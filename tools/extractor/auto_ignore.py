#!/usr/bin/env python3
"""
Nom du fichier : auto_ignore.py

Dépendances : Aucune

Description :
Écart d'office des textes « à vérifier » qui ne peuvent pas être de l'interface (#51) :
règles sur la forme du texte (formats sans mot, identifiants, chemins, types MIME, lignes de
commande, gabarits, tri SQL). Ne s'applique qu'aux textes qui seraient à vérifier ; un écart
reste visible (page « À vérifier », rapport) et rattrapable par une décision « Traduire ».

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from .config import UI_CONTEXT_PATTERNS  # noqa: E402
from .utils import (blank_spans, is_in_technical_context, log_call_spans, mask_literals,  # noqa: E402
                    non_code_spans)

FORM_KINDS = ("format", "identifier", "path", "mime", "command", "template", "sql")
OWNER_KINDS = ("system",)

# Spécificateur de format Lua / C (%d, %.1f, %02X, %%…)
_FORMAT_SPEC = re.compile(r'%[-+ #0]*\d*(?:\.\d+)?[sdifgeEoxXcqu%]')
# Une lettre, toutes écritures (Où, Загрузка, 保存) : un texte sans aucune lettre hors
# spécificateurs de format n'a rien à traduire
_LETTER = re.compile(r'[^\W\d_]')
# Codes de date (os.date, LrDate.format…) : %Y, %m, %d, %H, %M, %S…
_DATE_SPEC = re.compile(r'%[aAbBcdHIjmMpSUwWxXyYZ]')
_IDENTIFIER = re.compile(r'^_*[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]*)+$|^_+[A-Za-z0-9]+$')
_DRIVE_PATH = re.compile(r'^[A-Za-z]:[/\\]')
# Marque d'adresse ou de fichier : extension (.php, .exe), spécificateur %, requête « ?/ »
# (« Yes/No? », « Width/Height: » n'en ont pas)
_PATH_MARK = re.compile(r'\.\w{2,4}\b|%|\?/')
_MIME = re.compile(r'^(video|audio|font|model)/[\w.+-]+$')
# Option de ligne de commande : double tiret collé (--log-file), ou tiret + une lettre (-v) ;
# « -- Mot » (commentaire écrit dans un fichier) et « -none- » n'en sont pas
_OPTION = re.compile(r'^\s*"?\s*(--[a-z][\w-]*|-[a-z])(?=\s|"|$)')
_REDIRECT = re.compile(r'\s\d?>\s*(nul|/dev/null)\b')
_CMD = re.compile(r'^\s*"?\s*cmd /c\b')
# Commande d'installation ou d'interpréteur suivie de ses arguments (en minuscules)
_INSTALL = re.compile(r'^\s*(winget|brew|choco|apt|apt-get|pip|pip3|npm|sh|bash|powershell|sudo)\s+\S')
# Fonctions système de Lua : leurs arguments (variable d'environnement, format de date, chemin,
# mode d'ouverture…) ne sont jamais des textes affichés
_SYSTEM_OWNER = re.compile(r'^(os|io)\.\w+$')
# Gabarits : {{champ}}, valeur nil affichée par tostring, modèle d'UUID (<none> est un libellé)
_TEMPLATE = re.compile(r'^(\{\{\w+\}\}|<nil>|[xy0-9-]{30,})$')
_SQL_ORDER = re.compile(r'^\w+ (ASC|DESC)$')


def form_reason(text: str) -> Optional[str]:
    """Famille technique (une valeur de FORM_KINDS) d'un texte réel, ou None s'il peut être affiché."""
    stripped = text.strip()
    if not _LETTER.search(_DATE_SPEC.sub('', _FORMAT_SPEC.sub('', text))):
        return "format"
    if _IDENTIFIER.match(stripped):
        return "identifier"
    if _DRIVE_PATH.match(stripped) or (
            ' ' not in stripped and re.search(r'[/\\]', stripped) and _PATH_MARK.search(stripped)):
        return "path"
    if _MIME.match(stripped):
        return "mime"
    if _OPTION.match(text) or _REDIRECT.search(text) or _CMD.match(text) or _INSTALL.match(text):
        return "command"
    if _TEMPLATE.match(stripped):
        return "template"
    if _SQL_ORDER.match(stripped):
        return "sql"
    return None


def owner_reason(owner: Optional[str]) -> Optional[str]:
    """« system » si owner est une fonction système de Lua (os.*, io.*), sinon None."""
    return "system" if owner and _SYSTEM_OWNER.match(owner) else None


def is_generic_owner(owner: Optional[str]) -> bool:
    """Vrai pour une fonction de la bibliothèque de Lua (string.format, table.insert…)."""
    return bool(owner and _GENERIC_OWNER.match(owner))


def word_pattern(name: str) -> re.Pattern:
    """Variable name comme mot entier : ni `x.name`, ni `x:name`, mais bien `"texte"..name`."""
    return re.compile(r'(?:(?<![\w.:])|(?<=\.\.))' + re.escape(name) + r'\b')


# -- lecture des fonctions du plugin ---------------------------------------------

@dataclass(frozen=True)
class ArgVerdict:
    """Ce que fait une fonction du plugin de son argument de rang donné."""
    kind: str                 # "technical" | "ui" | "unknown"
    why: str                  # "log" | "compare" | "unused" | "search" | "ui" | "stored" | "nodef" | "other"
    file: Optional[str]       # fichier (relatif, '/') de la preuve : usage décisif ou définition
    line: Optional[int]
    function: str             # fonction dont le paramètre décide (après transmission éventuelle)


_DEF_FUNCTION = re.compile(r'^\s*(local\s+)?function\s+([A-Za-z_][\w.:]*)\s*\(([^)]*)\)')
# `local f = function(…)` ou `A.b = function(…)`. Un `nom = function(…)` nu est écarté : c'est le
# plus souvent un champ de table ({ onError = function… }), pas une fonction appelable par son nom
_DEF_ASSIGNED = re.compile(r'^\s*(?:(local)\s+([A-Za-z_]\w*)|([A-Za-z_]\w*(?:\.\w+)+))\s*=\s*function\s*\(([^)]*)\)')
_OPENERS = re.compile(r'\b(function|if|do|repeat)\b')
_CLOSERS = re.compile(r'\b(end|until)\b')
# print global seulement (UI.print, obj:print sont d'autres fonctions)
_PRINT = re.compile(r'(?<![\w.:])print\s*\(')
_LOC = re.compile(r'\bLOC\b')
_REQUEST_PARAM = re.compile(r'\bname\s*=.*\bvalue\s*=')
_CALLEE = re.compile(r'([A-Za-z_][\w.:]*)\s*$')
# Appels transparents : on regarde l'appel qui les contient
_TRANSPARENT = {"tostring"}
# Appel dont un argument est cherché dans un texte : string.find(s, x) ou s:find(x)
_SEARCH_CALLEE = re.compile(r'(\bstring\s*\.|:)\s*(?:find|match|gmatch|gsub)\s*$')
_CASE_CALLEE = re.compile(r'\b(?:string\s*\.\s*(?:lower|upper)|tostring)\s*$')
# Champs qui rangent une valeur sans l'afficher : statut d'un appel, valeur d'un réglage. Ce qui
# est rangé là est peut-être affiché plus loin, ou seulement journalisé : ce n'est pas une preuve
_STORED_FIELDS = {"statusMsg", "message", "info", "label", "value"}
# Fonctions de la bibliothèque de Lua : elles servent à tout, un même argument reçoit des textes
# affichés et des valeurs techniques. Aucune règle « toujours » / « jamais » n'y a de sens
_GENERIC_OWNER = re.compile(
    r'^(?:(?:string|table)\.\w+|tostring|tonumber|type|print|pairs|ipairs|select|unpack|assert'
    r'|rawget|rawset|rawequal|setmetatable|getmetatable|pcall|xpcall)$')
_MAX_DEPTH = 2


@dataclass
class _Definition:
    file: str
    line: int                 # 1-based, ligne de la définition
    params: List[str]
    start_col: int            # colonne qui suit la liste des paramètres sur la ligne de définition
    local: bool               # `local function f` / `local f = function` : visible dans son fichier seul


def _code_lines(lines: List[str]) -> Tuple[List[str], List[str]]:
    """(code sans commentaires, code sans commentaires ni littéraux) de chaque ligne."""
    state = None
    plain, masked = [], []
    for line in lines:
        spans, state = non_code_spans(line, state)
        code = blank_spans(line, spans)
        plain.append(code)
        masked.append(mask_literals(code))
    return plain, masked


class FunctionIndex:
    """Définitions des fonctions d'un plugin, et suivi d'un paramètre dans leur corps."""

    def __init__(self, sources: Dict[str, List[str]]):
        self._plain: Dict[str, List[str]] = {}
        self._masked: Dict[str, List[str]] = {}
        self._defs: Dict[str, List[_Definition]] = {}
        self._cache: Dict[Tuple[str, int, Optional[str]], ArgVerdict] = {}
        for rel, lines in sources.items():
            rel = rel.replace("\\", "/")
            plain, masked = _code_lines(lines)
            self._plain[rel], self._masked[rel] = plain, masked
            for i, code in enumerate(masked):
                m = _DEF_FUNCTION.match(code)
                if m:
                    local, name, params_text = bool(m.group(1)), m.group(2), m.group(3)
                else:
                    m = _DEF_ASSIGNED.match(code)
                    if not m:
                        continue
                    local, name, params_text = bool(m.group(1)), m.group(2) or m.group(3), m.group(4)
                params = [p.strip() for p in params_text.split(",") if p.strip()]
                if ":" in name:
                    params = ["self"] + params
                self._defs.setdefault(name, []).append(_Definition(rel, i + 1, params, m.end(), local))

    @classmethod
    def from_plugin(cls, plugin_path: str, exclude_files: Iterable[str] = ()) -> "FunctionIndex":
        excluded = set(exclude_files)
        sources = {}
        for path in sorted(Path(plugin_path).rglob("*.lua")):
            if path.name in excluded:
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    sources[path.relative_to(plugin_path).as_posix()] = f.read().splitlines()
            except OSError:
                continue
        return cls(sources)

    def files(self) -> List[str]:
        """Fichiers lus (relatifs au plugin, séparateur '/')."""
        return list(self._plain)

    def code(self, file: str) -> Tuple[List[str], List[str]]:
        """(code sans commentaires, code sans commentaires ni littéraux) d'un fichier, par ligne."""
        return self._plain.get(file, []), self._masked.get(file, [])

    def classify_use(self, start: int, end: int, masked: str, spans: List[Tuple[int, int]],
                     file: str) -> Tuple[str, Optional[ArgVerdict]]:
        """Classe l'usage d'une variable, hors de toute fonction suivie (voir _classify)."""
        return self._classify(start, end, masked, spans, file, set(), 0)

    def _resolve(self, owner: Optional[str], file: Optional[str]) -> Optional[_Definition]:
        """
        Définition visible depuis file pour le nom complet owner, ou None (absente, ambiguë).
        Une définition `local` ne vaut que dans son fichier. Un nom simple lié localement dans le
        fichier appelant (`local notify = …`) y désigne autre chose qu'une fonction d'ailleurs.
        """
        if not owner:
            return None
        candidates = [d for d in self._defs.get(owner, []) if not d.local or d.file == file]
        if len(candidates) != 1:
            return None
        d = candidates[0]
        if file is not None and d.file != file and "." not in owner and ":" not in owner:
            binding = re.compile(r'^\s*local\s+(?:function\s+)?[\w\s,]*\b' + re.escape(owner) + r'\b')
            if any(binding.match(code) for code in self._masked.get(file, [])):
                return None
        return d

    def defined(self, owner: Optional[str], file: Optional[str] = None) -> bool:
        """Vrai si le nom complet désigne exactement une fonction du plugin, vue depuis file."""
        return self._resolve(owner, file) is not None

    def verdict(self, owner: str, arg: int, file: Optional[str] = None) -> ArgVerdict:
        """Verdict sur l'argument de rang arg (0 = premier) de owner appelé depuis file, mis en cache."""
        key = (owner, arg, file)
        if key not in self._cache:
            self._cache[key] = self._verdict(owner, arg, file, set(), 0)
        return self._cache[key]

    # -- interne -----------------------------------------------------------------

    def _verdict(self, owner: str, arg: int, file: Optional[str], seen: Set[Tuple[str, int]],
                 depth: int) -> ArgVerdict:
        d = self._resolve(owner, file)
        if d is None:
            return ArgVerdict("unknown", "nodef", None, None, owner)
        if (owner, arg) in seen or depth > _MAX_DEPTH:
            return ArgVerdict("unknown", "other", d.file, d.line, owner)
        seen = seen | {(owner, arg)}
        rank = arg + (1 if ":" in owner else 0)
        if rank >= len(d.params) or d.params[rank] == "...":
            return ArgVerdict("unknown", "other", d.file, d.line, owner)
        body = self._body(d)
        if body is None:
            return ArgVerdict("unknown", "other", d.file, d.line, owner)
        name = d.params[rank]
        word = word_pattern(name)
        # Paramètre réaffecté ou masqué (`nom = …`, `local nom`) : il ne porte plus forcément le
        # texte. Un champ de table `nom = nom,` (virgule finale) n'est pas une réaffectation.
        reassigned = re.compile(r'^\s*(?:local\s+' + re.escape(name) + r'\b|' + re.escape(name)
                                + r'\s*=(?!=))')
        for line_no, _col in body[1:]:
            masked = self._masked[d.file][line_no - 1]
            if reassigned.match(masked) and not masked.rstrip().endswith((",", ";")):
                return ArgVerdict("unknown", "other", d.file, line_no, owner)
        found: List[Tuple[str, Optional[ArgVerdict], int]] = []   # (classe, verdict transmis, ligne)
        open_call = None
        for line_no, start_col in body:
            plain = self._plain[d.file][line_no - 1]
            masked = self._masked[d.file][line_no - 1]
            spans, open_call = log_call_spans(plain, open_call)
            for m in word.finditer(masked, start_col):
                found.append(self._classify(m.start(), m.end(), masked, spans, d.file, seen, depth)
                             + (line_no,))
        if not found:
            return ArgVerdict("technical", "unused", d.file, d.line, owner)
        # Texte cherché dans un autre : le traduire fausserait la recherche, même s'il est aussi affiché
        for cls, sub, line_no in found:
            if cls == "search":
                return ArgVerdict("technical", "search", d.file, line_no, owner)
            if sub and sub.why == "search":
                return sub
        for cls, sub, line_no in found:
            if cls == "ui" or (sub and sub.kind == "ui"):
                return sub if sub and sub.kind == "ui" else ArgVerdict("ui", "ui", d.file, line_no, owner)
        unsure = [(cls, sub, n) for cls, sub, n in found
                  if not (cls in ("log", "compare") or (sub and sub.kind == "technical"))]
        if unsure:
            line_no = next((n for c, _s, n in unsure if c == "stored"), None)
            if line_no is not None:
                return ArgVerdict("unknown", "stored", d.file, line_no, owner)
            return ArgVerdict("unknown", "other", d.file, unsure[0][2], owner)
        cls, sub, line_no = found[0]
        if sub:
            return sub
        why = "log" if any(c == "log" or (s and s.why == "log") for c, s, _n in found) else "compare"
        first = next((n for c, _s, n in found if c == why), line_no)
        return ArgVerdict("technical", why, d.file, first, owner)

    def _body(self, d: _Definition) -> Optional[List[Tuple[int, int]]]:
        """(n° de ligne, colonne de départ) du corps, jusqu'au end qui ferme ; None sans fin."""
        masked = self._masked[d.file]
        depth = 0
        lines = []
        for i in range(d.line - 1, len(masked)):
            code = masked[i]
            depth += len(_OPENERS.findall(code)) - len(_CLOSERS.findall(code))
            lines.append((i + 1, d.start_col if i == d.line - 1 else 0))
            # Chaîne continuée par un antislash en fin de ligne : le masquage ligne par ligne
            # n'en voit pas la fin, un « end » du texte fermerait le corps trop tôt
            if self._plain[d.file][i].rstrip().endswith("\\"):
                return None
            if depth <= 0:
                return lines
        return None

    def _classify(self, start: int, end: int, masked: str, spans: List[Tuple[int, int]], file: str,
                  seen: Set[Tuple[str, int]], depth: int) -> Tuple[str, Optional[ArgVerdict]]:
        """
        Classe un usage : (« log » | « search » | « compare » | « ui » | « stored » | « call » |
        « other », verdict transmis).
        """
        if any(a <= start < b for a, b in spans) or _inside_call(masked, start, _PRINT):
            return "log", None
        if _is_searched(masked, start):
            return "search", None
        before, after = masked[:start].rstrip(), masked[end:].lstrip()
        if before.endswith(("==", "~=")) or after.startswith(("==", "~=")):
            return "compare", None
        # Paramètre de requête ({ name = …, value = … }) ou contexte HTTP : « value = » n'y est
        # pas un champ affiché
        request = _REQUEST_PARAM.search(masked) or is_in_technical_context(masked)
        contexts = set() if request else {name for name, pattern in UI_CONTEXT_PATTERNS if pattern.search(masked)}
        if not request and (_LOC.search(masked) or contexts - _STORED_FIELDS):
            return "ui", None
        if contexts:
            return "stored", None
        call = _enclosing_call(masked, start)
        while call and call[0] in _TRANSPARENT:
            call = _enclosing_call(masked, call[2])
        if call and self.defined(call[0], file):
            return "call", self._verdict(call[0], call[1], file, seen, depth + 1)
        return "other", None


def _is_searched(masked: str, pos: int) -> bool:
    """Vrai si la valeur en pos est le texte cherché : string.find(s, x), s:find(x:lower())…"""
    while True:
        level, commas = 0, 0
        for i in range(pos - 1, -1, -1):
            ch = masked[i]
            if ch in ")]}":
                level += 1
            elif ch in "([{" and level:
                level -= 1
            elif ch in "[{":
                return False
            elif ch == "(":
                break
            elif ch == "," and not level:
                commas += 1
        else:
            return False
        before = masked[:i]
        m = _SEARCH_CALLEE.search(before)
        if m:
            return commas == (0 if m.group(1) == ":" else 1)
        case = _CASE_CALLEE.search(before)
        if not case:
            return False
        pos = case.start()


def _enclosing_call(masked: str, pos: int) -> Optional[Tuple[str, int, int]]:
    """(fonction appelée, rang de l'argument, position du nom) de l'appel qui contient pos."""
    level, commas = 0, 0
    for i in range(pos - 1, -1, -1):
        ch = masked[i]
        if ch in ")]}":
            level += 1
        elif ch in "([{":
            if level == 0:
                if ch != "(":
                    return None
                m = _CALLEE.search(masked[:i])
                # Méthode appelée sur une expression (("%s"):format, t[k]:f) : pas un nom de fonction
                if not m or masked[:m.start(1)].rstrip().endswith((":", ".", ")", "]")):
                    return None
                return m.group(1), commas, m.start(1)
            level -= 1
        elif ch == "," and level == 0:
            commas += 1
    return None


def _inside_call(masked: str, pos: int, pattern: re.Pattern) -> bool:
    """Vrai si pos est dans les parenthèses d'un appel repéré par pattern (ex. print)."""
    for m in pattern.finditer(masked[:pos]):
        level = 0
        for ch in masked[m.end() - 1:pos]:
            level += {"(": 1, ")": -1}.get(ch, 0)
        if level > 0:
            return True
    return False
