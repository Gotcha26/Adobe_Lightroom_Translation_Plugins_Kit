"""
Nom du fichier : actions.py

Dépendances : gui.jobs, gui.translations, tools.extractor, tools.applicator, tools.translator, tools.toolbox,
core.paths, core.i18n

Description :
Actions de l'interface web : Préparer, Mettre à jour (AUTOSYNC), Restaurer, Nettoyer le dossier
temporaire, Comparer deux versions ou deux langues, Ajouter une langue. Chaque action fournit une
analyse à blanc (contenu de la boîte de confirmation, sans rien laisser dans le plugin) et
un runner qui exécute l'action avec des étapes lisibles (chaque runner refait ses propres
contrôles légers et lève NotAllowed). Restaurer copie d'abord l'état actuel dans une
sauvegarde neuve et sait retirer le fichier de langue installé par Préparer (annulation).
Aucune fonction métier interactive (input) n'est appelée.

Usage CLI :
    Non pourvu

Date : 2026-12-14
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import glob
import json
import os
import re
import shutil
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.i18n import _
from core.paths import (TOOL_FOLDER_NAMES, backup_once, find_latest_tool_output, fresh_backup_dir,
                        get_i18n_kit_path, get_tool_output_path)
from gui.jobs import JobContext
from gui.translations import installed_languages, language_progress


class UnknownAction(Exception):
    """Nom d'action inconnu."""


class NotAllowed(Exception):
    """Action refusée dans l'état actuel du plugin."""


def is_prepared(plugin_path: str) -> bool:
    """Vrai si la racine du plugin contient au moins un TranslatedStrings_*.txt."""
    return bool(glob.glob(os.path.join(plugin_path, "TranslatedStrings_*.txt")))


def lost_preparation(plugin_path: str) -> bool:
    """
    Vrai si l'outil a déjà écrit dans ce plugin (session Applicator avec sauvegardes) alors
    qu'aucun fichier de langue n'est présent : le plus souvent, une autre branche Git.
    """
    from tools.toolbox.restore_backup import find_applicator_sessions

    return not is_prepared(plugin_path) and bool(find_applicator_sessions(plugin_path))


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
        ignore_log=config.get("ignore_log", True),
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


def _review_pending(session: str) -> int:
    """Nombre de textes à vérifier relevés par une session de l'Extractor (#51)."""
    from tools.extractor.output import REVIEW_FILE_NAME

    try:
        with open(os.path.join(session, REVIEW_FILE_NAME), encoding="utf-8") as f:
            items = json.load(f).get("items", [])
        # Textes distincts, l'unité des décisions (un même texte peut figurer à plusieurs endroits)
        return len({item.get("text") for item in items if isinstance(item, dict)})
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


def _review_line(count: int) -> List[str]:
    """Ligne de l'analyse signalant les textes à vérifier (aucune s'il n'y en a pas)."""
    return [_("{n} texte(s) à décider (voir l'étape Trier)").format(n=count)] if count else []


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
            "review_pending": _review_pending(session),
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


def _origin_line(plugin_path: str, added: int) -> List[str]:
    """
    D'où viennent les nouveaux textes : du tri, ou reconnus d'office (#51). La ligne n'est
    donnée que si des décisions de tri y contribuent et si ce décompte retombe exactement
    sur le nombre annoncé au-dessus.
    """
    from gui.review import compute_review
    from tools.translator.config_loader import load_config

    if not added:
        return []
    try:
        counts = compute_review(plugin_path, load_config())["counts"]
    except Exception:  # explication facultative : jamais un échec de l'analyse
        return []
    # Sans décision de tri en attente, rien à expliquer : tout vient du code
    if counts["new_keys"] != added or not counts["new_from_review"]:
        return []
    return [_("dont {r} issu(s) de vos décisions de tri et {a} reconnu(s) d'office dans le code").format(
        r=counts["new_from_review"], a=counts["new_auto"])]


def _analyze_prepare(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    from tools.translator.config_loader import get_reference_lang

    title = _("Préparer le plugin")
    if is_prepared(plugin_path):
        return {"title": title, "lines": [], "backup_dir": None,
                "details": {"files": [], "added": [], "changed": []}, "allowed": False,
                "reason": _("Ce plugin est déjà préparé")}
    data = _dry_run(plugin_path, compare=False)
    lines = [
        _("{n} textes extraits dans {m} fichiers Lua").format(n=data["strings"], m=len(data["files"])),
        _("{k} lignes recevront un appel LOC").format(k=data["replacements"]),
        _("Le fichier TranslatedStrings_{ref}.txt sera installé à la racine du plugin").format(
            ref=get_reference_lang()),
    ] + _review_line(data["review_pending"])
    return {"title": title, "lines": lines, "backup_dir": _backup_parent(plugin_path),
            "details": {"files": data["files"], "added": [], "changed": []}, "allowed": True, "reason": None,
            "review_pending": data["review_pending"]}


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
    # Les langues citées sont celles dont le fichier existe déjà dans le plugin : la mise à
    # jour y ajoute les nouvelles clés, encore à traduire. Rien n'est choisi ici.
    if langs:
        first = _("{a} nouveaux textes → ajoutés, à traduire, aux langues déjà installées ({langs})").format(
            a=len(data["added"]), langs=langs)
    else:
        first = _("{a} nouveaux textes → ajoutés au fichier de référence (aucune autre langue installée)").format(
            a=len(data["added"]))
    lines = [
        first,
    ] + _origin_line(plugin_path, len(data["added"])) + [
        _("{c} textes modifiés → marqués à relire").format(c=len(data["changed"])),
        _("{m} fichiers Lua recevront des appels LOC").format(m=len(data["files"])),
        _("Sauvegarde automatique dans {dir}").format(dir=backup_dir),
    ] + _review_line(data["review_pending"])
    return {"title": title, "lines": lines, "backup_dir": backup_dir,
            "details": {"files": data["files"], "added": data["added"], "changed": data["changed"]},
            "allowed": True, "reason": None, "review_pending": data["review_pending"]}


def _runner_prepare(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    if is_prepared(plugin_path):
        raise NotAllowed(_("Ce plugin est déjà préparé"))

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
        # Session Applicator créée ici : son dossier de sauvegarde est connu avant toute écriture
        applicator_output = get_tool_output_path(plugin_path, "Applicator", create=True)
        backup_dir = os.path.join(applicator_output, "backups")
        # En cas d'échec, le résumé partiel permet d'« Annuler (restaurer) » depuis la page
        ctx.set_summary({"backup_dir": backup_dir, "installed": []})
        ok, report = process_plugin_directory(plugin_path, session, dry_run=False, create_backup=True,
                                              silent=True, backup_dir=backup_dir)
        if not ok:
            raise RuntimeError(_("{error} (sauvegarde des fichiers Lua : {dir})").format(
                error="; ".join(str(e.get("error", e)) for e in report.errors), dir=backup_dir))

        ctx.step(_("Installation du fichier de langue de référence"))
        try:
            ok, installed = install_translation_files(plugin_path, session)
            error = "" if ok else _("{filename} non généré par Extractor").format(filename=get_reference_filename())
        except OSError as exc:
            ok, installed, error = False, [], str(exc)
        if not ok:
            ctx.set_summary({"backup_dir": backup_dir, "installed": installed})
            raise RuntimeError(_("{error} (sauvegarde des fichiers Lua : {dir})").format(error=error, dir=backup_dir))

        ctx.step(_("Rapport"))
        summary = {
            "strings": strings,
            "files": len(_changed_files(report, plugin_path)),
            "replacements": report.stats["total_replacements"],
            "installed": installed,
            "backup_dir": backup_dir,
            "report_dir": applicator_output,
        }
        ctx.set_summary(summary)
        return summary

    return run


def _runner_autosync(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    if not is_prepared(plugin_path):
        raise NotAllowed(_("Ce plugin n'est pas encore préparé : utilisez Préparer"))

    def run(ctx: JobContext) -> Dict:
        from tools.toolbox.restore_backup import count_backup_files
        from tools.translator.autosync import run_autosync
        from tools.translator.config_loader import get_update_filename

        ctx.step(_("Analyse et sauvegarde"))
        ctx.step(_("Synchronisation (AUTOSYNC)"))
        results = run_autosync(plugin_path, assume_yes=True)
        # Sauvegarde propre à cette mise à jour (code et langues), connue aussi en cas d'échec :
        # « Annuler (restaurer) » vise celle-ci, jamais une plus ancienne
        backup_dir = results.get("backup_dir")
        backup = {"backup_dir": backup_dir} if backup_dir and count_backup_files(backup_dir) else {}
        if results["errors"]:
            ctx.set_summary(dict(backup))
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
                   "errors": results["errors"], "report_dir": compare_dir, **backup}
        ctx.set_summary(summary)
        return summary

    return run


_SESSION_RE = re.compile(r"^(\d{8}_\d{6})((?: \(\d+\))?)$")


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _refused(title: str, reason: str) -> Dict[str, Any]:
    """Résultat d'analyse d'une action refusée."""
    return {"title": title, "lines": [], "backup_dir": None,
            "details": {"files": [], "added": [], "changed": []}, "allowed": False, "reason": reason}


def _session_label(label: str) -> str:
    """Date lisible d'une session (YYYYMMDD_HHMMSS), sinon le libellé tel quel."""
    from tools.toolbox.restore_backup import format_timestamp

    match = _SESSION_RE.match(label)
    return format_timestamp(match.group(1)) + match.group(2) if match else label


def _translator_backup_sources(plugin_path: str) -> List[Tuple[str, str]]:
    """
    Sauvegardes de l'éditeur de traductions : (libellé, dossier) de chaque
    `<temp>/3_Translator/<session>/backups*` contenant au moins un .bak (sous-dossiers compris),
    la plus récente d'abord.
    """
    from core.paths import find_session_dirs
    from tools.toolbox.restore_backup import count_backup_files

    sources: List[Tuple[str, str]] = []
    for session in find_session_dirs(get_i18n_kit_path(plugin_path), "Translator"):
        stamp = os.path.basename(session)
        try:
            leaves = os.listdir(session)
        except OSError:
            continue
        found = []
        for leaf in leaves:
            match = re.fullmatch(r"backups(?:_(\d+))?", leaf)
            path = os.path.join(session, leaf)
            if not match or not os.path.isdir(path):
                continue
            # .bak cherchés aussi dans les sous-dossiers (copie de sûreté de ui/Dialog.lua…)
            if not count_backup_files(path):
                continue
            number = int(match.group(1)) if match.group(1) else 1
            suffix = "" if match.group(1) is None else " ({})".format(number)
            found.append((number, stamp + suffix, path))
        for _number, label, path in sorted(found, reverse=True):
            sources.append((label, path))
    return sources


def _all_restore_sources(plugin_path: str) -> List[Tuple[str, str]]:
    """Sources de restauration de la boîte à outils, puis sauvegardes de l'éditeur de traductions."""
    from tools.toolbox.restore_backup import find_restore_sources

    return list(find_restore_sources(plugin_path)) + _translator_backup_sources(plugin_path)


def _find_source(plugin_path: str, backup_dir: Optional[str]) -> Optional[Tuple[str, str]]:
    """Source de restauration (libellé, dossier) correspondant à `backup_dir`, ou None."""
    if not backup_dir:
        return None
    for label, path in _all_restore_sources(plugin_path):
        if _norm(path) == _norm(backup_dir):
            return label, path
    return None


def _restore_pairs(plugin_path: str, backup_dir: str) -> List[Tuple[str, str]]:
    from tools.toolbox.restore_backup import find_source_pairs

    return find_source_pairs(backup_dir, plugin_path)


def list_backup_sources(plugin_path: str) -> List[Dict[str, Any]]:
    """Sources de restauration du plugin, la plus récente d'abord, pour l'écran Restaurer."""
    from tools.toolbox.restore_backup import count_source_files

    sources = []
    for label, path in _all_restore_sources(plugin_path):
        sources.append({"label": label, "path": path,
                        "files": count_source_files(path, plugin_path), "date": _session_label(label)})
    return sources


# Fichier de langue installé par « Préparer » (retiré quand on annule la préparation)
_INSTALLED_RE = re.compile(r"^TranslatedStrings_[A-Za-z0-9_-]+\.txt$")


def original_pairs(plugin_path: str) -> List[Tuple[str, str]]:
    """
    Paires (fichier cible, .bak) qui ramènent les .lua à leur état d'avant le kit.

    « Préparer » et « Mettre à jour » écrivent tous deux dans les .lua, chacun dans sa
    propre session Applicator : pour un fichier touché plusieurs fois, c'est la sauvegarde
    de la session la **plus ancienne** qui porte l'état d'origine. Les sources sans
    horodatage (dossiers hors session, .bak posés à côté des fichiers) ne sont pas
    utilisées : rien ne permet de les situer dans le temps.
    """
    from tools.toolbox.restore_backup import find_applicator_sessions, find_backup_pairs_in_dir

    oldest: Dict[str, Tuple[str, str]] = {}
    # find_applicator_sessions trie de la plus récente à la plus ancienne : on la remonte
    for _label, backup_dir in reversed(find_applicator_sessions(plugin_path)):
        for target, bak in find_backup_pairs_in_dir(backup_dir, plugin_path):
            oldest.setdefault(_norm(target), (target, bak))
    return sorted(oldest.values(), key=lambda pair: pair[0])


def language_files(plugin_path: str) -> List[Dict[str, Any]]:
    """
    Fichiers de langue de la racine du plugin : `{"name", "generated"}`, triés par nom.

    `generated` dit si le fichier porte la signature du kit ; un fichier sans signature a
    pu être écrit à la main ou livré par l'auteur du plugin, et n'est donc jamais retiré
    sans un choix explicite de l'utilisateur.
    """
    from tools.translator.common import has_kit_header

    files = []
    if not os.path.isdir(plugin_path):
        return files
    for name in sorted(os.listdir(plugin_path)):
        if _INSTALLED_RE.match(name):
            files.append({"name": name, "generated": has_kit_header(os.path.join(plugin_path, name))})
    return files


def _installed_to_remove(plugin_path: str, pairs: List[Tuple[str, str]], params: Optional[Dict]) -> List[str]:
    """
    Chemins des fichiers `params["remove_installed"]` à retirer après la restauration (annulation
    de « Préparer »). Seuls des TranslatedStrings_xx.txt de la racine du plugin, que la sauvegarde
    ne restaure pas elle-même, sont acceptés (NotAllowed sinon) ; un fichier déjà absent est ignoré.
    """
    names = (params or {}).get("remove_installed") or []
    if not isinstance(names, list):
        raise NotAllowed(_("Requête invalide"))
    restored = {_norm(target) for target, _bak in pairs}
    paths: List[str] = []
    for name in names:
        path = os.path.join(plugin_path, name) if isinstance(name, str) else ""
        if not path or not _INSTALLED_RE.match(name) or _norm(path) in restored:
            raise NotAllowed(_("Fichier installé non retirable : {file}").format(file=name))
        if os.path.isfile(path):
            paths.append(path)
    return paths


def _analyze_restore(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    title = _("Restaurer une sauvegarde")
    source = _find_source(plugin_path, (params or {}).get("backup_dir"))
    if not source:
        return _refused(title, _("Sauvegarde introuvable pour ce plugin"))
    label, backup_dir = source
    pairs = _restore_pairs(plugin_path, backup_dir)
    if not pairs:
        return _refused(title, _("Cette sauvegarde ne contient aucun fichier"))
    try:
        installed = _installed_to_remove(plugin_path, pairs, params)
    except NotAllowed as e:
        return _refused(title, str(e))
    files = [os.path.relpath(src, plugin_path).replace("\\", "/") for src, _bak in pairs]
    lines = [_("{n} fichiers seront remplacés par leur sauvegarde du {date}").format(
        n=len(pairs), date=_session_label(label))]
    lines += [_("Le fichier {file} installé sera retiré").format(file=os.path.basename(path)) for path in installed]
    lines.append(_("L'état actuel sera d'abord copié dans une nouvelle sauvegarde"))
    return {"title": title, "lines": lines, "backup_dir": backup_dir,
            "details": {"files": files, "added": [], "changed": []}, "allowed": True, "reason": None}


def _runner_restore(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    source = _find_source(plugin_path, (params or {}).get("backup_dir"))
    if not source:
        raise NotAllowed(_("Sauvegarde introuvable pour ce plugin"))
    backup_dir = source[1]
    pairs = _restore_pairs(plugin_path, backup_dir)
    if not pairs:
        raise NotAllowed(_("Cette sauvegarde ne contient aucun fichier"))
    installed = _installed_to_remove(plugin_path, pairs, params)

    def run(ctx: JobContext) -> Dict:
        from tools.toolbox.restore_backup import restore_files

        # Copie de sûreté de tout ce qui va être écrasé ou retiré, dans un dossier neuf
        ctx.step(_("Copie de sûreté de l'état actuel"))
        safety_dir: Optional[str] = fresh_backup_dir(plugin_path)
        for target in [t for t, _bak in pairs] + installed:
            if os.path.isfile(target):
                backup_once(target, plugin_path, safety_dir)
        if not os.listdir(safety_dir):
            os.rmdir(safety_dir)
            safety_dir = None
        ctx.set_summary({"backup_dir": backup_dir, "safety_backup_dir": safety_dir})

        ctx.step(_("Restauration"))
        restored = restore_files(pairs)
        if restored != len(pairs):
            raise RuntimeError(_("{n} fichiers sur {total} restaurés").format(n=restored, total=len(pairs)))
        removed = []
        for path in installed:
            os.remove(path)
            removed.append(os.path.basename(path))
        ctx.step(_("Rapport"))
        summary = {"restored": restored, "removed": removed, "backup_dir": backup_dir,
                   "safety_backup_dir": safety_dir}
        ctx.set_summary(summary)
        return summary

    return run


def _langs_to_remove(plugin_path: str, params: Optional[Dict]) -> List[str]:
    """
    Chemins des fichiers de langue cochés dans `params["remove_langs"]`.

    Seuls des TranslatedStrings_xx.txt de la racine du plugin sont acceptés (NotAllowed
    sinon) ; un fichier déjà absent est ignoré.
    """
    names = (params or {}).get("remove_langs") or []
    if not isinstance(names, list):
        raise NotAllowed(_("Requête invalide"))
    present = {entry["name"] for entry in language_files(plugin_path)}
    paths: List[str] = []
    for name in names:
        if not isinstance(name, str) or not _INSTALLED_RE.match(name) or name not in present:
            raise NotAllowed(_("Fichier de langue non retirable : {file}").format(file=name))
        paths.append(os.path.join(plugin_path, name))
    return paths


def _undated_sources(plugin_path: str) -> bool:
    """
    Vrai s'il existe des sauvegardes sans horodatage, que le revert ne peut pas situer.

    Seules les sources de `find_restore_sources` comptent : les sessions Translator, bien
    que hors du périmètre du revert, sont datées — les compter ferait apparaître
    l'avertissement à chaque enregistrement de l'éditeur, et après chaque revert.
    """
    from tools.toolbox.restore_backup import find_applicator_sessions, find_restore_sources

    return len(find_restore_sources(plugin_path)) > len(find_applicator_sessions(plugin_path))


def _analyze_revert(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    title = _("Revenir à l'état d'origine")
    pairs = original_pairs(plugin_path)
    if not pairs:
        return _refused(title, _("Aucune sauvegarde de l'Applicator : rien à annuler"))
    try:
        removed = _langs_to_remove(plugin_path, params)
    except NotAllowed as e:
        return _refused(title, str(e))
    lines = [_("{n} fichiers Lua seront remis dans l'état d'avant le premier passage du kit").format(
        n=len(pairs))]
    lines += [_("Le fichier {file} sera retiré").format(file=os.path.basename(path)) for path in removed]
    # is_prepared ne regarde que la présence d'un TranslatedStrings_* : en laisser un
    # décoché laisse le plugin « préparé », donc « Préparer » refusé. Le dire ici.
    kept = len(language_files(plugin_path)) - len(removed)
    if kept > 0:
        lines.append(_("{n} fichier(s) de langue resteront : le plugin sera encore vu comme préparé").format(
            n=kept))
    if _undated_sources(plugin_path):
        lines.append(_("D'autres sauvegardes sans date existent et ne sont pas utilisées : voir Restaurer"))
    lines.append(_("L'état actuel sera d'abord copié dans une nouvelle sauvegarde"))
    lines.append(_("Le dossier temporaire n'est pas supprimé : utilisez Nettoyer ensuite"))
    files = [os.path.relpath(target, plugin_path).replace("\\", "/") for target, _bak in pairs]
    return {"title": title, "lines": lines, "backup_dir": None,
            "details": {"files": files, "added": [], "changed": []}, "allowed": True, "reason": None}


def _runner_revert(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    pairs = original_pairs(plugin_path)
    if not pairs:
        raise NotAllowed(_("Aucune sauvegarde de l'Applicator : rien à annuler"))
    removed = _langs_to_remove(plugin_path, params)

    def run(ctx: JobContext) -> Dict:
        from tools.toolbox.restore_backup import restore_files

        # Copie de sûreté de tout ce qui va être écrasé ou retiré, dans un dossier neuf :
        # elle reste dans le dossier temporaire, que cette action ne supprime jamais
        ctx.step(_("Copie de sûreté de l'état actuel"))
        safety_dir: Optional[str] = fresh_backup_dir(plugin_path)
        for target in [t for t, _bak in pairs] + removed:
            if os.path.isfile(target):
                backup_once(target, plugin_path, safety_dir)
        if not os.listdir(safety_dir):
            os.rmdir(safety_dir)
            safety_dir = None
        ctx.set_summary({"safety_backup_dir": safety_dir})

        ctx.step(_("Restauration"))
        restored = restore_files(pairs)
        if restored != len(pairs):
            raise RuntimeError(_("{n} fichiers sur {total} restaurés").format(n=restored, total=len(pairs)))
        gone = []
        for path in removed:
            if os.path.isfile(path):
                os.remove(path)
                gone.append(os.path.basename(path))

        ctx.step(_("Rapport"))
        summary = {"restored": restored, "removed": gone, "safety_backup_dir": safety_dir}
        ctx.set_summary(summary)
        return summary

    return run


def _temp_dir_refusal(plugin_path: str, temp_dir: str) -> Optional[str]:
    """Motif de refus de la suppression du dossier temporaire, ou None si elle est permise."""
    if not plugin_path:
        return _("Chemin du plugin manquant")
    if not os.path.isdir(temp_dir):
        return _("Aucun dossier temporaire à supprimer")
    real_plugin = os.path.normcase(os.path.realpath(plugin_path))
    real_temp = os.path.normcase(os.path.realpath(temp_dir))
    if os.path.islink(temp_dir) or os.path.dirname(real_temp) != real_plugin:
        return _("Le dossier temporaire est un lien ou sort du plugin : suppression refusée")
    return None


def _analyze_delete_temp(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    from tools.toolbox.delete_temp_dir import find_backup_dirs, format_size, get_dir_size, list_subdirs

    title = _("Supprimer le dossier temporaire")
    temp_dir = get_i18n_kit_path(plugin_path)
    reason = _temp_dir_refusal(plugin_path, temp_dir)
    if reason:
        return _refused(title, reason)
    size, count = get_dir_size(temp_dir)
    lines = [
        _("Le dossier {dir} ({size}, {n} fichiers) sera supprimé").format(
            dir=temp_dir, size=format_size(size), n=count),
        _("Il contient {k} sauvegardes").format(k=len(find_backup_dirs(temp_dir))),
    ]
    return {"title": title, "lines": lines, "backup_dir": None,
            "details": {"files": [d["name"] for d in list_subdirs(temp_dir)], "added": [], "changed": []},
            "allowed": True, "reason": None}


def _runner_delete_temp(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    temp_dir = get_i18n_kit_path(plugin_path)
    reason = _temp_dir_refusal(plugin_path, temp_dir)
    if reason:
        raise NotAllowed(reason)

    def run(ctx: JobContext) -> Dict:
        from tools.toolbox.delete_temp_dir import get_dir_size

        ctx.step(_("Suppression"))
        reason_now = _temp_dir_refusal(plugin_path, temp_dir)
        if reason_now:
            raise NotAllowed(reason_now)
        size, count = get_dir_size(temp_dir)
        shutil.rmtree(temp_dir)
        summary = {"deleted": temp_dir, "files": count, "bytes": size}
        ctx.set_summary(summary)
        return summary

    return run


def _analyze_compare_versions(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    title = _("Comparer deux versions")
    old, new = (params or {}).get("old"), (params or {}).get("new")
    if not old or not new or not os.path.exists(old) or not os.path.exists(new):
        return _refused(title, _("Deux fichiers existants sont nécessaires"))
    lines = [_("Comparaison de {old} avec {new}").format(old=old, new=new),
             _("Le rapport sera écrit dans le dossier temporaire du plugin")]
    return {"title": title, "lines": lines, "backup_dir": None,
            "details": {"files": [old, new], "added": [], "changed": []}, "allowed": True, "reason": None}


def _runner_compare_versions(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    if not _analyze_compare_versions(plugin_path, params)["allowed"]:
        raise NotAllowed(_("Deux fichiers existants sont nécessaires"))
    old, new = params["old"], params["new"]  # type: ignore[index]

    def run(ctx: JobContext) -> Dict:
        from tools.translator.compare import run_compare

        ctx.step(_("Comparaison"))
        report_dir = run_compare(old, new, get_tool_output_path(plugin_path, "Translator"))
        ctx.step(_("Rapport"))
        summary = {"report_dir": str(report_dir)}
        ctx.set_summary(summary)
        return summary

    return run


def _lang_files(plugin_path: str, params: Optional[Dict]) -> Optional[Tuple[str, str, str, str]]:
    """(langue 1, langue 2, fichier 1, fichier 2) si les deux langues existent à la racine du plugin."""
    lang1, lang2 = (params or {}).get("lang1"), (params or {}).get("lang2")
    if not lang1 or not lang2:
        return None
    file1 = os.path.join(plugin_path, "TranslatedStrings_{lang}.txt".format(lang=lang1))
    file2 = os.path.join(plugin_path, "TranslatedStrings_{lang}.txt".format(lang=lang2))
    if not os.path.isfile(file1) or not os.path.isfile(file2):
        return None
    return lang1, lang2, file1, file2


def _analyze_compare_langs(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    title = _("Comparer deux langues")
    found = _lang_files(plugin_path, params)
    if not found:
        return _refused(title, _("Deux langues installées sont nécessaires"))
    lang1, lang2, file1, file2 = found
    lines = [_("Comparaison des langues {lang1} et {lang2}").format(lang1=lang1, lang2=lang2),
             _("Le rapport sera écrit dans le dossier temporaire du plugin")]
    return {"title": title, "lines": lines, "backup_dir": None,
            "details": {"files": [os.path.basename(file1), os.path.basename(file2)], "added": [], "changed": []},
            "allowed": True, "reason": None}


def _runner_compare_langs(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    found = _lang_files(plugin_path, params)
    if not found:
        raise NotAllowed(_("Deux langues installées sont nécessaires"))
    lang1, lang2, file1, file2 = found

    def run(ctx: JobContext) -> Dict:
        from tools.translator.compare_langs import run_compare_langs

        ctx.step(_("Comparaison"))
        report_dir = run_compare_langs(file1, file2, lang1, lang2, get_tool_output_path(plugin_path, "Translator"))
        ctx.step(_("Rapport"))
        summary = {"report_dir": str(report_dir)}
        ctx.set_summary(summary)
        return summary

    return run


def _check_new_lang(plugin_path: str, params: Optional[Dict]) -> Tuple[Optional[str], Optional[str]]:
    """(code normalisé, motif de refus) : le code doit être valide et la langue pas déjà installée."""
    from tools.translator.addlang import validate_language_code
    from tools.translator.config_loader import get_reference_lang

    ok, code, error = validate_language_code(str((params or {}).get("lang") or ""))
    if not ok:
        return None, error or _("Code langue invalide")
    wanted = "translatedstrings_{lang}.txt".format(lang=code).lower()
    # Scan insensible à la casse : sous Windows TranslatedStrings_DE.txt est le même fichier que _de
    exists = os.path.isdir(plugin_path) and any(n.lower() == wanted for n in os.listdir(plugin_path))
    if exists or code in installed_languages(plugin_path) or code == get_reference_lang():
        return None, _("La langue {lang} est déjà installée").format(lang=code)
    return code, None


def _analyze_addlang(plugin_path: str, params: Optional[Dict]) -> Dict[str, Any]:
    title = _("Ajouter une langue")
    code, reason = _check_new_lang(plugin_path, params)
    if not code:
        return _refused(title, reason or "")
    lines = [_("Le fichier TranslatedStrings_{lang}.txt sera créé à la racine du plugin").format(lang=code)]
    return {"title": title, "lines": lines, "backup_dir": None,
            "details": {"files": ["TranslatedStrings_{lang}.txt".format(lang=code)], "added": [], "changed": []},
            "allowed": True, "reason": None}


def _runner_addlang(plugin_path: str, params: Optional[Dict]) -> Callable[[JobContext], Dict]:
    code, reason = _check_new_lang(plugin_path, params)
    if not code:
        raise NotAllowed(reason or "")

    def run(ctx: JobContext) -> Dict:
        from tools.translator.addlang import run_addlang_cli

        ctx.step(_("Création du fichier de langue"))
        recheck, reason_now = _check_new_lang(plugin_path, params)
        if not recheck:
            raise NotAllowed(reason_now or "")
        # force=False : la langue est absente (vérifié ci-dessus), aucune question ne peut être posée
        if not run_addlang_cli(plugin_path, code, force=False):
            raise RuntimeError(_("Le fichier de langue {lang} n'a pas pu être créé").format(lang=code))
        ctx.step(_("Rapport"))
        summary = {"lang": code, "file": os.path.join(plugin_path, "TranslatedStrings_{lang}.txt".format(lang=code))}
        ctx.set_summary(summary)
        return summary

    return run


ACTIONS: Dict[str, Tuple[Callable[[str, Optional[Dict]], Dict], Callable[[str, Optional[Dict]], Callable]]] = {
    "prepare": (_analyze_prepare, _runner_prepare),
    "autosync": (_analyze_autosync, _runner_autosync),
    "restore": (_analyze_restore, _runner_restore),
    "revert": (_analyze_revert, _runner_revert),
    "delete_temp": (_analyze_delete_temp, _runner_delete_temp),
    "compare_versions": (_analyze_compare_versions, _runner_compare_versions),
    "compare_langs": (_analyze_compare_langs, _runner_compare_langs),
    "addlang": (_analyze_addlang, _runner_addlang),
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
