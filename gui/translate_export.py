"""
Nom du fichier : translate_export.py

Dépendances : core.i18n, core.paths, gui.translations, tools.translator.common,
tools.translator.config_loader

Description :
Aller-retour de traduction par une IA. Lit dans les sessions de l'Extractor le contexte de
chaque chaîne (rôle dans l'interface, fichier, ligne et ligne de code), écrit un fichier
TRANSLATE_<lang>.ai.txt enrichi de ce contexte, et relit le fichier revenu.

Le contexte est reconstitué en fusionnant **toutes** les sessions de l'Extractor : le
`replacements.json` d'une extraction lancée sur un plugin déjà préparé exclut les clés déjà
localisées, seules les sessions antérieures à la pose des clés les portent.

L'export est écrit dans un sous-dossier `ai/` de la session Translator : le flux CLI
d'injection liste un dossier sans descendre dans ses sous-dossiers, un export aux cibles
vides ne peut donc pas y être injecté par mégarde — ce qui remplirait toutes les clés avec
la langue de référence en les marquant traduites.

Usage CLI :
    Non pourvu

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from core.i18n import _
from core.paths import find_session_dirs, get_i18n_kit_path, get_tool_output_path
from tools.translator.common import (TRANSLATE_ARROW, TRANSLATE_KEY, translate_ref_marker,
                                     translate_target_marker)
from tools.translator.config_loader import get_reference_lang


def N_(text: str) -> str:
    """Marque une chaîne à extraire pour gettext sans la traduire immédiatement."""
    return text


# Sous-dossier des exports (voir la Description : c'est une mesure de sûreté)
AI_SUBDIR = "ai"

# Ligne de code rognée à cette longueur dans le contexte
CODE_WIDTH = 160

# Ce que chaque motif de l'Extractor dit du rôle de la chaîne dans l'interface
ROLE_LABELS = {
    "title": N_("titre ou libellé de champ, court"),
    "label": N_("libellé de champ"),
    "value": N_("valeur d'une liste de choix"),
    "tooltip": N_("infobulle"),
    "message": N_("message"),
    "statusMsg": N_("message de progression"),
    "LrDialogs.message": N_("phrase d'une boîte de dialogue"),
    "LrDialogs.confirm": N_("question fermée d'une boîte de confirmation"),
    "LrDialogs.presentModalDialog": N_("texte d'une boîte de dialogue modale"),
    "LrErrors.throwUserError": N_("message d'erreur montré à l'utilisateur"),
    "actionVerb": N_("libellé du bouton d'action : très court"),
    "cancelVerb": N_("libellé du bouton d'annulation : très court"),
    "otherVerb": N_("libellé d'un troisième bouton : très court"),
    "LrPluginName": N_("nom du plugin : NE PAS TRADUIRE"),
}


@dataclass(frozen=True)
class Occurrence:
    """Un endroit du code où une clé LOC est employée, le rôle qu'elle y tient, sa ligne.

    `file` est le nom de base du fichier ; `path` son chemin relatif au plugin, séparateurs `/`.
    """
    file: str
    line: int
    role: str
    code: str = ""
    path: str = ""


# -- contexte d'extraction --------------------------------------------------


def _read_session(path: str) -> Dict[str, List[Occurrence]]:
    """Occurrences d'un `replacements.json` ; dict vide si le fichier est absent ou illisible."""
    found: Dict[str, List[Occurrence]] = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError):
        return found
    # JSON valide mais d'une autre forme : les parties malformées sont ignorées, sans exception
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return found
    for file_path, entry in files.items():
        if not isinstance(entry, dict):
            continue
        replacements = entry.get("replacements")
        if not isinstance(replacements, list):
            continue
        # Séparateurs normalisés avant le nom de base : sous Linux, `ui\Dialog.lua` garderait son `\`
        relative = str(file_path).replace("\\", "/")
        name = relative.rsplit("/", 1)[-1]
        for replacement in replacements:
            if not isinstance(replacement, dict):
                continue
            line = replacement.get("line_num")
            if not isinstance(line, int):
                continue
            role = replacement.get("pattern")
            role = role if isinstance(role, str) else ""
            code = replacement.get("original_line")
            code = code.strip() if isinstance(code, str) else ""
            members = replacement.get("members")
            if not isinstance(members, list):
                continue
            for member in members:
                if not isinstance(member, dict):
                    continue
                key = member.get("loc_key")
                if key and isinstance(key, str):
                    found.setdefault(key, []).append(
                        Occurrence(file=name, line=line, role=role, code=code, path=relative))
    return found


def load_string_context(plugin_path: str) -> Dict[str, List[Occurrence]]:
    """
    Contexte de chaque clé LOC : où elle est employée, avec quel rôle, et la ligne de code.

    Les sessions de l'Extractor sont parcourues de la plus ancienne à la plus récente et
    fusionnées ; les occurrences sont dédoublonnées et triées par (chemin, ligne).
    """
    merged: Dict[str, List[Occurrence]] = {}
    for session in sorted(find_session_dirs(get_i18n_kit_path(plugin_path), "Extractor")):
        for key, occurrences in _read_session(os.path.join(session, "replacements.json")).items():
            merged.setdefault(key, []).extend(occurrences)
    return {key: sorted(set(items), key=lambda o: (o.path, o.file, o.line, o.role))
            for key, items in merged.items()}


def load_origins(plugin_path: str) -> Dict[str, List[Occurrence]]:
    """
    Origines actuelles de chaque clé LOC : les endroits du code où elle est employée.

    Les sessions de l'Extractor sont parcourues de la plus ancienne à la plus récente ; pour
    chaque (clé, fichier), la dernière session qui cite la clé dans ce fichier remplace ce qui
    était retenu, les lignes ayant pu bouger. Une session qui ne cite plus la clé (extraction
    faite après la pose des clés) ne l'efface pas. Résultat dédoublonné et trié par
    (chemin, ligne, rôle).
    """
    retained: Dict[str, Dict[str, List[Occurrence]]] = {}
    # find_session_dirs rend la plus récente en premier : ordre inversé, sans re-trier
    for session in reversed(find_session_dirs(get_i18n_kit_path(plugin_path), "Extractor")):
        for key, occurrences in _read_session(os.path.join(session, "replacements.json")).items():
            by_path: Dict[str, List[Occurrence]] = {}
            for occurrence in occurrences:
                by_path.setdefault(occurrence.path, []).append(occurrence)
            retained.setdefault(key, {}).update(by_path)
    return {key: sorted({o for group in groups.values() for o in group},
                        key=lambda o: (o.path, o.line, o.role))
            for key, groups in retained.items()}


def origins_payload(occurrences: List[Occurrence]) -> List[Dict[str, Any]]:
    """Origines sérialisables pour l'API ; `role_label` traduit, vide pour un rôle inconnu."""
    return [{"path": o.path, "line": o.line, "role": o.role,
             "role_label": _(ROLE_LABELS[o.role]) if o.role in ROLE_LABELS else ""}
            for o in occurrences]


# -- écriture de l'export ---------------------------------------------------


def _role_line(role: str) -> str:
    """« rôle : <motif> — <ce que ce rôle est> » ; le motif seul si on ne le connaît pas."""
    label = ROLE_LABELS.get(role)
    if not label:
        return _("# rôle : {role}\n").format(role=role)
    return _("# rôle : {role} — {label}\n").format(role=role, label=_(label))


def export_header(lang: str, degraded: bool, corpora: List[str]) -> str:
    """Bloc d'instructions placé en tête de chaque fichier d'export, adressé à une IA."""
    rule = "# " + "=" * 76 + "\n"
    out = [rule,
           _("# TRADUCTION ASSISTÉE — langue cible : {lang}\n").format(lang=lang.upper()),
           rule, "#\n",
           _("# Remplissez le texte après la flèche de la ligne « [{lang}] → ».\n").format(
               lang=lang.upper()),
           _("# Ne modifiez ni les lignes « [KEY] », ni les lignes de référence.\n"),
           _("# Les lignes commençant par # sont des indications : elles sont ignorées.\n"),
           _("# Reproduisez les jetons (%1, ^1, \\n) exactement tels quels.\n"),
           _("# Un guillemet double s'écrit \\\" dans la traduction.\n"),
           _("# En cas de doute, laissez la ligne vide plutôt que d'inventer.\n"),
           _("# Suivez les usages d'interface propres à la langue cible : un libellé de\n"),
           _("# bouton est court, un message d'erreur est une phrase complète.\n"),
           "#\n",
           _("# Rôles possibles :\n")]
    for role, label in ROLE_LABELS.items():
        out.append("#   {role:<30} {label}\n".format(role=role, label=_(label)))
    if degraded:
        out.append("#\n")
        out.append(_("# Aucune extraction exploitable : ni le rôle ni la ligne de code ne\n"))
        out.append(_("# figurent dans ce fichier.\n"))
    if corpora:
        out.append("#\n")
        out.append(_("# Vocabulaire : alignez-vous sur ces références présentes sur ce poste\n"))
        out.append(_("# plutôt que d'inventer des termes.\n"))
        for path in corpora:
            out.append("#   {path}\n".format(path=path))
    out.append(rule)
    out.append("\n")
    return "".join(out)


def _entry_lines(key: str, reference: str, value: str, tokens: List[str],
                 occurrences: List[Occurrence], lang: str) -> List[str]:
    """Bloc d'une clé : son contexte en commentaires, puis ses trois lignes machine."""
    lines: List[str] = []
    first = occurrences[0] if occurrences else None
    if first is not None:
        lines.append(_role_line(first.role))
        code = first.code
        if code:
            if len(code) > CODE_WIDTH:
                code = code[:CODE_WIDTH] + "…"
            lines.append(_("# code : ligne {line} — {code}\n").format(line=first.line, code=code))
        else:
            lines.append(_("# code : ligne {line}\n").format(line=first.line))
        for other in occurrences[1:]:
            lines.append(_("# aussi : {file}:{line} — {role}\n").format(
                file=other.file, line=other.line, role=other.role))
        if len({o.role for o in occurrences}) > 1:
            lines.append(_("# attention : cette chaîne sert à plusieurs usages\n"))
    if tokens:
        lines.append(_("# jetons à reproduire : {tokens}\n").format(tokens=", ".join(tokens)))
    lines.append("{marker} {key}\n".format(marker=TRANSLATE_KEY, key=key))
    lines.append("{marker}  {value}\n".format(
        marker=translate_ref_marker(get_reference_lang()), value=reference))
    lines.append("{marker}{value}\n".format(marker=translate_target_marker(lang), value=value))
    lines.append("\n")
    return lines


Block = Tuple[Optional[str], List[str]]


def _split(blocks: List[Block], chunk: int) -> List[List[Block]]:
    """
    Découpe en parts d'environ `chunk` entrées.

    Une part dépasse le quota plutôt que de couper un fichier Lua en deux ; un fichier dont
    le nombre d'entrées dépasse à lui seul le quota est coupé, faute de quoi le découpage
    n'aurait aucun effet sur lui.
    """
    if chunk <= 0 or len(blocks) <= chunk:
        return [blocks]
    per_file = Counter(name for name, _lines in blocks)
    parts: List[List[Block]] = []
    current: List[Block] = []
    previous: Optional[str] = None
    for name, lines in blocks:
        starts_new_file = name != previous
        too_big_alone = per_file[name] > chunk
        if current and len(current) >= chunk and (starts_new_file or too_big_alone):
            parts.append(current)
            current = []
        current.append((name, lines))
        previous = name
    if current:
        parts.append(current)
    return parts


def _continuation(part: List[Block], previous_part: Optional[List[Block]]) -> str:
    """Ligne « suite de <fichier> » quand une part reprend le fichier de la précédente."""
    if not part or not previous_part:
        return ""
    name = part[0][0]
    if name and name == previous_part[-1][0]:
        return _("# suite de {file}\n\n").format(file=name)
    return ""


def write_export(plugin_path: str, lang: str, keys: List[str], chunk: int = 150,
                 corpora: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Écrit le ou les fichiers TRANSLATE_<lang>.ai[.partN].txt pour les clés demandées.

    Les entrées sont groupées par fichier Lua puis par ligne, pour qu'un même écran arrive
    d'un bloc. Une clé employée à plusieurs endroits ne produit qu'un seul bloc : le format
    ne garde qu'une cible par clé, et deux blocs inviteraient à deux traductions divergentes.
    """
    from gui.translations import load_language, required_tokens

    rows = {row.key: row for row in load_language(plugin_path, lang).rows}
    context = load_string_context(plugin_path)
    degraded = not context

    def sort_key(key: str):
        occurrences = context.get(key)
        if not occurrences:
            return (1, "", 0, key)
        return (0, occurrences[0].file, occurrences[0].line, key)

    wanted = sorted((key for key in keys if key in rows), key=sort_key)

    blocks: List[Block] = []
    current_file: Optional[str] = None
    for key in wanted:
        row = rows[key]
        occurrences = context.get(key, [])
        name = occurrences[0].file if occurrences else None
        lines: List[str] = []
        if name != current_file:
            current_file = name
            title = name if name else _("(emplacement inconnu)")
            lines.append("# ─── {title} ───\n".format(title=title))
        # Préremplir seulement s'il y a déjà du travail : une valeur égale à la référence
        # n'est pas une traduction, et la proposer inviterait l'IA à la recopier
        value = row.value if row.value and row.value != row.reference else ""
        lines += _entry_lines(key, row.reference, value, required_tokens(row.reference),
                              occurrences, lang)
        blocks.append((name, lines))

    out_dir = ai_dir(plugin_path)

    header = export_header(lang, degraded, corpora or [])
    parts = _split(blocks, chunk)
    files: List[str] = []
    for index, part in enumerate(parts, start=1):
        suffix = "" if len(parts) == 1 else ".part{n}".format(n=index)
        path = os.path.join(out_dir,
                            "TRANSLATE_{lang}.ai{suffix}.txt".format(lang=lang, suffix=suffix))
        with open(path, "w", encoding="utf-8") as f:
            f.write(header)
            f.write(_continuation(part, parts[index - 2] if index > 1 else None))
            for _name, lines in part:
                f.writelines(lines)
        files.append(path)

    return {"dir": out_dir, "files": files, "rows": len(wanted), "degraded": degraded}


# -- relecture du fichier revenu --------------------------------------------

def _target_re(lang: str) -> "re.Pattern[str]":
    """
    Ligne de cible de la **langue visée** seulement : « [FR] → … ».

    Accepter n'importe quel code ferait prendre pour une traduction la ligne de référence
    quand une IA y mime la flèche (« [EN] → OK ») : la vraie traduction serait perdue et
    l'anglais écrit à sa place, dans tous les fichiers de langue.
    """
    return re.compile(r"^\[\s*" + re.escape(lang) + r"\s*\] ?" + re.escape(TRANSLATE_ARROW),
                      re.IGNORECASE)


def read_export(text: str, lang: str) -> Dict[str, str]:
    """
    Traductions d'un fichier TRANSLATE revenu : clé → valeur telle qu'écrite.

    Une cible vide est **absente** du résultat, à la différence de
    `tools.translator.inject.parse_translate_file` qui lui substitue la valeur de référence :
    cette substitution rend indistinguables « l'IA n'a pas répondu » et « la traduction est
    légitimement identique à l'anglais » (OK, Email, Piwigo), et ferait perdre la seconde.
    """
    text = text.lstrip("\ufeff")  # « UTF-8 avec BOM »
    target = _target_re(lang)
    found: Dict[str, str] = {}
    key: Optional[str] = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(TRANSLATE_KEY):
            key = line[len(TRANSLATE_KEY):].strip() or None
            continue
        match = target.match(line)
        if match and key:
            value = line[match.end():].strip()
            if value:
                found[key] = value
            else:
                found.pop(key, None)
            key = None
    return found


def count_entries(text: str) -> int:
    """Nombre de blocs `[KEY]` d'un fichier revenu, cibles vides comprises."""
    return sum(1 for line in text.lstrip("\ufeff").splitlines() if line.strip().startswith(TRANSLATE_KEY))


def ai_dir(plugin_path: str) -> str:
    """
    Dossier `ai/` de la session Translator courante, réutilisé s'il en existe une.

    `get_tool_output_path` crée une session neuve à chaque appel et attend la seconde
    suivante si l'horodatage est pris : l'appeler pour chaque export puis pour chaque import
    sèmerait des sessions quasi vides dans la liste que propose le menu CLI, et séparerait la
    trace d'un import de l'export dont il vient.
    """
    from core.paths import find_session_dirs

    sessions = sorted(find_session_dirs(get_i18n_kit_path(plugin_path), "Translator"))
    session = sessions[-1] if sessions else get_tool_output_path(plugin_path, "Translator")
    out_dir = os.path.join(session, AI_SUBDIR)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def store_pasted(plugin_path: str, lang: str, content: str) -> str:
    """Écrit un contenu collé sous le dossier des exports, pour garder trace de l'import."""
    out_dir = ai_dir(plugin_path)
    path = os.path.join(out_dir, "IMPORT_{lang}.ai.txt".format(lang=lang))
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


# -- corpus de référence ----------------------------------------------------

# Emplacements usuels d'une installation Lightroom Classic, par plateforme
LIGHTROOM_ROOTS = (
    r"C:\Program Files\Adobe\Adobe Lightroom Classic\Resources",
    "/Applications/Adobe Lightroom Classic/Adobe Lightroom Classic.app/Contents/Resources",
)


def corpora_paths(lang: str, extra_dirs: Optional[List[str]] = None) -> List[str]:
    """
    Références terminologiques présentes sur ce poste, pour la langue cible.

    Le fichier de Lightroom dépend de la langue : `Resources/<lang>/TranslatedStrings.txt`.
    Les autres dossiers viennent de la configuration : le toolkit n'a aucun moyen de deviner
    où vivent, par exemple, les fichiers de langue d'un autre projet.
    """
    found: List[str] = []
    for root in LIGHTROOM_ROOTS:
        candidate = os.path.join(root, lang, "TranslatedStrings.txt")
        if os.path.isfile(candidate):
            found.append(candidate)
            break
    for path in extra_dirs or []:
        if os.path.isdir(path):
            found.append(path)
    return found
