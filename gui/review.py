"""
Nom du fichier : review.py

Dépendances : gui.actions, tools.extractor, core.defaults, core.i18n

Description :
Page « À vérifier » de l'interface web (#51). compute_review lance l'Extractor en mémoire
(aucune session écrite) et renvoie les textes ni extraits ni écartés d'office, avec les
décisions déjà prises. set_decision, set_decisions et set_rule écrivent ces décisions dans
<plugin>/.i18n_kit.json, lu par la console comme par la GUI : les autres clés du fichier et
leur ordre sont gardés, l'écriture est atomique, un fichier illisible n'est jamais réécrit
(RulesFileError).

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import json
import os
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from core.defaults import PLUGIN_RULES_FILE
from core.i18n import _
from gui.actions import is_prepared
from tools.extractor.config import normalize_rel_path

DECISIONS = ("translate", "ignore", "undo")
RULE_KINDS = ("function", "property")
RULE_MODES = ("display", "ignore")


class RulesFileError(Exception):
    """Fichier .i18n_kit.json illisible ou qui ne contient pas un objet JSON."""


def _decision_dict(text: str, file: Optional[str]) -> Dict[str, str]:
    return {"file": file, "text": text} if file else {"text": text}


def compute_review(plugin: str, config: Any) -> Dict[str, Any]:
    """Textes à vérifier et décisions prises, d'après une extraction en mémoire."""
    from core.defaults import DEFAULT_PREFIX
    from tools.extractor.auto_ignore import is_generic_owner
    from tools.extractor.engine import LocalizableStringExtractor

    extractor = LocalizableStringExtractor(
        plugin,
        prefix=DEFAULT_PREFIX,
        min_length=config.get("min_length", 3),
        exclude_files=config.get("exclude_files") or [],
        ignore_log=config.get("ignore_log", True),
    )
    extractor.extract_all()
    rules = extractor.rules
    def place(i) -> Dict[str, Any]:
        return {"file": i.file_path, "line": i.line_num, "column": i.column, "quote": i.quote,
                "text": i.text, "line_content": i.line_content, "owner": i.owner, "arg": i.arg,
                "decision": i.decision, "reason": i.reason}

    def order(i):
        return (i.file_path, i.line_num, i.column or 0)

    pending = [place(i) for i in sorted(extractor.to_review, key=order)]
    # Endroits à décider, déjà décidés et écartés d'office (« auto ») : la page montre les
    # deux derniers grisés, les écartés sous leur propre filtre
    places = [place(i) for i in sorted(extractor.to_review + extractor.reviewed + extractor.auto_ignored,
                                       key=order)]
    texts = _text_groups(places)
    functions = _function_groups(places, {t["text"]: t for t in texts})
    for group in functions:
        # Vue depuis le fichier du premier texte du groupe (une fonction local vaut dans son fichier)
        caller = group["items"][0]["file"] if group["items"] else None
        verdict = extractor.functions.verdict(group["name"], group["arg"], caller)
        group["defined"] = extractor.functions.defined(group["name"], caller)
        # string.format, table.insert… : la page n'y propose pas de règle de groupe
        group["generic"] = is_generic_owner(group["name"])
        group["usage"] = {"kind": verdict.kind, "why": verdict.why, "file": verdict.file, "line": verdict.line}
    translate = [_decision_dict(d.text, d.file) for d in rules.review_translate]
    ignore = [_decision_dict(d.text, d.file) for d in rules.review_ignore]
    new_keys = _new_keys(extractor.extracted)
    return {
        "pending": pending,
        "decided": {
            "translate": translate,
            "ignore": ignore,
            "functions": {name: sorted(args) for name, args in sorted(rules.display_functions.items())},
            "ignored_functions": {name: sorted(args) for name, args in sorted(rules.ignore_functions.items())},
            "properties": sorted(rules.display_properties),
        },
        "functions": functions,
        "texts": texts,
        "counts": {"pending": len(pending), "texts": len({p["text"] for p in pending}),
                   "functions": len({(p["owner"], p["arg"]) for p in pending if p["arg"] is not None}),
                   "translate": len(translate), "ignore": len(ignore),
                   # Décidés « à traduire » mais encore en clair dans le code : ils attendent
                   # « Mettre à jour » (ou « Préparer ») pour entrer dans les fichiers de langue
                   "to_apply": len({p["text"] for p in places if p["decision"] == "translate"}),
                   # Ce que « Mettre à jour » ajoutera aux fichiers de langue : clés nouvelles,
                   # issues du tri ou d'un contexte reconnu d'office
                   "new_keys": new_keys["review"] + new_keys["auto"],
                   "new_from_review": new_keys["review"], "new_auto": new_keys["auto"],
                   # Fichiers Lua que la mise à jour réécrira
                   "update_files": len({e.file_path for e in extractor.extracted
                                        if e.pattern_name != "existing_loc"}),
                   "auto_ignored": sum(1 for t in texts if t["decision"] == "auto")},
        "prepared": is_prepared(plugin),
    }


def _new_keys(extracted: List[Any]) -> Dict[str, int]:
    """
    Clés que la prochaine mise à jour créera : celles qu'aucun appel LOC du code ne porte déjà.
    review : clés dues seulement à une décision « Traduire » du tri ; auto : clés d'un texte
    reconnu d'office (contexte sûr) pas encore remplacé dans le code. Un texte trié dont le
    texte a déjà une clé la réutilise : il ne compte pas ici.
    """
    patterns: Dict[str, set] = {}
    for entry in extracted:
        patterns.setdefault(entry.suggested_key, set()).add(entry.pattern_name)
    new = [found for found in patterns.values() if "existing_loc" not in found]
    review = sum(1 for found in new if found == {"review_translate"})
    return {"review": review, "auto": len(new) - review}


# Exemples montrés par groupe de fonction
def _function_groups(places: List[Dict[str, Any]], entries: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Un groupe par (fonction, rang) recevant des textes, avec la liste complète de ses textes
    distincts, décidés compris : identifiant et décision de l'entrée par texte (entries),
    premier endroit de ce texte reçu par la fonction. count : textes encore à décider ;
    total : tous ses textes. Les groupes sans texte à décider passent en fin de liste.
    """
    groups: Dict[Tuple[str, int], Dict[str, Dict[str, Any]]] = {}
    for spot in places:  # déjà triés par fichier puis ligne
        if spot["owner"] is None or spot["arg"] is None:
            continue
        items = groups.setdefault((spot["owner"], spot["arg"]), {})
        if spot["text"] not in items:
            entry = entries[spot["text"]]
            items[spot["text"]] = {"id": entry["id"], "text": spot["text"], "decision": entry["decision"],
                                   "file": spot["file"], "line": spot["line"]}
    result = [{"name": name, "arg": arg, "items": list(items.values()), "total": len(items),
               "count": sum(1 for item in items.values() if item["decision"] is None)}
              for (name, arg), items in groups.items()]
    return sorted(result, key=lambda g: (g["count"] == 0, -g["count"], g["name"], g["arg"]))


def _text_groups(places: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Une entrée par texte distinct avec tous ses endroits, dans l'ordre du premier endroit.
    decision : None tant qu'un endroit reste à décider, sinon la décision prise (une décision
    explicite passe avant « auto », écarté d'office). reason : raison du premier écart d'office.
    """
    by_text: Dict[str, List[Dict[str, Any]]] = {}
    for spot in places:
        by_text.setdefault(spot["text"], []).append(
            {k: spot[k] for k in ("file", "line", "column", "line_content", "owner", "arg", "decision", "reason")})
    result = []
    for n, (text, spots) in enumerate(by_text.items(), 1):
        decisions = [s["decision"] for s in spots]
        decision = None if None in decisions else next((d for d in decisions if d != "auto"), "auto")
        reason = next((s["reason"] for s in spots if s["decision"] == "auto"), None)
        result.append({"id": "T%d" % n, "text": text, "places": spots, "decision": decision, "reason": reason})
    return result


# -- écriture de .i18n_kit.json ----------------------------------------------

def _rules_path(plugin: str) -> str:
    return os.path.join(plugin, PLUGIN_RULES_FILE)


def _read_rules(plugin: str) -> Dict[str, Any]:
    path = _rules_path(plugin)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise RulesFileError(_("Impossible de lire {path} : {error}").format(path=path, error=exc))
    if not isinstance(data, dict):
        raise RulesFileError(_("{path} doit contenir un objet JSON").format(path=path))
    return data


def _write_rules(plugin: str, data: Dict[str, Any]) -> None:
    """Écriture atomique : fichier temporaire du même dossier, puis remplacement."""
    path = _rules_path(plugin)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=".i18n_kit.", suffix=".tmp", dir=plugin)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except OSError as exc:
        # Ex. sous Windows : fichier gardé ouvert par un éditeur
        raise RulesFileError(_("Impossible d'écrire {path} : {error}").format(path=path, error=exc))
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.remove(tmp)


def _review_lists(data: Dict[str, Any]) -> Dict[str, List]:
    """Objet review du fichier, avec ses deux listes (créées ou réparées si besoin)."""
    review = data.get("review")
    if not isinstance(review, dict):
        review = {}
        data["review"] = review
    for kind in ("translate", "ignore"):
        if not isinstance(review.get(kind), list):
            review[kind] = []
    return review


def _same_decision(entry: Any, text: str, file: Optional[str]) -> bool:
    """Vrai si l'entrée du fichier vise (text, file) ; une entrée invalide écrite à la main
    (ignorée au chargement) ne vise rien et reste telle quelle."""
    if not isinstance(entry, dict) or entry.get("text") != text:
        return False
    entry_file = entry.get("file")
    if entry_file is not None and not isinstance(entry_file, str):
        return False
    return (normalize_rel_path(entry_file) if entry_file else None) == file


def _apply(review: Dict[str, List], text: str, file: Optional[str], decision: str) -> None:
    file = normalize_rel_path(file) if file else None
    for kind in ("translate", "ignore"):
        review[kind] = [entry for entry in review[kind] if not _same_decision(entry, text, file)]
    if decision != "undo":
        review[decision].append(_decision_dict(text, file))


def set_decisions(plugin: str, items: List[Tuple[str, Optional[str]]], decision: str) -> None:
    """Applique une même décision à plusieurs textes (text, file) ; une seule écriture."""
    if decision not in DECISIONS:
        raise ValueError(decision)
    data = _read_rules(plugin)
    review = _review_lists(data)
    for text, file in items:
        _apply(review, text, file, decision)
    _write_rules(plugin, data)


def set_decision(plugin: str, text: str, file: Optional[str], decision: str) -> None:
    """« translate », « ignore » ou « undo » pour un texte, dans un fichier ou tout le plugin."""
    set_decisions(plugin, [(text, file)], decision)


def _function_rule(data: Dict[str, Any], key: str, name: str, arg: int, add: bool) -> None:
    """Ajoute ou retire le couple (name, arg) de la règle de fonctions key du fichier."""
    functions = data.get(key)
    if not isinstance(functions, dict):
        if not add:
            return
        functions = {}
        data[key] = functions
    current = functions.get(name)
    args = [a for a in current if a != arg] if isinstance(current, list) else []
    if add:
        args = sorted(args + [arg])
    if args:
        functions[name] = args
    else:
        functions.pop(name, None)


def apply_rule(data: Dict[str, Any], kind: str, name: str, arg: Optional[int], remove: bool,
               mode: str = "display") -> None:
    """set_rule sur le contenu chargé de .i18n_kit.json (sans écriture)."""
    if kind not in RULE_KINDS or not name or mode not in RULE_MODES or (kind == "function" and (
            not isinstance(arg, int) or isinstance(arg, bool) or arg < 0)):
        raise ValueError(kind)
    if kind == "function":
        key, other = (("display_functions", "ignore_functions") if mode == "display"
                      else ("ignore_functions", "display_functions"))
        _function_rule(data, key, name, arg, add=not remove)
        if not remove:  # un couple est affiché ou jamais traduit, pas les deux
            _function_rule(data, other, name, arg, add=False)
    else:
        properties = data.get("display_properties")
        if not isinstance(properties, list):
            properties = []
            data["display_properties"] = properties
        properties[:] = [p for p in properties if p != name] + ([] if remove else [name])


def set_rule(plugin: str, kind: str, name: str, arg: Optional[int], remove: bool,
             mode: str = "display") -> None:
    """
    Ajoute ou retire une règle : fonction affichée (mode display) ou jamais traduite (mode
    ignore), nom + rang ; ou propriété affichée (mode sans effet).
    """
    data = _read_rules(plugin)
    apply_rule(data, kind, name, arg, remove, mode)
    _write_rules(plugin, data)
