# Restore_backup — Restauration

📚 **Retour à la documentation principale** : [Lisez-moi.md](../Lisez-moi.md)

---

## 🎯 Objectif

***Restore_backup*** restaure les fichiers du plugin depuis leurs sauvegardes `.bak`, en priorité celles générées par ***Applicator***. Cet outil permet de revenir à l'état précédent après une application incorrecte des localisations.

Sources proposées, dans cet ordre :

1. les sessions ***Applicator*** : `__i18n_tmp__/2_Applicator/<timestamp>/backups/` (de la plus récente à la plus ancienne) ;
2. le dossier de **repli** : `<plugin>/__i18n_tmp__/backups/` (sauvegardes faites hors session) ;
3. l'**ancien format** : `<plugin>/backups/` (laissé par des versions antérieures, qui n'y écrivent plus) ;
4. **à côté des fichiers** : anciens `<fichier>.lua.bak` posés directement à côté des `.lua` (ancienne structure), proposés en dernier quand il en existe.

Seules les sources contenant au moins un `.bak` sont proposées. Dans tous les cas, les `.bak` suivent l'arborescence relative au plugin et sont restaurés à leur place d'origine.

---

## 📥 Entrées / 📤 Sorties

```mermaid
flowchart LR
    subgraph Input["📂 Entrées"]
        I["__i18n_tmp__/2_Applicator/"]
        I1["&lt;timestamp&gt;/backups/"]
        I2["Dialog.lua.bak"]
        I3["Settings.lua.bak"]
    end

    subgraph Process["⚙️ Restauration"]
        P["RESTORE_BACKUP"]
    end

    subgraph Output["📂 Sorties"]
        O["plugin.lrplugin/"]
        O1["Dialog.lua ← restauré"]
        O2["Settings.lua ← restauré"]
    end

    I1 --> P
    I2 --> P
    I3 --> P
    P --> O1
    P --> O2

    style P fill:#4CAF50,color:#fff
```

| Type | Description |
|------|-------------|
| **Entrée** | Fichiers `.bak` dans `__i18n_tmp__/2_Applicator/<timestamp>/backups/` |
| **Entrée (repli)** | Fichiers `.bak` dans `__i18n_tmp__/backups/` |
| **Entrée (ancien format)** | Fichiers `.bak` dans `<plugin>/backups/` |
| **Entrée (à côté des fichiers)** | Fichiers `.lua.bak` posés à côté des `.lua` du plugin |
| **Sortie** | Fichiers restaurés dans le plugin |

---

## 🔄 Fonctionnement

### Algorithme de restauration

```mermaid
flowchart TD
    A["Lancer Restore_backup"] --> B["Saisir chemin plugin"]
    B --> C["Rechercher sessions Applicator<br/>puis repli / ancien format / à côté des fichiers"]
    C --> D{"Sources trouvées ?"}

    D -->|Oui| E["Afficher la liste des sauvegardes"]
    D -->|Non| F["⚠️ Rien à restaurer"]

    E --> G["Présélectionner la première<br/>(session la plus récente)"]
    G --> H["Sélectionner une source"]
    H --> I["Charger fichiers .bak"]

    I --> L["Demander confirmation"]
    L --> M["Copier .bak → .lua"]
    M --> N{"Supprimer .bak ?"}
    N -->|Oui| O["Supprimer fichiers .bak"]
    N -->|Non| P["Conserver .bak"]

    O --> R["✅ Restauration terminée"]
    P --> R

    style G fill:#4CAF50,color:#fff
```

### Modes de fonctionnement

| Mode | Description | Fichiers modifiés |
|------|-------------|-------------------|
| **Restauration** | Restauration effective | `.lua` écrasés par `.bak` |
| **Restauration + suppression** | Restauration + nettoyage | `.lua` écrasés, `.bak` supprimés |

---

## 💻 Utilisation

### Mode interactif (recommandé)

```bash
python -m tools.toolbox.restore_backup
```

Le menu interactif guide l'utilisateur à travers :
1. Sélection du plugin
2. Choix de la sauvegarde (session Applicator, repli, ancien format ou à côté des fichiers)
3. Confirmation de restauration
4. Suppression optionnelle des `.bak`

### Mode CLI direct

```bash
# Source unique : prise directement ; plusieurs sources : menu de choix (défaut : la première)
python -m tools.toolbox.restore_backup /path/to/plugin.lrplugin

# Avec plugin pré-configuré (via LocalisationToolKit)
python -m tools.toolbox.restore_backup --default-plugin /path/to/plugin.lrplugin
```

### Options CLI

| Option | Description |
|--------|-------------|
| `<path>` | Chemin du plugin (mode CLI direct) |
| `--default-plugin <path>` | Plugin pré-configuré |
| `--help`, `-h` | Afficher l'aide |

---

## 📋 Exemple de session

### Sélection de session

```
══════════════════════════════════════════════════════════════════════
  RESTAURATION DES FICHIERS .bak
══════════════════════════════════════════════════════════════════════

[OK] Plugin: piwigoPublish.lrplugin
     Chemin: D:\Lightroom\piwigoPublish.lrplugin

[INFO] 3 session(s) Applicator trouvée(s) dans __i18n_tmp__/
[INFO] 3 autre(s) dossier(s) de sauvegarde trouvé(s)

Sauvegardes disponibles
────────────────────────────────────────────────────────────

  1. [DERNIÈRE] 2026-02-01 15:30:45 (14 fichier(s))
  2.            2026-01-28 10:15:22 (12 fichier(s))
  3.            2026-01-25 09:00:00 (10 fichier(s))
  4.            repli (<plugin>/__i18n_tmp__/backups) (2 fichier(s))
  5.            ancien format (<plugin>/backups) (6 fichier(s))
  6.            à côté des fichiers (<plugin>) (3 fichier(s))
  0. Annuler

Choisir une session [1 par défaut]: 1

[OK] Sauvegarde sélectionnée : 2026-02-01 15:30:45
```

Les sources hors session (repli, ancien format, à côté des fichiers) viennent toujours après les sessions et ne portent jamais la marque `[DERNIÈRE]`.

En mode CLI direct, le même menu s'affiche dès qu'il existe plusieurs sources ; une source unique est prise sans question. Pour la source « à côté des fichiers », la ligne `Source` de l'étape suivante affiche `Legacy (fichiers .bak à côté des .lua)`.

### Liste des fichiers

```
════════════════════════════════════════════════════════════════════
RECHERCHE DES FICHIERS .bak
════════════════════════════════════════════════════════════════════
Plugin: D:\Lightroom\piwigoPublish.lrplugin
Source: D:\Lightroom\piwigoPublish.lrplugin\__i18n_tmp__\2_Applicator\20260201_153045\backups

[INFO] Fichiers trouvés: 14

  [REMPLACER] Dialog.lua
  [REMPLACER] ExportDialog.lua
  [REMPLACER] Info.lua
  [NOUVEAU]   NewFile.lua
  ...
```

### Résultat de la restauration

```
════════════════════════════════════════════════════════════════════
RESTAURATION
════════════════════════════════════════════════════════════════════

  [OK] Dialog.lua
  [OK] ExportDialog.lua
  [OK] Info.lua
  [OK] NewFile.lua
  ...

Supprimer les fichiers .bak ? [o/N]: o

[INFO] Suppression des .bak

  [OK] Supprimé: Dialog.lua.bak
  [OK] Supprimé: ExportDialog.lua.bak
  ...

[OK] 14 fichier(s) .bak supprimé(s)

════════════════════════════════════════════════════════════════════
RÉSUMÉ
════════════════════════════════════════════════════════════════════
Fichiers restaurés: 14

[OK] Terminé!
```

---

## 🧮 Algorithme détaillé

### Recherche des sessions

```mermaid
flowchart TD
    A["find_restore_sources(plugin_path)"] --> A1["find_applicator_sessions(plugin_path)"]
    A1 --> B["Construire chemin __i18n_tmp__"]
    B --> D["Dossier outil au nom exact<br/>2_Applicator ou Applicator"]
    D --> E["Pour chaque session (timestamp)"]
    E --> F{"Format YYYYMMDD_HHMMSS ?"}
    F -->|Oui| G{"Dossier backups/ existe ?"}
    F -->|Non| H["Ignorer"]
    G -->|Oui| I{"Fichiers .bak présents ?"}
    G -->|Non| H
    I -->|Oui| J["Ajouter à la liste"]
    I -->|Non| H
    J --> K["Trier par timestamp décroissant"]
    K --> M["Ajouter find_backup_sources(plugin_path) :<br/>repli __i18n_tmp__/backups, puis ancien backups/<br/>(s'ils contiennent un .bak)"]
    M --> N["Ajouter « à côté des fichiers »<br/>(si find_backup_pairs_legacy trouve des .lua.bak)"]
    N --> L["Retourner liste"]
```

Les sessions sont reconnues par leur nom exact (`core.paths.find_session_dirs`) : un dossier dont le nom contient seulement « applicator » n'est jamais pris pour une session.

### Création des paires de fichiers

```mermaid
flowchart TD
    A["find_backup_pairs_in_dir(backup_dir, plugin_path)"] --> B["Parcourir backup_dir<br/>(sous-dossiers compris)"]
    B --> C["Pour chaque fichier .bak"]
    C --> D["Chemin relatif à backup_dir, sans .bak"]
    D --> E["Construire chemin cible dans plugin"]
    E --> F["Créer paire (lua_path, bak_path)"]
    F --> G["Trier par nom"]
    G --> H["Retourner liste de paires"]
```

Pour la source « à côté des fichiers », `find_source_pairs()` utilise `find_backup_pairs_legacy()` à la place : chaque `fichier.lua.bak` est restauré sur le `fichier.lua` voisin.

### Restauration

```mermaid
flowchart TD
    A["restore_files(pairs)"] --> B["Pour chaque paire"]
    B --> C["shutil.copy2(bak → lua)"]
    C --> D{"Succès ?"}
    D -->|Oui| E["Afficher [OK]"]
    D -->|Non| F["Afficher [FAIL] + erreur"]
    E --> G["Incrémenter compteur"]
    G --> H["Continuer"]
    F --> H
    H --> I{"Autres paires ?"}
    I -->|Oui| B
    I -->|Non| J["Retourner nb restaurés"]
```

---

## ⚠️ Points d'attention

### Mode legacy (à côté des fichiers)

Les fichiers `.lua.bak` placés directement à côté des fichiers `.lua` (ancienne structure) forment une source à part entière, « à côté des fichiers », proposée en dernier dès qu'il en existe — y compris quand des sessions ou des dossiers de repli existent aussi. Les dossiers `Locales`, `Resources`, `.git` et `__i18n_tmp__` ne sont pas parcourus, et seuls les `.lua.bak` dont le `.lua` existe encore sont retenus.

Si aucune source n'est trouvée, il n'y a rien à restaurer :

```
[ATTENTION] Aucune session Applicator trouvée dans __i18n_tmp__/
...
[ATTENTION] Aucun fichier .bak trouvé

[INFO] Rien à restaurer
```

### Fichiers [NOUVEAU] vs [REMPLACER]

| Marqueur | Signification |
|----------|---------------|
| `[REMPLACER]` | Le fichier `.lua` existe et sera écrasé |
| `[NOUVEAU]` | Le fichier `.lua` n'existe plus, sera recréé |

### Présélection automatique

La première source de la liste est **présélectionnée par défaut** :
- c'est la session la plus récente, marquée `[DERNIÈRE]` ; sans session Applicator, c'est le dossier de repli (à défaut l'ancien format, puis « à côté des fichiers »), sans marque
- Entrée vide = sélection automatique

```
Choisir une session [1 par défaut]: ↵
```

### Contenu d'un `.bak` de repli

Un `.bak` du dossier de repli est **écrasé** à chaque opération : il contient l'état du fichier **juste avant la dernière** opération hors session (INJECT, SYNC ou Applicator en repli). Le restaurer annule donc cette dernière opération seulement, sans effacer le travail fait entre-temps. Dans une session, au contraire, le premier écrivain gagne : un `.bak` déjà présent n'est jamais écrasé.

---

## 🔗 Interactions avec les autres outils

```mermaid
flowchart LR
    subgraph Applicator["2_Applicator"]
        A["Application des LOC"]
        B["Création des .bak"]
    end

    subgraph Tools["tools/toolbox"]
        C["Restore_backup"]
        D["Delete_temp_dir"]
    end

    subgraph Plugin["Plugin"]
        E["Fichiers .lua"]
    end

    F["Sauvegardes hors session<br/>__i18n_tmp__/backups (repli)<br/>backups/ (ancien format)<br/>.lua.bak à côté des fichiers"]

    A -->|"Modifie"| E
    A -->|"Sauvegarde dans"| B
    B -->|"Source pour"| C
    F -->|"Source pour"| C
    C -->|"Restaure"| E
    D -->|"Peut supprimer"| B

    style C fill:#4CAF50,color:#fff
```

---

## 📚 Ressources

| Élément | Information |
|---------|-------------|
| Module source | `restore_backup.py` |
| Fonction principale | `main()` |
| Recherche sessions | `find_applicator_sessions()` |
| Toutes les sources | `find_restore_sources()` (sessions + `core.paths.find_backup_sources()` + à côté des fichiers) |
| Paires d'une source | `find_source_pairs()` |
| Paires fichiers | `find_backup_pairs_in_dir()` |
| Paires legacy | `find_backup_pairs_legacy()` |
| Restauration | `restore_files()` |
| Suppression .bak | `delete_backups()` |
| Menu interactif | `interactive_menu()` |
| Sélection de la source | `select_backup_session()` |

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *RESTORE_BACKUP.md* | **Version** | 3.1 |
| **Type** | Guide utilisateur RESTORE - Avancé | **Langue** | FR - *[EN](../../en/tools/RESTORE_BACKUP.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-03 |
| **Licence** | [MIT](../../../../../LICENSE) | | |
