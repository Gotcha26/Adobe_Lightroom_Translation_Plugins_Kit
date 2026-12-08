# Tools - Documentation technique

Ce document présente les **outils utilitaires** du toolkit. Ces scripts permettent de gérer les fichiers temporaires et de restaurer les backups créés par ***Applicator***.

> **Public cible** : Développeurs et utilisateurs ayant besoin de nettoyer leur environnement ou de revenir en arrière après une application.

---

### Plan du document

1. [Vue d'ensemble](#-vue-densemble) — Rôle des outils
2. [Installation et prérequis](#-installation-et-prérequis) — Ce qu'il faut pour démarrer
3. [Architecture](#-architecture) — Structure des fichiers
4. [Outils disponibles](#-outils-disponibles) — DELETE_TEMP_DIR et RESTORE_BACKUP
5. [Intégration workflow](#-intégration-workflow) — Cas d'usage typiques
6. [Dépannage](#-dépannage) — Résolution de problèmes
7. [Changelog](#-changelog---suivi-des-modifications)

---

## 🎯 Vue d'ensemble

Les **Tools** sont des utilitaires de **maintenance** qui complètent le workflow de localisation. Ils interviennent après l'exécution des outils principaux (Extractor, Applicator, Translator).

```mermaid
flowchart LR
    subgraph Toolkit["🔧 Localisation Toolkit"]
        A["Extractor"] --> B["Applicator"]
        B --> C["Translator"]
    end

    subgraph Tools["🛠 Utilitaires"]
        D["Delete_temp_dir"]
        E["Restore_backup"]
    end

    B -.->|"Crée backups"| E
    A & B & C -.->|"Génère fichiers"| D

    style Tools fill:#FFF3E0
```

### Problématiques résolues

| Problème | Outil | Solution |
|----------|-------|----------|
| Espace disque occupé par `__i18n_tmp__` | **Delete_temp_dir** | Suppression sélective ou totale |
| Application incorrecte des LOC | **Restore_backup** | Restauration des fichiers originaux |
| Besoin de repartir de zéro | **Delete_temp_dir** | Nettoyage complet |
| Tests itératifs (appliquer/annuler) | **Restore_backup** | Retour rapide à l'état précédent |

---

## 🛠 Installation et prérequis

### Prérequis

- **Python 3.10+** installé sur votre système
- Aucune dépendance externe requise (bibliothèque standard uniquement)

### Structure des fichiers

```
tools/toolbox/
├── delete_temp_dir.py  ← Nettoyage du dossier temporaire
├── restore_backup.py   ← Restauration des backups
└── __doc__/
    └── fr/
        ├── Lisez-moi.md    ← Ce fichier
        └── outils/
            ├── DELETE_TEMP_DIR.md
            └── RESTORE_BACKUP.md
```

### Utilisation standalone vs lanceur du toolkit

Les deux outils peuvent fonctionner de manière **indépendante** :

```bash
python -m tools.toolbox.delete_temp_dir
python -m tools.toolbox.restore_backup
```

Cependant, l'utilisation via ***LocalizationToolKit.py*** est recommandée car le chemin du plugin est automatiquement transmis.

```mermaid
flowchart TB
    subgraph Standalone["🔧 Mode standalone"]
        S1["python -m tools.toolbox.delete_temp_dir"]
        S2["python -m tools.toolbox.restore_backup"]
    end

    subgraph Lanceur["🚀 Mode lanceur (recommandé)"]
        L["python LocalizationToolKit.py"]
        L --> |"Option 4"| R["Restore_backup"]
        L --> |"Option 5"| D["Delete_temp_dir"]
    end

    style Lanceur fill:#E3F2FD
```

---

## 🏗 Architecture

### Structure du dossier temporaire

Les outils interagissent avec le dossier `__i18n_tmp__` généré par le toolkit :

```
plugin.lrplugin/
├── *.lua                       ← Fichiers du plugin
└── __i18n_tmp__/
    ├── 1_Extractor/            ← Sorties Extractor
    │   └── <timestamp>/
    │       ├── TranslatedStrings_en.txt
    │       └── replacements.json
    ├── 2_Applicator/           ← Sorties Applicator + BACKUPS
    │   └── <timestamp>/
    │       ├── application_report.txt
    │       └── backups/        ← Fichiers .bak
    │           ├── Dialog.lua.bak
    │           └── Settings.lua.bak
    ├── 3_Translator/           ← Sorties Translator
    │   └── <timestamp>/
    │       └── TranslatedStrings_*.txt
    └── backups/                ← Sauvegardes de repli (hors session)
```

Sans session (ni chemin de plugin connu), INJECT, SYNC ou Applicator sauvegardent dans le dossier de repli `__i18n_tmp__/backups/`. Ce dossier persiste d'une exécution à l'autre : chaque opération y écrase le `.bak`, qui contient donc l'état du fichier juste avant la dernière opération (dans une session, au contraire, le premier `.bak` écrit n'est jamais écrasé). Un ancien dossier `<plugin>/backups/` laissé par des versions antérieures n'est plus alimenté, mais reste proposé à la restauration.

---

## 🛠 Outils disponibles

### Delete_temp_dir — Nettoyage

📄 **Documentation complète** : [outils/DELETE_TEMP_DIR.md](outils/DELETE_TEMP_DIR.md)

Supprime tout ou partie du dossier temporaire `__i18n_tmp__`.

```mermaid
flowchart LR
    subgraph Input["📂 Dossier temporaire"]
        I1["1_Extractor/"]
        I2["2_Applicator/"]
        I3["3_Translator/"]
    end

    subgraph Options["🗑 Options"]
        O1["Supprimer backups seuls"]
        O2["Supprimer TOUT"]
    end

    I2 -->|Option 1| O1
    I1 & I2 & I3 -->|Option 2| O2

    style O2 fill:#F44336,color:#fff
```

**Deux modes de suppression** :
1. **Backups uniquement** — Libère de l'espace, conserve extractions
2. **Tout le dossier** — Nettoyage complet (triple confirmation)

---

### Restore_backup — Restauration

📄 **Documentation complète** : [outils/RESTORE_BACKUP.md](outils/RESTORE_BACKUP.md)

Restaure les fichiers du plugin depuis leurs sauvegardes `.bak` : sessions Applicator d'abord, puis dossier de repli `__i18n_tmp__/backups/`, ancien format `<plugin>/backups/` et, en dernier, les anciens `.lua.bak` posés à côté des fichiers.

```mermaid
flowchart LR
    subgraph Source["📂 Backups"]
        S["__i18n_tmp__/2_Applicator/<br/>&lt;timestamp&gt;/backups/"]
        S1["Dialog.lua.bak"]
        S2["Settings.lua.bak"]
    end

    subgraph Dest["📂 Plugin"]
        D["plugin.lrplugin/"]
        D1["Dialog.lua"]
        D2["Settings.lua"]
    end

    S -->|RESTORE| D

    style S fill:#FFF3E0
    style D fill:#E8F5E9
```

**Fonctionnalités** :
- Sélection de la source (sessions horodatées, puis repli, ancien format et `.lua.bak` à côté des fichiers) ; en mode CLI, une source unique est prise directement, plusieurs sont proposées au choix
- Présélection automatique de la session la plus récente
- Liste des fichiers (`[REMPLACER]` / `[NOUVEAU]`) et confirmation avant toute copie
- Suppression optionnelle des `.bak` après restauration

---

## 🔄 Intégration workflow

### Workflow recommandé avec nettoyage

```mermaid
flowchart TD
    A["Développement terminé"] --> B["Extractor"]
    B --> C["Applicator"]
    C --> D["Test dans Lightroom"]

    D --> E{"Résultat OK ?"}

    E -->|Non| F["Restore_backup"]
    F --> G["Corriger code"]
    G --> B

    E -->|Oui| H["Translator (optionnel)"]
    H --> I["Delete_temp_dir<br/>(backups uniquement)"]
    I --> J["Commit Git"]

    style F fill:#FFEB3B,color:#000
    style I fill:#FFF3E0
```

### Quand utiliser chaque outil

| Situation | Outil | Mode |
|-----------|-------|------|
| Application incorrecte | **Restore_backup** | Session récente |
| Libérer de l'espace | **Delete_temp_dir** | Backups uniquement |
| Avant commit Git | **Delete_temp_dir** | Tout supprimer |
| Tests itératifs | **Restore_backup** | Session récente, `.bak` conservés |
| Changer de plugin | **Delete_temp_dir** | Backups uniquement |

---

## 🔧 Dépannage

### Problèmes courants

| Problème | Cause probable | Solution |
|----------|----------------|----------|
| Permission refusée | Fichier ouvert | Fermer éditeurs/Lightroom |
| Aucun backup trouvé | Applicator avec `--no-backup` | Relancer Applicator normalement |
| Plugin par défaut invalide | Chemin obsolète | Reconfigurer dans LocalisationToolKit |

### Erreur de permission (Windows)

```
[ERREUR] Permission refusée: [WinError 32]
```

**Solutions** :
1. Fermer tous les éditeurs de code
2. Fermer Lightroom Classic
3. Fermer l'explorateur de fichiers pointant vers le dossier
4. Relancer en administrateur si nécessaire

### Aucun backup disponible

```
[ATTENTION] Aucune session Applicator trouvée dans __i18n_tmp__/
...
[ATTENTION] Aucun fichier .bak trouvé

[INFO] Rien à restaurer
```

Ce message n'apparaît que si aucune source n'existe (ni session, ni dossier de repli `__i18n_tmp__/backups/`, ni ancien `<plugin>/backups/`, ni `.lua.bak` à côté des fichiers).

**Causes** :
- Applicator jamais exécuté
- Option `--no-backup` utilisée
- Dossier `__i18n_tmp__` supprimé

**Alternative** : Utiliser Git pour restaurer
```bash
git checkout HEAD -- plugin.lrplugin/*.lua
```

---

## 📋 Changelog - Suivi des modifications

| Version | Date | Modifications |
|---------|------|---------------|
| Kit (non publiée) | 2026-12 | Restore_backup : propose aussi le dossier de repli `__i18n_tmp__/backups/` et l'ancien `<plugin>/backups/` après les sessions, puis les `.lua.bak` à côté des fichiers ; un `.bak` de repli contient l'état d'avant la dernière opération |
| Kit 1.1.0 | 2026-11-08 | Version unique du kit (`core.__version__`) affichée par les bannières ; sessions reconnues par leur nom exact ; `.bak` rangés selon l'arborescence du plugin — voir [CHANGELOG.md](../../../../CHANGELOG.md) |
| 3.0 | 2026-02-01 | Restore_backup : présélection session récente, intégration menu_generator |
| 2.0 | 2026-02-01 | Delete_temp_dir : suppression sélective (backups/tout) |
| 1.0 | 2026-01-30 | Version initiale des deux outils |

---

## 📚 Ressources et crédits

| Élément | Information |
|---------|-------------|
| Python shutil | [Documentation](https://docs.python.org/3/library/shutil.html) |
| Python os.path | [Documentation](https://docs.python.org/3/library/os.path.html) |
| ANSI Colors | [Wikipedia](https://en.wikipedia.org/wiki/ANSI_escape_code) |

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *Lisez-moi.md* | **Version** | 3.1 |
| **Type** | Guide utilisateur RESTORE - Avancé | **Langue** | FR - *[EN](../en/README.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-02 |
| **Licence** | [MIT](../../../../LICENSE) | | |
