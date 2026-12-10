"""Chaînes Lua entre apostrophes : extraites quand elles sont affichées, et elles seules.

`title = 'Import Albums'` restait en anglais ; à l'inverse, les valeurs techniques
voisines (`type = 'string'`, `id = '…'`) ne doivent jamais être remplacées.
"""

import pytest

from tests.test_extractor_positions import _texts
from tools.applicator.main import apply_replacements_to_line, process_plugin_directory
from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.main import run_extraction
from tools.extractor.utils import ui_slot


@pytest.mark.parametrize("source, expected", [
    ("f:push_button { title = 'Import Albums' }\n", ["Import Albums"]),
    ("{ id = 'myCustomStatus', title = 'Status', type = 'string' },\n", ["Status"]),
    ("f:static_text { title = \"Album Name\", alignment = 'Left Side' }\n", ["Album Name"]),
    ("f:checkbox { title = ok and 'Ready now' or 'Failed now' }\n", ["Failed now", "Ready now"]),
    ("if x.title == 'Some Title' then end\n", []),
    ("f:checkbox { value = bind 'Some Key', title = \"Can't connect\" }\n", ["Can't connect"]),
    ("LrDialogs.message('Upload failed', 'Check the log', 'info')\n",
     ["Check the log", "Upload failed"]),
    ("f:static_text { title = 'Total: ' .. count .. ' new photos' }\n", ["Total:", "new photos"]),
    ("LrDialogs.message('Upload failed', utils.read('Some Setting'))\n", ["Upload failed"]),
    ("f:view { title = \"Main view\", f:row { spacing = 'Wide gap' } }\n", ["Main view"]),
    ("f:push_button {\n    title =\n        'Import Albums',\n}\n", []),
    ("LrDialogs.message(\n    'Upload failed',\n    'Check the log')\n",
     ["Check the log", "Upload failed"]),
])
def test_single_quoted(tmp_path, source, expected):
    assert _texts(tmp_path, source) == expected


@pytest.mark.parametrize("line, literal, slot", [
    ("title = 'X'", "'X'", ("title", None)),
    ("title = (a and 'X')", "'X'", ("title", None)),
    ('LrDialogs.confirm("a, b", f(c, d), \'X\')', "'X'", ("LrDialogs.confirm", 2)),
    ("title = fn('X')", "'X'", ("fn", 0)),
    ("{ id = 'X' }", "'X'", ("id", None)),
    ("local a = { 'X' }", "'X'", (None, None)),
])
def test_ui_slot(line, literal, slot):
    assert ui_slot(line, line.index(literal)) == slot


def test_applied_code_uses_loc_with_double_quotes(tmp_path):
    plugin = tmp_path / "test.lrplugin"
    plugin.mkdir()
    lua = plugin / "UI.lua"
    lua.write_text("title = 'Say \"hi\" to Bob\\'s album',\n", encoding="utf-8")
    out = tmp_path / "out"
    run_extraction(str(plugin), str(out), "$$$/Test", "en", [], 3, True, silent=True)
    session = next(out.iterdir())
    ok, report = process_plugin_directory(str(plugin), str(session), dry_run=False,
                                          create_backup=False, silent=True)
    assert ok and report.stats["total_replacements"] == 1

    extractor = LocalizableStringExtractor(str(plugin), prefix="$$$/Test")
    extractor.extract_all()
    key = extractor.extracted[0].suggested_key
    assert lua.read_text(encoding="utf-8") == (
        'title = LOC "' + key + '=Say \\"hi\\" to Bob\'s album",\n')


def test_replacements_without_quote_still_apply():
    member = {"original_text": "Hello there", "base_text": "Hello there", "loc_key": "$$$/T/K"}
    line, applied = apply_replacements_to_line('title = "Hello there"\n', [member])
    assert line == 'title = LOC "$$$/T/K=Hello there"\n'
    assert applied == [member]
