"""
Nom du fichier : review_export.py

Dépendances : gui.review, core.paths, core.i18n

Description :
Aller-retour de tri des textes à vérifier avec un agent IA (#51). write_review_export écrit
un ou plusieurs fichiers REVIEW_<horodatage>.ai.txt : des blocs F (fonction + rang
d'argument, décision always / never) puis des blocs T (un texte distinct et ses endroits,
décision translate / ignore), et un manifeste review_<horodatage>.json qui relie chaque
identifiant à sa fonction ou à son texte. read_review_import relit la réponse : chaque bloc
doit avoir un identifiant connu du manifeste, recopier son texte (blocs T) ou sa fonction et
son rang (blocs F) à l'identique et porter une décision reconnue, sinon il est refusé ; un
collage qui enchaîne plusieurs exports est relu export par export, chacun avec son manifeste. apply_review_import écrit toutes les
décisions en une seule écriture de .i18n_kit.json, par fichier pour les textes (jamais plus
large qu'un clic) ; une décision de texte s'applique après celle de sa fonction.

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from core.i18n import _
from core.paths import get_i18n_kit_path
from gui.review import _apply, _read_rules, _review_lists, _write_rules, apply_rule

EXPORT_HEADER_TAG = "# review export "
FUNCTION_DECISIONS = {"always": "display", "never": "ignore"}
TEXT_DECISIONS = ("translate", "ignore")
MAX_LINE_CONTENT = 160

# Instructions à l'agent : en anglais, comme l'export de traduction
INSTRUCTIONS = """\
# You are sorting strings found in the Lua code of an Adobe Lightroom Classic plugin.
# For each block, decide whether the string is text SHOWN TO THE USER (dialog, label,
# progress caption, error message displayed in Lightroom) or a technical value (identifier,
# setting name, file name, format, value compared or sent to a server, log-only message).
# Do NOT translate anything. Only fill the DECISION line of each block:
#   F blocks (a function and the index of the argument receiving these strings):
#     DECISION: always   -> every string passed to this argument is shown to the user
#     DECISION: never    -> no string passed to this argument is shown
#     (leave empty when the function mixes both: decide the T blocks instead)
#   T blocks (one distinct string and the places where it is written):
#     DECISION: translate -> shown to the user
#     DECISION: ignore    -> technical
#     (leave empty when unsure)
# A T decision wins over the F decision of its function for that string.
# Never change the TEXT line, the block identifiers or the first line of this file.
"""

_BLOCK_START = re.compile(r"^### (\S+)", re.M)
_FUNCTION_HEADER = re.compile(r"^### (\S+) (\S+) arg (\d+)\b")
_STAMP = re.compile(r"^[0-9_-]+$")
_EXPORT_HEADER = re.compile(r"^" + re.escape(EXPORT_HEADER_TAG) + r"\S+", re.M)


class ReviewImportError(Exception):
    """Réponse illisible : sans en-tête d'export, ou manifeste introuvable."""


def review_ai_dir(plugin: str) -> str:
    """Dossier des exports de tri : <dossier temporaire du kit>/Review/ai (créé)."""
    path = os.path.join(get_i18n_kit_path(plugin), "Review", "ai")
    os.makedirs(path, exist_ok=True)
    return path


def _function_block(block_id: str, group: Dict[str, Any]) -> str:
    lines = ["### {id} {name} arg {arg} ({count} {unit})".format(
        id=block_id, name=group["name"], arg=group["arg"], count=group["count"],
        unit="text" if group["count"] == 1 else "texts")]
    for item in group["items"]:
        lines.append("- {text}  {file}:{line}".format(
            text=json.dumps(item["text"], ensure_ascii=False), file=item["file"], line=item["line"]))
    lines.append("DECISION:")
    return "\n".join(lines) + "\n"


def _text_block(entry: Dict[str, Any]) -> str:
    n = len(entry["places"])
    lines = ["### {id} ({n} {unit})".format(id=entry["id"], n=n, unit="place" if n == 1 else "places"),
             "TEXT: " + json.dumps(entry["text"], ensure_ascii=False)]
    for place in entry["places"]:
        lines.append("- {file}:{line}  {code}".format(
            file=place["file"], line=place["line"], code=place["line_content"][:MAX_LINE_CONTENT]))
    lines.append("DECISION:")
    return "\n".join(lines) + "\n"


def _new_stamp(out_dir: str) -> str:
    """Horodatage libre dans out_dir (suffixe -2, -3… si la seconde est déjà prise)."""
    base = datetime.now().strftime("%Y%m%d_%H%M%S")
    stamp, n = base, 1
    while os.path.exists(os.path.join(out_dir, "review_%s.json" % stamp)):
        n += 1
        stamp = "%s-%d" % (base, n)
    return stamp


def _frame(plugin: str) -> str:
    """Titre encadré (comme l'export de traduction) et dossier du plugin, pour qu'un agent
    puisse ouvrir les fichiers cités."""
    rule = "# " + "=" * 76 + "\n"
    return (rule + "# ASSISTED REVIEW — sort only, do not translate\n" + rule
            + "# Plugin folder: %s\n" % plugin
            + "# The places below are paths relative to that folder: open the files when the\n"
            + "# quoted line is not enough to decide.\n#\n")


def write_review_export(plugin: str, review: Dict[str, Any], chunk: int = 150,
                        texts: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Écrit les fichiers à donner à l'agent et leur manifeste.

    Args:
        review: retour de gui.review.compute_review
        chunk: blocs par fichier (0 : un seul fichier)
        texts: textes affichés dans la page ; donnés, eux seuls partent (None : tous)

    Returns:
        {"dir": dossier, "files": [noms des fichiers], "blocks": nombre de blocs}
    """
    out_dir = review_ai_dir(plugin)
    stamp = _new_stamp(out_dir)
    manifest: Dict[str, Any] = {"stamp": stamp, "functions": {}, "texts": {}}
    blocks: List[str] = []
    wanted = None if texts is None else set(texts)

    def leaves(item: Dict[str, Any]) -> bool:
        # Seuls les textes encore à décider partent chez l'agent
        return item.get("decision") is None and (wanted is None or item["text"] in wanted)

    functions = []
    for group in review["functions"]:
        if group.get("generic"):
            continue  # string.format, table.insert… : ses textes se décident un par un (blocs T)
        items = [item for item in group["items"] if leaves(item)]
        if items:
            functions.append(dict(group, items=items, count=len(items)))
    for n, group in enumerate(functions, 1):
        block_id = "F%d" % n
        manifest["functions"][block_id] = {"name": group["name"], "arg": group["arg"]}
        blocks.append(_function_block(block_id, group))
    for entry in (e for e in review["texts"] if leaves(e)):
        files = []
        for place in entry["places"]:
            if place["file"] not in files:
                files.append(place["file"])
        manifest["texts"][entry["id"]] = {"text": entry["text"], "files": files}
        blocks.append(_text_block(entry))

    size = chunk if chunk > 0 else max(len(blocks), 1)
    parts = [blocks[i:i + size] for i in range(0, len(blocks), size)] or [[]]
    names = []
    for k, part in enumerate(parts, 1):
        name = "REVIEW_%s.ai.txt" % stamp if len(parts) == 1 else "REVIEW_%s_%d.ai.txt" % (stamp, k)
        header = EXPORT_HEADER_TAG + stamp + "\n"
        if len(parts) > 1:
            header += "# part %d/%d\n" % (k, len(parts))
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(header + _frame(plugin) + INSTRUCTIONS + "\n" + "\n".join(part))
        names.append(name)
    with open(os.path.join(out_dir, "review_%s.json" % stamp), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    return {"dir": out_dir, "files": names, "blocks": len(blocks)}


def store_pasted(plugin: str, content: str) -> str:
    """Garde trace d'une réponse collée à côté des exports ; jamais écrasée."""
    out_dir = review_ai_dir(plugin)
    base = datetime.now().strftime("%Y%m%d_%H%M%S")
    path, n = os.path.join(out_dir, "IMPORT_%s.ai.txt" % base), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(out_dir, "IMPORT_%s-%d.ai.txt" % (base, n))
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def _manifest(plugin: str, text: str) -> Dict[str, Any]:
    match = re.search(r"^" + re.escape(EXPORT_HEADER_TAG) + r"(\S+)", text, re.M)
    if not match:
        raise ReviewImportError(_("Réponse sans en-tête « {tag}… » : ce n'est pas un export de tri").format(
            tag=EXPORT_HEADER_TAG.strip()))
    stamp = match.group(1)
    missing = ReviewImportError(_("Export {stamp} introuvable dans {dir}").format(
        stamp=stamp, dir=review_ai_dir(plugin)))
    # Tampon écrit par _new_stamp : chiffres, _ et -. Tout autre (« ../x ») viserait un autre fichier
    if not _STAMP.match(stamp):
        raise missing
    try:
        with open(os.path.join(review_ai_dir(plugin), "review_%s.json" % stamp), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        raise missing
    if (not isinstance(manifest, dict) or not isinstance(manifest.get("functions"), dict)
            or not isinstance(manifest.get("texts"), dict)):
        raise missing
    return manifest


def _valid_function_target(target: Any) -> bool:
    """Entrée F du manifeste exploitable : nom non vide, rang entier >= 0."""
    return (isinstance(target, dict) and isinstance(target.get("name"), str) and bool(target["name"])
            and isinstance(target.get("arg"), int) and not isinstance(target["arg"], bool)
            and target["arg"] >= 0)


def _valid_text_target(target: Any) -> bool:
    """Entrée T du manifeste exploitable : texte non vide, fichiers en liste de chaînes."""
    return (isinstance(target, dict) and isinstance(target.get("text"), str) and bool(target["text"])
            and isinstance(target.get("files"), list) and all(isinstance(f, str) for f in target["files"]))


def _segments(texts: List[str]) -> List[str]:
    """
    Découpe chaque texte à chaque en-tête d'export : des réponses de deux exports collées
    l'une après l'autre sont relues chacune avec son propre manifeste (les identifiants F
    changent d'un export à l'autre). Le texte avant le premier en-tête (bavardage de
    l'agent) est écarté ; un texte sans en-tête est gardé tel quel, et refusé par _manifest.
    """
    segments = []
    for text in texts:
        # « UTF-8 avec BOM » (Bloc-notes et autres éditeurs Windows)
        text = text.lstrip("\ufeff")
        starts = [m.start() for m in _EXPORT_HEADER.finditer(text)]
        if not starts:
            segments.append(text)
            continue
        segments.extend(text[a:b] for a, b in zip(starts, starts[1:] + [len(text)]))
    return segments


def _field(block: str, name: str):
    match = re.search(r"^" + name + r":[ \t]*(.*)$", block, re.M)
    return None if match is None else match.group(1).strip()


def read_review_import(plugin: str, texts: List[str]) -> Dict[str, Any]:
    """
    Relit la réponse de l'agent (un texte par fichier ou collage).

    Returns:
        {"functions": [(name, arg, "display"|"ignore")], "texts": [(text, [files], decision)],
         "empty": int, "rejected": [{"id", "reason"}]} ; un bloc répété : la dernière version compte
    """
    functions: Dict[Tuple[str, str], Tuple[str, int, str]] = {}
    decided: Dict[Tuple[str, str], Tuple[str, List[str], str]] = {}
    empty: Dict[Tuple[str, str], bool] = {}
    rejected: Dict[Tuple[str, str], str] = {}
    for segment in _segments(texts):
        manifest = _manifest(plugin, segment)
        text = segment
        starts = [m.start() for m in _BLOCK_START.finditer(text)] + [len(text)]
        for start, end in zip(starts, starts[1:]):
            block = text[start:end]
            block_id = _BLOCK_START.match(block).group(1)
            # Clé (export, identifiant) : les identifiants se répètent d'un export à l'autre
            key = (manifest.get("stamp"), block_id)
            for store in (functions, decided, empty, rejected):
                store.pop(key, None)
            decision = _field(block, "DECISION")
            if decision is None:
                rejected[key] = _("ligne DECISION absente")
                continue
            decision = decision.lower()
            if block_id in manifest["functions"]:
                target = manifest["functions"][block_id]
                if not _valid_function_target(target):
                    rejected[key] = _("manifeste invalide")
                    continue
                # Nom et rang recopiés dans l'en-tête : un bloc renuméroté ou permuté par
                # l'agent ne doit pas viser une autre fonction
                header = _FUNCTION_HEADER.match(block)
                if not header or (header.group(2), int(header.group(3))) != (target["name"], target["arg"]):
                    rejected[key] = _("fonction modifiée")
                elif not decision:
                    empty[key] = True
                elif decision in FUNCTION_DECISIONS:
                    functions[key] = (target["name"], target["arg"], FUNCTION_DECISIONS[decision])
                else:
                    rejected[key] = _("décision inconnue : {decision}").format(decision=decision)
            elif block_id in manifest["texts"]:
                target = manifest["texts"][block_id]
                if not _valid_text_target(target):
                    rejected[key] = _("manifeste invalide")
                    continue
                raw = _field(block, "TEXT")
                try:
                    same = raw is not None and json.loads(raw) == target["text"]
                except ValueError:
                    same = False
                if not same:
                    rejected[key] = _("texte modifié")
                elif not decision:
                    empty[key] = True
                elif decision in TEXT_DECISIONS:
                    decided[key] = (target["text"], target["files"], decision)
                else:
                    rejected[key] = _("décision inconnue : {decision}").format(decision=decision)
            else:
                rejected[key] = _("identifiant inconnu")
    return {"functions": list(functions.values()), "texts": list(decided.values()),
            "empty": len(empty), "rejected": [{"id": k[1], "reason": v} for k, v in rejected.items()]}


def apply_review_import(plugin: str, parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Écrit les décisions lues (une seule écriture, aucune s'il n'y a rien à appliquer)."""
    applied = len(parsed["functions"]) + len(parsed["texts"])
    if applied:
        data = _read_rules(plugin)
        for name, arg, mode in parsed["functions"]:
            apply_rule(data, "function", name, arg, remove=False, mode=mode)
        review = _review_lists(data)
        for text, files, decision in parsed["texts"]:
            for file in files:
                _apply(review, text, file, decision)
        _write_rules(plugin, data)
    return {"applied": applied, "empty": parsed["empty"], "rejected": parsed["rejected"]}
