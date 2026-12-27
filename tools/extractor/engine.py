#!/usr/bin/env python3
"""
Nom du fichier : engine.py

Dépendances : .config, .models, .utils

Description :
Moteur principal d'extraction des chaînes localisables. Classe LocalizableStringExtractor
qui analyse les fichiers Lua, gère les contextes multi-lignes, les concaténations, les suffixes et espaces.

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
import re
from bisect import bisect_right
from pathlib import Path
from dataclasses import replace
from typing import Any, Dict, List, Tuple, Optional

# Ajouter la racine du projet au path pour importer core
# (remonter de 2 niveaux: tools/xxx/ -> tools/ -> racine)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.i18n import _

from .config import (IGNORE_EXACT, UI_CONTEXT_PATTERNS, decision_matches, load_plugin_rules,
                     normalize_rel_path, owner_matches)
from core.defaults import DEFAULT_PREFIX
from .auto_ignore import FunctionIndex, form_reason, owner_reason
from .models import ExtractedString, ExtractionStats, ReviewItem
from .utils import (
    all_quoted_literals, literal_owner, mask_literals, is_table_index, is_safe_owner, is_technical_owner,
    extract_spacing, extract_all_string_literals, is_line_concatenated,
    extract_suffix, is_technical_string, generate_loc_key, generate_replacement_code,
    is_in_technical_context, is_non_ui_position, unescape_lua_string, has_undecoded_escape,
    is_button_label, is_joining_word,
    find_literal_positions, log_call_spans, blank_spans, non_code_spans
)
from .value_use import ValueIndex


# Appel LOC déjà posé, avec ou sans parenthèses : LOC "$$$/Clé=valeur" ou
# LOC("$$$/Clé=valeur ^1", x), entre guillemets ou apostrophes. La valeur s'arrête
# au premier délimiteur identique non échappé.
# Groupes : 1 délimiteur, 2 clé, 3 valeur.
_EXISTING_LOC_START = re.compile(r"""\bLOC\s*\(?\s*["']\$\$\$/""")
# Fenêtre de lignes lue autour d'un littéral pour son propriétaire et sa position
_OWNER_WINDOW_BEFORE = 20
_OWNER_WINDOW_AFTER = 2
# Fin de ligne qui annonce la suite de l'instruction sur la ligne suivante
_CONTINUES_NEXT_LINE = re.compile(r'(?:[,({\[=+\-*/%^<>~]|\.\.|\band|\bor|\bnot)\s*$')
# Mot-clé qui ouvre une nouvelle instruction : le propriétaire n'est pas cherché avant
_STATEMENT_KEYWORD = re.compile(r'\b(?:then|do|else|elseif|end|return|local|break|goto|repeat|until)\b')

_EXISTING_LOC_PATTERN = re.compile(
    r"""\bLOC\s*\(?\s*(["'])(\$\$\$/[^=]+)=((?:\\.|(?!\1)[^\\])+)\1""")


def _paren_balance(line: str) -> int:
    """Parenthèses ouvertes moins fermées, hors littéraux : "Size (MB" n'ouvre rien."""
    code = mask_literals(line)
    return code.count('(') - code.count(')')


class MultiLineContext:
    """
    Gère le contexte pour les appels multi-lignes (LrDialogs, LrErrors, statusMsg, etc.).

    Détecte quand un appel de fonction ou une assignation s'étale sur plusieurs lignes
    et accumule le contenu jusqu'à ce que les parenthèses soient équilibrées ou que
    la chaîne concaténée soit complète.

    Stocke chaque ligne avec son numéro pour pouvoir retrouver la ligne exacte
    d'une chaîne extraite. Les lignes stockées sont les lignes de code
    (commentaires et arguments de log effacés, colonnes inchangées) ; la ligne
    source correspondante est gardée à part pour l'affichage.
    """

    def __init__(self):
        self.active = False
        self.pattern_name = ""
        self.start_line = 0
        self.paren_depth = 0
        self.lines_with_numbers = []  # Liste de tuples (line_num, ligne de code)
        self.source_lines = {}  # line_num -> ligne source
        self.is_concatenation = False

    def start(self, pattern_name: str, line_num: int, line: str,
              source: Optional[str] = None):
        """Démarre un nouveau contexte multi-ligne (source : ligne source, défaut line)."""
        self.active = True
        self.pattern_name = pattern_name
        self.start_line = line_num
        self.paren_depth = _paren_balance(line)
        self.lines_with_numbers = [(line_num, line)]
        self.source_lines = {line_num: line if source is None else source}
        self.is_concatenation = line.rstrip().endswith('..')

    def add_line(self, line_num: int, line: str, source: Optional[str] = None) -> bool:
        """
        Ajoute une ligne au contexte.

        Args:
            line_num: Numéro de la ligne
            line: Ligne de code (zones ignorées effacées)
            source: Ligne source correspondante (défaut : line)

        Returns:
            True si le contexte est maintenant complet
        """
        if not self.active:
            return False

        self.lines_with_numbers.append((line_num, line))
        self.source_lines[line_num] = line if source is None else source
        self.paren_depth += _paren_balance(line)

        line_stripped = line.rstrip()
        self.is_concatenation = line_stripped.endswith('..')

        if self.paren_depth <= 0 and not self.is_concatenation:
            return True

        return False

    def reset(self):
        """Réinitialise le contexte."""
        self.active = False
        self.pattern_name = ""
        self.start_line = 0
        self.paren_depth = 0
        self.lines_with_numbers = []
        self.source_lines = {}
        self.is_concatenation = False

    def get_combined_content(self) -> str:
        """Retourne le contenu combiné de toutes les lignes."""
        return ' '.join(line.strip() for _, line in self.lines_with_numbers)

    def find_literal_occurrence(self, search_text: str, occurrence: int = 0,
                                quote: str = '"') -> Tuple[int, Optional[int]]:
        """
        Trouve la n-ième occurrence d'un littéral dans le bloc.

        Les occurrences sont comptées dans l'ordre du bloc (ligne par ligne, de
        gauche à droite) : la n-ième fois qu'un même littéral est rencontré
        dans le contenu combiné correspond à la n-ième occurrence ici.

        Args:
            search_text: La chaîne à rechercher, sous sa forme source (échappée,
                         telle que capturée par extract_all_string_literals)
            occurrence: Rang de l'occurrence cherchée (0 : la première)

        Returns:
            (numéro de ligne, position du guillemet ouvrant dans la ligne de
            code), ou (start_line, None) si l'occurrence est introuvable
        """
        # Littéral entier uniquement (recherche ancrée) : un littéral Lua entre
        # guillemets ne s'étend jamais sur deux lignes
        remaining = occurrence
        for line_num, line_content in self.lines_with_numbers:
            positions = find_literal_positions(line_content, search_text, quote)
            if remaining < len(positions):
                return line_num, positions[remaining]
            remaining -= len(positions)

        # Par défaut, la première ligne
        return self.start_line, None

    def find_line_for_string(self, search_text: str, occurrence: int = 0) -> int:
        """
        Trouve le numéro de ligne réel de la n-ième occurrence d'une chaîne.

        Voir find_literal_occurrence ; start_line par défaut.
        """
        return self.find_literal_occurrence(search_text, occurrence)[0]


class LocalizableStringExtractor:
    """Moteur d'extraction des chaînes localisables."""

    def __init__(self, plugin_path: str, prefix: str = DEFAULT_PREFIX,
                 min_length: int = 3, exclude_files: Optional[List[str]] = None,
                 ignore_log: bool = True):
        self.plugin_path = plugin_path
        self.prefix = prefix
        self.min_length = min_length
        self.ignore_log = ignore_log
        self.exclude_files = set(exclude_files or [])
        self.exclude_files.add('JSON.lua')
        self.rules = load_plugin_rules(plugin_path)
        # Libellé de bouton affiché : « Close » ou « Cancel » y sont du texte. Seules
        # restent écartées la valeur SDK « < exclude > » et les règles du plugin
        self.button_rules = replace(
            self.rules,
            ignore_exact=(self.rules.ignore_exact - IGNORE_EXACT) | {'< exclude >'})

        self.extracted: List[ExtractedString] = []
        self.stats = ExtractionStats()
        self.seen_texts: Dict[str, ExtractedString] = {}
        self.text_to_key: Dict[str, str] = {}
        self.spacing_metadata: Dict[str, Dict] = {}
        self.used_keys: set = set()
        # Avertissements de l'analyse (déjà affichés), ex. appel de log jamais refermé
        self.warnings: List[str] = []

        # Textes ni extraits ni écartés d'office : à vérifier par l'utilisateur (#51)
        self.to_review: List[ReviewItem] = []
        # Textes qu'une décision « Traduire » / « Ne pas traduire » a tranchés (decision renseigné)
        self.reviewed: List[ReviewItem] = []
        # Textes à vérifier écartés d'office (forme technique, argument d'une fonction du plugin
        # qui ne sert qu'au journal, à une comparaison ou à rien) : decision "auto", reason
        self.auto_ignored: List[ReviewItem] = []
        # Fonctions du plugin (construit par extract_all ; vide pour extract_from_file seul)
        self.functions = FunctionIndex({})
        # Usages des variables et champs qui portent un texte (idem)
        self.values = ValueIndex(self.functions)

        # Contexte multi-ligne
        self.multi_line_ctx = MultiLineContext()
        # Instruction en cours (parenthèses suivies) pour le classement des littéraux
        self.stmt_ctx = MultiLineContext()

    def _blank_log_calls(self, text: str, open_call: Optional[Tuple[str, int]] = None
                         ) -> Tuple[str, Optional[Tuple[str, int]]]:
        """
        Efface (espaces) les arguments des appels de log et compte la ligne.

        Args:
            open_call: Appel de log resté ouvert à la ligne précédente (voir log_call_spans)

        Returns:
            (ligne effacée, appel de log encore ouvert en fin de ligne ou None)
        """
        spans, open_call = log_call_spans(text, open_call)
        if not spans:
            return text, open_call
        self.stats.log_lines_ignored += 1
        return blank_spans(text, spans), open_call

    def _is_ignored_text(self, real_text: str, line_context: Optional[str],
                         button: bool = False) -> bool:
        """
        Vrai si une chaîne (texte réel) ne doit pas être extraite.

        Chaîne technique, ou chaîne contenant une séquence Lua non décodée
        (octets UTF-8 invalides, \\z...) : pas représentable telle quelle dans
        un fichier texte UTF-8, elle reste en dur dans le source.
        """
        return (has_undecoded_escape(real_text)
                or is_technical_string(real_text, line_context,
                                       self.button_rules if button else self.rules))

    def _too_short(self, text: str, line: str, start: int, end: int) -> bool:
        """Vrai sous la longueur minimale, sauf mot isolé d'une phrase concaténée (« of »)."""
        return len(text.strip()) < self.min_length and not is_joining_word(text, line, start, end)

    def _decided_ignore(self, original_text: str, rel_path: str) -> bool:
        """Vrai (et compté) si une décision « Ne pas traduire » vise ce littéral (forme source)."""
        if not self.rules.review_ignore:
            return False
        if decision_matches(self.rules.review_ignore, unescape_lua_string(original_text), rel_path):
            self.stats.review_ignored += 1
            return True
        return False

    def _find_non_localized_strings(self, line: str) -> List[Tuple[str, int, int]]:
        """
        Trouve les chaînes qui ne sont PAS encore localisées dans une ligne.

        Gère les lignes mixtes avec certaines chaînes déjà localisées.

        Returns:
            Liste de (texte, start_pos, end_pos) pour les chaînes non localisées
        """
        all_strings = extract_all_string_literals(line)
        non_localized = []

        for text, start_pos, end_pos in all_strings:
            if not text.strip():
                continue

            # Vérifier si cette chaîne est dans un appel LOC
            # Chercher LOC " immédiatement avant la position (avec espaces possibles)
            before = line[:start_pos]

            # Pattern plus robuste: chercher LOC suivi d'espaces puis " juste avant start_pos
            # Exemple: "... LOC   "$$$/" ou "... .. LOC "$$$/"
            if re.search(r'LOC\s*"$', before.rstrip()):
                if text.startswith('$$$/'):
                    # C'est une clé LOC existante (format: LOC "$$$/Key=value")
                    continue

            # Pattern: chaîne commence par $$$/ (erreur utilisateur)
            if text.startswith('$$$/'):
                continue

            non_localized.append((text, start_pos, end_pos))

        return non_localized

    def extract_from_file(self, file_path: str):
        """Extrait les chaînes d'un fichier Lua, y compris les chaînes concaténées et multi-lignes."""
        self.stats.files_processed += 1
        file_name = os.path.basename(file_path)
        rel_path = os.path.relpath(file_path, self.plugin_path)

        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
        except Exception as e:
            print(_("Erreur lecture {path}: {error}").format(path=file_path, error=e))
            return

        file_has_strings = False
        self.multi_line_ctx.reset()
        self.stmt_ctx.reset()
        # Lignes traitées par le chemin des contextes sûrs
        handled_lines: set = set()
        # Commentaire bloc ou chaîne longue ouvert en fin de ligne précédente
        # (voir non_code_spans), None hors de ces blocs
        block_state = None
        # Appel de log resté ouvert à la ligne précédente (voir log_call_spans)
        # et ligne où il s'est ouvert
        log_open_call = None
        log_open_line = 0

        for line_num, line in enumerate(lines, 1):
            line_stripped = line.strip()

            # Commentaires Lua et chaînes longues multi-lignes : seul le code de
            # la ligne est analysé. Ces zones (fin d'un bloc ouvert plus haut,
            # bloc ouvert et fermé sur la ligne, bloc resté ouvert ou commentaire
            # de ligne) sont effacées par des espaces pour garder les colonnes
            # de la ligne source.
            spans, block_state = non_code_spans(line, block_state)
            code_line = blank_spans(line, spans)

            # CONTRAINTE 1: Ignorer les arguments des appels de log. Seuls ces
            # arguments sont effacés (espaces, colonnes inchangées) : le reste de
            # la ligne (`log:info("x"); title = "Export"`) est analysé normalement.
            # Un appel ouvert sur plusieurs lignes est effacé jusqu'à son
            # délimiteur fermant. L'effacement précède le bloc multi-ligne : ses
            # lignes stockées ne contiennent plus aucun argument de log.
            if self.ignore_log:
                was_open = log_open_call is not None
                code_line, log_open_call = self._blank_log_calls(code_line, log_open_call)
                if log_open_call is not None and not was_open:
                    log_open_line = line_num

            if not code_line.strip():
                continue  # Ligne vide, entièrement en commentaire ou dans un log

            # Contextes sûrs (chemin historique) ; les lignes qu'il traite sont
            # exclues du classement des autres littéraux
            handled, extracted = self._handle_ui_line(
                code_line, line, line_stripped, rel_path, file_name, line_num)
            if handled:
                handled_lines.add(line_num)
            if extracted:
                file_has_strings = True

            # Classement des autres littéraux, instruction par instruction (#51)
            if self._feed_statement(line_num, code_line, line, rel_path, file_name, handled_lines):
                file_has_strings = True

        # Gérer le cas où le fichier se termine avec un contexte multi-ligne non fermé
        if self.multi_line_ctx.active:
            extracted_from_block = self._extract_from_combined_block(
                self.multi_line_ctx, rel_path, file_name
            )
            self.multi_line_ctx.reset()
            if extracted_from_block:
                file_has_strings = True
        # ... ou avec une instruction restée ouverte : la classer telle quelle
        if self.stmt_ctx.active:
            if self._classify_statement(self.stmt_ctx, rel_path, file_name, handled_lines):
                file_has_strings = True
            self.stmt_ctx.reset()

        # Appel de log jamais refermé : tout ce qui le suit a été effacé. Le
        # signaler, les chaînes de cette fin de fichier ne sont pas extraites.
        if log_open_call is not None:
            warning = _("Avertissement : appel de log jamais refermé dans {file} (ouvert ligne {line}) : "
                        "la suite du fichier n'a pas été analysée.").format(file=rel_path, line=log_open_line)
            self.warnings.append(warning)
            print(warning)

        if file_has_strings:
            self.stats.files_with_strings += 1

    def _handle_ui_line(self, code_line: str, line: str, line_stripped: str,
                        rel_path: str, file_name: str, line_num: int) -> Tuple[bool, bool]:
        """
        Chemin des contextes sûrs (UI_CONTEXT_PATTERNS, blocs multi-lignes, LOC existants).

        Returns:
            (ligne traitée par ce chemin, au moins une chaîne enregistrée)
        """
        # Gestion du contexte multi-ligne en cours
        if self.multi_line_ctx.active:
            extracted = False
            if self.multi_line_ctx.add_line(line_num, code_line, line):
                # Bloc complet : extraire avec le contexte pour retrouver les lignes
                extracted = self._extract_from_combined_block(self.multi_line_ctx, rel_path, file_name)
                self.multi_line_ctx.reset()
            return True, extracted

        # EXTRACTION DES LOC EXISTANTS (même sans UI_CONTEXT_PATTERN)
        extracted = False
        if _EXISTING_LOC_START.search(code_line) is not None:
            self._extract_existing_loc(code_line, rel_path, file_name, line_num, line_stripped)
            extracted = True

        # Vérifier si la ligne contient un contexte UI
        matched_pattern = None
        for pattern_name, pattern_re in UI_CONTEXT_PATTERNS:
            if pattern_re.search(code_line):
                matched_pattern = pattern_name
                break
        if not matched_pattern:
            return False, extracted

        # Appel/assignation multi-ligne : parenthèses non fermées, ou ligne se
        # terminant par ".." (concaténation qui continue)
        if _paren_balance(code_line) > 0 or code_line.rstrip().endswith('..'):
            self.multi_line_ctx.start(matched_pattern, line_num, code_line, line)
            return True, extracted

        # Traitement standard (ligne simple complète)
        if self._process_single_line(code_line, line_stripped, rel_path, file_name, line_num,
                                     matched_pattern, indent=len(line) - len(line.lstrip())):
            extracted = True
        return True, extracted

    def _feed_statement(self, line_num: int, code_line: str, line: str, rel_path: str,
                        file_name: str, handled_lines: set) -> bool:
        """
        Ajoute une ligne de code à l'instruction en cours ; la classe quand elle est complète.

        Une instruction s'étend tant que des parenthèses restent ouvertes (pas
        d'accolades : un `f:column { … }` resterait sinon un seul bloc).

        Returns:
            True si des chaînes ont été extraites
        """
        ctx = self.stmt_ctx
        if ctx.active:
            ctx.add_line(line_num, code_line, line)
        else:
            ctx.start('statement', line_num, code_line, line)
        if ctx.paren_depth > 0:
            return False
        extracted = self._classify_statement(ctx, rel_path, file_name, handled_lines)
        ctx.reset()
        return extracted

    def _auto_reason(self, text: str, owner: Optional[str], arg: Optional[int],
                     rel_path: str, line_num: int) -> Optional[Dict[str, Any]]:
        """Raison d'un écart d'office (voir auto_ignore.py), ou None si le texte reste à vérifier."""
        kind = form_reason(text)
        if kind is not None:
            return {"kind": kind, "function": None, "file": None, "line": None}
        if arg is not None and owner_reason(owner):
            return {"kind": owner_reason(owner), "function": owner, "file": None, "line": None}
        if owner and arg is not None:
            verdict = self.functions.verdict(owner, arg, rel_path)
            if verdict.kind == "technical":
                return {"kind": verdict.why, "function": verdict.function,
                        "file": verdict.file, "line": verdict.line}
        if owner and arg is None:
            return self.values.reason(text, owner, rel_path, line_num)
        return None

    def _reread_by_code(self, original_text: str, line: str, start: int, rel_path: str,
                        line_num: int, column: Optional[int], line_content: str) -> bool:
        """
        Vrai (et noté comme écarté d'office) si un texte d'un contexte sûr est relu par le code :
        `local label = "x"` puis `s:find(label)`, `statusMsg = "x"` puis `r.statusMsg == "x"`.
        Une décision « Traduire » l'emporte.
        """
        owner, arg = literal_owner(line, start)
        if owner is None or arg is not None:
            return False
        rel, text = normalize_rel_path(rel_path), unescape_lua_string(original_text)
        if decision_matches(self.rules.review_translate, text, rel):
            return False
        reason = self.values.reason(text, owner, rel, line_num)
        if reason is None:
            return False
        self.auto_ignored.append(ReviewItem(
            file_path=rel, line_num=line_num, column=column, quote=line[start],
            original_text=original_text, text=text, line_content=line_content,
            owner=owner, arg=None, decision="auto", reason=reason))
        self.stats.auto_ignored += 1
        return True

    def _classify_statement(self, ctx: MultiLineContext, rel_path: str, file_name: str,
                            handled_lines: set) -> bool:
        """
        Classe chaque littéral d'une instruction hors des lignes déjà traitées :
        extrait (contexte sûr, règle ou décision), ignoré, ou à vérifier (#51).

        Returns:
            True si des chaînes ont été extraites
        """
        lines = ctx.lines_with_numbers
        combined = ctx.get_combined_content()
        # Début de chaque ligne dans le contenu combiné (lignes jointes par une espace)
        offsets = []
        offset = 0
        for _num, code in lines:
            offsets.append(offset)
            offset += len(code.strip()) + 1

        rel = normalize_rel_path(rel_path)
        extracted_any = False
        for original_text, start, end in all_quoted_literals(combined):
            index = bisect_right(offsets, start) - 1
            line_num, code = lines[index]
            if line_num in handled_lines or original_text.startswith('$$$/'):
                continue
            real_text = unescape_lua_string(original_text)
            if not real_text.strip():
                continue

            # Ligne et colonne du littéral (relative à la ligne source sans indentation)
            source = ctx.source_lines[line_num]
            position = start - offsets[index] + (len(code) - len(code.lstrip()))
            column = position - (len(source) - len(source.lstrip()))
            quote = combined[start]

            # Position et propriétaire lus dans une fenêtre limitée à l'instruction
            # Lua du littéral : la ligne du littéral, plus les lignes précédentes
            # qui se continuent (`f(a,` puis `"texte")`), coupée au dernier mot-clé
            # qui ouvre une instruction. Sinon un `return "x"` hériterait du
            # `local synopsis =` de la ligne d'avant. Une fenêtre trop courte ne
            # fait que perdre le propriétaire : le texte reste à vérifier.
            first = index
            while (first > 0 and index - first < _OWNER_WINDOW_BEFORE
                   and _CONTINUES_NEXT_LINE.search(lines[first - 1][1])):
                first -= 1
            w0 = offsets[first]
            keyword = None
            for keyword in _STATEMENT_KEYWORD.finditer(mask_literals(combined[w0:start])):
                pass
            if keyword is not None:
                w0 += keyword.end()
            after = index + 1 + _OWNER_WINDOW_AFTER
            w1 = offsets[after] if after < len(offsets) else len(combined)
            window, w_start, w_end = combined[w0:w1], start - w0, end - w0

            owner, arg = literal_owner(window, w_start)
            tech_line = code if is_in_technical_context(code, self.rules) else None

            def reviewed(decision: str) -> ReviewItem:
                return ReviewItem(
                    file_path=rel, line_num=line_num, column=column, quote=quote,
                    original_text=original_text, text=real_text, line_content=source.strip(),
                    owner=owner, arg=arg, decision=decision)

            # 1. Décision « Ne pas traduire » : l'emporte sur tout. Le texte reste
            # signalé comme décidé (la page le montre grisé, annulable)
            if decision_matches(self.rules.review_ignore, real_text, rel):
                self.stats.review_ignored += 1
                self.reviewed.append(reviewed("ignore"))
                continue

            # Fonction déclarée « jamais traduite » : l'emporte sur display_functions, pas
            # sur une décision « Traduire » prise pour ce texte
            if (owner_matches(self.rules.ignore_functions, owner, arg, exact=True)
                    and not decision_matches(self.rules.review_translate, real_text, rel)):
                self.stats.technical_ignored += 1
                continue

            # 2. Contexte sûr, règle du plugin ou décision « Traduire » : extraction
            pattern = is_safe_owner(owner, arg, self.rules)
            if pattern is None and decision_matches(self.rules.review_translate, real_text, rel):
                pattern = 'review_translate'
            if pattern is not None:
                # Une décision vise (texte, fichier) : ses autres occurrences en
                # index de table ou en argument technique restent intouchées
                if (self._too_short(original_text, combined, start, end)
                        or is_non_ui_position(window, w_start, w_end)
                        or is_table_index(window, w_start, w_end) or is_technical_owner(owner)
                        or self._is_ignored_text(real_text, tech_line)):
                    self.stats.technical_ignored += 1
                    continue
                if self._create_entry(original_text, source.strip(), rel_path, file_name,
                                      line_num, pattern, column=column, quote=quote):
                    extracted_any = True
                    if pattern == 'review_translate':
                        self.reviewed.append(reviewed("translate"))
                continue

            # 3. Position, index de table, fonction technique, contexte HTTP : ignoré
            # 4. Chaîne technique, trop courte ou sans lettre : ignorée
            if (is_non_ui_position(window, w_start, w_end) or is_table_index(window, w_start, w_end)
                    or is_technical_owner(owner) or tech_line is not None
                    or self._is_ignored_text(real_text, None)
                    or self._too_short(real_text, combined, start, end)
                    or not any(ch.isalpha() for ch in real_text)):
                self.stats.technical_ignored += 1
                continue

            # 5. Écart d'office : forme technique, ou argument qu'une fonction du plugin ne sert
            # qu'au journal, à une comparaison ou à rien (#51). Visible et rattrapable
            reason = self._auto_reason(real_text, owner, arg, rel, line_num)
            if reason is not None:
                self.auto_ignored.append(ReviewItem(
                    file_path=rel, line_num=line_num, column=column, quote=quote,
                    original_text=original_text, text=real_text, line_content=source.strip(),
                    owner=owner, arg=arg, decision="auto", reason=reason))
                self.stats.auto_ignored += 1
                continue

            # 6. À vérifier
            self.to_review.append(ReviewItem(
                file_path=rel, line_num=line_num, column=column, quote=quote,
                original_text=original_text, text=real_text, line_content=source.strip(),
                owner=owner, arg=arg))
            self.stats.review_pending += 1
        return extracted_any

    def _extract_from_combined_block(self, ctx: MultiLineContext, rel_path: str,
                                      file_name: str) -> bool:
        """
        Extrait les chaînes d'un bloc combiné multi-ligne.

        Args:
            ctx: Le contexte multi-ligne contenant les lignes avec leurs numéros
            rel_path: Chemin relatif du fichier
            file_name: Nom du fichier

        Returns:
            True si des chaînes ont été extraites
        """
        # Lignes de code : commentaires et arguments de log déjà effacés
        combined = ctx.get_combined_content()
        pattern_name = ctx.pattern_name

        extracted_any = False

        # EXTRACTION DES LOC EXISTANTS dans le bloc multi-ligne
        if _EXISTING_LOC_START.search(combined):
            for line_num, line_content in ctx.lines_with_numbers:
                if _EXISTING_LOC_START.search(line_content):
                    self._extract_existing_loc(line_content, rel_path, file_name, line_num,
                                               ctx.source_lines[line_num].strip())
                    extracted_any = True

        # Utiliser _find_non_localized_strings pour ne pas re-localiser
        non_localized = self._find_non_localized_strings(combined)

        if not non_localized:
            return extracted_any

        # Occurrences déjà rencontrées de chaque littéral : la n-ième occurrence
        # dans le contenu combiné est la n-ième dans les lignes du bloc
        occurrences: Dict[Tuple[str, str], int] = {}

        for original_text, start_pos, end_pos in non_localized:
            quote = combined[start_pos]
            occurrence = occurrences.get((original_text, quote), 0)
            occurrences[(original_text, quote)] = occurrence + 1

            if self._too_short(original_text, combined, start_pos, end_pos):
                continue

            if self._decided_ignore(original_text, rel_path):
                continue

            if (is_non_ui_position(combined, start_pos, end_pos)
                    or self._is_ignored_text(unescape_lua_string(original_text), combined,
                                             is_button_label(combined, start_pos))):
                self.stats.technical_ignored += 1
                continue

            # Ligne réelle et position de cette occurrence du littéral
            actual_line_num, position = ctx.find_literal_occurrence(original_text, occurrence, quote)

            # line_content : la ligne source (sans indentation), pas la ligne de
            # code aux zones effacées. La colonne est celle du littéral dans la
            # ligne de code (un littéral identique dans un log ou un commentaire
            # plus tôt sur la ligne n'est pas le bon), relative à line_content.
            actual_line_content = combined  # Par défaut
            column = None
            if actual_line_num in ctx.source_lines:
                source = ctx.source_lines[actual_line_num]
                actual_line_content = source.strip()
                if position is not None:
                    column = position - (len(source) - len(source.lstrip()))

            if self._reread_by_code(original_text, combined, start_pos, rel_path,
                                    actual_line_num, column, actual_line_content):
                continue

            entry = self._create_entry(
                original_text, actual_line_content, rel_path, file_name,
                actual_line_num, pattern_name, is_concat=False, column=column,
                quote=quote
            )

            if entry:
                extracted_any = True

        return extracted_any

    def _process_single_line(self, line: str, line_stripped: str,
                             rel_path: str, file_name: str,
                             line_num: int, matched_pattern: str,
                             indent: int = 0) -> bool:
        """
        Traite une ligne simple (non multi-ligne).

        Args:
            line: Ligne à analyser, aux colonnes de la ligne source (les zones
                  ignorées, arguments de log ou commentaire, sont des espaces)
            line_stripped: Ligne source sans indentation (line_content)
            indent: Indentation de la ligne source : la colonne enregistrée
                    est relative à line_stripped

        Returns:
            True si des chaînes ont été extraites
        """
        # TRAITEMENT SPÉCIAL: Lignes avec LOC existants - extraire UNIQUEMENT les chaînes non localisées
        has_existing_loc = _EXISTING_LOC_START.search(line) is not None

        if has_existing_loc:
            # Extraire les clés LOC existantes pour référence
            self._extract_existing_loc(line, rel_path, file_name, line_num, line_stripped)

            # Puis chercher les chaînes NON localisées
            non_localized = self._find_non_localized_strings(line)

            if not non_localized:
                return False
        else:
            # Pas de LOC existant - extraire tout
            non_localized = extract_all_string_literals(line)

        if not non_localized:
            return False

        # Vérifier le contexte technique (pour filtrer les headers HTTP etc.)
        is_tech_context = is_in_technical_context(line, self.rules)

        # Déterminer si c'est une ligne concaténée
        is_concat = is_line_concatenated(line) and len(non_localized) > 1

        # Filtrer les chaînes valides
        valid_members = []
        for original_text, start_pos, end_pos in non_localized:
            if self._too_short(original_text, line, start_pos, end_pos):
                continue

            if self._decided_ignore(original_text, rel_path):
                continue

            if (is_non_ui_position(line, start_pos, end_pos)
                    or self._is_ignored_text(unescape_lua_string(original_text),
                                             line if is_tech_context else None,
                                             is_button_label(line, start_pos))):
                self.stats.technical_ignored += 1
                continue

            if self._reread_by_code(original_text, line, start_pos, rel_path,
                                    line_num, start_pos - indent, line_stripped):
                continue

            valid_members.append((original_text, start_pos, end_pos))

        if not valid_members:
            return False

        # Mettre à jour les stats de concaténation
        if is_concat and len(valid_members) > 1:
            self.stats.concatenated_lines += 1
            self.stats.concat_members_total += len(valid_members)

        # Traiter chaque membre valide
        for member_idx, (original_text, start_pos, end_pos) in enumerate(valid_members):
            self._create_entry(
                original_text, line_stripped, rel_path, file_name,
                line_num, matched_pattern,
                is_concat=(is_concat and len(valid_members) > 1),
                member_idx=member_idx,
                total_members=len(valid_members),
                column=start_pos - indent,
                quote=line[start_pos]
            )

        return len(valid_members) > 0

    def _create_entry(self, original_text: str, line_content: str,
                      rel_path: str, file_name: str, line_num: int,
                      pattern_name: str, is_concat: bool = False,
                      member_idx: int = 0, total_members: int = 1,
                      column: Optional[int] = None,
                      quote: str = '"') -> Optional[ExtractedString]:
        """
        Crée une entrée ExtractedString pour une chaîne.

        original_text est la forme source (échappée) : elle reste telle quelle
        pour que l'Applicator la retrouve dans la ligne. clean_text, base_text
        et suffix sont dés-échappés (texte réel, base de la clé LOC).

        Returns:
            L'entrée créée ou None si déjà vue/invalide
        """
        # ÉTAPE 1: Extraire les espaces de formatage (sur le texte réel)
        clean_text, leading, trailing = extract_spacing(unescape_lua_string(original_text))

        # Mot isolé (« of ») : déjà admis par _too_short malgré sa longueur
        if len(clean_text) < self.min_length and not (clean_text.isalpha() and leading + trailing):
            return None

        # ÉTAPE 2: Extraire les suffixes communs
        base_text, suffix = extract_suffix(clean_text)

        if suffix:
            # Les espaces qui suivent le suffixe en font partie : « X - » suivi d'une valeur
            # doit garder l'espace après le tiret (extract_spacing les a déjà retirés du texte)
            suffix += ' ' * trailing
            trailing = 0

        # Vérifier si ce TEXTE DE BASE a déjà une clé assignée
        text_key = base_text

        if text_key in self.text_to_key:
            loc_key = self.text_to_key[text_key]
        else:
            loc_key = generate_loc_key(base_text, file_name, self.prefix, self.used_keys,
                                   self.rules.strip_file_prefixes)
            if not loc_key:
                return None

            self.used_keys.add(loc_key)
            self.text_to_key[text_key] = loc_key

        # Générer le code de remplacement
        replacement = generate_replacement_code(
            pattern_name, loc_key, leading, trailing, suffix, original_text, base_text
        )

        # Créer l'entrée
        entry = ExtractedString(
            original_text=original_text,
            clean_text=clean_text,
            base_text=base_text,
            file_path=rel_path,
            file_name=file_name,
            line_num=line_num,
            line_content=line_content,
            pattern_name=pattern_name,
            suggested_key=loc_key,
            leading_spaces=leading,
            trailing_spaces=trailing,
            suffix=suffix,
            replacement_code=replacement,
            match_context=line_content[:100],
            is_concat_member=is_concat,
            concat_member_index=member_idx,
            concat_total_members=total_members,
            column=column,
            quote=quote
        )

        self.extracted.append(entry)
        self.stats.total_strings += 1

        # Stats par pattern
        self.stats.patterns_found[pattern_name] = \
            self.stats.patterns_found.get(pattern_name, 0) + 1

        # Stats espaces et suffixes
        if entry.has_spacing():
            self.stats.strings_with_spacing += 1
        if entry.has_suffix():
            self.stats.strings_with_suffix += 1

        # Déduplication
        dedup_key = f"{rel_path}:{line_num}:{clean_text}"
        if dedup_key not in self.seen_texts:
            self.seen_texts[dedup_key] = entry

            # Métadonnées d'espaces et suffixes
            if entry.has_spacing() or entry.has_suffix() or entry.is_concat_member:
                self.spacing_metadata[loc_key] = {
                    'original_text': original_text,
                    'clean_text': clean_text,
                    'base_text': base_text,
                    'leading_spaces': leading,
                    'trailing_spaces': trailing,
                    'suffix': suffix,
                    'is_concat_member': entry.is_concat_member,
                    'concat_index': member_idx,
                    'file': rel_path,
                    'line': line_num,
                    'pattern': pattern_name
                }

        return entry

    def _extract_existing_loc(self, line: str, rel_path: str, file_name: str, line_num: int,
                              display_line: Optional[str] = None):
        """
        Extrait les clés LOC existantes d'une ligne déjà localisée.

        Args:
            line: Ligne de code analysée (zones ignorées effacées)
            display_line: Ligne source sans indentation, enregistrée comme
                          line_content (défaut : line)
        """
        if display_line is None:
            display_line = line
        for match in _EXISTING_LOC_PATTERN.finditer(line):
            existing_key = match.group(2)
            raw_value = match.group(3)  # forme source (échappée)
            existing_value = unescape_lua_string(raw_value)

            # Ignorer les clés techniques (headers HTTP, identifiants, etc.)
            is_technical_key = any(
                pattern.search(existing_key) for pattern in self.rules.ignore_loc_key_patterns
            )
            if is_technical_key:
                self.stats.technical_ignored += 1
                continue

            # Ignorer les valeurs techniques, et celles qui gardent une séquence
            # Lua non décodée (non représentable dans les fichiers UTF-8 générés)
            if existing_value in self.rules.ignore_loc_values or has_undecoded_escape(existing_value):
                self.stats.technical_ignored += 1
                continue

            entry = ExtractedString(
                original_text=raw_value,
                clean_text=existing_value,
                base_text=existing_value,
                file_path=rel_path,
                file_name=file_name,
                line_num=line_num,
                line_content=display_line,
                pattern_name="existing_loc",
                suggested_key=existing_key,
                leading_spaces=0,
                trailing_spaces=0,
                suffix="",
                replacement_code="",
                match_context=f'LOC "{existing_key}={raw_value}"',
                is_concat_member=False,
                concat_member_index=0,
                concat_total_members=1
            )

            self.extracted.append(entry)
            self.used_keys.add(existing_key)
            self.text_to_key[existing_value] = existing_key
            self.stats.total_strings += 1
            self.stats.patterns_found["existing_loc"] = \
                self.stats.patterns_found.get("existing_loc", 0) + 1

    def extract_all(self):
        """Extrait les chaînes de tous les fichiers Lua."""
        lua_files = [f for f in sorted(Path(self.plugin_path).rglob('*.lua'))
                     if f.name not in self.exclude_files]
        self._reserve_existing_keys(lua_files)
        self.functions = FunctionIndex.from_plugin(self.plugin_path, self.exclude_files)
        self.values = ValueIndex(self.functions)

        for lua_file in lua_files:
            self.extract_from_file(str(lua_file))

        self.stats.unique_strings = len(self.used_keys)

    def _reserve_existing_keys(self, lua_files: List[Path]) -> None:
        """
        Réserve les clés des LOC déjà posés avant toute génération.

        Sans cela, une nouvelle chaîne lue plus haut qu'un LOC prendrait sa clé,
        et la traduction de l'un s'afficherait à la place de l'autre.
        """
        for lua_file in lua_files:
            try:
                with open(lua_file, 'r', encoding='utf-8', errors='replace') as f:
                    lines = f.readlines()
            except OSError:
                continue  # extract_from_file signale l'erreur
            block_state = None
            for line in lines:
                spans, block_state = non_code_spans(line, block_state)
                for match in _EXISTING_LOC_PATTERN.finditer(blank_spans(line, spans)):
                    self.used_keys.add(match.group(2))
                    self.text_to_key.setdefault(unescape_lua_string(match.group(3)), match.group(2))
