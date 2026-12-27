"""
Nom du fichier : api.py

Dépendances : core, core.i18n, core.paths, gui.actions, gui.explorer, gui.jobs, gui.sources, gui.translations

Description :
Routes JSON de l'interface web : état, chaînes d'interface, langue, explorateur de dossiers,
plugin courant, configuration (valeurs validées), arrêt, ouverture d'un dossier de sortie dans
l'explorateur du système, actions (analyse / lancement), jobs, sauvegardes, aperçu du retour à
l'état d'origine, lecture confinée d'un fichier Lua du plugin, traductions, et aller-retour
de traduction par une IA (export contextualisé puis import des valeurs, marquées à relire). Les opérations qui touchent le plugin ou la configuration (analyse,
enregistrement, restauration, écriture de la configuration, arrêt) prennent le verrou des
actions (`JobManager.exclusive`) : 409 si une action tourne. `Api.dispatch` s'appuie sur une table de routes exactes (méthode, chemin) puis
sur une liste de routes paramétrées (méthode, expression régulière) ; les erreurs sont
toujours `{"error": <message traduit>}`. Le flux SSE des jobs est servi par gui.server.

Usage CLI :
    Non pourvu

Date : 2026-12-15
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

import os
import re
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

import core
from core.i18n import _, get_current_language, get_supported_languages, set_language
from core.paths import backup_once, fresh_backup_dir, get_i18n_kit_path, set_i18n_dir, validate_plugin_path
from gui import actions, explorer, review, review_export, sources, translate_export
from gui.actions import NotAllowed, is_prepared, list_backup_sources, lost_preparation
from gui.git_info import current_branch
from gui.jobs import Busy, JobManager
from gui.translations import (_CONTROL_RE, InvalidValue, StaleVersion, UnknownKey,
                              escape_newlines, installed_languages, language_progress,
                              load_language, save_language)
from tools.translator.common import escape_translation_value, parse_translation_file

# Clés de configuration modifiables depuis la page, avec leur valeur par défaut (lecture)
CONFIG_DEFAULTS: Dict[str, Any] = {
    "prefix": None,
    "lang": None,
    "temp_dir": None,
    "auto_add_gitignore": None,
    "exclude_files": [],
    "min_length": 3,
    "ignore_log": True,
    "corpora_dirs": [],
}
CONFIG_KEYS = tuple(CONFIG_DEFAULTS)

# Code de langue accepté dans les chemins /api/translations/<lang>
LANG_RE = re.compile(r"^[a-z]{2,3}$")

# Langue source de la configuration (même règle que le menu terminal : deux lettres)
CONFIG_LANG_RE = re.compile(r"^[a-z]{2}$")

# Caractères interdits dans le nom du dossier temporaire (séparateurs compris)
TEMP_DIR_FORBIDDEN = '/\\:*?"<>|'


def _clean_config_value(key: str, value: Any) -> Any:
    """Valeur de configuration validée (normalisée), ou ValueError avec un message traduit."""
    invalid = ValueError(_("Valeur invalide pour {key}").format(key=key))
    if key in ("auto_add_gitignore", "ignore_log"):
        if not isinstance(value, bool):
            raise invalid
        return value
    if key == "prefix":
        if not isinstance(value, str) or not value.strip():
            raise invalid
        return value.strip()
    if key == "lang":
        if not isinstance(value, str) or not CONFIG_LANG_RE.match(value.strip()):
            raise invalid
        return value.strip()
    if key == "temp_dir":
        if not isinstance(value, str) or not value.strip() or value.strip() in (".", ".."):
            raise invalid
        if any(char in value for char in TEMP_DIR_FORBIDDEN):
            raise ValueError(_("Caractères invalides dans le nom: {chars}").format(chars=TEMP_DIR_FORBIDDEN))
        return value.strip()
    if key == "min_length":
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 50:
            raise invalid
        return value
    if key == "corpora_dirs":
        # Dossiers de référence terminologique donnés à une IA : ils doivent exister, sinon
        # l'option « mon agent a accès à mes fichiers » annoncerait des chemins morts
        values = [part.strip() for part in value.split(",")] if isinstance(value, str) else value
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise invalid
        cleaned = [v.strip() for v in values if v.strip()]
        for path in cleaned:
            if not os.path.isdir(path):
                raise ValueError(_("Dossier introuvable : {path}").format(path=path))
        return cleaned
    if key == "exclude_files":
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            raise invalid
        return [v.strip() for v in value]
    raise invalid

def N_(text: str) -> str:
    """Marque une chaîne à extraire pour gettext sans la traduire immédiatement."""
    return text


# Chaînes sources (français) de la page, par clé stable ; traduites à chaque requête
UI_STRINGS = {
    "app.title": N_("Lightroom Translation Kit"),
    "prepare.title": N_("Préparer mon plugin"),
    "prepare.desc": N_("Rend le plugin traduisible : extraction des textes et remplacement dans le code."),
    "prepare.done": N_("Ce plugin est déjà préparé"),
    "prepare.options": N_("Options"),
    "prepare.exclude": N_("Fichiers Lua à exclure (séparés par des virgules)"),
    "prepare.min_length": N_("Longueur minimale d'un texte extrait"),
    "prepare.ignore_log": N_("Ignorer les messages de journalisation (log)"),
    "update.title": N_("Mettre à jour mes traductions"),
    "update.short": N_("Mettre à jour"),
    "update.desc": N_("Fait entrer dans le plugin les textes triés « à traduire » et resynchronise les "
                      "fichiers de traduction avec le code."),
    "update.waiting": N_("{n} nouveau(x) texte(s) à faire entrer dans le plugin : {r} issu(s) du tri, "
                         "{a} reconnu(s) d'office dans le code."),
    "update.reused": N_("{n} texte(s) trié(s) reprennent une traduction déjà présente : ils n'ajoutent rien "
                        "à traduire."),
    "step.label": N_("Étape {n}"),
    # En-tête commun des écrans : parcours, place, suite ; outils hors parcours
    "prepare.short": N_("Préparer"),
    "lost.title": N_("Ce plugin a déjà été préparé, mais ses fichiers de traduction sont absents."),
    "lost.branch": N_("Le dossier est sur la branche Git « {branch} » : est-ce la bonne ?"),
    "lost.help": N_("Si vos traductions sont sur une autre branche, revenez-y avant de trier ou de préparer : "
                    "tout serait à refaire ici. "
                    "Si vous avez volontairement remis le plugin dans son état d'origine, ignorez ce message."),
    "path.label": N_("Étapes du parcours"),
    "path.place": N_("Étape {n} sur {total}"),
    "path.done": N_("terminé"),
    "path.todo": N_("{n} restant(s)"),
    "path.continue": N_("Continuer : {step} ›"),
    "path.express": N_("Mettre à jour et traduire ›"),
    "path.express.note": N_("{n} nouveau(x) texte(s) à faire entrer dans le plugin "
                            "({m} fichier(s) Lua modifié(s), sauvegarde automatique)."),
    "tr.updated": N_("Plugin mis à jour : {n} nouveau(x) texte(s) à traduire ci-dessous."),
    "tr.updated.more": N_("Plugin mis à jour : {n} nouveau(x) texte(s) à traduire ci-dessous, "
                          "en plus des {m} qui attendaient déjà."),
    "path.tool": N_("Outil avancé — hors parcours"),
    "path.out_of_steps": N_("Hors parcours — quand vous voulez"),
    "path.next.prepare": N_("Ensuite : trier les textes incertains (étape 2)."),
    "path.next.review": N_("Ensuite : mettre à jour (étape 3) pour faire entrer vos choix dans le plugin."),
    "path.next.review_prepare": N_("Ensuite : préparer le plugin (étape 1), vos choix y seront pris en compte."),
    "path.next.update": N_("Ensuite : traduire les nouveaux textes (étape 4)."),
    "path.desc.translate": N_("Écrivez, relisez et enregistrez les textes affichés par le plugin dans cette langue."),
    "path.next.translate": N_("Dernière étape : une fois enregistré, redémarrez Lightroom pour voir le résultat."),
    "tool.addlang": N_("Ajouter une langue"),
    "tool.addlang.desc": N_("Prépare un nouveau fichier de langue, à remplir ensuite à l'étape 4 (Traduire)."),
    "tool.addlang.effect": N_("Effet sur le plugin : un fichier de langue ajouté, le code n'est pas touché."),
    "tool.restore.desc": N_("Revient en arrière : remet les fichiers d'une sauvegarde faite par l'outil."),
    "tool.restore.effect": N_("Effet sur le plugin : ses fichiers sont remplacés, après une copie de sûreté."),
    "tool.revert.desc": N_("Remet le code du plugin comme avant le premier passage de l'outil."),
    "tool.revert.effect": N_("Effet sur le plugin : la localisation est retirée du code, après une copie de sûreté."),
    "tool.clean.desc": N_("Supprime le dossier temporaire de l'outil pour libérer de la place."),
    "tool.clean.effect": N_("Effet sur le plugin : ni le code ni les traductions ne changent, mais les "
        "sauvegardes sont perdues : plus de retour en arrière possible."),
    "tool.compare_versions.desc": N_("Montre ce qui a été ajouté, modifié ou retiré entre deux fichiers de langue."),
    "tool.compare_langs.desc": N_("Montre les écarts entre deux langues installées."),
    "tool.compare.effect": N_("Effet sur le plugin : aucun, seul un rapport est écrit dans le dossier temporaire."),
    "zone.filters": N_("Filtrer"),
    "zone.actions": N_("Actions"),
    "update.disabled": N_("Ce plugin n'est pas encore préparé : utilisez Préparer mon plugin"),
    "translate.title": N_("Traduire"),
    "translate.desc": N_("Ouvre l'éditeur de traductions d'une langue installée."),
    "translate.add": N_("+ langue"),
    "translate.none": N_("Aucune langue installée"),
    "translate.wait_sort": N_("En attente de l'étape 2 (Trier) : {n} texte(s) ne sont pas encore comptés, "
                              "les pourcentages sont provisoires."),
    "translate.wait_update": N_("En attente de l'étape 3 (Mettre à jour) : {n} texte(s) ne sont pas encore "
                                "comptés, les pourcentages sont provisoires."),
    "update.blocked": N_("En attente de l'étape 2 (Trier) : {n} texte(s) restent à décider."),
    "advanced.title": N_("Outils avancés"),
    "tool.restore": N_("Restaurer"),
    "tool.revert": N_("Revenir à l'état d'origine"),
    "tool.clean": N_("Nettoyer"),
    "tool.compare_versions": N_("Comparer deux versions"),
    "tool.compare_langs": N_("Comparer deux langues"),
    "config.title": N_("Configuration"),
    "config.prefix": N_("Préfixe des clés"),
    "config.lang": N_("Langue source"),
    "config.temp_dir": N_("Dossier temporaire"),
    "config.auto_gitignore": N_("Ajouter automatiquement au .gitignore"),
    "config.save": N_("Enregistrer"),
    "config.saved": N_("Configuration enregistrée"),
    "plugin.change": N_("Changer de plugin"),
    "plugin.change.short": N_("Changer"),
    "plugin.invalid": N_("Ce dossier n'est pas un plugin Lightroom valide"),
    "explorer.title": N_("Choisir le dossier du plugin"),
    "explorer.path": N_("Chemin du dossier"),
    "explorer.browse": N_("Parcourir"),
    "explorer.roots": N_("Emplacements"),
    "explorer.up": N_("Dossier parent"),
    "explorer.choose": N_("Choisir ce dossier"),
    "explorer.cancel": N_("Annuler"),
    "explorer.plugin": N_("plugin"),
    "explorer.empty": N_("Aucun sous-dossier"),
    "soon": N_("Bientôt disponible"),
    "back": N_("Retour"),
    "error": N_("Erreur"),
    "error.network": N_("Impossible de joindre le serveur local"),
    "quit": N_("Quitter"),
    "quit.done": N_("Interface arrêtée : vous pouvez fermer cet onglet."),
    "language": N_("Langue"),
    "busy": N_("Une action est en cours : patientez avant d'en lancer une autre."),
    "close": N_("Fermer"),
    "cancel": N_("Annuler"),
    "copy": N_("Copier"),
    "copied": N_("Copié"),
    "dashboard.back": N_("‹ Tableau de bord"),
    "action.analyzing": N_("Analyse en cours…"),
    "action.backup": N_("Sauvegarde dans :"),
    "action.details": N_("Voir le détail"),
    "action.open_backup": N_("Ouvrir le dossier de sauvegarde"),
    "action.open_backup.later": N_("Le dossier de sauvegarde sera créé au moment d'appliquer."),
    "action.apply": N_("Appliquer"),
    "action.files": N_("Fichiers concernés"),
    "action.log": N_("Afficher le journal technique"),
    "action.done": N_("Terminé"),
    "action.starting": N_("Démarrage…"),
    "action.polling": N_("Connexion perdue, suivi par sondage…"),
    "tr.lost": N_("{n} modification(s) n'ont pas pu être réappliquées : la clé n'existe plus."),
    "action.failed": N_("Échec"),
    "step.running": N_("en cours"),
    "step.done": N_("terminé"),
    "step.failed": N_("échec"),
    "sum.added": N_("Ajoutées"),
    "sum.changed": N_("Modifiées"),
    "sum.errors": N_("Erreurs"),
    "sum.strings": N_("Textes extraits"),
    "sum.files": N_("Fichiers"),
    "sum.replacements": N_("Remplacements"),
    "sum.installed": N_("Installés"),
    "sum.restored": N_("Restaurés"),
    "sum.removed": N_("Retirés"),
    "sum.deleted": N_("Supprimé"),
    "sum.bytes": N_("Octets"),
    "sum.lang": N_("Langue"),
    "sum.file": N_("Fichier"),
    "result.todo": N_("À traduire en {lang}"),
    "result.translate_now": N_("Traduire {lang} maintenant"),
    "result.report": N_("Ouvrir le rapport"),
    "result.report_path": N_("Dossier du rapport"),
    "result.undo": N_("Annuler (restaurer)"),
    "form.continue": N_("Continuer"),
    "form.lang": N_("Code de la nouvelle langue (ex. de)"),
    "form.backup": N_("Sauvegarde à restaurer"),
    "form.langs": N_("Fichiers de langue à retirer"),
    "form.lang_unsigned": N_("{file} — ne porte pas la signature du kit"),
    "form.old": N_("Ancienne version (chemin du fichier)"),
    "form.new": N_("Nouvelle version (chemin du fichier)"),
    "form.lang1": N_("Première langue"),
    "form.lang2": N_("Seconde langue"),
    "restore.option": N_("{label} · {date} · {n} fichiers"),
    "restore.none": N_("Aucune sauvegarde disponible"),
    "tr.title": N_("Traduction : {lang}"),
    "tr.search": N_("Rechercher une clé ou un texte"),
    "tr.filter.todo": N_("À faire"),
    "tr.filter.review": N_("À relire"),
    "tr.filter.changed": N_("Modifiées"),
    "tr.filter.all": N_("Tout"),
    "tr.col.ref": N_("Référence"),
    "tr.col.value": N_("Traduction"),
    "tr.origin.unknown": N_("origine inconnue"),
    "tr.origin.more": N_("+{n}"),
    "tr.state.ok": N_("OK"),
    "tr.state.todo": N_("À faire"),
    "tr.state.changed": N_("Modifiée"),
    "tr.state.review": N_("À relire"),
    "tr.state.validated": N_("Validée"),
    "tr.state.error": N_("Erreur"),
    "tr.flag.refChanged": N_("Référence modifiée"),
    "tr.flag.refChanged.hint": N_("Le texte de référence a changé depuis la traduction : elle est à refaire."),
    "tr.progress": N_("{ok} / {total} traduites ({percent} %)"),
    "tr.progress.review": N_("{n} à relire"),
    "tr.progress.label": N_("Avancement"),
    "tr.save": N_("Enregistrer ({n} modifiées)"),
    "tr.save.force": N_("Enregistrer quand même"),
    "tr.stale": N_("Rien n'a été écrit : le fichier a été modifié ailleurs depuis l'ouverture de cette page. "
                   "Rechargez pour voir la version actuelle ; vos saisies seront conservées."),
    "tr.reload": N_("Recharger"),
    "tr.saved": N_("Enregistré · sauvegarde dans {dir}"),
    "tr.undo": N_("Annuler les modifications"),
    "tr.undone": N_("Modifications annulées"),
    "tr.errors": N_("Éléments à conserver manquants dans {n} lignes"),
    "tr.tokens": N_("Éléments à conserver"),
    "tr.missing": N_("manquant"),
    "tr.prev": N_("Précédente à traiter"),
    "tr.next": N_("Suivante à traiter"),
    "tr.validate": N_("Valider"),
    "tr.unvalidate": N_("Retirer la validation"),
    "tr.validate.refused": N_("Valeur vide ou non traduite : rien à valider."),
    "tr.bulk": N_("Valider les {n} lignes à relire affichées"),
    "tr.bulk.confirm": N_("{n} lignes vont être validées sans être relues une par une. Une ligne « à relire » "
                           "peut aussi être une ancienne traduction dont le texte anglais a changé. "
                           "Elles seront comptées traduites à l'enregistrement. Continuer ?"),
    "tr.close": N_("Fermer"),
    "tr.empty": N_("Aucune ligne"),
    "tr.open": N_("Modifier"),
    "tr.enter.hint": N_("Entrée valide la ligne et passe à la suivante à traiter ; Maj + Entrée ajoute un saut "
                        "de ligne ; Échap referme."),
    "tr.leave": N_("Des modifications ne sont pas enregistrées. Quitter quand même ?"),
    "tr.export": N_("Exporter pour une IA"),
    "tr.export.rows": N_("{n} lignes affichées seront exportées"),
    "tr.export.chunk": N_("Entrées par fichier (0 = tout)"),
    "tr.export.corpora": N_("Mon agent a accès à mes fichiers"),
    "tr.export.corpora_none": N_("Aucun corpus de référence trouvé sur ce poste"),
    "tr.export.degraded": N_("Aucune extraction exploitable : export sans rôle ni ligne de code"),
    "tr.export.done": N_("{n} fichier(s) écrits dans :"),
    "tr.export.send": N_("Écrire le fichier"),
    "tr.import": N_("Importer une traduction"),
    "tr.import.content": N_("Collez ici le fichier revenu de l'IA, ou un chemin de fichier par ligne"),
    "tr.import.send": N_("Appliquer"),
    "tr.import.done": N_("{applied} appliquées, {unchanged} inchangées, {empty} vides, {rejected} refusées"),
    "tr.import.open": N_("Ouvrir le dossier"),
    "src.line": N_("ligne {n}"),
    "src.count": N_("{i} / {n}"),
    "src.prev": N_("Emplacement précédent"),
    "src.next": N_("Emplacement suivant"),
    "src.close": N_("Fermer"),
    "src.moved": N_("Indiquée ligne {from} par l'extraction, trouvée ligne {to}."),
    "src.missing": N_("La clé n'apparaît plus dans ce fichier tel qu'il est aujourd'hui."),
    # Page « Trier » (#51), anciennement « À vérifier »
    "review.title": N_("Trier"),
    "review.desc": N_("La plupart des textes sont reconnus d'office et proposés à la traduction. Pour quelques-uns, "
                      "le code ne permet pas de savoir s'ils sont affichés à l'écran ou purement techniques : "
                      "c'est vous qui tranchez."),
    "review.intro": N_("« Traduire » : le texte entrera dans les fichiers de langue. « Non » : il restera tel quel dans le code. "
                       "Rien n'est remplacé avant l'étape suivante ; vos choix sont gardés dans .i18n_kit.json."),
    "review.open": N_("Trier ces textes"),
    "review.count": N_("{n} texte(s) à décider"),
    "review.none": N_("Aucun texte à trier."),
    "review.tile.done": N_("Tri terminé : aucun texte à décider."),
    "review.tile.waiting": N_("{n} texte(s) à traduire attendent « Mettre à jour » (étape 3)."),
    "review.tile.waiting_prepare": N_("{n} texte(s) à traduire attendent « Préparer » (étape 1)."),
    "review.open_file": N_("Ouvrir le fichier à cet endroit"),
    "review.src.missing": N_("Ce texte n'apparaît plus dans ce fichier tel qu'il est aujourd'hui."),
    "tr.waiting": N_("{n} texte(s) n'apparaissent pas encore ici : ils sont à trier ou attendent « Mettre à jour »."),
    "tr.waiting.go": N_("Voir l'étape Trier"),
    "tr.hint.review": N_("Ces traductions viennent d'un import : relisez-les. Pour en accepter une, cliquez-la "
                         "puis Entrée (ou « Valider ») ; pour les accepter toutes, « Valider les lignes à relire "
                         "affichées ». Terminez par « Enregistrer » : elles sont alors comptées comme traduites."),
    "tr.hint.todo": N_("Cliquez une traduction pour la saisir, puis Entrée pour la valider — même si le texte "
                       "reste identique à l'original (nom propre, sigle). Terminez par « Enregistrer »."),
    "tr.hint.save": N_("{n} ligne(s) validée(s) ou modifiée(s) : cliquez « Enregistrer » pour les écrire dans le "
                       "fichier de langue."),
    "review.no_match": N_("Aucun texte ne correspond au filtre."),
    "review.loading": N_("Analyse du code…"),
    "review.search": N_("Rechercher un texte, un fichier, une fonction"),
    "review.owner_fn": N_("{name} (arg. {arg})"),
    "review.translate": N_("Traduire"),
    "review.ignore": N_("Ne pas traduire"),
    "review.saved": N_("Décision enregistrée"),
    "review.banner.update": N_("{n} texte(s) à traduire attendent « Mettre à jour » pour entrer dans le plugin "
                               "et dans les fichiers de langue."),
    "review.banner.prepare": N_("{n} texte(s) à traduire attendent « Préparer » pour entrer dans le plugin "
                                "et dans les fichiers de langue."),
    "review.go.update": N_("Mettre à jour maintenant"),
    "review.go.prepare": N_("Préparer maintenant"),
    "review.decided.translate": N_("À traduire"),
    "review.decided.ignore": N_("À ne pas traduire"),
    "review.decided.functions": N_("Fonctions dont le texte est toujours traduit"),
    "review.decided.properties": N_("Propriétés dont le texte est toujours traduit"),
    "review.decided.none": N_("Aucune décision pour l'instant."),
    "review.undo": N_("Revenir sur ce choix"),
    "review.last.translate": N_("« {text} » : à traduire."),
    "review.last.ignore": N_("« {text} » : à ne pas traduire."),
    "review.last.always": N_("{name} : toujours traduit."),
    "review.last.never": N_("{name} : jamais traduit."),
    "review.fn.progress": N_("{n} à décider sur {total}"),
    "review.fn.always_n": N_("Toujours traduire ({n})"),
    "review.fn.never_n": N_("Ne jamais traduire ({n})"),
    "review.col.text": N_("Texte"),
    "review.col.where": N_("Endroit"),
    "review.col.decision": N_("Décision"),
    "review.col.fn": N_("Fonction"),
    "review.filter.file": N_("Fichier"),
    "review.filter.group": N_("Grouper par"),
    "review.opt.pending": N_("À décider"),
    "review.opt.all": N_("Toutes"),
    "review.opt.all_files": N_("Tous les fichiers"),
    "review.opt.all_fns": N_("Toutes les fonctions"),
    "review.opt.no_group": N_("Aucun"),
    "review.seg.no": N_("Non"),
    "review.code": N_("code"),
    "review.group.nofn": N_("Sans fonction (return, variables…)"),
    "review.last.reset": N_("« {text} » : à décider."),
    "review.cancel": N_("Annuler"),
    "review.sel.count": N_("{n} sélectionné(s) :"),
    "review.sel.reset": N_("Revenir à « à décider »"),
    "review.sel.clear": N_("Tout décocher"),
    "review.sel.all": N_("Cocher les lignes affichées"),
    "review.sel.row": N_("Cocher « {text} »"),
    "review.default.label": N_("Pour les {n} textes non tranchés affichés :"),
    "review.default.apply": N_("Appliquer"),
    "review.default.confirm": N_("Décider « {decision} » pour {n} texte(s) non tranché(s) affiché(s) ?"),
    "review.last.bulk_translate": N_("{n} texte(s) : à traduire."),
    "review.last.bulk_ignore": N_("{n} texte(s) : à ne pas traduire."),
    "review.last.bulk_reset": N_("{n} texte(s) : à décider."),
    "review.rules": N_("Règles ({n})"),
    "review.opt.auto": N_("Écartés d'office"),
    "review.auto.count": N_("{n} texte(s) écarté(s) d'office (techniques)."),
    "review.auto.show": N_("Voir"),
    "review.fn.shown": N_("affiché ({where})"),
    "review.fn.stored": N_("rangé dans un champ ({where}) : affichage non prouvé"),
    "review.fn.generic": N_("fonction de Lua : à décider texte par texte"),
    "review.reason.format": N_("format sans mot"),
    "review.reason.identifier": N_("identifiant technique"),
    "review.reason.path": N_("chemin ou adresse"),
    "review.reason.mime": N_("type de fichier"),
    "review.reason.command": N_("ligne de commande"),
    "review.reason.template": N_("gabarit"),
    "review.reason.sql": N_("ordre de tri SQL"),
    "review.reason.system": N_("argument d'une fonction système de Lua (os, io)"),
    "review.reason.log": N_("argument de {fn} : journal seulement ({where})"),
    "review.reason.compare": N_("argument de {fn} : comparaison seulement ({where})"),
    "review.reason.unused": N_("argument de {fn} : inutilisé ({where})"),
    "review.reason.search": N_("{fn} : texte recherché par le code ({where}), le traduire casserait la recherche"),
    "review.reason.var_log": N_("variable {fn} : journal seulement ({where})"),
    "review.reason.var_compare": N_("{fn} : comparé mot pour mot par le code ({where})"),
    "review.keys.button": N_("Raccourcis clavier (?)"),
    "review.keys.move": N_("ligne précédente / suivante"),
    "review.keys.translate": N_("traduire, puis ligne suivante"),
    "review.keys.ignore": N_("ne pas traduire, puis ligne suivante"),
    "review.keys.reset_key": N_("Suppr ou 0"),
    "review.keys.reset": N_("remettre à décider"),
    "review.keys.space": N_("Espace"),
    "review.keys.toggle": N_("cocher / décocher la ligne"),
    "review.keys.enter": N_("Entrée"),
    "review.keys.expand": N_("déplier / replier les endroits et le code"),
    "review.keys.search": N_("aller à la recherche"),
    "review.keys.help": N_("afficher / masquer cette aide"),
    "review.places_more": N_("+{n} autre(s) endroit(s)"),
    "review.show_places": N_("Voir les endroits et le code"),
    "review.decided.ignored_functions": N_("Fonctions dont le texte n'est jamais traduit"),
}


def ui_strings() -> Dict[str, str]:
    """Retourne les chaînes de la page dans la langue courante."""
    return {key: _(text) for key, text in UI_STRINGS.items()}


Response = Tuple[int, Dict[str, Any]]


def _error(status: int, message: str) -> Response:
    return status, {"error": message}


def open_in_file_manager(path: str) -> None:
    """Ouvre `path` dans l'explorateur de fichiers du système (appel non bloquant)."""
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]  # appel API, pas de shell
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class Api:
    """Routeur des requêtes `/api/*` (indépendant de la couche HTTP)."""

    def __init__(self, config, jobs: JobManager) -> None:
        self.config = config
        self.jobs = jobs
        # Rappel d'arrêt, posé par le serveur
        self.on_quit: Optional[Callable[[], None]] = None
        self._routes: Dict[Tuple[str, str], Callable[[Dict, Optional[Dict]], Response]] = {
            ("GET", "/api/state"): self._state,
            ("GET", "/api/i18n"): self._i18n,
            ("POST", "/api/lang"): self._lang,
            ("GET", "/api/fs/roots"): self._fs_roots,
            ("GET", "/api/fs/list"): self._fs_list,
            ("POST", "/api/plugin"): self._set_plugin,
            ("GET", "/api/config"): self._get_config,
            ("POST", "/api/config"): self._set_config,
            ("POST", "/api/quit"): self._quit,
            ("POST", "/api/open"): self._open,
            ("GET", "/api/backups"): self._backups,
            ("GET", "/api/revert"): self._revert_info,
            ("GET", "/api/source"): self._source,
            ("GET", "/api/review"): self._review_get,
            ("POST", "/api/review/decide"): self._review_decide,
            ("POST", "/api/review/rule"): self._review_rule,
            ("POST", "/api/review/export"): self._review_export,
            ("POST", "/api/review/import"): self._review_import,
        }
        # Routes paramétrées, essayées dans l'ordre après la table exacte
        self._patterns: List[Tuple[str, "re.Pattern[str]", Callable[..., Response]]] = [
            ("POST", re.compile(r"^/api/actions/([a-z_]+)/analyze$"), self._action_analyze),
            ("POST", re.compile(r"^/api/actions/([a-z_]+)/run$"), self._action_run),
            ("GET", re.compile(r"^/api/jobs/([0-9a-f]+)$"), self._job_get),
            ("GET", re.compile(r"^/api/translations/([^/]+)$"), self._translation_get),
            ("POST", re.compile(r"^/api/translations/([^/]+)$"), self._translation_save),
            ("POST", re.compile(r"^/api/translations/([^/]+)/restore$"), self._translation_restore),
            ("POST", re.compile(r"^/api/translations/([^/]+)/export$"), self._translation_export),
            ("POST", re.compile(r"^/api/translations/([^/]+)/import$"), self._translation_import),
        ]

    def dispatch(self, method: str, path: str, query: Dict[str, List[str]],
                 body: Optional[Dict]) -> Tuple[int, Dict]:
        """Exécute la route (méthode, chemin) et retourne (statut HTTP, corps JSON)."""
        method = method.upper()
        handler = self._routes.get((method, path))
        if handler is not None:
            return handler(query, body)
        for verb, pattern, param_handler in self._patterns:
            match = pattern.match(path) if verb == method else None
            if match:
                return param_handler(match.group(1), query, body)
        return _error(404, _("Route inconnue"))

    # -- état -----------------------------------------------------------

    def plugin_object(self, path: str) -> Dict[str, Any]:
        """Décrit le plugin donné (validité, préparation, langues installées)."""
        valid, normalized, warning = validate_plugin_path(path)
        prepared = lost = False
        languages: List[Dict[str, Any]] = []
        if valid:
            prepared = is_prepared(normalized)
            lost = lost_preparation(normalized)
            progress = language_progress(normalized)
            languages = [{"code": code, "ok": ok, "total": total}
                         for code, (ok, total) in sorted(progress.items())]
        return {
            "path": normalized,
            "name": normalized.replace("\\", "/").rstrip("/").split("/")[-1],
            "valid": bool(valid),
            "warning": warning,
            "prepared": prepared,
            # Déjà préparé, mais fichiers de langue absents : la page demande si la branche est la bonne
            "lost_preparation": lost,
            "branch": current_branch(normalized) if lost else None,
            "languages": languages,
        }

    def _state(self, query, body) -> Response:
        path = self.config.get("plugin_path", "") or ""
        current = self.jobs.current()
        return 200, {
            "version": core.__version__,
            "ui_lang": get_current_language(),
            "languages_available": get_supported_languages(),
            "plugin": self.plugin_object(path) if path else None,
            "busy": current is not None,
            "job_id": current.id if current is not None else None,
        }

    def _i18n(self, query, body) -> Response:
        return 200, ui_strings()

    def _lang(self, query, body) -> Response:
        lang = (body or {}).get("lang")
        if not isinstance(lang, str) or not set_language(lang):
            return _error(400, _("Langue non prise en charge"))
        return 200, {"ui_lang": get_current_language()}

    # -- explorateur ----------------------------------------------------

    def _fs_roots(self, query, body) -> Response:
        return 200, {"roots": explorer.list_roots()}

    def _fs_list(self, query, body) -> Response:
        path = (query.get("path") or [""])[0]
        try:
            return 200, explorer.list_dir(path)
        except explorer.NotADirectory as e:
            return _error(400, str(e))

    # -- plugin et configuration ---------------------------------------

    def _set_plugin(self, query, body) -> Response:
        raw = (body or {}).get("path")
        if not isinstance(raw, str):
            return _error(400, _("Chemin de plugin manquant"))
        cleaned = raw.strip().strip("\"'").strip()
        valid, normalized, warning = validate_plugin_path(cleaned)
        if not valid:
            return _error(400, warning or _("Chemin de plugin invalide"))
        self.config.set("plugin_path", normalized)
        return 200, self.plugin_object(normalized)

    def _get_config(self, query, body) -> Response:
        return 200, {key: self.config.get(key, default) for key, default in CONFIG_DEFAULTS.items()}

    def _set_config(self, query, body) -> Response:
        data = body or {}
        unknown = [key for key in data if key not in CONFIG_KEYS]
        if unknown:
            return _error(400, _("Clé de configuration non autorisée : {key}").format(key=unknown[0]))
        try:
            clean = {key: _clean_config_value(key, value) for key, value in data.items()}
        except ValueError as e:
            return _error(400, str(e))
        try:
            # Une action en cours lit la configuration : pas d'écriture pendant ce temps
            with self.jobs.exclusive():
                saved = True
                for key, value in clean.items():
                    saved = bool(self.config.set(key, value)) and saved
                if "temp_dir" in clean:
                    set_i18n_dir(clean["temp_dir"])
        except Busy as e:
            return _error(409, str(e))
        return 200, {"saved": saved}

    def _quit(self, query, body) -> Response:
        try:
            with self.jobs.exclusive():
                if self.on_quit is not None:
                    # Laisse la réponse partir avant l'arrêt du serveur
                    timer = threading.Timer(0.2, self.on_quit)
                    timer.daemon = True
                    timer.start()
        except Busy:
            return _error(409, _("Une action est en cours, attendez la fin"))
        return 200, {"ok": True}

    def _open(self, query, body) -> Response:
        """Ouvre un dossier de sortie du plugin dans l'explorateur de fichiers du système."""
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        raw = (body or {}).get("path")
        if not isinstance(raw, str) or not raw:
            return _error(400, _("Requête invalide"))
        # Confinement : seul le dossier temporaire du plugin est ouvrable
        root = os.path.realpath(get_i18n_kit_path(plugin))
        real = os.path.realpath(raw)
        try:
            inside = os.path.commonpath([root, real]) == root
        except ValueError:  # lecteurs différents (Windows)
            inside = False
        if not inside or not os.path.isdir(real):
            return _error(400, _("Dossier introuvable"))
        try:
            open_in_file_manager(real)
        except OSError as exc:
            return _error(500, _("Ouverture impossible : {error}").format(error=exc))
        return 200, {"ok": True}

    def _source(self, query, body) -> Response:
        """Texte d'un fichier Lua du plugin ouvert, chemin relatif confiné au plugin."""
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        rel = (query.get("path") or [""])[0]
        if not rel:
            return _error(400, _("Requête invalide"))
        try:
            text = sources.read_plugin_source(plugin, rel)
        except sources.SourceRefused as e:
            return _error(e.status, e.message)
        return 200, {"path": rel.replace("\\", "/"), "text": text}

    # -- textes à vérifier (#51) -----------------------------------------

    def _review_call(self, operation: Callable[[str], Dict]) -> Response:
        """Exécute une opération de revue sur le plugin configuré, sans action en cours."""
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        try:
            with self.jobs.exclusive():
                return 200, operation(plugin)
        except Busy as e:
            return _error(409, str(e))
        except review.RulesFileError as e:
            return _error(422, str(e))

    def _review_get(self, query, body) -> Response:
        # Lecture seule, sans le verrou : une extraction complète prend quelques secondes et
        # bloquerait sinon analyses, enregistrements et lancements. Seule une action en cours
        # (qui peut réécrire les fichiers Lua) la refuse.
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if self.jobs.current() is not None:
            return _error(409, str(Busy()))
        return 200, review.compute_review(plugin, self.config)

    def _review_decide(self, query, body) -> Response:
        data = body or {}
        decision = data.get("decision")
        if "items" in data:
            raw = data.get("items")
            if not isinstance(raw, list) or not all(isinstance(i, dict) for i in raw):
                return _error(400, _("Requête invalide"))
            items = [(i.get("text"), i.get("file")) for i in raw]
        else:
            items = [(data.get("text"), data.get("file"))]
        if (decision not in review.DECISIONS or not items
                or not all(isinstance(t, str) and t and (f is None or isinstance(f, str)) for t, f in items)):
            return _error(400, _("Requête invalide"))

        def run(plugin: str) -> Dict:
            review.set_decisions(plugin, items, decision)
            return {"ok": True}
        return self._review_call(run)

    def _review_rule(self, query, body) -> Response:
        data = body or {}
        kind, name, arg, remove = data.get("kind"), data.get("name"), data.get("arg"), data.get("remove", False)
        mode = data.get("mode", "display")
        if (kind not in review.RULE_KINDS or not isinstance(name, str) or not name.strip()
                or mode not in review.RULE_MODES
                or not isinstance(remove, bool)
                or (kind == "function" and (not isinstance(arg, int) or isinstance(arg, bool) or arg < 0))):
            return _error(400, _("Requête invalide"))

        def run(plugin: str) -> Dict:
            review.set_rule(plugin, kind, name.strip(), arg if kind == "function" else None, remove, mode)
            return {"ok": True}
        return self._review_call(run)

    def _review_export(self, query, body) -> Response:
        """Écrit les fichiers de tri à donner à un agent IA."""
        chunk = (body or {}).get("chunk", 150)
        # Textes affichés dans la page (filtres, recherche) ; absent : tous les textes à décider
        texts = (body or {}).get("texts")
        if (isinstance(chunk, bool) or not isinstance(chunk, int) or chunk < 0
                or (texts is not None and (not isinstance(texts, list)
                                           or not all(isinstance(t, str) for t in texts)))):
            return _error(400, _("Requête invalide"))
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if self.jobs.current() is not None:
            return _error(409, str(Busy()))
        # Calcul sans le verrou (lecture seule, quelques secondes), écriture sous le verrou
        data = review.compute_review(plugin, self.config)
        try:
            with self.jobs.exclusive():
                return 200, review_export.write_review_export(plugin, data, chunk, texts)
        except Busy as e:
            return _error(409, str(e))
        except OSError as e:
            return _error(500, str(e))

    def _review_import(self, query, body) -> Response:
        """Applique la réponse d'un agent IA : texte collé ou chemins de fichiers."""
        data = body or {}
        content, paths = data.get("content"), data.get("paths", [])
        if (not isinstance(paths, list) or not all(isinstance(p, str) for p in paths)
                or (content is not None and not isinstance(content, str))
                or (not content and not paths)):
            return _error(400, _("Requête invalide"))
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        try:
            with self.jobs.exclusive():
                texts = []
                if content:
                    # Le collage est tracé à côté des exports
                    review_export.store_pasted(plugin, content)
                    texts.append(content)
                for path in paths:
                    if not os.path.isfile(path):
                        return _error(400, _("Fichier introuvable : {path}").format(path=path))
                    with open(path, "r", encoding="utf-8", errors="replace") as f:
                        texts.append(f.read())
                parsed = review_export.read_review_import(plugin, texts)
                return 200, review_export.apply_review_import(plugin, parsed)
        except Busy as e:
            return _error(409, str(e))
        except review_export.ReviewImportError as e:
            return _error(400, str(e))
        except review.RulesFileError as e:
            return _error(422, str(e))
        except OSError as e:
            return _error(400, str(e))

    # -- actions et jobs ------------------------------------------------

    def _valid_plugin(self) -> Optional[str]:
        """Chemin du plugin configuré s'il est valide, sinon None."""
        path = self.config.get("plugin_path", "") or ""
        if not path:
            return None
        valid, normalized, _warning = validate_plugin_path(path)
        return normalized if valid else None

    @staticmethod
    def _params(body: Optional[Dict]) -> Optional[Dict]:
        params = (body or {}).get("params")
        return params if isinstance(params, dict) else None

    def _action_analyze(self, name: str, query, body) -> Response:
        if name not in actions.ACTIONS:
            return _error(404, _("Action inconnue"))
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        try:
            # L'analyse à blanc crée puis retire des sessions : aucune action ne doit tourner en même temps
            with self.jobs.exclusive():
                analysis = actions.analyze(name, plugin, self._params(body))
                # Le dossier de sauvegarde n'existe qu'après une première action : la page
                # n'offre de l'ouvrir que s'il est là
                analysis["backup_exists"] = bool(analysis.get("backup_dir")) and os.path.isdir(
                    analysis["backup_dir"])
                return 200, analysis
        except Busy as e:
            return _error(409, str(e))

    def _action_run(self, name: str, query, body) -> Response:
        if name not in actions.ACTIONS:
            return _error(404, _("Action inconnue"))
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        # Pas de nouvelle analyse complète : chaque runner fait ses propres contrôles (NotAllowed)
        try:
            job = self.jobs.start(name, actions.runner(name, plugin, self._params(body)))
        except (Busy, NotAllowed) as e:
            return _error(409, str(e) or _("Action non autorisée"))
        return 202, {"job_id": job.id}

    def _job_get(self, job_id: str, query, body) -> Response:
        job = self.jobs.get(job_id)
        if job is None:
            return _error(404, _("Job inconnu"))
        return 200, job.snapshot()

    def _backups(self, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        return 200, {"sources": list_backup_sources(plugin)}

    def _revert_info(self, query, body) -> Response:
        """Ce qu'un retour à l'état d'origine toucherait : fichiers Lua et fichiers de langue."""
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        return 200, {"files": len(actions.original_pairs(plugin)),
                     "langs": actions.language_files(plugin)}

    # -- traductions ----------------------------------------------------

    @staticmethod
    def _installed_lang(plugin: str, lang: str) -> bool:
        return bool(LANG_RE.match(lang)) and lang in installed_languages(plugin)

    def _translation_get(self, lang: str, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        table = load_language(plugin, lang)
        # Où chaque clé est employée dans le code ; liste vide si aucune session ne la cite
        origins = translate_export.load_origins(plugin)
        return 200, {
            "lang": table.lang,
            "version": table.version,
            "ok": table.ok,
            "total": table.total,
            "rows": [{"key": r.key, "reference": r.reference, "value": r.value,
                      "state": r.state, "tokens": r.tokens, "ref_changed": r.ref_changed,
                      "origins": translate_export.origins_payload(origins.get(r.key, []))}
                     for r in table.rows],
            # Références terminologiques proposables à une IA : elles dépendent de la langue
            # cible, /api/state ne peut donc pas les annoncer
            "corpora": translate_export.corpora_paths(lang, self.config.get("corpora_dirs", [])),
        }

    def _translation_save(self, lang: str, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        data = body or {}
        version, changes, force = data.get("version"), data.get("changes"), data.get("force", [])
        if (not isinstance(version, str) or not isinstance(changes, dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in changes.items())
                or not isinstance(force, list) or not all(isinstance(k, str) for k in force)):
            return _error(400, _("Requête invalide"))
        try:
            with self.jobs.exclusive():
                result = save_language(plugin, lang, changes, version, force)
        except (Busy, StaleVersion) as e:
            return _error(409, str(e))
        except (UnknownKey, InvalidValue) as e:
            return _error(400, str(e))
        return 200, {"saved": result.saved, "backup_dir": result.backup_dir,
                     "version": result.version, "errors": result.errors}

    def _translation_restore(self, lang: str, query, body) -> Response:
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        backup_dir = (body or {}).get("backup_dir")
        if not isinstance(backup_dir, str) or not backup_dir:
            return _error(400, _("Requête invalide"))
        try:
            with self.jobs.exclusive():
                return self._restore_language(plugin, lang, backup_dir)
        except Busy as e:
            return _error(409, str(e))

    @staticmethod
    def _restore_language(plugin: str, lang: str, backup_dir: str) -> Response:
        """Remet la langue dans l'état de `backup_dir` (dossier du dossier temporaire du plugin)."""
        root = os.path.realpath(get_i18n_kit_path(plugin))
        real = os.path.realpath(backup_dir)
        try:
            inside = os.path.commonpath([root, real]) == root
        except ValueError:  # lecteurs différents (Windows)
            inside = False
        source = os.path.join(real, f"TranslatedStrings_{lang}.txt.bak")
        if not inside or not os.path.isdir(real) or not os.path.isfile(source):
            return _error(400, _("Sauvegarde introuvable"))
        try:
            valid_bak = bool(parse_translation_file(source))
        except (OSError, UnicodeDecodeError):
            valid_bak = False
        if not valid_bak:
            return _error(400, _("Sauvegarde introuvable"))
        target = os.path.join(plugin, f"TranslatedStrings_{lang}.txt")
        # Copie de sûreté de l'état courant, dans un dossier neuf, avant d'écraser
        safety_dir = fresh_backup_dir(plugin)
        backup_once(target, plugin, safety_dir)
        shutil.copy2(source, target)
        return 200, {"version": load_language(plugin, lang).version, "backup_dir": safety_dir}

    def _translation_export(self, lang: str, query, body) -> Response:
        """Écrit le ou les fichiers TRANSLATE enrichis à donner à une IA."""
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        data = body or {}
        keys, chunk = data.get("keys"), data.get("chunk", 150)
        if (not isinstance(keys, list) or not keys
                or not all(isinstance(k, str) for k in keys)
                or isinstance(chunk, bool) or not isinstance(chunk, int) or chunk < 0):
            return _error(400, _("Requête invalide"))
        known = {row.key for row in load_language(plugin, lang).rows}
        unknown = [key for key in keys if key not in known]
        if unknown:
            return _error(400, _("Clé inconnue : {key}").format(key=unknown[0]))
        corpora = []
        if data.get("with_corpora"):
            corpora = translate_export.corpora_paths(lang, self.config.get("corpora_dirs", []))
        try:
            with self.jobs.exclusive():
                return 200, translate_export.write_export(plugin, lang, keys, chunk, corpora)
        except Busy as e:
            return _error(409, str(e))
        except OSError as e:
            return _error(500, str(e))

    def _translation_import(self, lang: str, query, body) -> Response:
        """Applique un ou plusieurs fichiers TRANSLATE revenus d'une IA."""
        plugin = self._valid_plugin()
        if plugin is None:
            return _error(400, _("Aucun plugin valide sélectionné"))
        if not self._installed_lang(plugin, lang):
            return _error(404, _("Langue introuvable"))
        data = body or {}
        content, paths, version = data.get("content"), data.get("paths", []), data.get("version")
        if (not isinstance(version, str) or not isinstance(paths, list)
                or not all(isinstance(p, str) for p in paths)
                or (content is not None and not isinstance(content, str))
                or (not content and not paths)):
            return _error(400, _("Requête invalide"))
        try:
            with self.jobs.exclusive():
                return self._apply_translate_files(plugin, lang, content, paths, version)
        except Busy as e:
            return _error(409, str(e))
        except StaleVersion as e:
            return _error(409, str(e))
        except InvalidValue as e:
            return _error(400, str(e))
        except OSError as e:
            return _error(400, str(e))

    @staticmethod
    def _apply_translate_files(plugin: str, lang: str, content: Optional[str],
                               paths: List[str], version: str) -> Response:
        """Lit les sources, classe chaque clé, puis écrit en marquant les valeurs à relire."""
        from tools.translator.common import MARKER_NEEDS_REVIEW

        texts = []
        if content:
            # Le collage est tracé sur le disque, au même endroit que les exports
            kept = translate_export.store_pasted(plugin, lang, content)
            texts.append((kept, content))
        for path in paths:
            if not os.path.isfile(path):
                return _error(400, _("Fichier introuvable : {path}").format(path=path))
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                texts.append((path, f.read()))

        rows = {row.key: row for row in load_language(plugin, lang).rows}
        proposed, blocks = {}, 0
        for _source, text in texts:
            blocks += translate_export.count_entries(text)
            proposed.update(translate_export.read_export(text, lang))

        def canonical(value: str) -> str:
            """Forme comparable : l'en-tête demande à l'IA d'écrire `\\"`, l'éditeur affiche `"`."""
            return escape_translation_value(escape_newlines(value))

        rejected, changes, unchanged = [], {}, 0
        for key, value in proposed.items():
            row = rows.get(key)
            if row is None:
                rejected.append({"key": key, "reason": _("Clé inconnue")})
            elif _CONTROL_RE.search(escape_newlines(value)):
                # Refusée seule : un seul caractère de contrôle ne doit pas faire échouer
                # l'import entier, qui perdrait toutes les autres traductions
                rejected.append({"key": key, "reason": _("Caractère de contrôle interdit")})
            elif canonical(value) == canonical(row.value):
                unchanged += 1
            else:
                changes[key] = value

        empty = max(blocks - len(proposed), 0)
        if not changes:
            return 200, {"applied": 0, "empty": empty, "unchanged": unchanged,
                         "rejected": rejected, "backup_dir": None, "version": version}

        result = save_language(plugin, lang, changes, version, mark=MARKER_NEEDS_REVIEW)
        for key, missing in result.errors.items():
            rejected.append({"key": key, "reason": _("Éléments à conserver manquants : {tokens}").format(
                tokens=", ".join(missing))})
        return 200, {"applied": result.saved, "empty": empty, "unchanged": unchanged,
                     "rejected": rejected, "backup_dir": result.backup_dir,
                     "version": result.version}
