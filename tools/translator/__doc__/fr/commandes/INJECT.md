# Commande INJECT

📚 **Retour à la documentation principale** : [Translator_fr.md](../Translator_fr.md)

---

## 🎯 Objectif

**INJECT** réinjecte les traductions depuis les fichiers `TRANSLATE_xx.txt` dans les fichiers complets `TranslatedStrings_xx.txt`. Elle gère automatiquement le fallback vers la valeur anglaise pour les clés non traduites.

> Cette commande fait partie du workflow avancé. Elle nécessite d'avoir exécuté **EXTRACT** au préalable.

---

## 📥 Entrées / 📤 Sorties

```mermaid
flowchart LR
    subgraph Input["📂 Entrées"]
        I1["TRANSLATE_fr.txt<br/>(traductions partielles)"]
        I2["TranslatedStrings_fr.txt<br/>(fichier complet existant)"]
        I3["UPDATE_&lt;ref&gt;.json<br/>(pour valeurs EN)"]
    end

    subgraph Process["⚙️ Injection"]
        P["INJECT"]
    end

    subgraph Output["📂 Sortie"]
        O["TranslatedStrings_fr.txt<br/>(mis à jour)"]
    end

    I1 --> P
    I2 --> P
    I3 -.->|"Fallback EN"| P
    P --> O

    style P fill:#9C27B0,color:#fff
```

| Type | Fichiers |
|------|----------|
| **Entrée** | `TRANSLATE_xx.txt` (traductions) |
| **Entrée** | `TranslatedStrings_xx.txt` existant |
| **Entrée** | `UPDATE_<ref>.json` (valeurs EN pour fallback) |
| **Sortie** | `TranslatedStrings_xx.txt` mis à jour |

---

## 🔄 Fonctionnement

### Algorithme d'injection

```mermaid
flowchart TD
    A["Parser TRANSLATE_xx.txt"] --> B["Pour chaque clé"]

    B --> C{"Traduction fournie ?<br/>(après →)"}

    C -->|Oui| D["Utiliser la traduction"]
    C -->|Non/Vide| E["Charger UPDATE_&lt;ref&gt;.json"]
    E --> F["Utiliser valeur EN"]

    D --> G["Fusionner avec fichier existant"]
    F --> G

    G --> H["Créer backup .bak"]
    H --> I["Écrire fichier mis à jour"]
    I --> J["✅ Injection terminée"]

    style J fill:#4CAF50,color:#fff
```

### Mécanisme de fallback

| Situation | Action |
|-----------|--------|
| `[FR] → Bonjour` | Utilise "Bonjour" |
| `[FR] →` (vide) | Utilise valeur EN depuis `UPDATE_<ref>.json` |
| `[FR] → ` (espaces) | Utilise valeur EN |

> **Important** : Le fallback EN garantit que toutes les clés ont une valeur, même non traduite.

---

## 💻 Utilisation

### Mode interactif

```
┌──────────────────────────────────────────────────────────────────┐
│  TRANSLATION MANAGER v1.2.0                                      │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  7. Options avancées → 4. INJECT (optionnel)                     │  ◄── Sélectionner
│     Réinjecte les traductions (EN par défaut si vide)            │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

Le menu propose deux modes :
1. **Fichier unique** : Un `TRANSLATE_xx.txt` vers un `TranslatedStrings_xx.txt`
2. **Batch** : Tous les `TRANSLATE_*.txt` d'un dossier

### Mode CLI

```bash
# Fichier unique
python -m tools.translator.main inject --translate ./TRANSLATE_fr.txt --target ./TranslatedStrings_fr.txt

# Batch (tous les TRANSLATE_*.txt)
python -m tools.translator.main inject --translate-dir ./20260201_151234 --locales ./plugin.lrplugin

# Avec auto-détection (plugin-path)
python -m tools.translator.main inject --plugin-path ./plugin.lrplugin --locales ./plugin.lrplugin

# Spécifier le dossier UPDATE pour fallback EN
python -m tools.translator.main inject --translate-dir ./translations --locales ./plugin.lrplugin --update ./20260201_151234
```

### Options CLI

| Option | Description | Requis |
|--------|-------------|--------|
| `--translate` | Fichier TRANSLATE_xx.txt unique | Mode fichier |
| `--target` | Fichier cible TranslatedStrings_xx.txt | Mode fichier |
| `--translate-dir` | Dossier contenant TRANSLATE_*.txt | Mode batch |
| `--locales` | Dossier des fichiers de langue | Mode batch |
| `--plugin-path` | Auto-détection dossier Translator | ❌ Non |
| `--update` | Dossier UPDATE pour valeurs EN | ❌ Non |

---

## 📋 Exemple de session

### Mode fichier unique

```
INJECT: Réinjecter les traductions
══════════════════════════════════════════════════════

[ATTENTION] Les clés non traduites (→ vide) recevront la valeur EN

Mode:
  1. Injecter un fichier TRANSLATE_xx.txt spécifique
  2. Injecter tous les fichiers TRANSLATE_*.txt d'un dossier

  Choix (1-2): 1

Fichier TRANSLATE_xx.txt:
  > ./20260201_151234/TRANSLATE_fr.txt

Fichier cible TranslatedStrings_xx.txt:
  > ./plugin.lrplugin/TranslatedStrings_fr.txt

Dossier UPDATE (contenant UPDATE_xx.json):
  (Entrée = même dossier que TRANSLATE)
  >

[INFO] Injection en cours...

══════════════════════════════════════════════════════
  RÉSULTAT
══════════════════════════════════════════════════════
  Traductions injectées  : 12
  Valeurs EN par défaut  : 6
  Entrées ignorées       : 0
  Total clés dans fichier: 148

[OK] Fichier mis à jour: ./plugin.lrplugin/TranslatedStrings_fr.txt
  Sauvegardes .bak : 1 fichier(s) dans <plugin>/__i18n_tmp__/3_Translator/20260201_151500/backups
```

### Mode batch

```
INJECT: Réinjecter les traductions
══════════════════════════════════════════════════════

  Choix (1-2): 2

Dossier contenant les fichiers TRANSLATE_*.txt:
  > ./20260201_151234

Répertoire des fichiers de langue (Locales):
  > ./plugin.lrplugin

Dossier UPDATE (contenant UPDATE_xx.json):
  (Entrée = même dossier que TRANSLATE)
  >

[INFO] Injection en cours...

══════════════════════════════════════════════════════
  RÉSULTAT
══════════════════════════════════════════════════════
  [DE] [OK] 8 traduites + 10 EN par défaut
  [FR] [OK] 12 traduites + 6 EN par défaut

[OK] Fichiers mis à jour
  Sauvegardes .bak : 2 fichier(s) dans <plugin>/__i18n_tmp__/3_Translator/20260201_151500/backups
```

---

## 📊 Statistiques retournées

| Métrique | Description |
|----------|-------------|
| **Traductions injectées** | Clés avec traduction fournie |
| **Valeurs EN par défaut** | Clés sans traduction (fallback) |
| **Entrées ignorées** | Clés non traitées (erreurs) |
| **Total clés** | Nombre total dans le fichier final |

---

## ⚠️ Points d'attention

### Backup automatique

Avant chaque modification, le fichier cible est sauvegardé en `.bak`, jamais à côté du fichier :

| Situation | Dossier des `.bak` |
|-----------|--------------------|
| Plugin configuré (menu, ou CLI avec `--plugin-path`) | `<plugin>/__i18n_tmp__/3_Translator/<timestamp>/backups/` |
| Sans plugin (repli) | `__i18n_tmp__/backups/` du dossier du fichier cible, soit `<plugin>/__i18n_tmp__/backups/` pour un `TranslatedStrings_xx.txt` à la racine |

Dans un dossier de session, un `.bak` déjà présent n'est **jamais écrasé** (le premier écrivain gagne). Le dossier de repli, lui, persiste d'une exécution à l'autre : son `.bak` est **écrasé** à chaque INJECT et contient donc l'état du fichier juste avant la dernière opération. Le message affiché donne le nombre de `.bak` réellement écrits par l'opération et le ou les dossiers utilisés (ou « Aucune nouvelle sauvegarde .bak » si, en session, tout était déjà sauvegardé). Le dossier de repli est proposé par [Restore_backup](../../../../toolbox/__doc__/fr/outils/RESTORE_BACKUP.md).

### Fusion intelligente

INJECT **fusionne** les traductions, elle ne remplace pas tout le fichier :
- Les clés existantes sont conservées
- Seules les clés du fichier TRANSLATE sont mises à jour
- Les nouvelles clés sont ajoutées ; une clé nouvelle restée en anglais reçoit le marqueur `[NEW]` (à traduire), retiré au premier INJECT qui lui apporte une traduction

---

## 🔗 Commandes liées

| Commande | Lien | Relation |
|----------|------|----------|
| **EXTRACT** | [EXTRACT.md](EXTRACT.md) | Étape précédente |
| **SYNC** | [SYNC.md](SYNC.md) | Étape suivante |
| **AUTO-SYNC** | [AUTOSYNC.md](AUTOSYNC.md) | Alternative simple |

---

## 📚 Ressources

| Élément | Information |
|---------|-------------|
| Module source | `inject.py` |
| Parser fichier | `parse_translate_file()` |
| Fonction principale | `run_inject()` |
| Fonction batch | `run_inject_from_dir()` |
| Menu interactif | `menu_inject()` |

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *INJECT.md* | **Version** | 1.0 |
| **Type** | Guide utilisateur - Avancé | **Langue** | FR - *[EN](../../en/commands/INJECT.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-02 |
| **Licence** | [MIT](../../../../../LICENSE) | | |
