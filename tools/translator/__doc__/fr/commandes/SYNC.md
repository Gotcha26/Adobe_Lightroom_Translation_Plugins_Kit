# Commande SYNC

📚 **Retour à la documentation principale** : [Translator_fr.md](../Translator_fr.md)

---

## 🎯 Objectif

**SYNC** synchronise un fichier de langue avec le fichier anglais de référence. Elle ajoute les marqueurs `[NEW]` et `[NEEDS_REVIEW]` pour guider les traducteurs.

> C'est la version **manuelle** de la synchronisation. Pour synchroniser tous les fichiers automatiquement, utilisez **AUTO-SYNC**.

---

## 📥 Entrées / 📤 Sorties

```mermaid
flowchart LR
    subgraph Input["📂 Entrées"]
        I1["TranslatedStrings_en.txt<br/>(référence)"]
        I2["TranslatedStrings_fr.txt<br/>(à synchroniser)"]
        I3["UPDATE_&lt;ref&gt;.json<br/>(optionnel)"]
    end

    subgraph Process["⚙️ Synchronisation"]
        P["SYNC"]
    end

    subgraph Output["📂 Sortie"]
        O["TranslatedStrings_fr.txt<br/>(synchronisé avec marqueurs)"]
    end

    I1 --> P
    I2 --> P
    I3 -.->|"Pour marqueurs<br/>[NEEDS_REVIEW]"| P
    P --> O

    style P fill:#00BCD4,color:#fff
```

| Type | Fichiers |
|------|----------|
| **Entrée** | `TranslatedStrings_en.txt` (référence) |
| **Entrée** | `TranslatedStrings_xx.txt` (à synchroniser) |
| **Entrée** | `UPDATE_<ref>.json` (optionnel, pour marqueurs détaillés) |
| **Sortie** | `TranslatedStrings_xx.txt` synchronisé |

---

## 🔄 Fonctionnement

### Algorithme de synchronisation

```mermaid
flowchart TD
    A["Charger EN (référence)"] --> B["Charger XX (à sync)"]
    B --> C["Identifier les différences"]

    C --> D["Clés dans EN mais pas XX"]
    D --> E["→ Ajouter avec valeur EN<br/>+ marqueur [NEW]"]

    C --> F["Clés dans XX mais pas EN"]
    F --> G["→ Supprimer (obsolètes)"]

    C --> H["Clés communes"]
    H --> I{"UPDATE_&lt;ref&gt;.json<br/>fourni ?"}

    I -->|Oui| J{"Clé dans CHANGED ?"}
    J -->|Oui| K["→ Conserver traduction<br/>+ marqueur [NEEDS_REVIEW]"]
    J -->|Non| L["→ Conserver traduction"]

    I -->|Non| L

    E & G & K & L --> N["Créer backup .bak<br/>(sauf s'il existe déjà)"]
    N --> M["Écrire fichier synchronisé"]
    M --> O["✅ Synchronisation terminée"]

    style O fill:#4CAF50,color:#fff
```

### Actions par catégorie

| Situation | Action | Marqueur |
|-----------|--------|----------|
| Clé nouvelle (pas dans XX) | Ajouter avec valeur EN | `[NEW]` |
| Clé modifiée (EN changé) | Conserver traduction | `[NEEDS_REVIEW]` |
| Clé existante | Conserver traduction | Aucun |
| Clé obsolète (pas dans EN) | Supprimer | - |

---

## 💻 Utilisation

### Mode interactif

```
┌──────────────────────────────────────────────────────────────────┐
│  TRANSLATION MANAGER v1.1.0                                      │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  7. Options avancées → 5. SYNC                                   │  ◄── Sélectionner
│     Met à jour les langues avec EN                               │
│     → Ajoute [NEW], marque [NEEDS_REVIEW], supprime obsolètes    │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

Le menu demande :
1. Si vous avez un dossier UPDATE (de COMPARE)
2. Le fichier EN de référence (ou dossier UPDATE)
3. Le répertoire des fichiers de langue

### Mode CLI

```bash
# Avec dossier UPDATE (marqueurs [NEEDS_REVIEW])
python -m tools.translator.main sync --update ./20260201_151234 --locales ./plugin.lrplugin

# Avec fichier EN direct (pas de [NEEDS_REVIEW])
python -m tools.translator.main sync --ref ./TranslatedStrings_en.txt --locales ./plugin.lrplugin

# Avec plugin-path (auto-détection)
python -m tools.translator.main sync --plugin-path ./plugin.lrplugin --locales ./plugin.lrplugin
```

### Options CLI

| Option | Description | Requis |
|--------|-------------|--------|
| `--ref` | Fichier EN de référence | Conditionnel |
| `--update` | Dossier UPDATE (avec `UPDATE_<ref>.json`) | Conditionnel |
| `--plugin-path` | Auto-détection dossier Translator | ❌ Non |
| `--locales` | Répertoire des fichiers de langue | ✅ Oui |

> **Note** : `--ref` OU `--update` OU `--plugin-path` requis.

---

## 📋 Exemple de session

```
SYNC: Synchroniser les langues étrangères
══════════════════════════════════════════════════════

Avez-vous un dossier UPDATE (généré par COMPARE) ?
  (Permet de marquer les clés [NEEDS_REVIEW])
  [O/n]: O

[INFO] Dossier sélectionné: __i18n_tmp__/3_Translator/20260201_151234/

Répertoire des fichiers de langues (Locales):
  (Entrée = même répertoire que la référence)
  > ./plugin.lrplugin

[INFO] Synchronisation en cours...

══════════════════════════════════════════════════════════════════════
RAPPORT DE SYNCHRONISATION
══════════════════════════════════════════════════════════════════════

[DE]
  Clés conservées  : 130
  Clés ajoutées    : 7  [NEW] à traduire
  Clés à réviser   : 1  [NEEDS_REVIEW]
  Clés supprimées  : 2
  Total            : 137
  Nouvelles clés:
    + $$$/Plugin/NewFeature/Description
    + $$$/Plugin/NewFeature/Hint
    + $$$/Plugin/NewFeature/Label
    + $$$/Plugin/NewFeature/Title
    + $$$/Plugin/NewFeature/Tooltip
    ... et 2 autres
  Clés à réviser:
    ? $$$/Plugin/Settings/Help

[FR]
  (même structure)

────────────────────────────────────────────────────────────
TOTAL
────────────────────────────────────────────────────────────
  Langues traitées : 2
  Clés ajoutées    : 14
  Clés à réviser   : 2
  Clés supprimées  : 4

[OK] Fichiers mis à jour
  Sauvegardes .bak : 2 fichier(s) dans <plugin>/__i18n_tmp__/3_Translator/20260201_160000/backups

[INFO] PROCHAINE ÉTAPE:
  Recherchez [NEW] et [NEEDS_REVIEW] dans les fichiers
  pour compléter les traductions.
```

> **Sauvegardes** : chaque fichier de langue existant est sauvegardé avant d'être réécrit, dans `<plugin>/__i18n_tmp__/3_Translator/<timestamp>/backups/` quand un plugin est configuré, sinon dans le dossier de repli `__i18n_tmp__/backups/` du dossier du fichier. En session, un `.bak` déjà présent n'est jamais écrasé (le premier écrivain gagne) ; dans le dossier de repli, qui persiste d'une exécution à l'autre, le `.bak` est écrasé et contient l'état du fichier juste avant la dernière opération. Le message indique le nombre de `.bak` réellement écrits et le ou les dossiers utilisés.

---

## 📁 Format du fichier synchronisé

```
-- =============================================================================
-- Plugin Localization - FR
-- Generated: 2026-02-01 16:00:00
-- Total keys: 145
-- New keys: 15
-- Changed keys: 3
-- Source: SYNC
-- =============================================================================

-- IMPORTANT NOTES FOR TRANSLATORS:
-- 1. DO NOT translate: %s, %d, \n, \\, ...
-- 2. PRESERVE spaces around text
-- 3. Keep punctuation style
-- =============================================================================

-- Dialog
"$$$/Plugin/Dialog/OK=OK"
"$$$/Plugin/Dialog/Cancel=Annuler"
-- [NEW] To translate
"$$$/Plugin/Dialog/NewButton=New Button"
-- [NEEDS_REVIEW] English text was modified
"$$$/Plugin/Settings/Help=Cliquez ici pour obtenir de l'aide"
```

### Signification des marqueurs

| Marqueur | Apparence | Action requise |
|----------|-----------|----------------|
| `-- [NEW] To translate` | Avant la clé | Traduire la valeur (actuellement en EN) |
| `-- [NEEDS_REVIEW] English text was modified` | Avant la clé | Vérifier si la traduction est toujours correcte |

> **Note** : Les marqueurs sont des **commentaires Lua** (`--`), ils n'affectent pas l'affichage dans Lightroom.

---

## 🆚 SYNC vs AUTO-SYNC

| Aspect | SYNC | AUTO-SYNC |
|--------|------|-----------|
| **Fichiers traités** | Tous dans `--locales` | Tous automatiquement |
| **Détection source** | Manuel (`--ref` ou `--update`) | Auto (dernière extraction) |
| **Marqueurs [NEW]** | ✅ Oui (si `--update`) | ❌ Non |
| **[NEEDS_REVIEW]** | ✅ Oui (si `--update`) | ❌ Non |
| **Rapport détaillé** | ✅ Oui | Simplifié |

---

## 🔗 Commandes liées

| Commande | Lien | Relation |
|----------|------|----------|
| **COMPARE** | [COMPARE.md](COMPARE.md) | Génère `UPDATE_<ref>.json` |
| **INJECT** | [INJECT.md](INJECT.md) | Étape précédente (optionnel) |
| **AUTO-SYNC** | [AUTOSYNC.md](AUTOSYNC.md) | Alternative automatique |

---

## 📚 Ressources

| Élément | Information |
|---------|-------------|
| Module source | `sync.py` |
| Fonction principale | `run_sync()` |
| Fonction interne | `_sync_language()` |
| Générateur rapport | `generate_sync_report()` |
| Menu interactif | `menu_sync()` |

---

| 📜 | Traçabilité |  |  |
|--|--|--|--|
| **Nom** | *SYNC.md* | **Version** | 1.0 |
| **Type** | Guide utilisateur - Avancé | **Langue** | FR - *[EN](../../en/commands/SYNC.md)* |
| **Projet GitHub** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-02 |
| **Licence** | [MIT](../../../../../LICENSE) | | |
