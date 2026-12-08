"""
Nom du fichier : actions.py

Dépendances : gui.jobs, gui.translations, tools.extractor, tools.applicator, tools.translator, core.paths, core.i18n

Description :
Actions Préparer et Mettre à jour (AUTOSYNC) de l'interface web. Chaque action fournit une
analyse à blanc (contenu de la boîte de confirmation, sans rien laisser dans le plugin) et
un runner qui exécute l'action avec des étapes lisibles. Aucune fonction métier
interactive (input) n'est appelée.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import glob
import json
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.i18n import _
from core.paths import TOOL_FOLDER_NAMES, find_latest_tool_output, get_i18n_kit_path
from gui.jobs import JobContext
from gui.translations import installed_languages, language_progress


class UnknownAction(Exception):
    """Nom d'action inconnu."""


class NotAllowed(Exception):
    """Action refusée dans l'état actuel du plugin."""


def is_prepared(plugin_path: str) -> bool:
    """Vrai si la racine du plugin contient au moins un TranslatedStrings_*.txt."""
    return bool(glob.glob(os.path.join(plugin_path, "TranslatedStrings_*.txt")))


def _backup_parent(plugin_path: str) -> str:
    """Dossier qui contiendra la session Applicator (et ses sauvegardes) à l'exécution."""
    return os.path.join(get_i18n_kit_path(plugin_path), TOOL_FOLDER_NAMES.get("Applicator", "2_Applicator"))


def _extract(plugin_path: str) -> str:
    """Lance l'Extractor selon la configuration ; renvoie le dossier de la session créée."""
    from tools.extractor.main import run_extraction
    from tools.translator.config_loader import get_prefix, get_reference_lang, load_config

    config = load_config()
    run_extraction(
        plugin_path=plugin_path,
        output_dir="",
        prefix=get_prefix(),
        lang=get_reference_lang(),
        exclude_files=config.get("exclude_files") or [],
        min_length=config.get("min_length", 3),
        ignore_log=True,
        silent=True,
    )
    session = find_latest_tool_output(plugin_path, "Extractor")
    if not session:
        raise RuntimeError(_("Extraction échouée - aucun répertoire généré"))
    return session


def _changed_files(report: Any, plugin_path: str) -> List[str]:
    """Fichiers Lua distincts touchés par un rapport Applicator, relatifs au plugin."""
    files: List[str] = []
    for change in report.changes:
        rel = os.path.relpath(change["file"], plugin_path).replace("\\", "/") \
            if os.path.isabs(change["file"]) else str(change["file"]).replace("\\", "/")
        if rel not in files:
            files.append(rel)
    return files


def _dry_run(plugin_path: str, compare: bool) -> Dict[str, Any]:
    """Extraction temporaire + Applicator à blanc ; ne laisse aucune session derrière elle."""
    from tools.applicator.main import process_plugin_directory
    from tools.translator.autosync import _remove_new_sessions, _snapshot_sessions
    from tools.translator.common import parse_translation_file
    from tools.translator.compare import VersionComparator
    from tools.translator.config_loader import get_reference_filename

    kit = get_i18n_kit_path(plugin_path)
    kit_dirs = [kit] + [os.path.join(kit, n) for n in TOOL_FOLDER_NAMES.values()]
    dirs_before = {d for d in kit_dirs if os.path.isdir(d)}
    before = _snapshot_sessions(plugin_path)
    try:
        session = _extract(plugin_path)
        ok, report = process_plugin_directory(plugin_path, session, dry_run=True, create_backup=False, silent=True)
        if not ok:
            raise RuntimeError("; ".join(str(e.get("error", e)) for e in report.errors))
        new_file = os.path.join(session, get_reference_filename())
        new_strings = parse_translation_file(new_file) if os.path.isfile(new_file) else {}
        result: Dict[str, Any] = {
            "strings": len(new_strings),
            "files": _changed_files(report, plugin_path),
            "replacements": report.stats["total_replacements"],
            "added": [], "changed": [],
        }
        if compare:
            old_file = os.path.join(plugin_path, get_reference_filename())
            old_strings = parse_translation_file(old_file) if os.path.isfile(old_file) else {}
            diff = VersionComparator(old_strings, new_strings).compare()
            result["added"] = sorted(diff["added"])
            result["changed"] = sorted(diff["changed"])
        return result
    finally:
        _remove_new_sessions(plugin_path, before)
        # Dossiers d'outil (puis dossier temporaire) créés par l'analyse et restés vides
        for d in sorted(kit_dirs, key=len, reverse=True):
            if d not in dirs_before and os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)


def _analyze_prepare(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    from tools.translator.config_loader import get_reference_lang

    title = _("Préparer le plugin")
    if is_prepared(plugin_path):
        return {"title": title, "lines": [], "backup_dir": None,
                "details": {"files": [], "added": [], "changed": []}, "allowed": False,
                "reason": _("Ce plugin est déjà préparé : utilisez Mettre à jour")}
    data = _dry_run(plugin_path, compare=False)
    lines = [
        _("{n} textes extraits dans {m} fichiers Lua").format(n=data["strings"], m=len(data["files"])),
        _("{k} lignes recevront un appel LOC").format(k=data["replacements"]),
        _("Le fichier TranslatedStrings_{ref}.txt sera installé à la racine du plugin").format(
            ref=get_reference_lang()),
    ]
    return {"title": title, "lines": lines, "backup_dir": _backup_parent(plugin_path),
            "details": {"files": data["files"], "added": [], "changed": []}, "allowed": True, "reason": None}


def _analyze_autosync(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    from tools.translator.config_loader import get_reference_lang

    title = _("Mettre à jour le plugin")
    if not is_prepared(plugin_path):
        return {"title": title, "lines": [], "backup_dir": None,
                "details": {"files": [], "added": [], "changed": []}, "allowed": False,
                "reason": _("Ce plugin n'est pas encore préparé : utilisez Préparer")}
    data = _dry_run(plugin_path, compare=True)
    ref = get_reference_lang()
    langs = ", ".join(lang for lang in installed_languages(plugin_path) if lang != ref)
    backup_dir = _backup_parent(plugin_path)
    lines = [
        _("{a} nouveaux textes → ajoutés aux langues {langs}").format(a=len(data["added"]), langs=langs),
        _("{c} textes modifiés → marqués à relire").format(c=len(data["changed"])),
        _("{m} fichiers Lua recevront des appels LOC").format(m=len(data["files"])),
        _("Sauvegarde automatique dans {dir}").format(dir=backup_dir),
    ]
    return {"title": title, "lines": lines, "backup_dir": backup_dir,
            "details": {"files": data["files"], "added": data["added"], "changed": data["changed"]},
            "allowed": True, "reason": None}


def _runner_prepare(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    if is_prepared(plugin_path):
        raise NotAllowed(_("Ce plugin est déjà préparé : utilisez Mettre à jour"))

    def run(ctx: JobContext) -> Dict:
        from tools.applicator.main import process_plugin_directory
        from tools.translator.common import parse_translation_file
        from tools.translator.config_loader import get_reference_filename
        from tools.translator.install import install_translation_files

        ctx.step(_("Extraction"))
        session = _extract(plugin_path)
        ref_file = os.path.join(session, get_reference_filename())
        strings = len(parse_translation_file(ref_file)) if os.path.isfile(ref_file) else 0

        ctx.step(_("Pose des clés LOC"))
        ok, report = process_plugin_directory(plugin_path, session, dry_run=False, create_backup=True, silent=True)
        if not ok:
            raise RuntimeError("; ".join(str(e.get("error", e)) for e in report.errors))

        ctx.step(_("Installation du fichier de langue de référence"))
        ok, installed = install_translation_files(plugin_path, session)
        if not ok:
            raise RuntimeError(_("{filename} non généré par Extractor").format(filename=get_reference_filename()))

        ctx.step(_("Rapport"))
        summary = {
            "strings": strings,
            "files": len(_changed_files(report, plugin_path)),
            "replacements": report.stats["total_replacements"],
            "installed": installed,
            "report_dir": find_latest_tool_output(plugin_path, "Applicator"),
        }
        ctx.set_summary(summary)
        return summary

    return run


def _runner_autosync(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    def run(ctx: JobContext) -> Dict:
        from tools.translator.autosync import run_autosync
        from tools.translator.config_loader import get_update_filename

        ctx.step(_("Analyse et sauvegarde"))
        ctx.step(_("Synchronisation (AUTOSYNC)"))
        results = run_autosync(plugin_path, assume_yes=True)
        if results["errors"]:
            raise RuntimeError("; ".join(results["errors"]))

        ctx.step(_("Rapport"))
        added = changed = 0
        compare_dir = results.get("compare_dir")
        update_json = os.path.join(compare_dir, get_update_filename()) if compare_dir else ""
        if update_json and os.path.isfile(update_json):
            with open(update_json, "r", encoding="utf-8") as f:
                stats = json.load(f).get("summary", {})
            added, changed = stats.get("added", 0), stats.get("changed", 0)
        todo = {lang: total - ok for lang, (ok, total) in language_progress(plugin_path).items()}
        summary = {"added": added, "changed": changed, "todo": todo,
                   "errors": results["errors"], "report_dir": compare_dir}
        ctx.set_summary(summary)
        return summary

    return run


ACTIONS: Dict[str, Tuple[Callable[[str, Optional[Dict]], Dict], Callable[[str, Optional[Dict]], Callable]]] = {
    "prepare": (_analyze_prepare, _runner_prepare),
    "autosync": (_analyze_autosync, _runner_autosync),
}


def _get(name: str) -> Tuple[Callable, Callable]:
    try:
        return ACTIONS[name]
    except KeyError:
        raise UnknownAction(name) from None


def analyze(name: str, plugin_path: str, params: Optional[Dict] = None) -> Dict[str, Any]:
    """Analyse à blanc : contenu de la boîte de confirmation de l'action."""
    return _get(name)[0](plugin_path, params)


def runner(name: str, plugin_path: str, params: Optional[Dict] = None) -> Callable[[JobContext], Dict]:
    """Construit le runner de l'action, à passer à `JobManager.start`."""
    return _get(name)[1](plugin_path, params)
