[Consulter la version FR (référence) 🇫🇷](LISEZMOI.md)

# Adobe Lightroom Translation Plugins Kit

Make your **Adobe Lightroom Classic** plugin multilingual **in a few clicks, from a local web page**. No command line to learn, no `.po` files, no compilation: the kit extracts your texts, sets up the `LOC()` keys and keeps translations up to date, while staying 100% compliant with the Adobe SDK.

Are you a translator? It also gives you a simple editor to translate a plugin without touching the code.

![Graphical interface dashboard: four numbered tiles](doc/img/gui-dashboard.en.png)

*The dashboard: four numbered steps, in the order of the work.*

> The French version, [`LISEZMOI.md`](LISEZMOI.md), is the reference: this page is its translation.

---

## Get started in 30 seconds

**Requirement**: Python 3.10 or newer. Nothing else to install.

1. [Download the kit](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/archive/refs/heads/main.zip) (or `git clone`) and unzip it.
2. **Double-click** the launcher for your system:

| System | Launcher |
| :---: | --- |
| Windows | `LocalizationToolKit-GUI.cmd` |
| macOS | `LocalizationToolKit-GUI.command` |
| Linux | `python3 LocalizationToolKit.py gui` |

3. A page opens in your browser. Pick your plugin folder, then follow the tiles.

> The page is served only on `127.0.0.1` (your computer, never the network) and protected by a per-session key. Nothing leaves your machine.

---

## The workflow: four tiles, in order

```mermaid
flowchart LR
    A["1. Prepare<br/>(once)"] --> B["2. Sort<br/>(if needed)"]
    B --> C["3. Update<br/>(after each change)"]
    C --> D["4. Translate"]
    D -. "the code changes" .-> C
```

| Step | What it does |
| :---: | --- |
| **1. Prepare** | Analyses your code, extracts the texts it recognises on its own and sets up the `LOC()` calls **while keeping** your original strings. The plugin stays 100% functional, no compilation. |
| **2. Sort** | For uncertain cases (text shown on screen, or a plain technical value?), a table asks you to decide. A human decision is still needed, and it is remembered. |
| **3. Update** | Brings the texts sorted as "to translate" into the plugin and resynchronises the language files with the code. If nothing changed, nothing to do. |
| **4. Translate** | Opens the translation editor for an installed language (or adds one). |

A tile waiting for the previous step is greyed out and says which one: you cannot get lost.

### No surprises

- **Confirmation before writing**: every action starts with an analysis (what will change, where the backup goes) and only runs when you click **Apply**.
- **Automatic backup** before any modification, and one-click **undo**.
- **Readable progress**: plain steps, not a flood of text.
- An **Advanced tools** area covers restore, clean-up, comparisons and configuration.

### The translation editor

One entry per key, with the reference and the translation side by side.

![The translation editor: filters, progress, reference and translation side by side](doc/img/gui-editor.en.png)

*The translation editor, here on a real plugin that is 100% translated.*

- Click the translation to edit it in place; click the origin (`file.lua:line`) to see the Lua code involved.
- **To do / To review / Changed / All** filters and a progress bar.
- Check of the elements to keep (`%s`, `\n`…), save with automatic backup, undo.

---

## Who is this for?

**Lightroom plugin developers**: you code with hardcoded text, the kit handles the rest.
- Automatic extraction of strings and key generation following Adobe SDK conventions.
- Synchronisation of language files with each code update.
- Automatic backups to revert if needed.

> *"I code in English, I run the kit, and boom: my plugin is ready to receive translations in French, German, Spanish..."*

**Translators and contributors**: no need to be a developer.
- Translation files in simple text format, built-in editor.
- Clear instructions for each level of involvement.
- Ability to test your translations immediately.

> *"I received a file, translated the lines, sent it back. Simple."*

## What the kit does not do

- **It does not translate for you**: translation stays human (context matters), even though the editor allows an AI round trip.
- **It does not replace the original language**: the Adobe SDK requires a default string to stay in the `.lua` files.
- **It does not fix your plumbing**, and it won't make you rich either.

---

## The challenge

Internationalising a Lightroom plugin is tedious: dozens (even hundreds) of strings to extract, keys to create and maintain, translation files to resynchronise with every change, and an SDK format that isn't intuitive. As a result, many plugins stay monolingual, for lack of time or suitable tools.

## Under the hood: three tools, one launcher

The graphical interface drives three tools, which can also be used on their own or from the terminal.

| Tool | Role |
| --- | --- |
| ***Extractor*** | Scans your Lua code and extracts the texts |
| ***Applicator*** | Replaces the texts with `LOC()` calls |
| ***Translator*** | Synchronises all language files |

```
       Your Lua code                          Multilingual plugin
      (hardcoded text)                        (ready for translation)
            │                                        ▲
            └──────────►   LocalizationToolKit   ────┘
```

### Prefer the terminal?

The terminal menu and the command line do exactly the same work as the graphical interface:

```bash
python LocalizationToolKit.py        # interactive menu (entry 8 starts the graphical interface)
python LocalizationToolKit.py gui    # graphical interface, [--no-browser] to not open the page
```

Set the interface port with the `TOOLKIT_GUI_PORT` environment variable (a free port is chosen by default).

---

## Going further

[Toolkit overview](doc/en/README.md)

| You are... | Start here... |
| --- | --- |
| Lightroom plugin developer | [Installation Guide](doc/en/dev/01_Dev_Installation.md) |
| Developer in maintenance mode | [Maintenance Guide](doc/en/dev/02_Dev_Maintenance.md) |
| Advanced developer | [Advanced Workflows](doc/en/dev/03_Dev_Advanced.md) |
| Beginner translator | [Simple Contributor](doc/en/trad/01_Simple_Contributor.md) |
| Self-taught translator | [Resourceful Contributor](doc/en/trad/02_Resourceful_Contributor.md) |
| Professional translator | [Professional Contributor](doc/en/trad/03_Professional_Contributor.md) |

Technical documentation of each tool:
[Extractor](tools/extractor/__doc__/en/README.md) · [Applicator](tools/applicator/__doc__/en/README.md) · [Translator](tools/translator/__doc__/en/Translator_en.md) · [Toolbox](tools/toolbox/__doc__/en/README.md)

---

## FAQ

**Do I need to know how to code to use the graphical interface?**
No. You pick a folder, read what will change, and click **Apply**.

**Is my code safe?**
A backup is made before any modification, and every action can be undone. Nothing is written without your confirmation.

**Do I need to install dependencies?**
No: Python 3.10+ and its standard library are enough.

**Does it work without the graphical interface?**
Yes: the terminal menu and the command line remain available and do the same work.

**Which language file format?**
The Adobe SDK's `TranslatedStrings_xx.txt`, in plain text. No `.pot`, `.mo` or `.po`.

---

## Contributing

- **To the kit**: report a bug or suggest an improvement via [GitHub Issues](https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/issues). Pull requests are welcome (see [CONTRIBUTING.md](CONTRIBUTING.md)).
- **To a plugin's translations**: read its documentation, fork, translate, submit a PR, or simply send your translated file to the developer.

## Credits

This project was born from a personal need: making my own Lightroom plugin multilingual without spending hours on it. Thanks to the assistance of **Claude (Anthropic)**, it has become a tool that I hope will be useful to the whole community. Feedback, suggestions and contributions are warmly encouraged!

*Made in France 🇫🇷 with love and sunshine in the south of Drôme Provençale, between Mistral and lavender.*

## License

[MIT](LICENSE)

---

##### Quick links:
| Resource | Link |
|---|---|
| Project | https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit |
| Report an issue | https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit/issues |
| Author | Gotcha (Julien Moreau) — https://julien-moreau.fr |
