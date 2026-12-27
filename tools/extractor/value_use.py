#!/usr/bin/env python3
"""
Nom du fichier : value_use.py

Dépendances : .auto_ignore, .utils

Description :
Lecture de ce que le code fait d'un texte rangé dans une variable ou un champ. Un texte que le
code relit (recherché dans une réponse, comparé mot pour mot) casserait le plugin une fois
traduit ; un texte dont la variable ne sert qu'au journal n'est jamais affiché. Ces textes sont
écartés d'office, avec leur raison. Au moindre doute (variable masquée, retournée, transmise à
une fonction inconnue…) : None, le texte garde son classement habituel.

Usage CLI :
    Non pourvu

Date : 2026-12-27
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from .auto_ignore import FunctionIndex, word_pattern  # noqa: E402
from .utils import all_quoted_literals, log_call_spans, unescape_lua_string  # noqa: E402

# Position dans un fichier : (index de ligne, colonne)
Position = Tuple[int, int]

_LEFT_OPERAND = re.compile(r'([A-Za-z_]\w*)\s*[=~]=\s*$')
_RIGHT_OPERAND = re.compile(r'^\s*[=~]=\s*[\w.:]*?([A-Za-z_]\w*)(?![\w.:(\[])')
_BLOCK = re.compile(r'\b(function|if|do|repeat|end|until|else|elseif)\b')


class ValueIndex:
    """Usages des variables et des champs qui portent un texte, lus dans tout le plugin."""

    def __init__(self, functions: FunctionIndex):
        self._functions = functions
        # (nom de la variable ou du champ, texte) -> premier endroit où il est comparé
        self._compared: Dict[Tuple[str, str], Tuple[str, int]] = {}
        for file in functions.files():
            plain, masked = functions.code(file)
            for i, line in enumerate(plain):
                if "==" not in masked[i] and "~=" not in masked[i]:
                    continue
                for text, start, end in all_quoted_literals(line):
                    m = _LEFT_OPERAND.search(masked[i][:start]) or _RIGHT_OPERAND.match(masked[i][end:])
                    if m and text.strip():
                        self._compared.setdefault((m.group(1), unescape_lua_string(text)), (file, i + 1))

    def reason(self, text: str, name: str, file: str, line: int) -> Optional[Dict[str, Any]]:
        """Raison d'écarter le texte affecté à name (variable ou champ) à cette ligne, ou None."""
        spot = self._compared.get((name, text))
        if spot:
            return {"kind": "var_compare", "function": name, "file": spot[0], "line": spot[1]}
        return self._variable_reason(name, file, line)

    # -- interne -----------------------------------------------------------------

    def _variable_reason(self, name: str, file: str, line: int) -> Optional[Dict[str, Any]]:
        """Verdict sur la variable locale name, d'après tous ses usages dans sa portée."""
        plain, masked = self._functions.code(file)
        if not 0 < line <= len(masked):
            return None
        scope = self._scope(masked, name, line - 1)
        if scope is None:
            return None
        (first, first_col), (last, last_col) = scope
        # Chaîne continuée par un antislash : le masquage ligne par ligne n'en voit pas la fin
        if any(code.rstrip().endswith("\\") for code in plain[first:last + 1]):
            return None
        rebound = re.compile(r'\blocal\s+(?:function\s+)?[\w\s,]*\b' + re.escape(name) + r'\b'
                             r'|\bfunction\b[^()]*\([^)]*\b' + re.escape(name) + r'\b[^)]*\)'
                             r'|\bfor\s+[\w\s,]*\b' + re.escape(name) + r'\b')
        word = word_pattern(name)
        found: List[Tuple[str, int]] = []
        open_call = None
        for i in range(first, last + 1):
            spans, open_call = log_call_spans(plain[i], open_call)
            begin = first_col if i == first else 0
            end = last_col if i == last else len(masked[i])
            # Autre variable du même nom dans la portée : on ne sait plus qui est lu
            if rebound.search(masked[i], begin, end):
                return None
            for m in word.finditer(masked[i], begin, end):
                if re.match(r'\s*=(?!=)', masked[i][m.end():]):
                    continue  # affectation (ou champ de table du même nom) : pas une lecture
                kind, sub = self._functions.classify_use(m.start(), m.end(), masked[i], spans, file)
                if sub is not None and sub.kind == "technical":
                    kind = "search" if sub.why == "search" else "log"
                found.append((kind, i + 1))
        for kind, reason in (("search", "search"), ("log", "var_log"), ("compare", "var_compare")):
            spot = next((n for k, n in found if k == kind), None)
            # Une recherche suffit ; journal et comparaison doivent être les seuls usages
            if spot and (kind == "search" or all(k in ("log", "compare") for k, _n in found)):
                return {"kind": reason, "function": name, "file": file, "line": spot}
        return None

    @staticmethod
    def _scope(masked: List[str], name: str, line: int) -> Optional[Tuple[Position, Position]]:
        """
        Portée de la variable locale name affectée à la ligne line (index) : de la fin du nom
        déclaré au end qui ferme son bloc. None si l'affectation n'est pas celle d'une variable
        locale (champ de table, globale).
        """
        assigned = re.compile(r'(?:^|;|\b(?:local|then|do|else)\s)\s*(' + re.escape(name) + r')\s*=(?!=)')
        declared = re.compile(r'\blocal\s+(?!function\b)(?:\w+\s*,\s*)*(' + re.escape(name)
                              + r')\s*(?=[,=;]|$)')
        target = None
        for i in range(line, max(line - 20, -1), -1):
            m = assigned.search(masked[i])
            if m:
                target = (i, m.start(1))
                break
        if target is None:
            return None
        for i in range(target[0], -1, -1):
            for m in reversed(list(declared.finditer(masked[i]))):
                if (i, m.start(1)) > target:
                    continue
                start = (i, m.end(1))
                end = _block_end(masked, start)
                if end <= target:
                    continue  # bloc déjà fermé : une autre variable du même nom
                if (i, m.start(1)) != target and _open_braces(masked, start, target) > 0:
                    return None  # { name = "texte" } : champ de table
                return start, end
        return None


def _block_end(masked: List[str], start: Position) -> Position:
    """Fin du bloc qui contient start : end, until ou else qui le ferme, sinon fin du fichier."""
    depth = 0
    for i in range(start[0], len(masked)):
        for m in _BLOCK.finditer(masked[i], start[1] if i == start[0] else 0):
            word = m.group(1)
            if word in ("else", "elseif"):
                if depth == 0:
                    return i, m.start()
            else:
                depth += -1 if word in ("end", "until") else 1
                if depth < 0:
                    return i, m.start()
    return len(masked) - 1, len(masked[-1])


def _open_braces(masked: List[str], start: Position, stop: Position) -> int:
    """Accolades restées ouvertes entre deux positions."""
    level = 0
    for i in range(start[0], stop[0] + 1):
        code = masked[i][start[1] if i == start[0] else 0:stop[1] if i == stop[0] else None]
        level += code.count("{") - code.count("}")
    return level
