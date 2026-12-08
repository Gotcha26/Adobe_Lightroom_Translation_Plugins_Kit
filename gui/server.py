"""
Nom du fichier : server.py

Dépendances : gui.api, gui.jobs, core.i18n

Description :
Serveur HTTP local de l'interface web (127.0.0.1 uniquement). Protégé par un jeton aléatoire
(cookie lrtk_key ou en-tête X-LRTK-Key), contrôle de l'en-tête Host sur toute requête et de
l'en-tête Origin sur les POST, taille
de corps limitée, fichiers statiques de gui/static servis sans cache. Le flux SSE
/api/jobs/<id>/events est écrit ici ; les autres routes /api/* sont déléguées à gui.api.Api.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import json
import os
import queue
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, unquote, urlparse

from core.i18n import _
from gui.api import Api
from gui.jobs import JobManager

COOKIE_NAME = "lrtk_key"
KEY_HEADER = "X-LRTK-Key"
MAX_BODY = 1024 * 1024  # 1 MiB
EVENTS_RE = re.compile(r"^/api/jobs/([0-9a-f]+)/events$")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}


def _same_key(supplied: str, token: str) -> bool:
    """Compare deux clés en temps constant, y compris si `supplied` n'est pas en ASCII."""
    if not supplied:
        return False
    return secrets.compare_digest(supplied.encode("utf-8", "surrogateescape"),
                                  token.encode("utf-8", "surrogateescape"))


class Handler(BaseHTTPRequestHandler):
    """Gestionnaire de requêtes ; l'état (jeton, API) est porté par `self.server`."""

    protocol_version = "HTTP/1.0"

    def log_message(self, format, *args):  # noqa: A002 - signature imposée
        """Silencieux : les jobs capturent stdout/stderr pour tout le processus."""

    # -- réponses -------------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str,
              extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8")

    def _send_html_error(self, status: int, message: str) -> None:
        html = f'<!doctype html><meta charset="utf-8"><p>{message}</p>'
        self._send(status, html.encode("utf-8"), "text/html; charset=utf-8")

    # -- contrôles ------------------------------------------------------

    def _cookie_key(self) -> str:
        for part in self.headers.get("Cookie", "").split(";"):
            name, _sep, value = part.strip().partition("=")
            if name == COOKIE_NAME:
                return value
        return ""

    def _token_ok(self) -> bool:
        token = self.server.token
        supplied = self.headers.get(KEY_HEADER) or self._cookie_key()
        return _same_key(supplied, token)

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        port = self.server.server_address[1]
        return origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    # -- méthodes HTTP --------------------------------------------------

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def _host_ok(self) -> bool:
        """En-tête Host attendu : 127.0.0.1 ou localhost sur notre port (parade au DNS rebinding)."""
        port = self.server.server_address[1]
        return (self.headers.get("Host") or "").lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _handle(self, method: str) -> None:
        try:
            parsed = urlparse(self.path)
            if not self._host_ok():
                self._send_html_error(403, _("Hôte refusé"))
            elif parsed.path.startswith("/api/"):
                self._handle_api(method, parsed)
            elif method == "GET":
                self._handle_static(parsed)
            else:
                self._send_html_error(404, _("Introuvable"))
        except Exception:  # aucune requête ne doit laisser la connexion sans réponse
            try:
                if urlparse(self.path).path.startswith("/api/"):
                    self._send_json(500, {"error": _("Erreur interne")})
                else:
                    self._send_html_error(500, _("Erreur interne"))
            except Exception:
                pass

    def _handle_api(self, method: str, parsed) -> None:
        if not self._token_ok():
            self._send_json(403, {"error": _("Clé invalide : relancez la GUI")})
            return
        if method == "GET":
            events_match = EVENTS_RE.match(parsed.path)
            if events_match:
                self._stream_events(events_match.group(1))
                return
        body: Optional[Dict] = None
        if method == "POST":
            if not self._origin_ok():
                self._send_json(403, {"error": _("Origine refusée")})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self._send_json(400, {"error": _("Requête invalide")})
                return
            if length < 0:
                self._send_json(400, {"error": _("Requête invalide")})
                return
            if length > MAX_BODY:
                self._drain(length)
                self._send_json(413, {"error": _("Requête trop volumineuse")})
                return
            if length:
                try:
                    body = json.loads(self.rfile.read(min(length, MAX_BODY)).decode("utf-8"))
                except ValueError:
                    self._send_json(400, {"error": _("JSON invalide")})
                    return
                if not isinstance(body, dict):
                    self._send_json(400, {"error": _("JSON invalide")})
                    return
        try:
            status, payload = self.server.api.dispatch(method, parsed.path, parse_qs(parsed.query), body)
        except Exception:  # une route ne doit jamais faire tomber le serveur ni fuiter son erreur
            status, payload = 500, {"error": _("Erreur interne")}
        self._send_json(status, payload)

    def _write_event(self, event: Dict[str, Any]) -> None:
        self.wfile.write(f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8"))
        self.wfile.flush()

    def _stream_events(self, job_id: str) -> None:
        """Relaie les événements d'un job en Server-Sent Events, jusqu'à l'événement `done`.

        Limite assumée : `queue.get` consomme les événements, un second client SSE sur le même
        job manquerait ceux déjà lus (un onglet par job). Un job déjà terminé à la connexion
        est rejoué depuis son instantané (étapes courantes puis fin), ce qui couvre une
        reconnexion tardive.
        """
        job = self.server.api.jobs.get(job_id)
        if job is None:
            self._send_json(404, {"error": _("Job inconnu")})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            if job.status != "running":
                snap = job.snapshot()
                self._write_event({"type": "step", "steps": snap["steps"]})
                self._write_event({"type": "done", "status": snap["status"],
                                   "summary": snap["summary"], "error": snap["error"]})
                return
            while True:
                try:
                    event = job.events.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                self._write_event(event)
                if event.get("type") == "done":
                    return
        except ConnectionError:
            pass

    def _drain(self, length: int) -> None:
        """Consomme (sans le garder) un corps refusé, pour que le client reçoive bien la réponse."""
        remaining = min(length, 16 * MAX_BODY)
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    def _handle_static(self, parsed) -> None:
        set_cookie: Dict[str, str] = {}
        rel = unquote(parsed.path)
        if rel in ("", "/"):
            supplied = (parse_qs(parsed.query).get("key") or [""])[0]
            if _same_key(supplied, self.server.token):
                set_cookie = {"Set-Cookie": f"{COOKIE_NAME}={self.server.token}; Path=/; SameSite=Strict; HttpOnly"}
            elif not self._token_ok():
                self._send_html_error(403, _("Clé invalide : relancez la GUI"))
                return
            rel = "/index.html"
        if (".." in rel or "\\" in rel or "\x00" in rel or ":" in rel
                or os.path.isabs(rel.lstrip("/")) or os.path.splitdrive(rel.lstrip("/"))[0]):
            self._send_html_error(404, _("Introuvable"))
            return
        full = os.path.realpath(os.path.join(STATIC_DIR, rel.lstrip("/")))
        root = os.path.realpath(STATIC_DIR)
        content_type = CONTENT_TYPES.get(os.path.splitext(full)[1].lower())
        if (content_type is None or os.path.commonpath([root, full]) != root
                or not os.path.isfile(full)):
            self._send_html_error(404, _("Introuvable"))
            return
        with open(full, "rb") as f:
            self._send(200, f.read(), content_type, set_cookie)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    token: str
    api: Api


class GuiServer:
    """Serveur local de la GUI : jeton, API et cycle de vie."""

    def __init__(self, base_dir: str, port: int = 0, open_browser: bool = True) -> None:
        from LocalizationToolKit import ConfigManager  # import paresseux (évite les cycles)

        self.base_dir = base_dir
        self.open_browser = open_browser
        self.token = secrets.token_urlsafe(32)
        self.config = ConfigManager(base_dir)
        self.jobs = JobManager()
        self.api = Api(self.config, self.jobs)
        self.api.on_quit = self.shutdown
        self._httpd = _Server(("127.0.0.1", port), Handler)
        self._httpd.token = self.token
        self._httpd.api = self.api
        self.port: int = self._httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/?key={self.token}"
        self._thread: Optional[threading.Thread] = None
        self._closed = False
        self._lock = threading.Lock()

    def start(self) -> None:
        """Démarre le serveur dans un thread, puis ouvre le navigateur si demandé."""
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        if self.open_browser:
            webbrowser.open(self.url)

    def serve_forever(self) -> None:
        """Bloque jusqu'à `shutdown()` (démarre le serveur au besoin)."""
        if self._thread is None:
            self.start()
        # join() sans délai n'est pas interruptible par Ctrl+C sous Windows (bpo-29971)
        while self._thread.is_alive():
            self._thread.join(0.5)

    def shutdown(self) -> None:
        """Arrête le serveur et libère le port (idempotent)."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if self._thread is not None:
            self._httpd.shutdown()
        self._httpd.server_close()
