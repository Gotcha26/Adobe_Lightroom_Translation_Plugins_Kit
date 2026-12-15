#!/usr/bin/env python3
"""
Nom du fichier : config.py

Dépendances : Aucune

Description :
Configuration et constantes pour l'extraction des chaînes localisables des plugins Lightroom.
Définit les patterns regex, suffixes, contextes UI, listes d'exclusion, patterns techniques, etc.
Les règles propres à un plugin sont lues dans <plugin>/.i18n_kit.json (load_plugin_rules).

Usage CLI :
    Non pourvu

Date : 2026-12-14
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import sys
import re
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from core.defaults import PLUGIN_RULES_FILE
from core.i18n import _


# =============================================================================
# REGEX PATTERNS
# =============================================================================

# CONTRAINTE 1: Regex des appels de log (arguments ignorés par l'Extractor).
# Le motif s'arrête au début de l'argument, vérifié par anticipation :
# parenthèse, table (`f{ … }`) ou littéral (`f "…"`, `f '…'`, `f [[…]]`).
# - méthode d'un journal : log:info(…), logger:trace "…", log:warn{ … }
# - fonction de log : log(…), logInfo(…), logWarn{ … }, logDebug "…"
# - forme historique : info:(…), error:log(…)
# `\b` exclut catalog:, dialog(, blogInfo ; l'argument exigé exclut logo,
# logInfoText ou `log = …`. À chercher hors des littéraux (voir log_call_spans).
_LOG_ARGUMENT_START = r'(?=[({"\']|\[=*\[)'
LOG_LINE_REGEX = re.compile(
    r'\b(?:log|logger)\s*:\s*\w+\s*' + _LOG_ARGUMENT_START
    + r'|\blog(?:Info|Warn|Error|Trace|Debug)?\s*' + _LOG_ARGUMENT_START
    + r'|\b(?:info|warn|error|trace|debug)\s*:\s*(?:log|info|warn|error|trace|debug)?\s*(?=\()',
    re.IGNORECASE
)

# Littéral Lua entre guillemets doubles, tolérant aux échappements (\" et \\).
# Le groupe 1 contient le texte tel qu'écrit dans le source (forme échappée).
LUA_STRING_LITERAL_PATTERN = re.compile(r'"((?:[^"\\]|\\.)*)"')

# Pattern pour extraire TOUTES les chaînes littérales d'une ligne
ALL_STRINGS_PATTERN = LUA_STRING_LITERAL_PATTERN

# Ouverture d'un commentaire bloc Lua : --[[ ou --[=*[ (le niveau = nombre de '=')
BLOCK_COMMENT_OPEN_PATTERN = re.compile(r'--\[(=*)\[')


# =============================================================================
# SUFFIXES ET CONTEXTES
# =============================================================================

# SUFFIXES COMMUNS à extraire (ordre important : du plus long au plus court)
COMMON_SUFFIXES: List[str] = [
    ' - ',      # " - " (espace-tiret-espace)
    ' -',       # " -" (espace-tiret)
    '...',      # "..." (points de suspension)
]

# Patterns pour détecter les CONTEXTES UI (sans capturer la chaîne)
# IMPORTANT: L'ordre compte - les patterns plus spécifiques doivent venir en premier
UI_CONTEXT_PATTERNS: List[tuple] = [
    # Patterns LrDialogs - tous les arguments sont potentiellement localisables
    ('LrDialogs.message', re.compile(r'LrDialogs\.message\s*\(')),
    ('LrDialogs.confirm', re.compile(r'LrDialogs\.confirm\s*\(')),
    ('LrDialogs.showError', re.compile(r'LrDialogs\.showError\s*\(')),
    ('LrDialogs.showBezel', re.compile(r'LrDialogs\.showBezel\s*\(')),
    ('LrDialogs.runOpenPanel', re.compile(r'LrDialogs\.runOpenPanel\s*\(')),
    ('LrDialogs.runSavePanel', re.compile(r'LrDialogs\.runSavePanel\s*\(')),
    ('LrDialogs.presentModalDialog', re.compile(r'LrDialogs\.presentModalDialog\s*\(')),
    # LrErrors - messages d'erreur à localiser
    ('LrErrors.throwUserError', re.compile(r'LrErrors\.throwUserError\s*\(')),
    ('LrErrors.throwCanceled', re.compile(r'LrErrors\.throwCanceled\s*\(')),
    # Propriétés UI standard
    ('title', re.compile(r'\btitle\s*=(?!=)')),
    ('tooltip', re.compile(r'\btooltip\s*=(?!=)')),
    ('label', re.compile(r'\blabel\s*=(?!=)')),
    ('placeholder', re.compile(r'\bplaceholder\s*=(?!=)')),
    ('actionVerb', re.compile(r'\bactionVerb\s*=(?!=)')),
    ('cancelVerb', re.compile(r'\bcancelVerb\s*=(?!=)')),
    ('otherVerb', re.compile(r'\botherVerb\s*=(?!=)')),
    ('message', re.compile(r'\bmessage\s*=(?!=)')),
    ('info', re.compile(r'\binfo\s*=(?!=)')),
    ('caption', re.compile(r'\bcaption\s*=(?!=)')),
    # Status messages (callStatus.statusMsg, etc.)
    ('statusMsg', re.compile(r'\bstatusMsg\s*=(?!=)')),
    # LrPluginName - filtré par les règles du plugin (ignore_exact) si besoin
    ('LrPluginName', re.compile(r'LrPluginName\s*=(?!=)')),
    ('popup_item', re.compile(r'\{\s*title\s*=\s*"[^"]*"\s*,\s*value\s*=')),
    # 'value' : la chaîne placée juste après `value =` n'est jamais extraite
    # (is_non_ui_position) ; le contexte sert aux expressions qui la calculent
    # (`value = ok and "Prêt" or "Erreur"`)
    ('value', re.compile(r'\bvalue\s*=(?!=)')),
]


# Contextes sûrs reconnus par le propriétaire du littéral (ui_slot), et non par
# un motif de ligne : `withWriteAccessDo("x", function()` ouvrirait sinon un bloc
# multi-ligne englobant tout le corps de la fonction (#51).
# Fonction -> rangs d'argument affichés (correspondance sur le dernier segment)
SAFE_OWNER_ARGS: Dict[str, Set[int]] = {
    'setCaption': {0},               # progressScope:setCaption("…")
    'withWriteAccessDo': {0},        # nom d'action visible dans Édition > Annuler
    'withPrivateWriteAccessDo': {0},
}
# Propriétés affichées absentes de UI_CONTEXT_PATTERNS
SAFE_PROPERTIES: Set[str] = {'synopsis'}
# Fonctions dont les arguments sont techniques (modules, chemins, HTTP, shell) :
# nom exact, ou préfixe terminé par '.'
TECHNICAL_OWNER_PREFIXES: Tuple[str, ...] = (
    'require', 'import', 'LrPathUtils.', 'LrFileUtils.', 'LrHttp.', 'LrShell.',
)


# =============================================================================
# LISTES D'EXCLUSION
# =============================================================================

# CONTRAINTE 5: Chaînes à ignorer (exactes)
IGNORE_EXACT: Set[str] = {
    '', ' ', '  ', '...', '.', ',', ':', ';', '-',
    'nil', 'true', 'false', 'null',
    'GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS',
    'UTF-8', 'utf-8', 'json', 'xml', 'html', 'text',
    # Headers HTTP
    'Accept', 'User-Agent', 'Content-Type', 'Authorization', 'Cookie',
    'Cache-Control', 'If-None-Match', 'If-Modified-Since',
    # Types MIME courants
    'application/json', 'application/xml', 'application/x-www-form-urlencoded',
    'text/plain', 'text/html', 'text/xml',
    'application/vnd.github.v3+json',
    'multipart/form-data',
    # Boutons standards LrDialogs (identifiants internes, pas des labels UI)
    'ok', 'cancel', 'other',
    'Ok', 'Cancel', 'Other',
    'OK', 'CANCEL', 'OTHER',
    # Verbes d'action courants utilisés comme identifiants dans LrDialogs.confirm
    'Reset', 'Import', 'Check', 'Delete', 'Remove', 'Apply', 'Save', 'Load',
    'Yes', 'No', 'Abort', 'Retry', 'Ignore', 'Continue', 'Stop', 'Close',
    # Types de messages LrDialogs.message (3ème argument)
    'info', 'warning', 'critical', 'error',
    # Identifiants techniques dans concaténations
    'boundary',
    # Valeur SDK qui masque le bouton Annuler : traduite, il réapparaît
    '< exclude >',
}

TECHNICAL_PATTERNS: List[re.Pattern] = [
    re.compile(r'^https?://'),           # URLs
    re.compile(r'^\d+\.\d+\.\d+'),        # Versions (1.0.0)
    re.compile(r'^application/'),         # MIME types
    re.compile(r'^text/'),                # MIME types text/*
    re.compile(r'^image/'),               # MIME types image/*
    re.compile(r'^[a-z_]+(\[\])?$'),      # snake_case pur, ou paramètre tableau PHP (image_ids[])
    re.compile(r'^[a-z][a-z0-9]*(_[a-z0-9]+)+(\[\])?$'),  # snake_case avec chiffres (key_12, image_2x)
    re.compile(r'^[A-Za-z_]\w*(\.[A-Za-z_]\w*)+$'),  # Identifiant à points (pwg.images.getInfo)
    re.compile(r'^[a-z]+[A-Z][A-Za-z0-9]*$'),         # camelCase sans espace (vtkGeneratePoster)
    re.compile(r'^[a-z]{3,15}$'),         # Mots courts minuscules = variables (boundary, length, etc.)
    re.compile(r'^[A-Z][a-z]+(-[A-Z][a-z]+)+$'),  # Headers HTTP (Content-Type, User-Agent)
    re.compile(r'^Lr[A-Z]'),              # SDK Lightroom
    re.compile(r'^DEBUG'),                # Messages debug
    # Note: \\n est retiré car légitime dans les messages UI pour le formatage
    re.compile(r'^[/\\]'),                # Chemins
    re.compile(r'^\.\.?[/\\]'),          # Chemins relatifs (../icons/x.png)
    re.compile(r'^\d+$'),                 # Nombres purs
    re.compile(r'^[a-f0-9-]{36}$', re.IGNORECASE),  # UUIDs
    re.compile(r'^<system(/\w+)*>$'),        # Polices du SDK (<system/small/bold>)
]

# Patterns de contexte technique - si la ligne matche, ignorer les chaînes 'value'
# Utilisé pour éviter d'extraire les valeurs dans des contextes techniques
TECHNICAL_CONTEXT_PATTERNS: List[re.Pattern] = [
    re.compile(r'\bfield\s*=\s*[\"\']'),       # { field = "Accept", value = "..." }
    re.compile(r'headers?\s*=\s*\{'),          # headers = { ... }
    re.compile(r'http\.request'),              # Requêtes HTTP
    re.compile(r'LrHttp\.'),                   # SDK Lightroom HTTP
    re.compile(r'multipart/form-data'),        # Multipart requests (boundary, etc.)
    re.compile(r'\bboundary\b'),               # Contexte avec boundary
]

# Stop words pour génération de clé
STOP_WORDS: Set[str] = {
    'the', 'a', 'an', 'is', 'if', 'to', 'for', 'be', 'will',
    'as', 'on', 'this', 'in', 'of', 'and', 'or', 'not', 'can',
    'has', 'have', 'been', 'are', 'was', 'were', 'being', 'it'
}

# Fichiers à exclure par défaut
DEFAULT_EXCLUDED_FILES: Set[str] = {'JSON.lua'}

# =============================================================================
# CLÉS LOC TECHNIQUES À IGNORER
# =============================================================================

# Patterns de clés LOC existantes à ignorer (éléments techniques non-traduisibles)
# Ces clés sont utilisées pour des headers HTTP, identifiants, etc.
IGNORE_LOC_KEY_PATTERNS: List[re.Pattern] = []

# Valeurs techniques à ignorer dans les LOC existantes
IGNORE_LOC_VALUES: Set[str] = {
    'Accept',
    'User-Agent',
}


# =============================================================================
# RÈGLES PROPRES À UN PLUGIN (<plugin>/.i18n_kit.json, optionnel)
# =============================================================================

@dataclass(frozen=True)
class ReviewDecision:
    """Décision prise sur un texte à vérifier (#51)."""
    text: str             # texte réel (dés-échappé)
    file: Optional[str]   # chemin relatif au plugin, séparateur '/' ; None : tout le plugin


@dataclass
class PluginRules:
    """Règles d'extraction : défauts génériques fusionnés avec celles du plugin."""
    ignore_exact: Set[str] = field(default_factory=lambda: set(IGNORE_EXACT))
    technical_patterns: List[re.Pattern] = field(default_factory=lambda: list(TECHNICAL_PATTERNS))
    ignore_loc_key_patterns: List[re.Pattern] = field(default_factory=lambda: list(IGNORE_LOC_KEY_PATTERNS))
    ignore_loc_values: Set[str] = field(default_factory=lambda: set(IGNORE_LOC_VALUES))
    technical_context_patterns: List[re.Pattern] = field(default_factory=lambda: list(TECHNICAL_CONTEXT_PATTERNS))
    strip_file_prefixes: List[str] = field(default_factory=list)
    # Fonctions maison dont un argument est affiché : nom -> rangs (rang brut de ui_slot)
    display_functions: Dict[str, Set[int]] = field(default_factory=dict)
    # Fonctions maison dont un argument n'est jamais affiché (l'emporte sur display_functions)
    ignore_functions: Dict[str, Set[int]] = field(default_factory=dict)
    # Propriétés affichées en plus des contextes du kit (`nom = "texte"`)
    display_properties: Set[str] = field(default_factory=set)
    # Décisions de la relecture « À vérifier »
    review_translate: List[ReviewDecision] = field(default_factory=list)
    review_ignore: List[ReviewDecision] = field(default_factory=list)


def normalize_rel_path(path: str) -> str:
    """Chemin relatif au plugin, séparateur '/'."""
    return path.replace("\\", "/")


def decision_matches(decisions: List[ReviewDecision], text: str, rel_path: str) -> bool:
    """Vrai si une décision vise ce texte (réel) dans ce fichier (relatif au plugin)."""
    rel_path = normalize_rel_path(rel_path)
    return any(d.text == text and (d.file is None or d.file == rel_path) for d in decisions)


def owner_matches(display_functions: Dict[str, Set[int]], owner: Optional[str],
                  arg: Optional[int], exact: bool = False) -> bool:
    """
    Vrai si l'argument de rang arg de la fonction owner figure dans la règle.

    Correspondance sur le nom complet, ou sur le dernier segment quand la clé
    n'a ni '.' ni ':' (`mkInfoRow` vise aussi `self:mkInfoRow`). exact : nom
    complet seul (règle qui supprime des textes : `addRow` ne vise pas `ui.addRow`).
    """
    if owner is None or arg is None:
        return False
    last = re.split(r'[.:]', owner)[-1]
    for name, args in display_functions.items():
        if arg not in args:
            continue
        if name == owner or (not exact and '.' not in name and ':' not in name and name == last):
            return True
    return False


def _warn_invalid(key: str, value, path: str) -> None:
    print(_("AVERTISSEMENT: entrée invalide ignorée dans '{key}' ({value}) ({path})").format(
        key=key, value=repr(value), path=path))


def _function_rules(data: dict, key: str, path: str) -> Dict[str, Set[int]]:
    """Lit une règle de fonctions {nom: [rangs entiers >= 0]} ; entrées invalides signalées."""
    value = data.get(key, {})
    if not isinstance(value, dict):
        _warn_invalid(key, value, path)
        return {}
    result: Dict[str, Set[int]] = {}
    for name, args in value.items():
        if (not isinstance(name, str) or not name or not isinstance(args, list) or not args
                or not all(isinstance(a, int) and not isinstance(a, bool) and a >= 0 for a in args)):
            _warn_invalid(key, {name: args}, path)
            continue
        result[name.replace(" ", "")] = set(args)
    return result


def _review_decisions(data: dict, kind: str, path: str) -> List[ReviewDecision]:
    """Lit review.<kind> : [{"text": …, "file"?: …}] ; entrées invalides signalées."""
    review = data.get("review", {})
    if not isinstance(review, dict):
        if kind == "translate":  # un seul avertissement pour l'objet entier
            _warn_invalid("review", review, path)
        return []
    entries = review.get(kind, [])
    key = "review." + kind
    if not isinstance(entries, list):
        _warn_invalid(key, entries, path)
        return []
    decisions = []
    for entry in entries:
        text = entry.get("text") if isinstance(entry, dict) else None
        file = entry.get("file") if isinstance(entry, dict) else None
        if not isinstance(text, str) or not text or (file is not None and not isinstance(file, str)):
            _warn_invalid(key, entry, path)
            continue
        decisions.append(ReviewDecision(text, normalize_rel_path(file) if file else None))
    return decisions


def _str_list(data: dict, key: str, path: str) -> List[str]:
    """Lit une liste de chaînes dans le JSON ; avertit et ignore si invalide."""
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        print(_("AVERTISSEMENT: '{key}' doit être une liste de chaînes ({path})").format(key=key, path=path))
        return []
    return value


def _compile_list(patterns: List[str], key: str, path: str) -> List[re.Pattern]:
    """Compile des regex ; une regex invalide est signalée puis ignorée."""
    compiled = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern))
        except re.error as exc:
            print(_("AVERTISSEMENT: regex invalide dans '{key}' ({pattern}): {error} ({path})").format(
                key=key, pattern=repr(pattern), error=exc, path=path))
    return compiled


def load_plugin_rules(plugin_path: str) -> PluginRules:
    """
    Charge les règles d'extraction d'un plugin.

    Lit <plugin>/.i18n_kit.json s'il existe et fusionne ses valeurs avec les
    défauts génériques. Sans fichier (ou fichier illisible), seuls les défauts
    génériques s'appliquent.
    """
    rules = PluginRules()
    path = os.path.join(plugin_path, PLUGIN_RULES_FILE)
    if not os.path.isfile(path):
        return rules

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        print(_("AVERTISSEMENT: impossible de lire {path}: {error}").format(path=path, error=exc))
        return rules
    if not isinstance(data, dict):
        print(_("AVERTISSEMENT: {path} doit contenir un objet JSON").format(path=path))
        return rules

    rules.ignore_exact |= set(_str_list(data, "ignore_exact", path))
    rules.ignore_loc_values |= set(_str_list(data, "ignore_loc_values", path))
    rules.technical_patterns += _compile_list(
        _str_list(data, "technical_patterns", path), "technical_patterns", path)
    rules.ignore_loc_key_patterns += _compile_list(
        _str_list(data, "ignore_loc_key_patterns", path), "ignore_loc_key_patterns", path)
    rules.strip_file_prefixes = _str_list(data, "strip_file_prefixes", path)
    rules.display_functions = _function_rules(data, "display_functions", path)
    rules.ignore_functions = _function_rules(data, "ignore_functions", path)
    rules.display_properties = set(_str_list(data, "display_properties", path))
    rules.review_translate = _review_decisions(data, "translate", path)
    rules.review_ignore = _review_decisions(data, "ignore", path)
    return rules
