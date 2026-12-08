"""Tests des limites de l'Extractor relevées après #32/#22/#12 (#34).

Instructions multiples (log + libellé UI), ligne de fermeture d'un commentaire
bloc, échappements non simples, affichage du rapport, recherche ancrée.
"""

import glob
import os

import pytest

from tools.applicator.main import apply_replacements_to_line, process_plugin_directory
from tools.extractor.engine import LocalizableStringExtractor, MultiLineContext
from tools.extractor.main import run_extraction
from tools.extractor.models import ExtractedString
from tools.extractor.output import OutputGenerator
from tools.extractor.utils import (
    VERBATIM_BACKSLASH, comment_spans, escape_lua_string, find_literal_positions,
    log_call_spans, non_code_spans, unescape_lua_string
)


def _plugin_with(tmp_path, source: str) -> str:
    plugin = tmp_path / "p.lrplugin"
    plugin.mkdir()
    (plugin / "PWExport.lua").write_text(source, encoding="utf-8")
    return str(plugin)


def _extract(plugin_dir):
    extractor = LocalizableStringExtractor(plugin_dir, prefix="$$$/Test")
    extractor.extract_all()
    return extractor


def _run_pipeline(plugin_dir) -> str:
    """Extraction puis application ; renvoie le PWExport.lua obtenu."""
    run_extraction(plugin_dir, "", "$$$/Test", "en", [], 3, True, silent=True)
    process_plugin_directory(plugin_dir, dry_run=False, create_backup=False, silent=True)
    with open(os.path.join(plugin_dir, "PWExport.lua"), encoding="utf-8") as f:
        return f.read()


def _extraction_file(plugin_dir, name) -> str:
    files = glob.glob(os.path.join(plugin_dir, "__i18n_tmp__", "*Extractor", "*", name))
    assert len(files) == 1, files
    with open(files[0], encoding="utf-8") as f:
        return f.read()


def _read_translated_strings(plugin_dir) -> str:
    return _extraction_file(plugin_dir, "TranslatedStrings_en.txt")


# --- Point 3 : échappements non simples ---------------------------------------

@pytest.mark.parametrize("source, real", [
    # Octets UTF-8 en décimal (\ddd), forme courante en Lua 5.1 : « é »
    ("Caf\\195\\169", "Café"),
    # Suite d'octets en UTF-8 invalide : conservée telle quelle, son \ marqué
    # par VERBATIM_BACKSLASH pour ne pas être doublé au ré-échappement
    ("Caf\\251x", "Caf" + VERBATIM_BACKSLASH + "251x"),
    ("Skip \\z  x", "Skip " + VERBATIM_BACKSLASH + "z  x"),
    ("\\65BC", "ABC"),
    ("A\\0B", "A\x00B"),
    # \xXX et \u{...} n'existent pas en Lua 5.1 (celui de Lightroom) : « \x41 »
    # y vaut « x41 ». Jamais décodés, conservés tels quels.
    ("Caf\\xC3\\xA9", "Caf" + VERBATIM_BACKSLASH + "xC3" + VERBATIM_BACKSLASH + "xA9"),
    ("\\x41", VERBATIM_BACKSLASH + "x41"),
    ("\\u{E9}t\\u{E9}", VERBATIM_BACKSLASH + "u{E9}t" + VERBATIM_BACKSLASH + "u{E9}"),
    # Un \xXX coupe une suite d'octets décimaux : \195 seul n'est pas de l'UTF-8
    ("\\195\\xA9", VERBATIM_BACKSLASH + "195" + VERBATIM_BACKSLASH + "xA9"),
])
def test_unescape_decodes_numeric_escapes(source, real):
    assert unescape_lua_string(source) == real


@pytest.mark.parametrize("source, back", [
    # Séquences décodées : ressortent sous une forme de même valeur Lua
    ("Caf\\195\\169", "Café"),
    ("NUL \\0 then 1\\0001", "NUL \\000 then 1\\0001"),
    ('Mixed \\"q\\" \\\\ \\n \\t \\195\\169', 'Mixed \\"q\\" \\\\ \\n \\t é'),
])
def test_unescape_escape_roundtrip_preserves_lua_value(source, back):
    assert escape_lua_string(unescape_lua_string(source)) == back
    assert unescape_lua_string(back) == unescape_lua_string(source)


@pytest.mark.parametrize("source", [
    "Bad \\200 byte", "\\xff\\xfe", "Skip \\z   spaces", "Bad \\q escape",
    "Too big \\300", "Big \\u{7FFFFFFF}", "Code \\u{D800}",
    "Caf\\xC3\\xA9", "Code \\u{48}", "\\x41\\u{E9}",
])
def test_undecoded_sequences_come_back_verbatim(source):
    """Une séquence non décodée ressort identique (\\ jamais doublé devant elle)."""
    assert escape_lua_string(unescape_lua_string(source)) == source


def test_real_backslash_is_still_doubled():
    # Texte réel « C:\200 » (barre oblique réelle) : jamais confondu avec \200
    assert escape_lua_string("C:\\200") == "C:\\\\200"
    assert unescape_lua_string("C:\\\\200") == "C:\\200"


def test_decoded_utf8_string_is_extracted_as_real_text(tmp_path):
    plugin = _plugin_with(tmp_path, 'local t = { title = "Caf\\195\\169 ouvert" }\n')
    entries = _extract(plugin).extracted
    assert [e.base_text for e in entries] == ["Café ouvert"]
    assert entries[0].original_text == "Caf\\195\\169 ouvert"


def test_decimal_escapes_end_to_end(tmp_path, isolated_config):
    plugin = _plugin_with(tmp_path, 'local t = { title = "Caf\\195\\169 ouvert" }\n'
                                    'local u = { title = "Bad \\200 byte here" }\n')
    lua = _run_pipeline(plugin)
    assert 'title = LOC "$$$/Test/PWExport/CafOuvert=Café ouvert"' in lua
    assert 'title = "Bad \\200 byte here"' in lua
    strings = _read_translated_strings(plugin)
    assert '"$$$/Test/PWExport/CafOuvert=Café ouvert"' in strings
    assert "Bad" not in strings


def test_undecodable_string_is_not_extracted(tmp_path):
    # Octet isolé (UTF-8 invalide) : pas représentable dans un fichier texte UTF-8
    plugin = _plugin_with(tmp_path, 'local t = { title = "Bad \\200 byte here" }\n')
    extractor = _extract(plugin)
    assert extractor.extracted == []
    assert extractor.stats.technical_ignored == 1


def test_hex_and_unicode_escapes_are_not_extracted(tmp_path, isolated_config):
    # Lua 5.1 affiche « Cafx41 » et « u{E9}t » : décoder changerait le texte affiché
    plugin = _plugin_with(tmp_path, 'local t = { title = "Caf\\x41 open" }\n'
                                    'local u = { title = "\\u{E9}t\\u{E9} label" }\n')
    extractor = _extract(plugin)
    assert extractor.extracted == []
    assert extractor.stats.technical_ignored == 2
    lua = _run_pipeline(plugin)
    assert lua == ('local t = { title = "Caf\\x41 open" }\n'
                   'local u = { title = "\\u{E9}t\\u{E9} label" }\n')


# --- Point 5 : recherche ancrée sur des littéraux entiers ----------------------

# "Open \"Export\"" se termine par \"Export\"" : un find brut de "Export\""
# (membre `Export\"`, texte réel « Export" ») tombe au milieu de ce littéral.
_TAIL_LINE = 'local t = { title = "Open \\"Export\\"", tooltip = "Export\\"" }'
_TAIL_MEMBER = {"original_text": 'Export\\"', "base_text": 'Export"', "loc_key": "$$$/T/E"}


def test_find_literal_positions_is_anchored():
    assert find_literal_positions(_TAIL_LINE, 'Export\\"') == [_TAIL_LINE.index('"Export\\"" }')]
    # Entre la fin d'un littéral et le début du suivant : pas un littéral
    assert find_literal_positions('t = {"a", "b"}', ', ') == []
    assert find_literal_positions('t = {"a", ", "}', ', ') == [10]
    # Un littéral entre apostrophes n'est pas une chaîne entre guillemets doubles
    assert find_literal_positions("s = '\"Export\"'", "Export") == []


def test_applicator_replaces_whole_literal_only():
    result, applied = apply_replacements_to_line(_TAIL_LINE, [_TAIL_MEMBER])
    assert applied == [_TAIL_MEMBER]
    assert result == 'local t = { title = "Open \\"Export\\"", tooltip = LOC "$$$/T/E=Export\\"" }'


def test_applicator_ignores_gap_between_literals():
    member = {"original_text": ", ", "base_text": ", ", "loc_key": "$$$/T/C"}
    result, applied = apply_replacements_to_line('t = {"a", "b"}', [member])
    assert (result, applied) == ('t = {"a", "b"}', [])


def test_build_replaced_line_is_anchored():
    # Littéral visé en premier : un rfind brut tomberait dans le second littéral
    line = 'local t = { tooltip = "Export\\"", title = "Open \\"Export\\"" }'
    entry = ExtractedString(
        original_text='Export\\"', clean_text='Export"', base_text='Export"',
        file_path="PWExport.lua", file_name="PWExport.lua", line_num=1,
        line_content=line, pattern_name="tooltip", suggested_key="$$$/T/E")
    replaced = OutputGenerator("", "$$$/T", silent=True)._build_replaced_line(line, [entry])
    assert replaced == 'local t = { tooltip = LOC "$$$/T/E=Export\\"", title = "Open \\"Export\\"" }'


def test_multiline_find_line_for_string_is_anchored():
    ctx = MultiLineContext()
    ctx.start("LrDialogs.message", 10, 'LrDialogs.message("Open \\"Export\\"",')
    ctx.add_line(11, '  "Export\\"")')
    assert ctx.find_line_for_string('Export\\"') == 11


def test_multiline_find_line_for_string_nth_occurrence():
    ctx = MultiLineContext()
    ctx.start("LrDialogs.message", 10, 'LrDialogs.message(')
    ctx.add_line(11, '  "Cancel upload", "Cancel upload",')
    ctx.add_line(12, '  "Cancel upload")')
    assert ctx.find_line_for_string('Cancel upload') == 11
    assert ctx.find_literal_occurrence('Cancel upload', 1) == (11, 19)
    assert ctx.find_literal_occurrence('Cancel upload', 2) == (12, 2)
    assert ctx.find_line_for_string('Cancel upload', 2) == 12
    # Occurrence introuvable : première ligne du bloc, colonne inconnue
    assert ctx.find_literal_occurrence('Cancel upload', 3) == (10, None)


_SAME_LITERAL_TWICE = (
    'LrDialogs.message(\n'
    '    "Cancel upload",\n'
    '    "Cancel upload",\n'
    '    "info")\n'
)


def test_same_literal_on_two_lines_of_a_block(tmp_path):
    plugin = _plugin_with(tmp_path, _SAME_LITERAL_TWICE)
    entries = _extract(plugin).extracted
    assert [(e.base_text, e.line_num, e.column) for e in entries] == [
        ("Cancel upload", 2, 0), ("Cancel upload", 3, 0)]


def test_same_literal_twice_on_one_line_of_a_block(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'LrDialogs.message(\n'
        '    "Cancel upload", "Cancel upload",\n'
        '    "info")\n'
    ))
    entries = _extract(plugin).extracted
    assert [(e.line_num, e.column) for e in entries] == [(2, 0), (2, 17)]


def test_same_literal_on_two_lines_of_a_block_end_to_end(tmp_path, isolated_config):
    lua = _run_pipeline(_plugin_with(tmp_path, _SAME_LITERAL_TWICE))
    loc = 'LOC "$$$/Test/PWExport/CancelUpload=Cancel upload"'
    assert lua == (
        'LrDialogs.message(\n'
        f'    {loc},\n'
        f'    {loc},\n'
        '    "info")\n'
    )


def test_anchored_search_end_to_end(tmp_path, isolated_config):
    plugin = _plugin_with(tmp_path, _TAIL_LINE + "\n")
    lua = _run_pipeline(plugin)
    assert lua == ('local t = { title = LOC "$$$/Test/PWExport/OpenExport=Open \\"Export\\"", '
                   'tooltip = LOC "$$$/Test/PWExport/Export=Export\\"" }\n')


# --- Point 1 : appel de log + libellé UI sur la même ligne ----------------------

def test_log_call_spans():
    line = 'log:info("Starting export"); title = "Export file"'
    assert log_call_spans(line) == ([(8, line.index(";"))], None)
    assert log_call_spans('logInfo("a", f("b")) x = "c"') == ([(7, 20)], None)
    # Appel sans parenthèses (sucre Lua) : seul le littéral est l'argument
    line = 'log:trace "Some message"; title = "Shown"'
    assert log_call_spans(line) == ([(10, 24)], None)
    # « log( » à l'intérieur d'une chaîne n'est pas un appel de log
    assert log_call_spans('title = "See log(s) here"') == ([], None)
    # Appel non fermé sur la ligne : jusqu'à la fin de la ligne, resté ouvert
    assert log_call_spans('log("a", "b"') == ([(3, 12)], ('(', 1))


def test_log_and_ui_literal_on_same_line(tmp_path, isolated_config):
    plugin = _plugin_with(tmp_path, 'log:info("Starting export"); title = "Export file"\n')
    extractor = _extract(plugin)
    assert [e.base_text for e in extractor.extracted] == ["Export file"]
    assert extractor.stats.log_lines_ignored == 1
    lua = _run_pipeline(plugin)
    assert lua == 'log:info("Starting export"); title = LOC "$$$/Test/PWExport/ExportFile=Export file"\n'


def test_log_and_ui_literal_with_same_text(tmp_path, isolated_config):
    # Même texte dans le log et dans l'UI : seul le littéral de l'UI est remplacé
    plugin = _plugin_with(tmp_path, '  logInfo("Export file"); local t = { title = "Export file" }\n')
    lua = _run_pipeline(plugin)
    assert lua == ('  logInfo("Export file"); '
                   'local t = { title = LOC "$$$/Test/PWExport/ExportFile=Export file" }\n')


def test_log_call_sugar_and_ui_literal(tmp_path):
    plugin = _plugin_with(tmp_path, 'log:trace "Some message"; title = "Shown title"\n')
    assert [e.base_text for e in _extract(plugin).extracted] == ["Shown title"]


def test_log_call_table_sugar_spans():
    # Appel avec une table pour argument (sucre Lua `f{...}`) : accolades équilibrées
    line = 'log:info{ title = "In log", n = { 1 } }; t = { title = "Shown" }'
    assert log_call_spans(line) == ([(8, line.index(";"))], None)
    # Accolade dans un littéral du log : ignorée ; table non fermée : fin de ligne
    line = 'log:info { "a } b", title = "x"'
    assert log_call_spans(line) == ([(9, len(line))], ('{', 1))


def test_log_call_table_sugar_and_ui_literal(tmp_path):
    plugin = _plugin_with(tmp_path, 'log:info{ title = "Log title" }; local t = { title = "Shown title" }\n')
    extractor = _extract(plugin)
    assert [e.base_text for e in extractor.extracted] == ["Shown title"]
    assert extractor.stats.log_lines_ignored == 1


def test_log_only_line_extracts_nothing(tmp_path):
    plugin = _plugin_with(tmp_path, 'logInfo("Saving title = now")\n')
    assert _extract(plugin).extracted == []


def test_log_word_inside_string_is_not_a_log_call(tmp_path):
    plugin = _plugin_with(tmp_path, 'local t = { title = "See log(s) here" }\n')
    extractor = _extract(plugin)
    assert [e.base_text for e in extractor.extracted] == ["See log(s) here"]
    assert extractor.stats.log_lines_ignored == 0


def test_log_literals_skipped_in_multiline_block(tmp_path):
    plugin = _plugin_with(tmp_path, 'LrDialogs.message("Upload failed",\n'
                                    '  "Check the server"); log:warn("Upload failed badly")\n')
    texts = [e.base_text for e in _extract(plugin).extracted]
    assert texts == ["Upload failed", "Check the server"]


# --- Point 2 : code après la fermeture d'un commentaire bloc --------------------

def test_comment_spans():
    assert comment_spans("  title = 1\n", None) == []
    assert comment_spans("  -- line comment\n", None) == [(2, 17)]
    assert comment_spans("still inside", "") == [(0, 12)]
    assert comment_spans("  ]] title = 1", "") == [(0, 4)]
    assert comment_spans("]] -- then a line comment", "") == [(0, 2), (3, 25)]
    assert comment_spans("]==] x", "==") == [(0, 4)]
    assert comment_spans("x ]] y ]==] z", "==") == [(0, 11)]
    assert comment_spans('--[[ c ]] --[==[ d ]==] title = "X"', None) == [(0, 9), (10, 23)]
    assert comment_spans("--[[ never closed", None) == [(0, 17)]
    # Commentaires hors chaînes uniquement
    line = ']] t = "a -- b" --[[ title = "old"'
    assert comment_spans(line, "") == [(0, 2), (line.index("--[["), len(line))]
    assert comment_spans('t = "x" -- "y"', None) == [(8, 14)]
    # Bloc ouvert et fermé au milieu de la ligne : le code qui suit reste analysé
    assert comment_spans('f{ title = "A" --[[c]], tooltip = "Export file" }', None) == [(15, 22)]
    assert comment_spans('title = --[[ old ]] "Export"', None) == [(8, 19)]
    line = 'a --[[ x ]] b --[==[ y ]] still'
    assert comment_spans(line, None) == [(2, 11), (14, len(line))]


def test_non_code_spans_long_strings():
    comment, string = ("comment", ""), ("string", "")
    # Chaîne longue fermée sur la ligne : un littéral, pas une zone
    assert non_code_spans('s = [[ a ( b ]] x', None) == ([], None)
    # Ouverte et non fermée : zone jusqu'à la fin de ligne, état « chaîne »
    assert non_code_spans('s = [[ a (\n', None) == ([(4, 10)], string)
    assert non_code_spans('s = [==[ x ]] --[[', None) == ([(4, 18)], ("string", "=="))
    # Ligne de fermeture : zone jusqu'au délimiteur de même niveau inclus
    assert non_code_spans(' b ]] t = 1', string) == ([(0, 5)], None)
    assert non_code_spans(' ]] b ]==] t', ("string", "==")) == ([(0, 10)], None)
    assert non_code_spans('still inside', string) == ([(0, 12)], string)
    # Commentaires inchangés
    assert non_code_spans('x --[[ c', None) == ([(2, 8)], comment)
    assert non_code_spans(']] y', comment) == ([(0, 2)], None)
    assert non_code_spans('t = 1 -- [[ x', None) == ([(6, 13)], None)
    # Chaîne longue dans un commentaire, commentaire dans une chaîne longue
    assert non_code_spans('--[[ [[ ]] t = 1', None) == ([(0, 10)], None)
    assert non_code_spans('s = [[ --', None) == ([(4, 9)], string)
    assert non_code_spans('"[[" .. \'[=[\' t', None) == ([], None)
    # Indexation : pas une chaîne longue
    assert non_code_spans('a = t[i] .. a[b[1]] .. c[ [=[x]=] ]', None) == ([], None)
    # Chaîne fermée puis commentaire bloc ouvert sur la même ligne
    line = 's = [[ a ]] --[==[ b'
    assert non_code_spans(line, None) == ([(12, len(line))], ("comment", "=="))


def test_code_after_mid_line_block_comment_is_extracted(tmp_path):
    plugin = _plugin_with(tmp_path, (
        'f{ title = "A" --[[c]], tooltip = "Export file" }\n'
        'title = --[[ old ]] "Export"\n'
        'local t = { title = "Kept" --[[ title = "Gone" ]] }\n'
    ))
    entries = _extract(plugin).extracted
    assert [e.base_text for e in entries] == ["Export file", "Export", "Kept"]
    # Colonnes de la ligne source (le commentaire effacé garde sa largeur)
    assert entries[0].column == entries[0].line_content.index('"Export file"')
    assert entries[1].column == entries[1].line_content.index('"Export"')


def test_code_after_mid_line_block_comment_end_to_end(tmp_path, isolated_config):
    plugin = _plugin_with(tmp_path, '  f{ title = "A" --[[c]], tooltip = "Export file" }\n')
    lua = _run_pipeline(plugin)
    assert lua == ('  f{ title = "A" --[[c]], '
                   'tooltip = LOC "$$$/Test/PWExport/ExportFile=Export file" }\n')


_CLOSING_SOURCE = (
    '--[[\n'
    '  title = "Old label two"\n'
    ']] local t = { title = "After close" }\n'
    '--[==[ title = "Inline old" ]==] local u = { title = "Inline after" }\n'
    '--[[\n'
    '  x ]] local v = { title = "Reopen first" } --[[ title = "Reopened old"\n'
    '  title = "Still comment"\n'
    ']]\n'
)


def test_code_after_block_comment_close_is_extracted(tmp_path):
    plugin = _plugin_with(tmp_path, _CLOSING_SOURCE)
    texts = [e.base_text for e in _extract(plugin).extracted]
    assert texts == ["After close", "Inline after", "Reopen first"]


def test_trailing_line_comment_is_not_extracted(tmp_path):
    plugin = _plugin_with(tmp_path, 'local t = { title = "Real label" } -- title = "Commented label"\n')
    assert [e.base_text for e in _extract(plugin).extracted] == ["Real label"]


def test_code_after_block_comment_close_end_to_end(tmp_path, isolated_config):
    plugin = _plugin_with(tmp_path, _CLOSING_SOURCE)
    lua = _run_pipeline(plugin)
    assert ']] local t = { title = LOC "$$$/Test/PWExport/AfterClose=After close" }\n' in lua
    assert ('--[==[ title = "Inline old" ]==] '
            'local u = { title = LOC "$$$/Test/PWExport/InlineAfter=Inline after" }\n') in lua
    assert ('  x ]] local v = { title = LOC "$$$/Test/PWExport/ReopenFirst=Reopen first" }'
            ' --[[ title = "Reopened old"\n') in lua
    assert '  title = "Old label two"\n' in lua
    assert '  title = "Still comment"\n' in lua


# --- Point 4 : une seule forme dans le rapport ---------------------------------

def test_report_shows_real_text_except_key_value_lines(tmp_path, isolated_config):
    plugin = _plugin_with(tmp_path, (
        'local t = { title = "Cannot open \\"file\\" - " }\n'
        'local u = { title = "Line one\\nLine two" }\n'
        'local v = { title = LOC "$$$/Test/PWExport/Quoted=Say \\"hi\\"" }\n'
    ))
    run_extraction(plugin, "", "$$$/Test", "en", [], 3, True, silent=True)
    report = _extraction_file(plugin, "extraction_report.txt")
    lines = report.splitlines()

    # Texte réel pour l'humain : membre recherché, base, valeur existante
    assert '"Cannot open "file" - "' in report
    assert '"Cannot open "file""' in report
    assert any(line.rstrip().endswith(': Say "hi"') for line in lines)
    # Caractère de contrôle rendu visible : le champ reste sur une ligne
    assert '"Line one\\nLine two"' in report
    assert not any(line.startswith("Line two") for line in lines)
    # Forme échappée uniquement dans les lignes clé=valeur et le code Lua (REMPLACER)
    escaped_lines = [line for line in lines if '\\"' in line]
    assert escaped_lines
    assert all("$$$/" in line for line in escaped_lines), escaped_lines
    assert '"$$$/Test/PWExport/CannotOpenFile=Cannot open \\"file\\""' in report
