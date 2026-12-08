# INJECT Command

📚 **Back to main documentation**: [Translator_en.md](../Translator_en.md)

---

## 🎯 Objective

**INJECT** reinjects translations from `TRANSLATE_xx.txt` files back into complete `TranslatedStrings_xx.txt` files. It automatically handles fallback to the English value for untranslated keys.

> This command is part of the advanced workflow. It requires running **EXTRACT** beforehand.

---

## 📥 Inputs / 📤 Outputs

```mermaid
flowchart LR
    subgraph Input["📂 Inputs"]
        I1["TRANSLATE_fr.txt<br/>(partial translations)"]
        I2["TranslatedStrings_fr.txt<br/>(existing complete file)"]
        I3["UPDATE_&lt;ref&gt;.json<br/>(for EN values)"]
    end

    subgraph Process["⚙️ Injection"]
        P["INJECT"]
    end

    subgraph Output["📂 Output"]
        O["TranslatedStrings_fr.txt<br/>(updated)"]
    end

    I1 --> P
    I2 --> P
    I3 -.->|"Fallback EN"| P
    P --> O

    style P fill:#9C27B0,color:#fff
```

| Type | Files |
|------|-------|
| **Input** | `TRANSLATE_xx.txt` (translations) |
| **Input** | Existing `TranslatedStrings_xx.txt` |
| **Input** | `UPDATE_<ref>.json` (EN values for fallback) |
| **Output** | Updated `TranslatedStrings_xx.txt` |

---

## 🔄 How It Works

### Injection Algorithm

```mermaid
flowchart TD
    A["Parse TRANSLATE_xx.txt"] --> B["For each key"]

    B --> C{"Translation provided?<br/>(after →)"}

    C -->|Yes| D["Use translation"]
    C -->|No/Empty| E["Load UPDATE_&lt;ref&gt;.json"]
    E --> F["Use EN value"]

    D --> G["Merge with existing file"]
    F --> G

    G --> H["Create .bak backup"]
    H --> I["Write updated file"]
    I --> J["✅ Injection complete"]

    style J fill:#4CAF50,color:#fff
```

### Fallback Mechanism

| Situation | Action |
|-----------|--------|
| `[FR] → Hello` | Uses "Hello" |
| `[FR] →` (empty) | Uses EN value from `UPDATE_<ref>.json` |
| `[FR] → ` (spaces) | Uses EN value |

> **Important**: The EN fallback ensures that all keys have a value, even if untranslated.

---

## 💻 Usage

### Interactive Mode

```
┌──────────────────────────────────────────────────────────────────┐
│  TRANSLATION MANAGER v1.2.0                                      │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  7. Advanced options → 4. INJECT (optional)                      │  ◄── Select
│     Reinject translations (EN by default if empty)               │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

The menu offers two modes:
1. **Single File**: One `TRANSLATE_xx.txt` to one `TranslatedStrings_xx.txt`
2. **Batch**: All `TRANSLATE_*.txt` from a folder

### CLI Mode

```bash
# Single file
python -m tools.translator.main inject --translate ./TRANSLATE_fr.txt --target ./TranslatedStrings_fr.txt

# Batch (all TRANSLATE_*.txt)
python -m tools.translator.main inject --translate-dir ./20260201_151234 --locales ./plugin.lrplugin

# With auto-detection (plugin-path)
python -m tools.translator.main inject --plugin-path ./plugin.lrplugin --locales ./plugin.lrplugin

# Specify UPDATE folder for EN fallback
python -m tools.translator.main inject --translate-dir ./translations --locales ./plugin.lrplugin --update ./20260201_151234
```

### CLI Options

| Option | Description | Required |
|--------|-------------|----------|
| `--translate` | Single TRANSLATE_xx.txt file | File mode |
| `--target` | Target TranslatedStrings_xx.txt file | File mode |
| `--translate-dir` | Folder containing TRANSLATE_*.txt | Batch mode |
| `--locales` | Folder of language files | Batch mode |
| `--plugin-path` | Auto-detection of Translator folder | ❌ No |
| `--update` | UPDATE folder for EN values | ❌ No |

---

## 📋 Example Session

### Single File Mode

```
INJECT: Re-inject translations
══════════════════════════════════════════════════════

[WARNING] Untranslated keys (→ empty) will receive the EN value

Mode:
  1. Inject a specific TRANSLATE_xx.txt file
  2. Inject all TRANSLATE_*.txt files from a folder

  Choice (1-2): 1

TRANSLATE_xx.txt file:
  > ./20260201_151234/TRANSLATE_fr.txt

Target TranslatedStrings_xx.txt file:
  > ./plugin.lrplugin/TranslatedStrings_fr.txt

UPDATE folder (containing UPDATE_xx.json):
  (Enter = same folder as TRANSLATE)
  >

[INFO] Injecting...

══════════════════════════════════════════════════════
  RESULT
══════════════════════════════════════════════════════
  Translations injected   : 12
  Default EN values       : 6
  Entries ignored          : 0
  Total keys in file      : 148

[OK] File updated: ./plugin.lrplugin/TranslatedStrings_fr.txt
  .bak backups: 1 file(s) in <plugin>/__i18n_tmp__/3_Translator/20260201_151500/backups
```

### Batch Mode

```
INJECT: Re-inject translations
══════════════════════════════════════════════════════

  Choice (1-2): 2

Folder containing TRANSLATE_*.txt files:
  > ./20260201_151234

Language files directory (Locales):
  > ./plugin.lrplugin

UPDATE folder (containing UPDATE_xx.json):
  (Enter = same folder as TRANSLATE)
  >

[INFO] Injecting...

══════════════════════════════════════════════════════
  RESULT
══════════════════════════════════════════════════════
  [DE] [OK] 8 translated + 10 EN default
  [FR] [OK] 12 translated + 6 EN default

[OK] Files updated
  .bak backups: 2 file(s) in <plugin>/__i18n_tmp__/3_Translator/20260201_151500/backups
```

---

## 📊 Returned Statistics

| Metric | Description |
|--------|-------------|
| **Translations injected** | Keys with translation provided |
| **Default EN values** | Keys without translation (fallback) |
| **Entries ignored** | Keys not processed (errors) |
| **Total keys** | Total number in final file |

---

## ⚠️ Points of Attention

### Automatic Backup

Before each modification, the target file is backed up as a `.bak`, never next to the file:

| Situation | `.bak` folder |
|-----------|---------------|
| Plugin configured (menu, or CLI with `--plugin-path`) | `<plugin>/__i18n_tmp__/3_Translator/<timestamp>/backups/` |
| No plugin (fallback) | `__i18n_tmp__/backups/` of the target file's folder, i.e. `<plugin>/__i18n_tmp__/backups/` for a `TranslatedStrings_xx.txt` at the plugin root |

In a session folder, an existing `.bak` is **never overwritten** (the first writer wins). The fallback folder, however, persists from one run to the next: its `.bak` is **overwritten** by every INJECT and therefore holds the state of the file just before the last operation. The message shown gives the number of `.bak` files actually written by the operation and the folder(s) used (or "No new .bak backup" when, in a session, everything was already backed up). The fallback folder is offered by [Restore_backup](../../../../toolbox/__doc__/en/tools/RESTORE_BACKUP.md).

### Smart Merging

INJECT **merges** translations, it doesn't replace the whole file:
- Existing keys are preserved
- Only keys from the TRANSLATE file are updated
- New keys are added; a new key left in English gets the `[NEW]` marker (to translate), removed by the first INJECT that brings a translation

---

## 🔗 Related Commands

| Command | Link | Relation |
|---------|------|----------|
| **EXTRACT** | [EXTRACT.md](EXTRACT.md) | Previous step |
| **SYNC** | [SYNC.md](SYNC.md) | Next step |
| **AUTO-SYNC** | [AUTOSYNC.md](AUTOSYNC.md) | Simple alternative |

---

## 📚 Resources

| Element | Information |
|---------|-------------|
| Source module | `inject.py` |
| File parser | `parse_translate_file()` |
| Main function | `run_inject()` |
| Batch function | `run_inject_from_dir()` |
| Interactive menu | `menu_inject()` |

---

| 📜 | Traceability |  |  |
|--|--|--|--|
| **Name** | *INJECT.md* | **Version** | 1.0 |
| **Type** | User Guide - Advanced | **Language** | EN - *[FR](../../fr/commandes/INJECT.md)* |
| **GitHub Project** | [Adobe Lightroom Translation Toolkit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit) | **Date** | 2026-02-02 |
| **License** | Open source | | |
