"""Tests de l'Applicator face aux commentaires Lua.

La recherche du littéral à remplacer se fait sur la ligne aux commentaires
effacés (mêmes colonnes) : un guillemet ou une apostrophe dans un commentaire
ne décale plus l'énumération des littéraux, et un littéral situé dans un
commentaire n'est jamais remplacé.
"""

from tools.applicator.main import (
    LocalizationReport, apply_replacements_to_line, process_file_with_replacements,
    process_plugin_directory
)
from tools.extractor.main import run_extraction

_MEMBER = {"original_text": "Export photos", "base_text": "Export photos",
           "loc_key": "$$$/T/ExportPhotos"}
_LOC = 'LOC "$$$/T/ExportPhotos=Export photos"'


def _apply_to_file(tmp_path, lines, line_num, member=_MEMBER):
    """Écrit `lines` dans un fichier Lua, applique `member` à la ligne line_num."""
    path = tmp_path / "PWExport.lua"
    path.write_text("".join(lines), encoding="utf-8")
    file_replacements = {"replacements": [{"line_num": line_num, "members": [member]}]}
    report = LocalizationReport("p")
    applied = process_file_with_replacements(str(path), file_replacements, report,
                                             dry_run=False, create_backup=False)
    return path.read_text(encoding="utf-8"), applied, report


def test_quote_in_block_comment_before_target(tmp_path):
    line = 'local x = 1 --[[ a " b ]] title = "Export photos"\n'
    content, applied, report = _apply_to_file(tmp_path, [line], 1)
    assert applied == 1
    assert content == f'local x = 1 --[[ a " b ]] title = {_LOC}\n'
    assert report.skipped == []


def test_apostrophe_in_line_comment_after_target(tmp_path):
    line = 'title = "Export photos" -- don\'t\n'
    content, applied, _report = _apply_to_file(tmp_path, [line], 1)
    assert applied == 1
    assert content == f"title = {_LOC} -- don't\n"


def test_target_inside_comment_not_replaced(tmp_path):
    line = '-- title = "Export photos"\n'
    content, applied, report = _apply_to_file(tmp_path, [line], 1)
    assert applied == 0
    assert content == line
    assert [skip['line'] for skip in report.skipped] == [1]


def test_target_inside_block_comment_not_replaced(tmp_path):
    line = 'local t = 1 --[[ title = "Export photos" ]]\n'
    content, applied, _report = _apply_to_file(tmp_path, [line], 1)
    assert applied == 0
    assert content == line


def test_multiline_block_comment_closing_line(tmp_path):
    lines = ["--[[ it's\n", ']] title = "Export photos"\n']
    content, applied, _report = _apply_to_file(tmp_path, lines, 2)
    assert applied == 1
    assert content == f"--[[ it's\n]] title = {_LOC}\n"


def test_multiline_block_comment_quote_on_closing_line(tmp_path):
    # Le guillemet de la fin du commentaire décalerait l'énumération des littéraux
    lines = ['--[==[ start\n', 'a " b ]==] title = "Export photos"\n']
    content, applied, _report = _apply_to_file(tmp_path, lines, 2)
    assert applied == 1
    assert content == f'--[==[ start\na " b ]==] title = {_LOC}\n'


def test_quote_in_multiline_long_string_before_target(tmp_path):
    # Le guillemet de la fin de la chaîne longue décalerait l'énumération des littéraux
    lines = ['local help = [[ say\n', 'a " b ]] title = "Export photos"\n']
    content, applied, report = _apply_to_file(tmp_path, lines, 2)
    assert applied == 1
    assert content == f'local help = [[ say\na " b ]] title = {_LOC}\n'
    assert report.skipped == []


def test_line_inside_multiline_long_string_not_replaced(tmp_path):
    lines = ["local help = [==[\n", 'title = "Export photos" ]]\n', "]==]\n"]
    content, applied, _report = _apply_to_file(tmp_path, lines, 2)
    assert applied == 0
    assert content == "".join(lines)


def test_pipeline_with_quote_in_multiline_long_string(tmp_path, isolated_config):
    plugin = tmp_path / "p.lrplugin"
    plugin.mkdir()
    source = 'local help = [[ say\n"hi ]] local t = { title = "Export photos" }\n'
    (plugin / "PWExport.lua").write_text(source, encoding="utf-8")
    run_extraction(str(plugin), "", "$$$/Test", "en", [], 3, True, silent=True)
    process_plugin_directory(str(plugin), dry_run=False, create_backup=False, silent=True)
    lua = (plugin / "PWExport.lua").read_text(encoding="utf-8")
    assert lua == ('local help = [[ say\n"hi ]] local t = { title = '
                   'LOC "$$$/Test/PWExport/ExportPhotos=Export photos" }\n')


def test_line_inside_multiline_block_comment_not_replaced(tmp_path):
    lines = ["--[[\n", 'title = "Export photos"\n', "]]\n"]
    content, applied, _report = _apply_to_file(tmp_path, lines, 2)
    assert applied == 0
    assert content == "".join(lines)


def test_column_preserved_with_comment(tmp_path):
    line = '    local t = { --[[ "Export photos" ]] title = "Export photos" }\n'
    code_pos = line.rindex('"Export photos"')
    member = dict(_MEMBER, column=code_pos - 4)  # Colonne relative à la ligne sans indentation
    content, applied, _report = _apply_to_file(tmp_path, [line], 1, member)
    assert applied == 1
    assert content == f'    local t = {{ --[[ "Export photos" ]] title = {_LOC} }}\n'


def test_literal_in_comment_never_chosen_without_column(tmp_path):
    # Sans colonne (replacements.json ancien) : le premier littéral libre en code
    line = 'local t = { --[[ "Export photos" ]] title = "Export photos" }\n'
    content, applied, _report = _apply_to_file(tmp_path, [line], 1)
    assert applied == 1
    assert content == f'local t = {{ --[[ "Export photos" ]] title = {_LOC} }}\n'


def test_loc_in_comment_does_not_block_replacement():
    line = 'title = "Export photos" -- LOC "x"'
    code_line = 'title = "Export photos"' + ' ' * len(' -- LOC "x"')
    result, applied = apply_replacements_to_line(line, [_MEMBER], code_line)
    assert applied == [_MEMBER]
    assert result == f'title = {_LOC} -- LOC "x"'


def test_code_line_defaults_to_line():
    result, applied = apply_replacements_to_line('title = "Export photos"', [_MEMBER])
    assert (result, applied) == (f'title = {_LOC}', [_MEMBER])


def test_pipeline_with_quote_in_block_comment(tmp_path, isolated_config):
    plugin = tmp_path / "p.lrplugin"
    plugin.mkdir()
    source = 'local t = { --[[ a " b ]] title = "Export photos" }\n'
    (plugin / "PWExport.lua").write_text(source, encoding="utf-8")
    run_extraction(str(plugin), "", "$$$/Test", "en", [], 3, True, silent=True)
    process_plugin_directory(str(plugin), dry_run=False, create_backup=False, silent=True)
    lua = (plugin / "PWExport.lua").read_text(encoding="utf-8")
    assert lua == ('local t = { --[[ a " b ]] title = '
                   'LOC "$$$/Test/PWExport/ExportPhotos=Export photos" }\n')
