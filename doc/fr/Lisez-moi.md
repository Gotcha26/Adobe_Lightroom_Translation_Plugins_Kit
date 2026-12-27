# Adobe Lightroom Translation Plugins Kit

Un ensemble d'outils Python pour internationaliser vos plugins **Adobe Lightroom Classic** sans effort.
Développé pour simplifier la gestion du multilingue, ce kit automatise l'extraction, l'application et la synchronisation des traductions.

---

## 📋 Pour qui ?

**Développeurs de plugins Lightroom**
- Vous voulez rendre votre plugin multilingue sans gérer manuellement les clés de traduction.
- Vous préférez coder avec du texte en dur et automatiser la conversion vers le système `LOC()`.
- Vous cherchez à maintenir facilement les traductions lors des évolutions de votre code.
- Vous cherchez à proposer l'internationnalisation sans effort et sans changer vos habitudes de codage.

**Contributeurs de traduction**
- Vous souhaitez traduire un plugin dans votre langue.
- Vous voulez contribuer via GitHub ou simplement partager un fichier traduit.
- Le plugin n'a pas encore de fichiers `TranslatedStrings_xx.txt` ? Ce kit facilitera la création.

---

## 🤚 Limitations

- **Ne modifie pas la langue d'origine** : Le SDK Adobe impose qu'une chaîne par défaut reste hardcodée dans les fichiers `.lua` pour le fallback.
- **Ne traduit pas automatiquement** : La traduction reste manuelle (et c'est mieux ainsi, le contexte compte !).
- **Guillemets `"` vs apostrophe `'`** : Le SDK Adobe autorise les 2 mais pour l'extraction, seuls les chaînes entre guillemets `"` sont ciblées.
- **Ne répare pas la plomberie** : Et ne rend pas riche non plus.

---

## 🎯 Le défi du multilingue

Internationaliser un plugin Lightroom implique :
- Extraire toutes les chaînes de texte du code.
- Créer et gérer des clés uniques pour chaque texte.
- Remplacer les textes en dur par des appels `LOC()` compatibles SDK Adobe.
- Synchroniser les fichiers de langue à chaque modification du code.
- Éviter les doublons, les clés obsolètes et les incohérences.

**Sans outils, c'est chronophage et source d'erreurs.**

---

## ✨ La solution : 3 outils complémentaires

```
┌─────────────────────────────────────────────────────────────┐
│                   LocalizationToolKit.py                    │
│                       Menu principal                        │
└─────────────────────────────────────────────────────────────┘
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
    ┌─────────┐         ┌──────────┐        ┌──────────┐
    │Extractor│         │Applicator│        │Translator│
    └─────────┘         └──────────┘        └──────────┘
```

### 1. ***Extractor*** - Extraction des chaînes

Scanne automatiquement votre code Lua pour en extraire toutes les chaînes de texte.

**Entrée :**
```lua
local dialog = LrDialogs.confirm("Delete this photo?", "This cannot be undone")
```

**Sortie** (`TranslatedStrings_en.txt`) :
```
"$$$/MyPlugin/Dialogs/DeleteConfirm=Delete this photo?"
"$$$/MyPlugin/Dialogs/DeleteWarning=This cannot be undone"
```

Génère des clés uniques selon une *recette* reproductible et cohérente.

### 2. ***Applicator*** - Application dans le code

Remplace automatiquement les chaînes hardcodées par des appels `LOC()`.

**Résultat :**
```lua
local dialog = LrDialogs.confirm(
    LOC "$$$/MyPlugin/Dialogs/DeleteConfirm=Delete this photo?",
    LOC "$$$/MyPlugin/Dialogs/DeleteWarning=This cannot be undone"
)
```

Crée des backups automatiques avec possibilité de restauration.

### 3. ***Translator*** - Synchronisation des traductions

Maintient tous vos fichiers de langue à jour automatiquement.

**Deux modes principaux :**

#### INSTALL (première fois)
Copie les fichiers générés par ***Extractor*** dans votre plugin et lance la conversion initiale.

#### AUTO-SYNC ⭐ (pour un usage quotidien)
Synchronise automatiquement toutes les langues présentes :
- Détecte la dernière extraction comme référence.
- Ajoute les nouvelles clés à tous les fichiers de langue.
- Supprime les clés obsolètes.
- Préserve toutes les traductions existantes.
- Utilise la langue d'origine par défaut pour les clés modifiées.

**C'est la commande à utiliser 99% du temps.**

#### COMPARE-LANGS (audit de cohérence)
Compare deux fichiers de traduction pour identifier les clés manquantes, les oublis de traduction et les incohérences entre langues.

#### Commandes avancées
Pour des besoins spécifiques, consultez la [documentation détaillée de Translator](../../3_Translator/__doc/fr/Lisez-moi.md).

---

## 🚀 Guide de démarrage

### Première utilisation (conversion d'un plugin LrC existant)

```
Code Lua hardcodé
         │
         ▼  [1] python LocalizationToolKit.py → Extractor
TranslatedStrings_en.txt
         │
         ▼  [2] Translator → INSTALL
Fichiers copiés dans plugin.lrplugin/
         │
         ▼  [3] Applicator
Code avec LOC() + Traductions actives
         │
         ▼  [4] Test dans Lightroom
Validation fonctionnelle
```

**Commandes :**
1. Configurer le chemin du plugin : `[Option 7]`
2. Extraire les chaînes : `[Option 1] Extractor`
3. Installer : `[Option 3] Translator → INSTALL`
4. Appliquer les clés : `[Option 2] Applicator`
5. Tester dans Lightroom.

### Maintenance quotidienne (après modifications du code)

```
Développement normal (texte en dur)
         │
         ▼  [1] Extractor
Nouvelle extraction
         │
         ▼  [2] AUTO-SYNC ⭐
Tous les fichiers de langue synchronisés
         │
         ▼  [3] Copie dans plugin + commit
Prêt pour traduction
```

**Workflow recommandé :**
1. Développez normalement avec du texte en dur
2. Lancez ***Extractor*** : `[Option 1]`
3. Synchronisez : `[Option 3] Translator → AUTO-SYNC`
4. Copiez les fichiers synchronisés :
   ```bash
   cp __i18n_tmp__/3_Translator/<timestamp>/TranslatedStrings_*.txt ./plugin.lrplugin/
   ```
5. Committez :
   ```bash
   git add .
   git commit -m "i18n: Update translation keys"
   git push
   ```

---

## 💡 Contribuer aux traductions

### Via GitHub (recommandé)

```
Fork du repo → Clonage → Traduction → Pull Request → Merge
```

**Étapes :**
1. Forkez le repository du plugin
2. Clonez : `git clone https://github.com/VOTRE_USERNAME/plugin.git`
3. Éditez `plugin.lrplugin/TranslatedStrings_XX.txt` (XX = votre langue)
4. Traduisez les clés (comparez avec `TranslatedStrings_en.txt`)
5. Créez une Pull Request :
   ```bash
   git add TranslatedStrings_fr.txt
   git commit -m "i18n(fr): Add French translation"
   git push
   ```

### Sans GitHub

1. Téléchargez le fichier `TranslatedStrings_XX.txt` depuis le dépôt.
2. Traduisez les lignes.
3. Envoyez le fichier au développeur (email, message).
4. Utilisez immédiatement votre version traduite en local !

### Rien n'est prêt ?!

Glissez-vous dans la peau d'un développeur et reprennez le fichier le présent fichier dès le début pour extraire par vous-même le fichier `TranslatedString_xx.txt` et tester l'application en direct chez vous !

---

## 📁 Structure des fichiers

```
plugin.lrplugin/
├── Info.lua
├── PluginCode.lua
├── TranslatedStrings_en.txt      ← Anglais (référence/origine)
├── TranslatedStrings_fr.txt      ← Français
├── TranslatedStrings_de.txt      ← Allemand
├── TranslatedStrings_es.txt      ← Espagnol
└── __i18n_tmp__/                 ← Dossier temporaire (auto-généré)
    ├── 1_Extractor/
    │   └── 20260131_120000/
    │       ├── TranslatedStrings_en.txt
    │       ├── replacements.json
    |       ├── spacing_metadata.json
    │       └── extraction_report.txt
    ├── 2_Applicator/
    │   └── 20260131_120500/
    │       ├── BACKUP/
    |       |   ├── Fichier1.lua.bak
    |       |   └── Fichier2.lua.bak
    │       └── applicator_report.txt
    └── 3_Translator/
        └── 20260131_121000/
            ├── TranslatedStrings_fr.txt
            ├── TranslatedStrings_de.txt
            ├── sync_report.txt
            ├── TRANSLATE_fr.txt
            ├── UPDATE_en.json
            ├── COMPARE_LANGS_data.json
            ├── COMPARE_LANGS_report.txt
```

**À propos du dossier temporaire `__i18n_tmp__/` :**
- Il est créé automatiquement lors de l'exécution.
- Son nom est configurable dans les paramètres.
- Il peut être supprimé sans risque (il sera recréé au besoin).
- Exclusion dans votre fichier `.gitignore` proposée automatiquement.

---

## 🎓 Format des fichiers de traduction

### Anatomie d'une clé

```
"$$$/Piwigo/Dialogs/ConfirmDelete=Are you sure?"
 │    │       │         │            │
 │    │       │         │            └─ Valeur par défaut
 │    │       │         └────────────── Nom descriptif
 │    │       └──────────────────────── Catégorie
 │    └──────────────────────────────── Préfixe du plugin
 └───────────────────────────────────── Marqueur SDK (obligatoire)
```

**Structure :**
- `$$$/` : Marqueur obligatoire, conforme au SDK Adobe.
- `Prefix` : Identifiant unique de votre plugin (ex: `Piwigo`).
- `Category/Key` : Hiérarchie organisationnelle (ex: `Dialogs/ConfirmDelete`).
- `=Default value` : Texte par défaut (langue d'origine du code).

### Placeholders (à préserver !)

> 🇫🇷 _"Placeholder"_ → Espace réservé

Les chaînes peuvent contenir des variables dynamiques :
- `%s` : Chaîne de texte.
- `%d` : Nombre entier.
- `\n` : Retour à la ligne.
- `\t` : Tabulation.

**⚠️ IMPORTANT : Ne jamais supprimer ni déplacer les placeholders !**

```
✅ Correct :
"$$$/Status=Albums created: %s, updated: %d"
→ "$$$/Status=Albums créés : %s, mis à jour : %d"

❌ Incorrect :
"$$$/Status=Albums créés, mis à jour"  (placeholders manquants)
```

### Conseils directement dans le fichier `TranslatedStrings_xx.txt`

Un bloc de conseils est systématiquement ajouter en en-tête de chaque fichiers `TranslatedStrings_xx.txt` reprennant les bonnes pratiques et les conseils pour bien traduire sans tout casser.

### Marqueurs de workflow avancé

> ℹ️ Uniquement avec la commande **COMPARE** (usage avancé) :
> - `-- [NEW]` : Nouvelle clé à traduire
> - `-- [NEEDS_REVIEW]` : Valeur d'origine modifiée, retraduction nécessaire

Ces marqueurs **ne sont PAS utilisés** avec **AUTO-SYNC** (workflow quotidien).

---

## ⚙️ Configuration

Le fichier `config.json` stocke vos préférences :

```json
{
  "plugin_path": "D:\\Lightroom\\monPlugin.lrplugin",
  "output_base_dir": "",
  "temp_dir": "__i18n_tmp__",
  "auto_add_gitignore": true,
  "enable_flip_anim": false,
  "prefix": "$$$/Piwigo",
  "lang": "en"
}
```

### Détail des paramètres

| Paramètre | Description | Valeur par défaut |
|-----------|-------------|-------------------|
| `plugin_path` | Chemin absolu vers le plugin `.lrplugin` | *(vide)* |
| `output_base_dir` | Répertoire de sortie (vide = à côté du script) | *(vide)* |
| `temp_dir` | Nom du dossier temporaire créé dans le plugin | `__i18n_tmp__` |
| `auto_add_gitignore` | Proposer d'ajouter le dossier temporaire au `.gitignore` | `true` |
| `enable_flip_anim` | Afficher l'animation au démarrage du menu | `true` |
| `prefix` | Préfixe des clés de localisation (ex: `$$$/Piwigo`) | `$$$/Piwigo` |
| `lang` | Langue par défaut du code source du plugin LrC cicblé | `en` |

Modifiable via : `[Option 7] Configurer le plugin`

> **Note** : Lorsque `auto_add_gitignore` est activé, le toolkit détecte automatiquement si le plugin est dans un dépôt Git et propose d'ajouter le dossier temporaire au `.gitignore` pour éviter de versionner les fichiers générés qui peuvent être nombreux et non essentiel à versionner.

### Règles propres à un plugin (`.i18n_kit.json`)

***Extractor*** écarte d'office les chaînes qui n'ont rien à faire dans un fichier de langue. Ce sont des **motifs techniques** : une chaîne qui y correspond n'est pas proposée à la traduction.

| Famille | Exemples écartés |
| --- | --- |
| Identifiants en `snake_case`, y compris paramètre tableau | `image_ids`, `image_ids[]` |
| Identifiants à points (méthodes d'API) | `pwg.images.getInfo` |
| `camelCase` sans espace | `vtkGeneratePoster` |
| Mots courts tout en minuscules | `boundary`, `length` |
| URL, types MIME, chemins, UUID, nombres, versions | `https://…`, `application/json`, `/tmp`, `1.0.0` |
| En-têtes HTTP, préfixe du SDK Lightroom | `Content-Type`, `LrHttp` |

Une phrase, un libellé avec des espaces ou un mot qui commence par une majuscule (`Piwigo`, `Annuler`) restent traduisibles. Un fragment à l'allure étrange comme `MB):\n\n` aussi : il contient une unité à traduire (`MB` → `Mo`).

Si votre plugin produit encore des chaînes parasites, inutile de toucher au kit. Déposez un fichier `.i18n_kit.json` **à la racine du plugin** : ***Extractor*** le lit et **ajoute** ses règles à celles par défaut.

```json
{
  "ignore_exact": ["Piwigo Publisher"],
  "technical_patterns": ["^[A-Z]{2,}_[A-Z_]+$"],
  "ignore_loc_key_patterns": ["/UpdateChecker/Accept$"],
  "ignore_loc_values": ["PiwigoPublish-Lightroom-Plugin"],
  "strip_file_prefixes": ["PW", "Piwigo"]
}
```

| Clé | Effet |
| --- | --- |
| `ignore_exact` | Chaînes à écarter telles quelles, casse comprise (nom du plugin, marque…) : `error` n'écarte pas `Error` |
| `technical_patterns` | Expressions régulières : toute chaîne qui y correspond est écartée (ici, les constantes `EN_MAJUSCULES`) |
| `ignore_loc_key_patterns` | Expressions régulières sur les **clés** `LOC` déjà présentes dans le code : les entrées correspondantes ne sont pas reprises |
| `ignore_loc_values` | Valeurs de `LOC` déjà présentes dans le code à ne pas reprendre |
| `strip_file_prefixes` | Préfixes retirés du nom de fichier pour former la catégorie de la clé (`PWExport.lua` → `…/Export/…`) |

Toutes les clés sont facultatives. Une expression régulière invalide est signalée puis ignorée, sans bloquer l'extraction. Un exemple complet se trouve dans [`doc/examples/.i18n_kit.json`](../examples/.i18n_kit.json).

> **Note** : une règle trop large rend une chaîne légitime non traduisible, sans que personne ne le remarque. Mieux vaut un motif précis qu'un filet trop grand.

### Textes à vérifier

Un texte affiché n'est pas toujours facile à reconnaître. `title = "Export"` l'est à coup sûr ; `return "Upload failed"` ou `addRow("Server:", value)` peut-être, peut-être pas. Plutôt que de deviner, ***Extractor*** range chaque chaîne du code (hors `LOC`, commentaires et journaux) dans l'une de trois cases :

```
          chaîne du code Lua
                  │
     ┌────────────┼──────────────────────┐
     ▼            ▼                      ▼
  EXTRAITE     IGNORÉE              À VÉRIFIER
  contexte     technique,           tout le reste :
  sûr, règle   comparaison,         listée, jamais
  du plugin    require, index…      remplacée d'office
```

| Case | Exemples | Ce qui se passe |
| --- | --- | --- |
| Extraite | `title = "…"`, `LrDialogs.message(…)`, `progressScope:setCaption("…")`, nom d'action de `withWriteAccessDo("…", …)`, `synopsis = "…"` | Remplacée par un appel `LOC` |
| Ignorée | `x == "ok"`, `require("x")`, `t["clé"]`, `LrPathUtils.child(dir, "a.txt")`, identifiants | Rien |
| À vérifier | `return "…"`, `local msg = "…"`, `table.insert(t, "…")`, `string.format("…", n)`, fonctions maison | Listée, **laissée telle quelle** |

Tant qu'il reste des textes à vérifier, l'outil le dit : avertissement en fin d'extraction, section « À VÉRIFIER » en tête de `extraction_report.txt`, fichier `to_review.json` dans la session, compteur dans l'interface graphique.

**Le parcours dans l'interface graphique** : le tableau de bord numérote quatre étapes. **1 Préparer** (une fois) extrait les textes reconnus sans aide. **2 Trier** vous soumet les cas incertains : selon la façon dont le code est écrit, une même expression est tantôt affichée à l'écran, tantôt purement technique, et une décision humaine reste nécessaire. **3 Mettre à jour** fait entrer dans le plugin les textes triés « à traduire ». **4 Traduire** ouvre l'éditeur. Tant que des textes sont à trier ou attendent « Mettre à jour », les tuiles, la page de tri et l'éditeur le disent : le pourcentage d'une langue ne les compte pas encore. Chaque écran rappelle ce parcours en haut de page : l'étape en cours, ✓ quand il n'y a plus rien à y faire, le nombre de textes restants, à quoi sert l'écran et ce qui vient ensuite. Un clic sur une étape l'ouvre. Quand le tri est fini, « Mettre à jour et traduire › » enchaîne les étapes 3 et 4 en un clic : le plugin est mis à jour, avec sauvegarde, puis l'éditeur s'ouvre et propose d'annuler. La confirmation habituelle revient si des textes déjà traduits ont changé. Les outils avancés, hors parcours, indiquent leur effet sur le plugin. Si le plugin a déjà été préparé mais que ses fichiers de traduction sont absents, un avertissement donne le nom de la branche Git du dossier : vérifiez-la avant de trier ou de préparer.

**Trancher dans l'interface graphique** : la tuile « Trier » ouvre la page, un tableau unique comme dans un tableur. L'endroit `fichier:ligne` d'un texte ouvre le fichier entier dans le lecteur de code, le même que dans l'éditeur de traduction. La barre est en deux zones nommées, **Filtrer** et **Actions**, comme dans l'éditeur de traduction. L'aller-retour avec une IA ne se fait pas ici : il a lieu une seule fois, à la fin, dans l'éditeur de traduction. Une ligne par texte distinct ; colonnes Texte, Fonction (celle qui reçoit le texte), Endroit (le premier, « +N autre(s) endroit(s) ») et Décision.

| Outil | Usage |
| --- | --- |
| Recherche | Texte, fichier ou fonction |
| Filtres | Décision (À décider par défaut, À traduire, À ne pas traduire, Toutes), Fichier, Fonction |
| Tri | Clic sur l'en-tête Texte, Fonction, Endroit ou Décision ; un second clic inverse l'ordre |
| Grouper par | Fonction (par défaut), Fichier ou Aucun ; chaque groupe se replie |
| Décision par ligne | **–** (à décider) / **Traduire** / **Non** ; « code » déplie les endroits et le code autour |
| Règle de fonction | Regroupé par fonction, l'en-tête du groupe propose **Ne jamais traduire (n)** ou **Toujours traduire (n)** : tous ses textes d'un coup, y compris ceux à venir. Pour une fonction du plugin, « Ne jamais traduire » est mis en avant, et l'en-tête montre « affiché (fichier:ligne) » quand l'outil a trouvé où la fonction affiche le texte ; pour `string.format`, `table.insert` ou le SDK, aucun bouton n'est mis en avant (une règle y viserait de nombreux vrais messages) |
| Sélection | Cases à cocher (celle de l'en-tête coche les lignes affichées), puis Traduire, Ne pas traduire ou Revenir à « à décider » |
| Décision par défaut | « Pour les N textes non tranchés affichés : Ne pas traduire / Traduire, Appliquer », après confirmation ; « Ne pas traduire » est proposé d'abord, par prudence ; les exceptions se corrigent ensuite ligne par ligne |
| Règles (n) | Les règles de fonction et de propriété en place, chacune annulable |

Une ligne décidée reste à sa place, grisée, jusqu'au prochain changement de filtre ; la page ne défile pas. Le bandeau du haut rappelle la dernière action avec **Annuler**, qui remet exactement l'état d'avant. Une décision de texte vaut pour chaque fichier où il apparaît ; elle l'emporte sur la règle de sa fonction pour ce texte-là. Un texte « Traduire » est remplacé au prochain « Préparer » ou « Mettre à jour ».

Raccourcis clavier (hors champ de saisie ; `?` ou le bouton « Raccourcis clavier » affiche l'aide) :

| Touche | Effet |
| --- | --- |
| ↑ ↓ (ou k j) | Ligne précédente / suivante |
| T | Traduire, puis ligne suivante |
| N | Ne pas traduire, puis ligne suivante |
| Suppr ou 0 | Remettre à décider |
| Espace | Cocher / décocher la ligne |
| Entrée | Déplier / replier les endroits et le code |
| / | Aller à la recherche |
| ? | Afficher / masquer l'aide |

**Écartés d'office** : un texte qui serait à vérifier mais qui ne peut pas être affiché n'arrive pas dans la liste. Quatre sortes de preuves :

- sa forme : format sans mot (`%.1f`, `%%%02X`, format de date `%Y-%m-%d %H:%M`), identifiant avec `_` (`LR_size_maxWidth`), chemin ou gabarit d'adresse (`C:/Program Files/…`, `%s/picture.php?/%s`), type de fichier (`video/mp4`), ligne de commande (` --log-file "`, ` 2>nul`, `winget install …`), gabarit (`{{title}}`, `<nil>`), ordre de tri SQL (`rank ASC`) ;
- un argument d'une fonction système de Lua (`os.date`, `os.getenv`, `io.open`…) ;
- la fonction du plugin qui le reçoit : l'outil lit sa définition et suit l'argument ; s'il ne sert qu'au journal (`log:info`…), qu'à une comparaison (`value == mode`) ou à rien, le texte est écarté. La fonction est retrouvée par son nom exact (`utils.handleError`) ; un appel par `self:` ou par un alias laisse le texte à vérifier ;
- ce que le code fait de la variable ou du champ qui porte le texte : il est **recherché** dans une réponse (`local msg = "Comments are disabled"` puis `string.find(reponse, msg)`), **comparé mot pour mot** (`r.state = "Not connected"` puis `r.state == "Not connected"`), ou n'est écrit que dans le journal. Traduire un texte recherché ou comparé casserait le plugin : il est écarté même s'il est aussi affiché, et même dans un contexte reconnu (`label =`, `statusMsg =`…).

Un argument seulement rangé dans un champ (`callStatus.statusMsg = msg`) n'est pas une preuve d'affichage : la page l'indique (« affichage non prouvé ») et laisse le texte à vérifier. Les fonctions de Lua (`string.format`, `table.insert`…) n'ont pas de bouton « Toujours / Ne jamais traduire » : elles reçoivent à la fois des messages et des valeurs techniques, leurs textes se décident un par un.

La page annonce leur nombre sous l'introduction, et le filtre Décision « Écartés d'office » les montre, grisés, avec leur raison (« argument de PiwigoAPI.withTokenRetry : journal seulement (PiwigoAPI.lua:2441) »). **Traduire** sur une de ces lignes rattrape une erreur : la décision l'emporte sur l'écart. Le rapport d'extraction les liste aussi (section « ÉCARTÉS D'OFFICE »).

**Trancher à la main** : les décisions vivent dans le même `.i18n_kit.json`, lu par la console comme par l'interface graphique.

```json
{
  "display_functions": { "mkInfoRow": [1], "utils.handleError": [1] },
  "display_properties": ["hint"],
  "review": {
    "translate": [ { "file": "vtk_ui.lua", "text": "Encoding Settings" } ],
    "ignore":    [ { "file": "PiwigoAPI.lua", "text": "rank ASC" }, { "text": "Accept" } ]
  }
}
```

| Clé | Effet |
| --- | --- |
| `display_functions` | Fonction → rangs des arguments affichés, comptés à partir de 0 avec tous les arguments écrits : dans `mkInfoRow(f, "Version")`, le texte est l'argument `1`. Un nom sans `.` ni `:` vaut aussi pour `self:mkInfoRow` |
| `ignore_functions` | Même forme : arguments jamais affichés. Le nom est comparé tel quel : `addRow` ne vise pas `ui.addRow`. L'emporte sur `display_functions` pour un même argument, pas sur une décision `review.translate` |
| `display_properties` | Propriétés dont la valeur est affichée (`hint = "…"`) |
| `review.translate` | Textes à extraire : `text` est le texte tel qu'affiché, `file` (facultatif) le fichier relatif au plugin |
| `review.ignore` | Textes à ne jamais extraire, même dans un contexte sûr |

> **Note** : une décision est liée au texte, pas au numéro de ligne : elle survit aux modifications du code. Revers de la médaille, un même texte dans un même fichier ne reçoit qu'une décision.

---

## 🛠️ Installation du toolkit

### Prérequis
- Python 3.10+
- Un plugin Adobe Lightroom Classic (`.lua`)
- Windows, Linux ou macOS

### Installation
```bash
git clone https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit.git
cd Adobe_Lightroom_Translation_Plugins_Kit
python LocalizationToolKit.py
```

**Aucune dépendance externe requise** (uniquement la bibliothèque standard Python).

---

## ❓ FAQ

### Dois-je traduire toutes les clés d'un coup ?
**Non.** Le SDK Lightroom utilise un système de fallback : si une clé manque, la valeur par défaut (hardcodée) s'affiche. Vous pouvez traduire progressivement.

### Lightroom n'affiche pas mes traductions
Vérifiez :
1. Le fichier `TranslatedStrings_xx.txt` est à la racine du plugin
2. Le nom correspond à votre langue système (ex: `TranslatedStrings_fr.txt` pour français)
3. Le module est **activé** dans le Gestionnaire de modules externes (un module désactivé peut s'afficher entièrement en anglais)
4. Après l'avoir activé, Lightroom a été **quitté complètement** puis rouvert : « Charger de nouveau le module ext. » ne suffit pas
5. Les clés du fichier correspondent au code (recherche dans les `.lua`)

### Puis-je éditer manuellement les fichiers ?
**Oui !** Les fichiers `TranslatedStrings_xx.txt` sont du texte pur. Éditez-les avec n'importe quel éditeur.

### Le dossier temporaire prend de la place
Les backups de ***Applicator*** peuvent être volumineuses. Vous pouvez :
- Le supprimer via `[Option 5] Supprimer` ou manuellement
- L'exclure de Git en ajoutant `__i18n_tmp__/` dans `.gitignore`
- Il sera recréé automatiquement au besoin

### Comment contribuer ou signaler un bug du toolkit ?
Utilisez les [GitHub Issues](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/issues).

---

## 🎨 Outils complémentaires (***Tools***)

### Restore (Option 4)
Restaure les fichiers `.lua` originaux mis de coté avant une modification par ***Applicator***.
Les backups sont créés automatiquement avant toute modification.

### Delete temp dir (Option 5)
Supprime `__i18n_tmp__/` pour libérer de l'espace.
Recommandé après chaque version majeure du toolkit.

---

## 📚 Centre de cocumentation enrivhie

### Guides par profil

| Vous êtes... | Commencez par... |
|--------------|------------------|
| Développeur d'un plugin LrC | [Guide Installation](./dev/01_Installation.md) |
| Développeur en maintenance | [Guide Maintenance](./dev/02_Maintenance.md) |
| Développeur avancé | [Workflows avancés](./dev/03_Avance.md) |
| Traducteur débutant | [Contributeur simple](./trad/01_Contributeur_simple.md) |
| Traducteur autonome | [Contributeur débrouillard](./trad/02_Contributeur_debrouillard.md) |
| Traducteur professionnel | [Contributeur pro](./trad/03_Contributeur_pro.md) |

### Documentation technique des outils

Pour approfondir chaque outil :
- ***[Extractor](../../1_Extractor/__doc/fr/Lisez-moi.md)*** — Extraction des chaînes
- ***[Applicator](../../2_Applicator/__doc/fr/Lisez-moi.md)*** — Application des clés LOC()
- ***[Translator](../../3_Translator/__doc/fr/Lisez-moi.md)*** — Gestion des traductions
- ***[Tools](../../9_Tools/__doc/fr/Lisez-moi.md)*** — Utilitaires (restauration, nettoyage)

---

## 🔗 Ressources externes

- [SDK Adobe Lightroom Classic](https://developer.adobe.com/console)
- [Format de localisation SDK](https://developer.adobe.com/console/servicesandapis)
- [Guide des Pull Requests GitHub](https://docs.github.com/en/pull-requests)

**Besoin d'aide ?** Consultez la documentation technique ou ouvrez une [issue GitHub](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/issues).

---

## 👏 Crédits

**Développé par Julien MOREAU** avec l'aide de **Claude (Anthropic)**.

Né d'un besoin personnel, ce projet a été créé sans connaissances techniques approfondies, grâce à l'assistance de Claude. Il est désormais un outil performant pour la communauté des développeurs de plugins Lightroom.

Les contributions sont bienvenues et les retours encouragés !

**Mes outils** : Windows11 | VScode + extensions

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *Lisez-moi.md* | **Version** | 3.1 |
| **Type** | Présentation - Vue globale | **Langue** | FR - *[EN](README.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-08 |
| **Licence** | [MIT](../../LICENSE) | | |
