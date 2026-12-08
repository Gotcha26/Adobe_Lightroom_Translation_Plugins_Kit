# Applicator - Documentation technique

Ce document décrit en détail le fonctionnement de l'outil ***Applicator***, deuxième maillon de la chaîne de localisation du toolkit. Il applique automatiquement les remplacements dans le code Lua en transformant les chaînes en dur en appels à la fonction `LOC` du SDK Lightroom.

**Public visé** : Développeurs de plugins Lightroom, contributeurs avancés souhaitant comprendre le processus d'application.

---

## 📑 Plan du document

1. [Vue d'ensemble](#-vue-densemble) — Rôle et positionnement dans le workflow
2. [Installation et prérequis](#-installation-et-prérequis) — Ce qu'il faut pour démarrer
3. [Utilisation](#-utilisation) — Modes interactif et CLI
4. [Structure des sorties](#-structure-des-sorties) — Backups et rapports
5. [Format SDK Lightroom](#-format-sdk-lightroom) — Syntaxe LOC et transformations
6. [Fonctionnement détaillé](#-fonctionnement-détaillé) — Les 3 phases d'application
7. [Gestion des cas complexes](#-gestion-des-cas-complexes) — Lignes mixtes, guillemets, etc.
8. [Gestion des traductions](#-gestion-des-traductions) — Fichiers TranslatedStrings
9. [Dépannage](#-dépannage) — Résolution des problèmes courants
10. [FAQ technique](#-faq-technique) — Questions fréquentes
11. [Changelog](#-changelog---suivi-des-modifications) — Historique des évolutions

---

## 🔭 Vue d'ensemble

***Applicator*** est le **deuxième outil** de la chaîne de localisation. Son rôle est d'appliquer automatiquement les remplacements identifiés par ***Extractor*** dans le code Lua du plugin.

### Positionnement dans le workflow

```mermaid
flowchart LR
    subgraph Toolkit["🧰 Toolkit i18n"]
        direction LR
        A["1️⃣ Extractor<br/><i>Analyse & extraction</i>"]
        B["2️⃣ <b>Applicator</b><br/><i>Application des LOC</i>"]
        C["3️⃣ Translator<br/><i>Traduction</i>"]
    end

    P["📦 Plugin<br/>Lightroom"] --> A
    A --> |"replacements.json<br/>+ métadonnées"| B
    B --> |"Plugin modifié<br/>+ backups"| C
    C --> |"Fichiers traduits"| D["🌍 Plugin<br/>multilingue"]

    style B fill:#2196F3,color:#fff
```

> ***Applicator*** **modifie les fichiers sources** du plugin. Il crée automatiquement des sauvegardes `.bak` avant chaque modification (sauf si désactivé).

---

## 🛠 Installation et prérequis

### Prérequis

- **Python 3.10+** installé sur votre système
- ***Extractor*** doit avoir été exécuté au préalable (génère `replacements.json`)
- Aucune dépendance externe requise (bibliothèque standard uniquement)

### Structure des fichiers

```
tools/applicator/
├── main.py  ← Point d'entrée, logique principale
├── menu.py  ← Interface interactive
└── __doc__/
    └── fr/
        └── Lisez-moi.md   ← Ce fichier
```

L'architecture est volontairement simple : un seul fichier principal contient toute la logique métier. Cela facilite la compréhension et les modifications.

| Module | Responsabilité |
|--------|----------------|
| `main.py` | Chargement JSON, application des remplacements, génération rapport |
| `menu.py` | Interface menu interactif "Ready to go" |

### Utilisation standalone vs lanceur du toolkit

***Applicator*** est conçu pour être **indépendant** et facilement déployable en ligne de commande (CLI).

Cependant, l'utilisation via le lanceur central ***LocalizationToolKit.py*** est généralement préférée car il :
- Centralise tous les outils du toolkit
- Conserve en mémoire le contexte du plugin en cours de traitement
- Transmet automatiquement les variables globales aux outils (chemin du plugin, etc.)
- Offre une navigation fluide entre les différentes étapes

```mermaid
flowchart TB
    subgraph Standalone["🔧 Mode standalone"]
        S["python -m tools.applicator.main<br/>--plugin-path ..."]
    end

    subgraph Lanceur["🚀 Mode lanceur (recommandé)"]
        L["python LocalizationToolKit.py"] --> E["Extractor"]
        L --> A["Applicator"]
        L --> T["Translator"]
        L --> O["Autres outils..."]
    end

    style Lanceur fill:#E3F2FD
```

---

## 🚀 Utilisation

### Mode interactif (recommandé)

Lancez simplement le script sans argument :

```bash
python -m tools.applicator.main
```

Un menu "Ready to go" s'affiche avec la configuration actuelle :

```
══════════════════════════════════════════════════════════════
        APPLICATOR - Application des localisations
══════════════════════════════════════════════════════════════

Configuration:

  1. Plugin                : .../monPlugin.lrplugin [OK]
  2. Extraction            : <plugin>/__i18n_tmp__/1_Extractor/20260130_150000 [OK]
  3. Mode simulation       : Non (modifications réelles)
  4. Sauvegardes .bak      : Oui (recommandé)
     Sortie                : <plugin>/__i18n_tmp__/2_Applicator/<timestamp>/

────────────────────────────────────────────────────────────
  ENTRÉE. Lancer l'application
  1-4. Modifier une option
  0. Quitter
```

### Mode CLI

Pour une utilisation scriptée ou automatisée :

```bash
python -m tools.applicator.main --plugin-path /chemin/vers/plugin.lrplugin [OPTIONS]
```

#### Options disponibles

| Option | Description | Défaut | Exemple |
|--------|-------------|--------|---------|
| `--plugin-path` | Chemin du plugin **(obligatoire)** | — | `./monPlugin.lrplugin` |
| `--extraction-dir` | Dossier Extractor spécifique | Auto-détection | `./plugin/__i18n_tmp__/1_Extractor/20260130_150000/` |
| `--dry-run` | Mode simulation (pas de modification) | `false` | `--dry-run` |
| `--no-backup` | Ne pas créer de backups `.bak` | `false` | `--no-backup` |
| `--yes` | Aucune question : ne pas proposer la gestion des fichiers de traduction ensuite | `false` | `--yes` |

#### Exemples

```bash
# Application standard avec auto-détection
python -m tools.applicator.main --plugin-path ./piwigoPublish.lrplugin

# Mode dry-run (simulation)
python -m tools.applicator.main --plugin-path ./plugin.lrplugin --dry-run

# Application avec extraction spécifique
python -m tools.applicator.main \
  --plugin-path ./plugin.lrplugin \
  --extraction-dir ./plugin/__i18n_tmp__/1_Extractor/20260128_120000/

# Sans backup (déconseillé)
python -m tools.applicator.main --plugin-path ./plugin.lrplugin --no-backup
```

---

## 📂 Structure des sorties

### Organisation des fichiers

```
monPlugin.lrplugin/
├── MyDialog.lua  ← Fichier modifié
├── Settings.lua  ← Fichier modifié
└── __i18n_tmp__/
    ├── 1_Extractor/
    │   └── 20260130_143022/         ← Source des remplacements
    │       ├── replacements.json
    │       └── TranslatedStrings_en.txt
    │
    └── 2_Applicator/
        └── 20260130_150000/         ← Sortie de cette exécution
            ├── application_report.txt
            └── backups/
                ├── MyDialog.lua.bak
                └── Settings.lua.bak
```

### Rapport d'application

Chaque exécution écrit son rapport dans son propre dossier de session : `application_report.txt` pour une exécution réelle, `application_report_dry_run.txt` pour une simulation (`--dry-run`). Les deux fichiers coexistent et ne s'écrasent jamais.

Les sauvegardes sont rangées dans le dossier `backups/` de la session. Sans dossier de session, les `.bak` de repli vont dans `<plugin>/__i18n_tmp__/backups/` (le nom du dossier temporaire vient de la configuration), jamais à côté du fichier modifié ni à la racine du plugin. Dans la session, un `.bak` déjà présent n'est jamais écrasé (il garde l'état d'origine) ; le dossier de repli, lui, persiste d'une exécution à l'autre et son `.bak` est écrasé à chaque passe : il contient l'état du fichier juste avant la dernière opération.

Le rapport documente toutes les modifications :

```
================================================================================
RAPPORT DE LOCALISATION - PiwigoPublish Plugin
================================================================================

STATISTIQUES GLOBALES
--------------------------------------------------------------------------------
Fichiers traites        : 12
Fichiers modifies       : 8
Lignes modifiees        : 156
Chaines remplacees      : 142
Chaines ignorees        : 14
Erreurs                 : 0

================================================================================
MODIFICATIONS EFFECTUEES
================================================================================

--------------------------------------------------------------------------------
Fichier: MyDialog.lua
--------------------------------------------------------------------------------

  Ligne 42:
  AVANT : title = "Submit",
  APRES : title = LOC "$$$/Piwigo/Dialog/Submit=Submit",
    - "Submit" -> $$$/Piwigo/Dialog/Submit

...

================================================================================
RECOMMANDATIONS POST-TRAITEMENT
================================================================================

1. Verifier les modifications avec Git diff
2. REDEMARRER Lightroom Classic (reload ne suffit pas)
3. Verifier que TranslatedStrings_fr.txt existe a la racine
4. Tester les textes dans l'interface
```

### Restauration des backups

Si nécessaire, utilisez l'outil ***Restore_backup*** ou restaurez manuellement :

```bash
# Restaurer un fichier manuellement
cp monPlugin.lrplugin/__i18n_tmp__/2_Applicator/20260130_150000/backups/MyDialog.lua.bak \
   monPlugin.lrplugin/MyDialog.lua

# Ou via Git si versionné
git checkout HEAD -- monPlugin.lrplugin/MyDialog.lua
```

> Voir aussi : [Restore_backup](../../../toolbox/__doc__/fr/outils/RESTORE_BACKUP.md)

---

## 📝 Format SDK Lightroom

Le SDK Lightroom impose un format strict pour la localisation :

```lua
LOC "$$$/Key=Default Value"
```

### Pourquoi la valeur par défaut est obligatoire ?

Sans valeur par défaut, Lightroom affiche la clé brute (`$$$/App/Submit`) au lieu du texte. C'est inesthétique et déroutant pour l'utilisateur.

### Exemples de transformations

#### Transformation simple

```lua
-- AVANT
title = "Submit"

-- APRÈS
title = LOC "$$$/Piwigo/Dialog/Submit=Submit"
```

#### Avec espaces de formatage

```lua
-- AVANT
label = "  Username  "

-- APRÈS
label = "  " .. LOC "$$$/Piwigo/Settings/Username=Username" .. "  "
```

#### Avec suffixe

```lua
-- AVANT
label = "Loading..."

-- APRÈS
label = LOC "$$$/Piwigo/Upload/Loading=Loading" .. "..."
```

#### Concaténation complexe

```lua
-- AVANT
message = "Uploading " .. count .. " photos"

-- APRÈS
message = LOC "$$$/Piwigo/Upload/Uploading=Uploading " .. count .. LOC "$$$/Piwigo/Upload/Photos= photos"
```

---

## ⚙ Fonctionnement détaillé

L'application se déroule en **3 phases** successives :

### Phase 1 : Chargement des données d'extraction

```mermaid
flowchart TD
    subgraph Detection["1️⃣ Auto-détection"]
        A["Plugin .lrplugin"] --> B{"__i18n_tmp__/1_Extractor/<br/>existe ?"}
        B -->|Oui| C["Lister les dossiers<br/>horodatés"]
        B -->|Non| D["❌ Erreur:<br/>Lancer Extractor d'abord"]
        C --> E["Trier par timestamp<br/>décroissant"]
        E --> F["Sélectionner le<br/>plus récent"]
    end

    subgraph Chargement["2️⃣ Chargement"]
        F --> G["Lire replacements.json"]
        G --> H{"Fichier valide ?"}
        H -->|Oui| I["✓ Données chargées"]
        H -->|Non| J["❌ Erreur:<br/>JSON invalide"]
    end

    style I fill:#4CAF50,color:#fff
```

Le fichier `replacements.json` contient toutes les instructions précises :

```json
{
  "files": {
    "MyDialog.lua": {
      "replacements": [
        {
          "line_num": 42,
          "original_line": "title = \"Submit\",",
          "members": [
            {
              "original_text": "Submit",
              "base_text": "Submit",
              "loc_key": "$$$/Piwigo/Dialog/Submit",
              "leading_spaces": 0,
              "trailing_spaces": 0,
              "suffix": ""
            }
          ]
        }
      ]
    }
  }
}
```

### Phase 2 : Application des remplacements

```mermaid
flowchart TD
    subgraph Fichier["Pour chaque fichier .lua"]
        A["Lecture ligne par ligne"] --> B{"Ligne référencée<br/>dans JSON ?"}
        B -->|Non| C["Conserver ligne<br/>inchangée"]
        B -->|Oui| D["Traiter les membres"]
    end

    subgraph Membre["Pour chaque membre"]
        D --> E["Rechercher chaîne<br/>(guillemets doubles,<br/>hors commentaires)"]
        E --> F{"Déjà dans<br/>un LOC ?"}
        F -->|Oui| G["Ignorer<br/>(déjà localisé)"]
        F -->|Non| H["Construire appel LOC"]
    end

    subgraph Construction["Construction LOC"]
        H --> I{"Espaces<br/>avant ?"}
        I -->|Oui| J["Ajouter: '\" \" .. '"]
        I -->|Non| K["—"]
        J --> L["LOC \"key=value\""]
        K --> L
        L --> M{"Suffixe ?"}
        M -->|Oui| N["Ajouter: ' .. \"suffix\"'"]
        M -->|Non| O{"Espaces<br/>après ?"}
        O -->|Oui| P["Ajouter: ' .. \" \"'"]
        O -->|Non| Q["—"]
    end

    subgraph Ecriture["Finalisation"]
        N --> R["Remplacer dans ligne"]
        P --> R
        Q --> R
        R --> S["Créer backup .bak"]
        S --> T["Écrire fichier modifié"]
    end

    style T fill:#4CAF50,color:#fff
```

#### Algorithme détaillé de construction LOC

```mermaid
flowchart LR
    subgraph Entree["📥 Entrée"]
        A["member = {<br/>original_text: '  Hello - '<br/>base_text: 'Hello'<br/>loc_key: '$$$/App/Hello'<br/>leading_spaces: 2<br/>suffix: ' - '<br/>}"]
    end

    subgraph Construction["🔧 Construction"]
        B["parts = []"]
        B --> C{"leading > 0 ?"}
        C -->|Oui| D["parts += '\"  \" .. '"]
        C -->|Non| E["—"]
        D --> F["parts += 'LOC \"key=value\"'"]
        E --> F
        F --> G{"suffix ?"}
        G -->|Oui| H["parts += ' .. \" - \"'"]
        G -->|Non| I{"trailing > 0 ?"}
        I -->|Oui| J["parts += ' .. \" \"'"]
        I -->|Non| K["—"]
    end

    subgraph Sortie["📤 Résultat"]
        H --> L["'\"  \" .. LOC \"$$$/App/Hello=Hello\" .. \" - \"'"]
        J --> L
        K --> L
    end

    style L fill:#4CAF50,color:#fff
```

### Phase 3 : Génération du rapport

```mermaid
flowchart LR
    E["Données collectées"] --> F1["application_report.txt"]
    E --> F2["backups/*.bak"]

    style F1 fill:#9C27B0,color:#fff
    style F2 fill:#FF9800,color:#fff
```

Le rapport contient :
- **Statistiques globales** (fichiers traités, modifiés, chaînes remplacées)
- **Détails des modifications** (avant/après pour chaque ligne)
- **Chaînes ignorées** (raison de l'ignorance)
- **Recommandations post-traitement**

---

## 🔀 Gestion des cas complexes

### Lignes déjà partiellement localisées

***Applicator*** détecte les appels `LOC` existants et n'applique que les remplacements nécessaires :

```lua
-- Ligne mixte (avant)
title = "Prefix " .. LOC "$$$/App/Existing=Existing" .. " Suffix"

-- Applicator remplace uniquement "Prefix " et " Suffix"
title = LOC "$$$/App/Prefix=Prefix " .. LOC "$$$/App/Existing=Existing" .. LOC "$$$/App/Suffix= Suffix"
```

### Guillemets doubles uniquement

> **Important** : Seuls les **guillemets doubles** sont supportés par le toolkit.

***Extractor*** n'extrait volontairement que les chaînes entre guillemets doubles, conformément aux recommandations du SDK Adobe Lightroom.

```lua
title = "Submit"   -- ✓ Supporté (guillemets doubles)
title = 'Submit'   -- ✗ Non extrait (guillemets simples)
```

Si votre plugin utilise des guillemets simples, convertissez-les en guillemets doubles avant l'extraction.

### Positions multiples de la même chaîne

Si une chaîne apparaît plusieurs fois sur la même ligne :

```lua
-- Avant
text = "OK" .. separator .. "OK"

-- Après (chaque occurrence traitée séparément)
text = LOC "$$$/App/OK=OK" .. separator .. LOC "$$$/App/OK2=OK"
```

***Applicator*** évite les doublons en trackant les positions déjà utilisées. Quand `replacements.json` fournit la `column` du littéral, c'est cette occurrence qui est remplacée (par exemple le libellé UI plutôt que le même texte dans un appel de log de la même ligne).

### Commentaires Lua ignorés

Pour localiser le littéral à remplacer, ***Applicator*** ignore les commentaires Lua (`-- …` et commentaires bloc `--[[ … ]]`, y compris sur plusieurs lignes) :

```lua
--[[ l'ancien "Submit" n'est plus utilisé ]]
title = "Submit", -- l'apostrophe ou le "Submit" du commentaire ne gênent pas
```

- un guillemet ou une apostrophe dans un commentaire ne décale plus la détection des littéraux ;
- un littéral situé dans un commentaire n'est **jamais** remplacé : seul `title = "Submit"` devient `title = LOC "…=Submit"`.

---

## 🌍 Gestion des traductions

Après l'application (et uniquement si le mode dry-run n'est pas activé),
***Applicator*** analyse les fichiers `TranslatedStrings_xx.txt` présents à la
racine du plugin et propose une action adaptée selon trois cas.

### Cas 1 : Première installation (aucun fichier à la racine)

Aucun `TranslatedStrings_xx.txt` n'existe encore. ***Applicator*** propose de
copier le template généré par ***Extractor*** directement à la racine :

```
Il semble que ce soit votre première installation
d'une langue à traduire.
Utiliseriez-vous le dernier fichier en date
extrait depuis Extractor ?

  TranslatedStrings_en.txt  →  <plugin>\TranslatedStrings_en.txt

Copier le fichier? [O/n]:
```

Si l'utilisateur répond **non**, un sous-menu apparaît :

```
  1  Choisir un fichier depuis l'extraction
  2  Importer un fichier depuis l'extérieur
  0  Sortir sans copier
```

> L'option **1** est utile lorsque plusieurs langues ont été générées par
> ***Extractor*** en une seule extraction.

### Cas 2 : Même langue déjà présente (mise à jour)

Un fichier de la même langue que le template existe déjà à la racine.
***Applicator*** propose de le remplacer par la version la plus récente :

```
Vous venez certainement de mettre à jour vos clés dans votre lua.
Un fichier TranslatedStrings_en.txt se trouve déjà à la racine
de votre plugin.
Il est très fortement conseillé de le remplacer afin de le mettre
à jour avec votre dernière mise à jour.

Remplacer le fichier déjà présent? [O/n]:
```

### Cas 3 : Plusieurs langues détectées → AUTOSYNC

Plusieurs fichiers `TranslatedStrings_xx.txt` sont trouvés à la racine
(ex : `_en.txt` + `_fr.txt`). Cela signifie qu'une mise à jour manuelle a été
effectuée en dehors du toolkit. ***Applicator*** lance automatiquement
***AUTOSYNC*** (depuis `tools/translator/autosync.py`) pour synchroniser
l'ensemble des langues avec les dernières clés :

```
Plusieurs langues détectées à la racine du plugin :
  - TranslatedStrings_en.txt
  - TranslatedStrings_fr.txt

Cela indique une mise à jour manuelle sans passer par les outils standard.
Lancement automatique de AUTOSYNC pour synchroniser l'ensemble.

Lancer AUTOSYNC ? [O/n]:
```

### Schéma décisionnel

```mermaid
flowchart TD
    A["Fin de l'application"] --> B{"fichiers\nTranslatedStrings\n à la racine ?"}
    B -->|Non| C{"Template dans\nl'extraction ?"}
    C -->|Non| D["Instructions\nmanuelle"]
    C -->|Oui| E["CAS 1 — Première\ninstallation"]
    E --> F{"Oui"}
    E --> G{"Non → sous-menu"}
    B -->|Oui| H{"Plusieurs\nlangues ?"}
    H -->|Oui| I["CAS 3 — AUTOSYNC"]
    H -->|Non| J{"Même langue\nque le template ?"}
    J -->|Oui| K["CAS 2 — Mise\nà jour"]
    J -->|Non| L["Info : rien\nà faire"]

    style E fill:#2196F3,color:#fff
    style K fill:#FF9800,color:#fff
    style I fill:#4CAF50,color:#fff
```

---

## 🔧 Dépannage

### Erreur : "Aucune extraction trouvée"

**Cause :** Aucun dossier `__i18n_tmp__/1_Extractor/` dans le plugin.

**Solution :**
```bash
# Lancer Extractor d'abord
python -m tools.extractor.main --plugin-path ./plugin.lrplugin
```

### Erreur : "Fichier replacements.json introuvable"

**Cause :** Le dossier d'extraction est incomplet ou corrompu.

**Solution :** Relancer une extraction complète.

### Chaînes non remplacées

**Causes possibles :**
1. Le code a changé depuis l'extraction (numéro de ligne différent)
2. La chaîne est déjà dans un LOC
3. Les guillemets sont différents (échappés, etc.)

**Solutions :**
1. Relancer ***Extractor*** pour mettre à jour `replacements.json`
2. Consulter le rapport section "CHAINES IGNOREES"

### Lightroom n'affiche pas les traductions

**Vérifications :**
1. Le fichier `TranslatedStrings_xx.txt` est à la racine du plugin ?
2. Le code contient bien les appels LOC ?
3. **Lightroom a été redémarré** (pas juste "Reload Plugin") ?
4. La langue système correspond au fichier ? (fr → `TranslatedStrings_fr.txt`)

---

## ❓ FAQ technique

### Puis-je appliquer deux fois le même replacements.json ?

Non, la deuxième application échouerait car les chaînes sont déjà dans des LOC.

### Les backups sont-ils automatiquement supprimés ?

Non, ils restent dans `__i18n_tmp__/2_Applicator/` jusqu'à suppression manuelle ou via ***Delete_temp_dir***.

### Puis-je personnaliser le format LOC ?

Non, le format `LOC "$$$/Key=Default"` est imposé par le SDK Lightroom.

### Performances typiques

| Taille du plugin | Temps d'exécution |
|------------------|-------------------|
| Petit (50 remplacements) | < 1 seconde |
| Moyen (200 remplacements) | 2-3 secondes |
| Grand (500+ remplacements) | 5-10 secondes |

---

## ✅ Checklist post-application

- [ ] Consulter le rapport d'application (`application_report.txt`)
- [ ] Vérifier les modifications avec `git diff`
- [ ] S'assurer que `TranslatedStrings_en.txt` est à la racine du plugin
- [ ] Copier et traduire pour les autres langues (`TranslatedStrings_fr.txt`, etc.)
- [ ] **Redémarrer** Lightroom Classic (pas juste "Reload Plugin")
- [ ] Tester toutes les interfaces utilisateur
- [ ] Commit des modifications dans Git

---

## 📋 Changelog - Suivi des modifications

| Version | Date | Modifications |
|---------|------|---------------|
| Kit (non publiée) | 2026-12 | Commentaires Lua ignorés pour localiser le littéral ; `column` des membres respectée ; `.bak` de repli dans `<plugin>/__i18n_tmp__/backups/` — voir [CHANGELOG.md](../../../../CHANGELOG.md) |
| Kit 1.1.0 | 2026-11-08 | Version unique du kit (`core.__version__`) ; `.bak` rangés selon l'arborescence du plugin ; option `--yes` ; fichiers `.lua` non UTF-8 signalés sans interrompre l'exécution |
| 7.2 | 2026-02 | Gestion des traductions : 3 cas + sous-menu + AUTOSYNC |
| 7.0 | 2026-01 | Structure `__i18n_tmp__/` avec auto-détection Extractor |
| 6.x | 2025-12 | Suppression support guillemets simples (doubles uniquement) |
| 5.x | 2025-11 | Ajout du mode dry-run |
| 4.x | 2025-10 | Système de backups horodatés |
| 3.x | 2025-09 | Support des métadonnées d'espaces et suffixes |
| 2.x | 2025-08 | Rapport d'application détaillé |
| 1.0 | 2025-07 | Version initiale |

---

## 📚 Ressources et crédits

| Élément | Information |
|---------|-------------|
| SDK Lightroom | [Adobe Developer Console](https://developer.adobe.com/console) |
| Format LOC | `LOC "$$$/Key=Default"` (valeur par défaut obligatoire) |
| Python JSON | [Documentation json](https://docs.python.org/3/library/json.html) |

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *Lisez-moi.md* | **Version** | 7.2 |
| **Type** | Guide utilisateur APPLICATOR - Avancé | **Langue** | FR - *[EN](../en/README.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-03 |
| **Licence** | [MIT](../../../../LICENSE) | | |
