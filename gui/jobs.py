"""
Nom du fichier : jobs.py

Dépendances : core.colors, core.i18n

Description :
Exécute les actions de l'interface web une à la fois, dans un thread. La sortie texte des
fonctions métier est capturée (codes ANSI retirés) et publiée sous forme d'événements
(étapes, lignes de journal, fin) dans une file, relayée ensuite en Server-Sent Events.
Tout input() est neutralisé (EOFError) pour ne jamais bloquer le serveur.
Attention : la redirection de stdout/stderr (et le remplacement de stdin) est globale au
processus. Pendant une action, tout ce qu'un thread imprime atterrit dans le journal du job ;
le serveur HTTP doit donc garder son `log_message` silencieux.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import contextlib
import io
import queue
import re
import secrets
import sys
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional

from core.colors import c
from core.i18n import _

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class Busy(Exception):
    """Levée quand une action est déjà en cours d'exécution."""

    def __init__(self) -> None:
        super().__init__(_("Une action est déjà en cours d'exécution."))


class Job:
    """État d'une action : étapes, résumé, erreur et file d'événements."""

    def __init__(self, name: str) -> None:
        self.id: str = secrets.token_hex(8)
        self.name: str = name
        self.status: str = "running"
        self.steps: List[Dict[str, str]] = []
        self.summary: Dict[str, Any] = {}
        self.error: Optional[str] = None
        self.events: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.thread: Optional[threading.Thread] = None

    def snapshot(self) -> Dict[str, Any]:
        """Retourne une copie sérialisable (JSON) de l'état courant."""
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "steps": [dict(s) for s in self.steps],
            "summary": dict(self.summary),
            "error": self.error,
        }


class JobContext:
    """Interface donnée au runner pour signaler étapes, lignes et résumé."""

    def __init__(self, job: Job) -> None:
        self._job = job

    def _emit_steps(self) -> None:
        self._job.events.put({"type": "step", "steps": [dict(s) for s in self._job.steps]})

    def _close_current(self, status: str = "done") -> None:
        """Termine l'étape en cours (si elle tourne) avec le statut donné."""
        steps = self._job.steps
        if steps and steps[-1]["status"] == "running":
            steps[-1]["status"] = status

    def step(self, label: str) -> None:
        """Termine l'étape courante en `done` et ouvre `label` en `running`."""
        self._close_current("done")
        self._job.steps.append({"label": label, "status": "running"})
        self._emit_steps()

    def log(self, line: str) -> None:
        """Publie une ligne de journal."""
        self._job.events.put({"type": "log", "line": line})

    def set_summary(self, summary: Dict[str, Any]) -> None:
        """Définit le résumé de l'action."""
        self._job.summary = dict(summary)


class _CapturingWriter:
    """Écrivain de type fichier : retire l'ANSI et émet une ligne par `\\n`."""

    def __init__(self, ctx: JobContext) -> None:
        self._ctx = ctx
        self._buffer = ""
        self._buffer_lock = threading.Lock()

    def write(self, text: str) -> int:
        # Le tampon est protégé : d'autres threads peuvent écrire sur stdout/stderr
        with self._buffer_lock:
            self._buffer += text
            *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            self._ctx.log(ANSI_RE.sub("", line.rstrip("\r")))
        return len(text)

    def flush(self) -> None:
        """Rien à faire : les lignes partielles sont émises par `finish`."""

    def finish(self) -> None:
        """Émet la dernière ligne partielle, s'il en reste une."""
        with self._buffer_lock:
            rest, self._buffer = self._buffer, ""
        if rest:
            self._ctx.log(ANSI_RE.sub("", rest.rstrip("\r")))


class JobManager:
    """Exécute au plus une action à la fois."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Job] = {}
        self._current: Optional[Job] = None

    def start(self, name: str, runner: Callable[[JobContext], Optional[Dict[str, Any]]]) -> Job:
        """Lance `runner` dans un thread ; lève `Busy` si une action tourne déjà."""
        if not self._lock.acquire(blocking=False):
            raise Busy()
        job = Job(name)
        self._jobs[job.id] = job
        self._current = job
        job.thread = threading.Thread(target=self._run, args=(job, runner), daemon=True)
        job.thread.start()
        return job

    @contextlib.contextmanager
    def exclusive(self) -> Iterator[None]:
        """
        Exclusivité non bloquante, avec le même verrou que `start` : lève `Busy` si une action
        (ou une autre opération exclusive) est en cours ; sinon aucune action ne peut démarrer
        tant que le bloc `with` s'exécute (analyse, enregistrement, écriture de la configuration).
        """
        if not self._lock.acquire(blocking=False):
            raise Busy()
        try:
            yield
        finally:
            self._lock.release()

    def _run(self, job: Job, runner: Callable[[JobContext], Optional[Dict[str, Any]]]) -> None:
        ctx = JobContext(job)
        writer = _CapturingWriter(ctx)
        colors_were_enabled = c.enabled
        old_stdin = sys.stdin
        final = "failed"
        try:
            c.disable()
            sys.stdin = io.StringIO()
            try:
                with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
                    result = runner(ctx)
                writer.finish()
                if result is not None:
                    job.summary = dict(result)
                ctx._close_current("done")
                final = "done"
            except BaseException as e:  # noqa: BLE001 - toute erreur doit clore proprement le job
                writer.finish()
                ctx._close_current("failed")
                job.error = str(e)
        finally:
            sys.stdin = old_stdin
            if colors_were_enabled:
                c.enable()
            ctx._emit_steps()
            # Statut posé au plus près de la libération du verrou (fenêtre minimale pour un poller)
            job.status = final
            job.events.put({"type": "done", "status": job.status, "summary": job.summary, "error": job.error})
            self._current = None
            self._lock.release()

    def get(self, job_id: str) -> Optional[Job]:
        """Retourne le job d'identifiant donné, ou None."""
        return self._jobs.get(job_id)

    def current(self) -> Optional[Job]:
        """Retourne le job en cours, ou None."""
        return self._current

    def wait(self, job_id: str, timeout: float) -> Job:
        """Attend la fin du job (KeyError si inconnu) et le retourne."""
        job = self._jobs[job_id]
        if job.thread is not None:
            job.thread.join(timeout)
        return job
