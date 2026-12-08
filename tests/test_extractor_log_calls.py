"""Tests des appels de log dans l'Extractor (points différés des vagues 2026-11).

Reconnaissance (`logger:`, sucre table ou chaîne des fonctions `logInfo`…),
appels de log multi-lignes, effacement avant les blocs UI multi-lignes et
contenu de ligne affiché (ligne source, pas la ligne aux zones effacées).
"""

import os

from tools.applicator.main import process_plugin_directory
from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.main import run_extraction
from tools.extractor.utils import log_call_spans


def _plugin_with(tmp_path, source: str) -> str:
    plugin = tmp_path / "p.lrplugin"
    plugin.mkdir(parents=True)
    (plugin / "PWExport.lua").write_text(source, encoding="utf-8")
    return str(plugin)


def _extract(plugin_dir, ignore_log=True):
    extractor = LocalizableStringExtractor(plugin_dir, prefix="$$$/Test", ignore_log=ignore_log)
    extractor.extract_all()
    return extractor


def _texts(plugin_dir):
    return [e.base_text for e in _extract(plugin_dir).extracted]


def _run_pipeline(plugin_dir) -> str:
    """Extraction puis application ; renvoie le PWExport.lua obtenu."""
    run_extraction(plugin_dir, "", "$$$/Test", "en", [], 3, True, silent=True)
    process_plugin_directory(plugin_dir, dry_run=False, create_backup=False, silent=True)
    with open(os.path.join(plugin_dir, "PWExport.lua"), encoding="utf-8") as f:
        return f.read()


# --- a) Reconnaissance des appels de log ----------------------------------------
# « title = » dans l'argument du log : sans reconnaissance du log, la ligne
# passerait pour un libellé UI et son littéral serait extrait.

def test_logger_colon_call_ignored(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'logger:info("title = Export done")\n'
        'logger:trace "title = Export done"\n'
    ))
    extractor = _extract(plugin)
    assert extractor.extracted == []
    assert extractor.stats.log_lines_ignored == 2


def test_log_function_table_sugar_ignored(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'logInfo{ "title = Export done" }\n'
        'logInfo "title = Export done"\n'
        "logWarn 'title = Export done'\n"
        'logDebug { title = "Export done" }\n'
    ))
    extractor = _extract(plugin)
    assert extractor.extracted == []
    assert extractor.stats.log_lines_ignored == 4


def test_non_log_identifiers_not_matched(tmp_path):
    source = (
        'title = catalog:getName() .. "Export photos"\n'
        'local t = { title = dialog("Dialog label") }\n'
        'local u = { title = blogInfo("Blog label") }\n'
        'local v = { logo = 1, title = "Logo label" }\n'
        'local w = { title = logInfoText, label = "Plain label" }\n'
    )
    plugin = _plugin_with(tmp_path, source)
    extractor = _extract(plugin)
    assert [e.base_text for e in extractor.extracted] == [
        "Export photos", "Dialog label", "Blog label", "Logo label", "Plain label"]
    assert extractor.stats.log_lines_ignored == 0
    # Même résultat que sans l'option « ignorer les logs »
    assert [e.base_text for e in _extract(plugin, ignore_log=False).extracted] == \
        [e.base_text for e in extractor.extracted]


def test_log_call_spans_new_forms():
    line = 'logger:info("a"); x = 1'
    assert log_call_spans(line) == ([(11, 16)], None)
    line = 'logInfo{ "a" }; x = 1'
    assert log_call_spans(line) == ([(7, 14)], None)
    line = 'logInfo "a"; x = 1'
    assert log_call_spans(line) == ([(8, 11)], None)
    assert log_call_spans('x = catalog:getName("a")') == ([], None)
    assert log_call_spans('x = dialog("a") .. blogInfo("b") .. logo') == ([], None)


def test_log_call_spans_carries_open_call():
    spans, open_call = log_call_spans('log:info("a", f(\n')
    assert spans == [(8, 16)]
    assert open_call == ('(', 2)
    # Ligne intermédiaire : tout est effacé, l'appel reste ouvert
    assert log_call_spans('  "b", "c",\n', open_call) == ([(0, 11)], ('(', 2))
    # Ligne de fermeture : effacée jusqu'au délimiteur fermant de même profondeur
    line = '  ")" )) title = "X"'
    assert log_call_spans(line, open_call) == ([(0, line.index("))") + 2)], None)
    # Accolades ; un nouvel appel de log sur la ligne de fermeture est reconnu
    line = '} log:info("y")'
    assert log_call_spans(line, ('{', 1)) == ([(0, 1), (10, 15)], None)
    assert log_call_spans('}, logInfo{', ('{', 1)) == ([(0, 1), (10, 11)], ('{', 1))


# --- b) Appels de log multi-lignes ----------------------------------------------

def test_multiline_log_table_call_ignored(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'log:info{\n'
        '  title = "Export photos",\n'
        '  details = { label = "Nested" },\n'
        '}\n'
    ))
    assert _texts(plugin) == []


def test_multiline_log_paren_call_ignored(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'log:info("a",\n'
        '  title = "Export photos")\n'
    ))
    assert _texts(plugin) == []

    # Dans un bloc UI multi-ligne : seuls les littéraux de l'UI sont extraits
    plugin = _plugin_with(tmp_path / "ui", (
        'LrDialogs.message("Upload failed",\n'
        '  "Check server"); log:info("a",\n'
        '  "Export photos")\n'
    ))
    assert _texts(plugin) == ["Upload failed", "Check server"]


def test_ui_label_after_multiline_log_extracted(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'log:info{\n'
        '  title = "Log only",\n'
        '}\n'
        'local t = { title = "Export photos" }\n'
        'log:warn("a",\n'
        '  "b"); local u = { title = "After close" }\n'
    ))
    entries = _extract(plugin).extracted
    assert [(e.base_text, e.line_num) for e in entries] == [
        ("Export photos", 4), ("After close", 6)]
    # Colonne relative à la ligne source sans indentation
    assert entries[1].column == entries[1].line_content.index('"After close"')


# --- c) Effacement avant le bloc UI multi-ligne ---------------------------------

def test_multiline_ui_block_does_not_point_to_log_literal(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'local r = LrDialogs.presentModalDialog({\n'
        '  log:info("Export photos"),\n'
        '  title = "Export photos",\n'
        '})\n'
    ))
    entries = _extract(plugin).extracted
    assert [(e.base_text, e.line_num) for e in entries] == [("Export photos", 3)]


def test_loc_in_log_arguments_of_multiline_block_not_read(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'local r = LrDialogs.presentModalDialog({\n'
        '  log:info(LOC "$$$/Test/Log/Key=Log text"),\n'
        '  title = LOC "$$$/Test/PWExport/Shown=Shown",\n'
        '})\n'
    ))
    entries = _extract(plugin).extracted
    assert [e.suggested_key for e in entries] == ["$$$/Test/PWExport/Shown"]


def test_multiline_block_replaces_ui_literal_not_log(tmp_path, isolated_config):
    source = (
        'local r = LrDialogs.presentModalDialog({\n'
        '  x = log:info("Export photos"), title = "Export photos",\n'
        '})\n'
    )
    lua = _run_pipeline(_plugin_with(tmp_path, source))
    assert lua == (
        'local r = LrDialogs.presentModalDialog({\n'
        '  x = log:info("Export photos"), '
        'title = LOC "$$$/Test/PWExport/ExportPhotos=Export photos",\n'
        '})\n'
    )


# --- d) Contenu de ligne affiché -------------------------------------------------

def test_line_content_is_source_line(tmp_path):
    plugin = _plugin_with(tmp_path, (
        '  local t = { title = "Single" } -- comment\n'
        '  local u = { title = "With log" }; log:info("x")\n'
        'LrDialogs.message("Export photos", --[[ note ]]\n'
        '  "Second text"); log:info("x") -- end\n'
        'local v = { title = LOC "$$$/Test/PWExport/Kept=Kept" } -- note\n'
    ))
    contents = {e.base_text: e.line_content for e in _extract(plugin).extracted}
    assert contents == {
        "Single": 'local t = { title = "Single" } -- comment',
        "With log": 'local u = { title = "With log" }; log:info("x")',
        "Export photos": 'LrDialogs.message("Export photos", --[[ note ]]',
        "Second text": '"Second text"); log:info("x") -- end',
        "Kept": 'local v = { title = LOC "$$$/Test/PWExport/Kept=Kept" } -- note',
    }


# --- e) Chaînes longues multi-lignes et appel de log jamais refermé ------------
# Le contenu d'une chaîne longue [[…]] / [=*[…]=*] répartie sur plusieurs lignes
# n'est pas du code : ses parenthèses ne comptent pas, ses « title = » non plus.

def test_long_string_paren_in_log_call_does_not_swallow_file(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'logger:info([[Start (\n'
        'details]])\n'
        'f:static_text { title = "Export photos" }\n'
        'f:static_text { title = "Cancel upload" }\n'
    ))
    entries = _extract(plugin).extracted
    assert [(e.base_text, e.line_num) for e in entries] == [
        ("Export photos", 3), ("Cancel upload", 4)]


def test_long_string_text_with_log_call_is_not_code(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'local help = [[\n'
        'Open the log (menu\n'
        ']]\n'
        'f:static_text { title = "Export photos" }\n'
    ))
    assert _texts(plugin) == ["Export photos"]


def test_ui_line_inside_multiline_long_string_not_extracted(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'local help = [==[\n'
        'title = "Inside text"\n'
        ']] title = "Still inside"\n'
        ']==] local t = { title = "Export photos" }\n'
        'local u = t[1] .. a[b[1]] local v = { title = "Cancel upload" }\n'
    ))
    entries = _extract(plugin).extracted
    assert [(e.base_text, e.line_num) for e in entries] == [
        ("Export photos", 4), ("Cancel upload", 5)]
    assert entries[0].column == entries[0].line_content.index('"Export photos"')


def test_unclosed_log_call_at_end_of_file_warns(tmp_path, capsys):
    plugin = _plugin_with(tmp_path, (
        'f:static_text { title = "Export photos" }\n'
        'log:info("x",\n'
        'f:static_text { title = "Cancel upload" }\n'
    ))
    extractor = _extract(plugin)
    assert [e.base_text for e in extractor.extracted] == ["Export photos"]
    out = capsys.readouterr().out
    assert "PWExport.lua" in out
    assert "ligne 2" in out
    assert len(extractor.warnings) == 1


def test_closed_log_call_does_not_warn(tmp_path, capsys):
    plugin = _plugin_with(tmp_path, 'log:info("x",\n  "y")\n')
    extractor = _extract(plugin)
    assert extractor.warnings == []
    assert capsys.readouterr().out == ""
