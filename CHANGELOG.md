# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added
- Extractor: texts the code reads back are auto-ignored, with their reason: a variable searched for in another text (`string.find(reply, disabledMsg)`), a value compared word for word under the same name (`r.state == "Not connected"`), a function argument used as a search text. Translating them would break the plugin, so this also applies in the recognised contexts (`label =`, `statusMsg =`…); a "Translate" decision still wins. A local variable that only goes to the log is auto-ignored too
- GUI: every screen now says where you are and what it is for. A common header shows the four steps (current one, ✓ when nothing is left to do, number of remaining texts, click to open), "Step 3 of 4", the purpose of the screen and what comes next. Tools outside the workflow say so, with their effect on the plugin. A "Continue: … ›" button leads to the next step at the end of an action or of the sorting
- GUI: once the sorting is finished, "Update and translate ›" updates the plugin and opens the editor in one click. The button says what will be written; the usual confirmation comes back if texts already translated have changed or if texts are still to sort, and the editor offers to undo the update
- GUI: a warning when the plugin has already been prepared but its translation files are missing, with the name of the current Git branch: sorting or preparing on the wrong branch would mean starting over

### Changed
- Extractor: a function name followed by a dash at the head of a message (`"PiwigoAPI.getInfos - " .. reason`) is no longer extracted: there is nothing to translate in it
- Extractor: a short word between two values (`n .. " of " .. total`, `size .. " MB"`) is no longer dropped silently by the minimal length: it is extracted in the recognised contexts and listed to review elsewhere. Values without a space (`"rb"`, `"ok"`) and single letters (`" x "`) are still ignored
- Extractor and GUI: an argument stored in a status field (`callStatus.statusMsg = msg`) is no longer presented as "shown"; the page says "display not proven"
- GUI: no "Always / Never translate" button on the functions of the Lua library (`string.format`, `table.insert`…), which receive both messages and technical values
- GUI: on the sorting page, the "Always / Never translate" buttons are aligned on the right; the Prepare tile only says that the plugin is already prepared
- GUI: when a language file has been modified elsewhere, the translation editor says that nothing was written and that what you typed is kept after reloading

### Fixed
- GUI: "Undo (restore)" after an update targets the backup of that update, no longer the first one of the list
- Extractor: the space after a final dash or ellipsis is kept: `"Server unreachable - " .. name` became `LOC "…=Server unreachable" .. " -" .. name`, which glued the value to the dash. Plugins already prepared are not repaired: look for `" -" ..` in the code
- Extractor: a parameter concatenated without a space (`"Error: "..msg`) was not seen as used, and a displayed text could be auto-ignored as "unused"

## [1.3.0] - 2026-12-18

### Added
- Web GUI: a browser interface served only on `127.0.0.1` with a per-session key, started by the new `gui` command (`python LocalizationToolKit.py gui [--no-browser]`, aliases `web` and `8`; port via `TOOLKIT_GUI_PORT`)
- Dashboard with three tiles (Prepare my plugin, Update my translations, Translate) and an Advanced tools area (restore, clean-up, compare versions or languages, add a language, configuration)
- Action flow: analysis and confirmation before anything is written, automatic backup, progress shown as readable steps, summary and undo (restore)
- Translation editor: full-width entries edited in place (key and origin on top, reference and translation side by side, stacked on narrow windows; Escape closes), To do / To review / Changed / All filters, progress bar (with the count of rows to review), validation of a row whose value is already right (Enter or Validate button) and of the displayed rows to review in one go after a confirmation, check of the elements to keep (`%s`, `\n`…), save with automatic backup, undo and detection of a file changed on disk
- Folder explorer to choose the plugin, with a clear message when a folder is not a valid plugin
- Double-click launchers `LocalizationToolKit-GUI.cmd` (Windows) and `LocalizationToolKit-GUI.command` (macOS)
- Terminal menu entry 8 (Graphical interface) and the matching line in `--help`
- English catalog extended to every GUI string (`N_()` marker added to the `xgettext` command and to the test extractor)
- Translation editor: each key shows where it comes from in the Lua code (`file.lua:line`, with the kind of text as a tooltip and a `+N` list when the same text is used in several places), taken from the Extractor sessions
- Source viewer: clicking an origin opens the Lua file in a dialog, with syntax colouring and the key's line centred, flashed then highlighted; ◂ ▸ go through the other places of the same key, the line is searched again when the file has changed since the extraction, and a warning says so when the key is no longer there
- Extractor: every string of the code is now classified as extracted, ignored or **to review**. Texts it cannot classify (returned values, local variables, `table.insert`, `string.format`, home-made functions…) are no longer dropped silently: they are listed in a "TO REVIEW" section of `extraction_report.txt`, in a new `to_review.json` session file, and announced at the end of the extraction (#51)
- Extractor: texts to review that cannot be displayed are auto-ignored, visibly: by their shape (format without words, identifier with `_`, path or address template, file type, command line, template, SQL sort order) or because the plugin function receiving them only logs, compares or does not use the argument (its definition is read, matched by exact name). They are listed with their reason in an "AUTO-IGNORED" section of `extraction_report.txt` and in the GUI; a "Translate" decision recovers one. On PiwigoPublish: 76 of 235 texts to review (#51)
- Extractor: also auto-ignored: date formats (`%Y-%m-%d %H:%M`), arguments of Lua system functions (`os.date`, `os.getenv`, `io.open`…) and install commands (`winget install …`, `brew install …`); a request parameter (`{ name = …, value = … }`, HTTP context) is no longer taken as proof that a function displays its argument (#51)
- GUI: "To review" page safer by default: "Auto-ignored" filter with the reason of each text and Translate to recover it, "Never translate" highlighted on the functions of the plugin (none highlighted on `string.format` / `table.insert`), proof "shown (file:line)" on a function that displays its argument, default decision "Do not translate" (#51)
- Extractor: new safe contexts `progressScope:setCaption("…")`, `synopsis = "…"` and the action name of `withWriteAccessDo` / `withPrivateWriteAccessDo`; arguments of `require`, `import`, `LrPathUtils.*`, `LrFileUtils.*`, `LrHttp.*`, `LrShell.*` and table indexes (`t["key"]`) are never proposed (#51)
- `.i18n_kit.json`: new keys `display_functions`, `display_properties`, `review.translate` and `review.ignore` to declare displayed arguments of home-made functions and record review decisions, per file or for the whole plugin; a "do not translate" decision wins over every safe context (#51)
- GUI: "To review" page and dashboard tile with the pending count. The page is a single spreadsheet-like table, one row per distinct text: search, Decision / File / Function filters, sort by column, grouping by function or file, a – / Translate / No switch per row with the places and surrounding code unfolding below it, multiple selection, a default decision for the undecided texts shown, a rules panel, an undo banner and keyboard shortcuts (↑ ↓, T, N, Del, Space, Enter, /, ?). Grouped by function, a group header decides all the texts passed to that argument at once (always / never translate). Decided rows stay in place, greyed out. The Prepare and Update analyses show the pending count with a link to the page (#51)
- GUI: one workflow instead of two unrelated pages. The dashboard numbers its tiles in the order of the work (1 Prepare, 2 Sort — formerly "To review" —, 3 Update, 4 Translate) and no longer hides work in progress: the texts sorted as "to translate" that have not entered the plugin yet are counted on the Sort and Update tiles, under the language percentages, in a permanent reminder on the sorting page and at the top of the translation editor. The sorting page explains why a human decision is needed, opens the same source viewer as the editor from every `file:line` place, and no longer has an AI export: the AI round trip happens once, at the end, in the translation editor. On both pages the toolbar is split into two named areas, Filter and Actions. The Update tile and its analysis say where the new texts come from (sorting decisions or texts recognised automatically in the code), so their total no longer looks at odds with the number of sorted texts. A tile waiting for a previous step is greyed and says which one (Translate while texts are still to sort or to update, its percentages being provisional; Update while the sorting is not finished). The confirmation card of an action is centred, offers to open the backup folder (also on the summary), and names the languages as those already installed
- `.i18n_kit.json`: new key `ignore_functions`, the never-translate counterpart of `display_functions` (#51)

### Changed
- Extractor: a parenthesis inside a string (`title = "Size (MB"`) no longer opens a multi-line block that swallowed the following lines and extracted their strings as if they were titles; snake_case identifiers with digits (`key_12`, `image_2x`) are skipped as technical (#51)
- Extractor: a lowercase word surrounded by spaces in a concatenation (`name .. " created"`, `" of " .. n .. " images"`) is a sentence fragment and is now extracted; it was skipped as an identifier by the short lowercase word pattern (#51)
- Extractor: `ignore_exact` (default list and plugin rules) is now case-sensitive: `error`, the type argument of `LrDialogs.message`, no longer skips the displayed title `"Error"` (#51)
- Extractor: single-quoted strings are now extracted when they are themselves the displayed value (`title = 'Import Albums'`, arguments of `LrDialogs.*` / `LrErrors.*`); other single-quoted literals (`'left'`, `'string'`) are left alone. The Applicator finds them back through the new `quote` field of `replacements.json`
- Extractor: displayed button labels are translated even when the word is skipped elsewhere (`actionVerb = "Close"`, buttons of `LrDialogs.confirm`)
- Extractor: font names (`<system/bold>`) and the SDK value `< exclude >`, which hides the Cancel button, are never extracted
- Extractor: existing keys are reserved before new ones are generated, and `LOC("…", value)` calls are recognised as existing keys
- Extractor: strings containing `..` (progress messages such as `"Cloning Images..."`) are extracted; Lua patterns (`gsub`, `match`, `gmatch`, `find`) and relative paths are not
- Extractor: the default technical patterns now also skip dotted identifiers (`pwg.images.getInfo`), single-word camelCase identifiers (`vtkGeneratePoster`) and snake_case array parameters (`image_ids[]`), which were extracted as strings to translate. Sentences, labels with spaces and PascalCase words are not affected (#47)

### Fixed
- AUTOSYNC (and the GUI Update action) no longer erases the `[NEW]` / `[NEEDS_REVIEW]` markers that carry each line's state: untranslated keys stay To do and unreviewed AI values stay To review. Only a `[NEW]` above a translated value (not empty, no `[XX] →` prefix, different from the reference) is removed; `[NEEDS_REVIEW]` is never removed automatically. INJECT now marks a new key left at its reference value with `[NEW]`, and drops that marker once the key is translated (#49)
- Translation editor: a key whose reference text changed (its translation replaced by the new reference text) shows as To do with a **Reference changed** badge, instead of To review: it can no longer be approved by the bulk validation of the rows to review (#49)
- Extractor: a string is skipped by its place in the code, whatever its text: the argument of a call without parentheses (`bind "key"`, `require "module"`), whose replacement `bind LOC "..."` is invalid Lua and stopped the plugin from loading; an operand of `==` / `~=`, compared with data; the value of a `value =` field (setting identifier, API parameter, menu item value — only its `title` is shown). The UI context patterns (`message =`, `title =`…) no longer match a `==` comparison
- Tools started directly (`python -m tools.extractor.main`…) no longer stop on `UnicodeEncodeError` in a non-UTF-8 Windows console: their output is written in UTF-8

---

## [1.2.0] - 2026-12-08

### Fixed
- `ConfigManager` no longer overwrites an unreadable `config.local.json` (invalid JSON, non-object root, encoding or I/O error): the change is kept in memory, an error names the file, and the file on disk is left untouched (#35)
- Toolbox (restore backup, delete temp dir) recognised Applicator sessions by substring: any folder whose name contained "applicator" was listed as a session. Sessions are now matched on the exact names created by `core.paths` (`2_Applicator`/`Applicator` then `YYYYMMDD_HHMMSS`), through a single `find_session_dirs` (#36)
- Fallback backups (no session, no plugin path) went to `backups/` next to the target file, i.e. at the plugin root for `TranslatedStrings_xx.txt`; they now go under `<temp_dir>/backups`. Applicator no longer drops `.bak` files next to the source file either (#36)
- Backups made without a session now go to `<plugin>/<temp_dir>/backups/`; a `<plugin>/backups/` folder left by earlier versions is no longer written to, but the restore tool still offers it (#36)
- Configuration menu: when `config.local.json` is unreadable (or cannot be written), the error was followed by a green success message ("Plugin configured…"). `ConfigManager.set()` now reports whether the value was saved, and the menu then says the value applies to the current session only (#35)
- INJECT/SYNC "backups created" messages now give the number of `.bak` files actually created by that operation and the folder really used, relative to the plugin (#36)
- Extractor: non-simple Lua escapes (`\ddd`, `\xXX`, `\u{...}`, `\z`) were kept as-is when unescaped, then their `\` was doubled when re-escaped, so `"Caf\195\169"` became `LOC "…=Caf\\195\\169"`. Decimal byte escapes forming valid UTF-8 are now decoded to real text (`Café`); any other sequence comes back verbatim, and a string that keeps such a sequence is left hard-coded instead of being extracted (#34)
- Extractor: `\xXX` and `\u{...}` escapes are not decoded. Lightroom runs Lua 5.1, where they are unknown escapes (`"\x41"` displays `x41`), so decoding them would change the default text of the `LOC`; a string holding them is left hard-coded (#34)
- Applicator (and the Extractor's `replaced_line` preview and multi-line line lookup) searched `"original_text"` with a raw `find`, which could match inside another literal ending with `\"X\""` or across two literals. The search now only matches whole literals of the line (#34)
- Extractor: a line holding both a log call and a UI label (`log:info("x"); title = "Export"`) was skipped entirely. Only the arguments of the log call are now ignored and the rest of the line is analysed; a log call is no longer detected inside a string (`title = "See log(s)"`). `replacements.json` members carry the literal's `column`, so the Applicator replaces the UI literal even when the log call holds the same text (#34)
- Extractor: a log call taking a table (`log:info{ title = "x" }`) was not recognised as a log call, so its literals were extracted; its argument, up to the matching `}`, is now ignored like a parenthesised one (#34)
- Extractor: the line closing a block comment (`]]`, `]==]`) was skipped entirely, as was a line starting with a block comment closed on the same line (`--[[ x ]] title = "X"`). The code after the closing delimiter is now analysed; strings in a comment that follows the code on the same line (`-- …` or `--[[ …`) are no longer extracted (#34)
- Extractor: a block comment opened and closed in the middle of a line (`f{ title = "A" --[[c]], tooltip = "Export file" }`, `title = --[[ old ]] "Export"`) no longer ends the code of the line: it is skipped and the code after it is analysed; only a block comment still open at the end of the line, or a line comment, ends it (#34)
- Extractor report mixed the escaped form (searched text, original) and the real text (base, value). It now shows a single form, the real text with control characters made visible (`\n`, `\t`); only the key=value section and the Lua code shown as such (line, replacement) stay escaped (#34)
- AUTOSYNC: the dry-run report no longer gets overwritten by the real run's report; they are now written side by side in the session as `application_report_dry_run.txt` and `application_report.txt` (#37)
- AUTOSYNC: declining the confirmation (or closed stdin) now removes the sessions created by that run (Extractor, Applicator, Translator, including the `_original_TranslatedStrings_xx.txt` copy) and lists what was cleaned; sessions that existed before are never touched (#37)
- `process_plugin_directory(..., silent=True)` printed messages when `extraction_dir` was auto-detected or invalid; it now prints nothing and records those errors in `report.errors` (#37)
- AUTOSYNC tests now cover the accepted-confirmation path (Lua modified, both reports present) (#37)
- Launcher: `--yes` / `--dry-run` were silently ignored by commands that do not support them. Each command now declares the options it handles (`extract`: `--yes`; `apply`: `--dry-run`, `--yes`; `autosync`: `--yes`; others: none) and any other option is refused with an error and exit code 2 (#37)
- Applicator menu: re-selecting the current extraction folder was treated as a cancellation and skipped the `replacements.json` check; it is now validated and confirmed like any other selection (#37)
- Translator EXTRACT menu: cancelling the folder selection is now reported (message and pause) before going back to the menu (#37)
- `clear_screen` is now only run on a terminal everywhere (launcher, Extractor, Applicator, Translator menus), through a single `core.cli.clear_screen` also used by the Toolbox (#37)
- COMPARE no longer hard-codes "EN": the CHANGELOG title, value lines, menu texts and docstrings use the configured reference language code (#37)
- INJECT: `parse_translate_file` detected the target line with a hard-coded `→` and `split`, so a reference value starting with `→` (`[EN]  → Next`) was read as a translation. The target line is now recognised from `[XX] →` at the start of the line, using `TRANSLATE_ARROW` (#39)
- `ngettext` fallback for the source language (French) now uses the French rule (singular for 0 and 1, plural for n > 1) instead of `n == 1` (#39)
- Extractor: log calls written as `logger:method(...)`, `logInfo{ ... }` or `logInfo "..."` are now ignored like `log:info(...)`; `catalog:`, `dialog(` and similar identifiers are not mistaken for logs
- Extractor: a log call spanning several lines is ignored up to its closing parenthesis or brace, and the code after it is still analysed; inside a multi-line UI block, a log literal is never chosen as the line of a UI string, and members found in a multi-line block now carry their `column`
- Extractor: the line shown in the report and in `replacements.json` (`original_line`) is the real source line, no longer the line with comments and log arguments blanked out
- Applicator: Lua comments are ignored when locating the literal to replace. A quote or apostrophe inside a comment (including a multi-line block comment) no longer shifts literal detection, and a literal inside a comment is never replaced
- Fallback backups (`<temp_dir>/backups`, used by INJECT, SYNC and the Applicator without a session) persist from one run to the next, so each `.bak` is overwritten with the state just before the latest operation and is counted in the backup message every time; keeping the first one would have made a restore bring back an old state and lose the work done in between. The backup message lists every folder used when backups went to several folders
- AUTOSYNC: cancelling now removes every temporary session it can and warns about any it cannot delete (e.g. a file locked on Windows), instead of stopping at the first failure. A session left half-deleted is renamed `<timestamp>_incomplete` so it is no longer picked as the latest session; if that also fails, the warning asks to delete the folder by hand
- Extractor: a long string `[[…]]` / `[=*[…]=*]` spanning several lines was not recognised, so a parenthesis inside it could leave a log call open and silently blank out the rest of the file. Its content is now skipped like a block comment, by the Extractor and the Applicator (a quote inside it no longer shifts literal detection, a `title = "X"` inside it is not extracted); a log call still open at the end of a file prints a warning with the file and the opening line
- Extractor: in a multi-line block, the same literal on two lines was attached twice to the first line, so only one was replaced. Each occurrence now maps to its own line and column
- Tool sessions started within the same second no longer share a folder: the toolkit waits for the next second instead of reusing an existing timestamped folder
- `ConfigManager.save()` no longer overwrites an unreadable `config.local.json`; the refusal now lives in `save()` itself, so every caller is protected, not just `set()`
- Applicator menu: the output folder was shown as `<plugin>/__i18n_tmp__/Applicator/<timestamp>/`, without the `2_` prefix of the folder actually created; it now uses the real name from `core.paths.TOOL_FOLDER_NAMES`

### Added
- The restore tool offers fallback (`<temp_dir>/backups`) and legacy (`backups/`) backup folders after the Applicator sessions, and restores them in place. Old `.lua.bak` files next to the source files are offered as an extra source ("beside the files") after the others, instead of only when no other source exists; in CLI mode a single source is used directly, and with several the user picks one
- Tests for SYNC from the menu, the `inject` CLI (`from_ref`), existing markers surviving INJECT, `parse_translate_file` guards (target equal to the reference, `[XX] →` without trailing space), malformed `.i18n_kit.json`, INJECT backup content, `isolated_config` covering `ConfigManager`, and the `is_technical_string("error\n")` behaviour (#39)

### Changed
- `--default-plugin` and `--plugin-path` argparse definitions shared by the Extractor, Applicator and Translator moved to `core.cli` (same names, help and defaults) (#37)
- Test suite: assertions that could never fail in the follow-up tests now check the exact output, and the config tests also check the message shown for an unreadable local file
- Embedded help pages (`tools/*/__doc__`) now use the current module names and `python -m tools.<tool>.main` commands, present the update file as `UPDATE_<ref>.json`, document the Applicator `--yes` option, its two reports and the fallback backup folder, and no longer contain broken relative links; `[1.1.0]` gains an Upgrade note on the `Colon` key suffix (#38)

---

## [1.1.0] - 2026-11-08

> **Upgrade note:** `replacements.json` files produced by an Extractor older than 1.1.0
> must be regenerated. Escape handling changed (escaped quotes, block comments), so
> positions and texts recorded by earlier versions no longer match.
>
> **Upgrade note (`Colon` key suffix):** `generate_loc_key` now appends a `Colon` suffix to the
> key of any string ending with `:` (as it already does with `Ellipsis` for `...` and `Question`
> for `?`). `"Name:"` now gets `$$$/<Category>/NameColon` instead of sharing `$$$/<Category>/Name`
> with `"Name"` (whichever came second got a numeric `2`). Re-extracting a plugin extracted with
> an older version therefore changes these keys, and the translations recorded under the old
> keys in `TranslatedStrings_xx.txt` become orphaned. To upgrade: re-extract with the Extractor,
> then run COMPARE (old reference file vs new one) and SYNC for each language: the old keys
> appear as removed and the `...Colon` keys as added, and the added ones must be translated
> again (the old value can be copied over).

### Fixed
- **Critical**: AUTOSYNC was inoperative because file names were corrupted by the automatic i18n pass (#11)
- **Critical**: Applicator generated invalid Lua `_(" ")` for strings with leading/trailing spaces (#12)
- **Critical**: ADD LANGUAGE raised `NameError` (missing `config_loader` imports) (#13)
- SYNC (menu) raised `NameError` on `get_update_filename` (#14)
- CLI `inject` raised `KeyError` `from_en` (the function returns `from_ref`) (#15)
- Residues of the automatic i18n pass: default suffix `"_("`, `[N_(]` prompts, corrupted regexes (#16)
- Backups were flattened by file name: collisions, and restoration to the plugin root for `.lua` files in subfolders (#17)
- `ConfigManager` wrote settings into the versioned `config.json`: they now always go to `config.local.json` (created if absent); personal path and Piwigo prefix removed from the defaults (#18)
- COMPARE ignored the configured reference language (`UPDATE_en.json` / `TranslatedStrings_en.txt` were hard-coded) (#19)
- Surgical update of TranslatedStrings: "removed" keys were kept, regexes were not escaped, sections were inconsistent (#20)
- `TRANSLATE_xx.txt` format: translatable markers and parser are no longer hard-coded to `[EN]` / `[EN APRÈS]`, so INJECT works with any UI language or reference language; a raw `"` typed in a translation is escaped instead of producing an unreadable line (#21)
- Extractor: escaped quotes `\"` were split incorrectly and `--[[ ]]` block comments were not ignored (#22)
- Language detection no longer relies on the deprecated `locale.getdefaultlocale()` and no longer silently falls back to EN (#23)
- `pyproject.toml` declared Python >= 3.7 while the code requires 3.10; the non-functional pip entry point was removed (#24)
- Wrong and contradictory references in help texts, docstrings, `epilog`s and the generated `CHANGELOG.txt` (`Translator_main.py`, `common.paths`...), contradictory version numbers, and missing i18n scripts in `CONTRIBUTING.md` (#31)
- Robustness: plugin-relative paths computed with `relpath` (case-insensitive on Windows) instead of `str.replace`, exact tool-folder matching merging old and prefixed folders, git repository detected at any depth above the plugin, non-UTF-8 `.lua` files reported by the Applicator instead of aborting the run, invalid config JSON reported, a single shared color instance honouring a failed `SetConsoleMode`, no ANSI animation or screen clearing outside a terminal, `"Export:"` and `"Export"` no longer share a LOC key, SYNC markers re-read through fixed prefixes, and `LocalizationToolKit.py --help` (#32)

### Changed
- AUTOSYNC uses the configured prefix instead of `$$$/Piwigo`, asks for confirmation before the real Applicator run, creates a single backup session whose `.bak` files keep the original content, and names the offending files when the Applicator fails (#25)
- Unified CLI: `apply` no longer forces `--dry-run`, `install` / `addlang` / `autosync` sub-commands added, blocking prompts avoided in scripted mode (#26)
- Piwigo-specific rules moved out of the generic Extractor into an optional per-plugin `.i18n_kit.json` (#27)
- Outputs are no longer written into the toolkit tree, `.bak` files no longer land at the plugin root, and the Translator output folder is consistent with the other tools (#28)
- Single version source: `core.__version__` (`1.1.0`) is used by the banners; `pyproject.toml` and the `.po` header carry the same value, checked by a test (#31)
- Extractor menu displays the real default output path (configured temporary folder and tool folder name) (#31)
- `CONTRIBUTING.md` describes the real gettext workflow (`xgettext`, `msgmerge`, `msgfmt`, `tests/tools/extract_messages.py`); Python 3.10+ stated everywhere; the unused `last_used` key removed from `config.json` and the docs (#24, #31)
- Dead code removed: `paths._extract_tool_prefix`, `engine.print_summary`, `engine._is_already_localized`, `config.UI_PATTERNS`, the flat-structure fallback of the launcher, `models.StringMember` and `models.ExtractedLine` (#31)

### Added
- Complete English catalog (`locale/en`), previously untranslated strings translated, real `ngettext` plural support (#29)
- Test suite on Lua fixtures, static analysis with `ruff` and CI workflow (#30)
- Version consistency and stale-reference tests (`tests/test_version.py`) (#31)

---

## [1.0.0] - 2026-02-04

### Added
- **Extractor**: Scans Lua code and extracts localizable text strings
- **Applicator**: Replaces text with `LOC()` calls while preserving strings
- **Translator**: Synchronizes all language files
  - `extract` - Extract strings from TranslatedStrings files
  - `inject` - Inject translations back
  - `sync` - Synchronize with reference language
  - `autosync` - One-click synchronization
  - `compare` - Compare translation files
  - `addlang` - Add a new language
  - `install` - Install translations in plugin
- **Toolbox**: Utilities
  - Backup restoration
  - Temporary folder cleanup
- **LocalizationToolKit.py**: Unified launcher with interactive menu
- Bilingual documentation (EN/FR)
- Bilingual UI (EN/FR) via gettext
- Configuration persistence (`config.json`)

### Technical
- Python 3.10+
- Zero external dependencies (standard library only)
- Adobe Lightroom SDK compliance

---

*For detailed documentation, see the [README](README.md) or 🇫🇷 [LISEZMOI](LISEZMOI.md).*
