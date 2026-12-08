"""
Nom du fichier : translations.py

Dépendances : tools.translator.common, tools.translator.config_loader, core.paths, core.i18n

Description :
Lecture et écriture d'une langue d'un plugin (TranslatedStrings_xx.txt) pour l'éditeur web.
Chaque clé devient une ligne avec un état (ok / todo / review : marquée à relire avec une
vraie valeur) et les jetons à conserver
(%1, %s, \\n...). L'écriture vérifie la version du fichier, convertit les sauts de ligne
saisis en séquence \\n (tout autre caractère de contrôle est refusé), contrôle les jetons,
sauvegarde le fichier d'origine dans un dossier propre à cet enregistrement, puis met à
jour uniquement les clés modifiées. L'écriture peut poser un marqueur sur les clés écrites
(paramètre `mark`) au lieu de retirer le leur : c'est ainsi qu'une traduction importée d'une
IA reste « à faire » jusqu'à sa relecture.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from core.i18n import _
from core.paths import backup_once, fresh_backup_dir
from tools.translator.common import (
    KEY_LINE_RE,
    MARKER_NEEDS_REVIEW,
    TRANSLATE_PREFIX_RE,
    escape_translation_value,
    is_marker_line,
    is_ref_changed_marker,
    parse_translation_file,
    update_translation_file_surgical,
)
from tools.translator.config_loader import get_reference_filename, get_reference_lang

# Jetons à conserver tels quels : %1..%9, spécificateurs de format, \n et \t
TOKEN_RE = re.compile(r"%[1-9]|%[sdfiuxXoceEgG]|\\n|\\t")

# Saut de ligne saisi (Maj + Entrée, collage) : devient la séquence \n du fichier
_NEWLINE_RE = re.compile(r"\r\n|\r|\n")

# Autres caractères de contrôle : ils casseraient ou corrompraient la ligne "CLÉ=valeur"
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class StaleVersion(Exception):
    """Le fichier a changé sur le disque depuis sa lecture."""


class UnknownKey(Exception):
    """Clé absente du fichier de la langue."""


class InvalidValue(Exception):
    """Valeur contenant un caractère de contrôle (autre qu'un saut de ligne)."""


def escape_newlines(value: str) -> str:
    """Remplace chaque saut de ligne réel (\\r\\n, \\r, \\n) par les deux caractères `\\n`."""
    return _NEWLINE_RE.sub(lambda _m: "\\n", value)


@dataclass
class Row:
    key: str
    reference: str
    value: str
    state: str  # "ok" | "todo" | "review" (marquée à relire, avec une vraie valeur)
    tokens: List[str] = field(default_factory=list)
    ref_changed: bool = False  # texte de référence modifié depuis la traduction (SYNC)


@dataclass
class LanguageTable:
    lang: str
    path: str
    version: str
    rows: List[Row]
    ok: int
    total: int


@dataclass
class SaveResult:
    saved: int
    backup_dir: Optional[str]
    errors: Dict[str, List[str]]
    version: str


def required_tokens(reference: str) -> List[str]:
    """Jetons de la référence, dédoublonnés, dans l'ordre d'apparition."""
    seen: List[str] = []
    for token in TOKEN_RE.findall(reference):
        if token not in seen:
            seen.append(token)
    return seen


def missing_tokens(reference: str, value: str) -> List[str]:
    """Jetons de la référence absents de la valeur."""
    present = set(TOKEN_RE.findall(value))
    return [t for t in required_tokens(reference) if t not in present]


def _lang_path(plugin_path: str, lang: str) -> str:
    return os.path.join(plugin_path, f"TranslatedStrings_{lang}.txt")


def _version_of(path: str) -> str:
    st = os.stat(path)
    return f"{st.st_mtime_ns}:{st.st_size}"


def _unescape(raw: str) -> str:
    """Valeur affichée : seul `\\"` est désérialisé (les autres séquences restent des jetons)."""
    return raw.replace('\\"', '"')


def installed_languages(plugin_path: str) -> List[str]:
    """Codes des TranslatedStrings_xx.txt à la racine du plugin, référence exclue, triés."""
    reference = get_reference_lang()
    langs = []
    if not os.path.isdir(plugin_path):
        return langs
    for name in os.listdir(plugin_path):
        if name.startswith("TranslatedStrings_") and name.endswith(".txt"):
            lang = name[len("TranslatedStrings_"):-len(".txt")]
            if lang and lang != reference:
                langs.append(lang)
    return sorted(langs)


def _reference_strings(plugin_path: str) -> Dict[str, str]:
    ref_path = os.path.join(plugin_path, get_reference_filename())
    return parse_translation_file(ref_path) if os.path.isfile(ref_path) else {}


def load_language(plugin_path: str, lang: str) -> LanguageTable:
    """Lit une langue : une ligne par clé, avec son état et ses jetons."""
    path = _lang_path(plugin_path, lang)
    reference = _reference_strings(plugin_path)
    rows: List[Row] = []
    marker: Optional[str] = None  # ligne marqueur qui précède immédiatement la clé
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if is_marker_line(stripped):
                marker = stripped
                continue
            match = KEY_LINE_RE.match(stripped)
            if match:
                key, raw = match.group(1), match.group(2)
                ref = reference.get(key, "")
                untranslated = not raw or bool(TRANSLATE_PREFIX_RE.match(raw))
                # « À relire » seulement pour une vraie valeur : une valeur vide, préfixée ou
                # identique à la référence (traduction à refaire après une référence
                # modifiée) reste « à faire », hors de portée de la validation en masse
                needs_review = bool(marker) and marker.startswith(MARKER_NEEDS_REVIEW)
                if needs_review and not untranslated and not (ref and raw == ref):
                    state = "review"
                elif marker or untranslated:
                    state = "todo"
                else:
                    state = "ok"
                rows.append(Row(
                    key=key,
                    reference=_unescape(ref),
                    value=_unescape(raw),
                    state=state,
                    tokens=required_tokens(ref),
                    ref_changed=needs_review and is_ref_changed_marker(marker),
                ))
            marker = None
    ok = sum(1 for r in rows if r.state == "ok")
    return LanguageTable(lang=lang, path=path, version=_version_of(path), rows=rows, ok=ok, total=len(rows))


def language_progress(plugin_path: str) -> Dict[str, Tuple[int, int]]:
    """{lang: (ok, total)} pour chaque langue installée."""
    progress = {}
    for lang in installed_languages(plugin_path):
        table = load_language(plugin_path, lang)
        progress[lang] = (table.ok, table.total)
    return progress


def _remove_markers_before(path: str, keys: Iterable[str]) -> None:
    """Retire la ligne marqueur qui précède immédiatement chacune des clés données."""
    wanted = set(keys)
    with open(path, "r", encoding="utf-8", newline="") as f:
        lines = f.readlines()
    out: List[str] = []
    for line in lines:
        match = KEY_LINE_RE.match(line.strip())
        if match and match.group(1) in wanted and out and is_marker_line(out[-1]):
            out.pop()
        out.append(line)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines(out)


def save_language(plugin_path: str, lang: str, changes: Dict[str, str], version: str,
                  force: Iterable[str] = (), mark: Optional[str] = None) -> SaveResult:
    """
    Enregistre des modifications de valeurs dans la langue.

    `mark` : marqueur à poser au-dessus de chaque clé écrite, au lieu de retirer celui
    qu'elle portait. Sert à l'import d'une traduction faite par une IA, dont les valeurs
    restent « à faire » jusqu'à relecture dans l'éditeur.

    Lève StaleVersion si le fichier a changé depuis `version`, UnknownKey si une clé
    n'existe pas, InvalidValue si une valeur contient un caractère de contrôle autre
    qu'un saut de ligne (les sauts de ligne deviennent la séquence `\\n`). Les clés dont
    des jetons manquent sont refusées (dans `errors`) sauf si listées dans `force`.
    Rien n'est écrit si aucune clé n'est valide. Chaque écriture a son propre dossier de
    sauvegarde (`fresh_backup_dir`), même si deux enregistrements tombent dans la même seconde.
    """
    path = _lang_path(plugin_path, lang)
    if _version_of(path) != version:
        raise StaleVersion(_("Le fichier a été modifié depuis sa lecture."))

    with open(path, "r", encoding="utf-8") as f:
        existing = {m.group(1) for m in (KEY_LINE_RE.match(ln.strip()) for ln in f) if m}
    unknown = [k for k in changes if k not in existing]
    if unknown:
        raise UnknownKey(_("Clé inconnue : {key}").format(key=unknown[0]))

    changes = {key: escape_newlines(value) for key, value in changes.items()}
    bad = [key for key, value in changes.items() if _CONTROL_RE.search(value)]
    if bad:
        raise InvalidValue(_("Caractère de contrôle interdit dans : {keys}").format(keys=", ".join(bad)))

    reference = _reference_strings(plugin_path)
    forced = set(force)
    errors: Dict[str, List[str]] = {}
    valid: Dict[str, str] = {}
    for key, value in changes.items():
        missing = [] if key in forced else missing_tokens(reference.get(key, ""), value)
        if missing:
            errors[key] = missing
        else:
            valid[key] = value

    if not valid:
        return SaveResult(saved=0, backup_dir=None, errors=errors, version=version)

    backup_dir = fresh_backup_dir(plugin_path)
    backup_once(path, plugin_path, backup_dir)
    markers = {key: mark for key in valid} if mark else None
    update_translation_file_surgical(path, None,
                                     {k: escape_translation_value(v) for k, v in valid.items()},
                                     markers=markers)
    if not mark:
        _remove_markers_before(path, valid)
    return SaveResult(saved=len(valid), backup_dir=backup_dir, errors=errors, version=_version_of(path))
