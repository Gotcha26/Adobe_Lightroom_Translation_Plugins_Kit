"""Règles d'extraction par plugin via .i18n_kit.json optionnel (#27)."""

import json
import os

from core.defaults import DEFAULT_PREFIX
from tools.extractor.config import (PluginRules, ReviewDecision, decision_matches,
                                    load_plugin_rules, owner_matches)
from tools.extractor.engine import LocalizableStringExtractor
from tools.extractor.utils import generate_loc_key, is_technical_string

RULES_FILE = ".i18n_kit.json"


def _write_rules(folder, data):
    with open(os.path.join(folder, RULES_FILE), "w", encoding="utf-8") as f:
        json.dump(data, f)


def _categories(plugin_dir):
    extractor = LocalizableStringExtractor(plugin_dir, prefix="$$$/Test")
    extractor.extract_all()
    return {e.suggested_key.split("/")[2] for e in extractor.extracted if e.file_name == "PWExport.lua"}


def test_default_prefix_is_generic():
    assert DEFAULT_PREFIX == "$$$/Plugin"
    assert "Piwigo" not in DEFAULT_PREFIX


def test_without_rules_category_keeps_pw_prefix(plugin_dir):
    os.remove(os.path.join(plugin_dir, RULES_FILE))
    assert "PWExport" in _categories(plugin_dir)


def test_with_strip_file_prefixes_category_is_stripped(plugin_dir):
    _write_rules(plugin_dir, {"strip_file_prefixes": ["PW"]})
    cats = _categories(plugin_dir)
    assert "Export" in cats and "PWExport" not in cats


def test_fixture_ships_its_own_rules(plugin_dir):
    cats = _categories(plugin_dir)
    assert "Export" in cats and "PWExport" not in cats


def test_piwigo_publisher_ignored_only_when_listed(tmp_path):
    empty = load_plugin_rules(str(tmp_path))
    assert isinstance(empty, PluginRules)
    assert not is_technical_string("Piwigo Publisher", None, empty)
    _write_rules(str(tmp_path), {"ignore_exact": ["Piwigo Publisher"]})
    listed = load_plugin_rules(str(tmp_path))
    assert is_technical_string("Piwigo Publisher", None, listed)


def test_regex_rules_are_compiled_and_merged(tmp_path):
    _write_rules(str(tmp_path), {
        "technical_patterns": [r"^pwg:"],
        "ignore_loc_key_patterns": [r"/Accept$"],
        "ignore_loc_values": ["User-Agent"],
    })
    rules = load_plugin_rules(str(tmp_path))
    # exemple qu'aucun motif par défaut ne couvre (pwg.session.login l'est depuis #47)
    assert is_technical_string("pwg:session", None, rules)
    assert not is_technical_string("pwg:session", None, load_plugin_rules(str(tmp_path / "x")))
    assert rules.ignore_loc_key_patterns[0].search("$$$/A/Accept")
    assert "User-Agent" in rules.ignore_loc_values
    # les règles génériques restent présentes
    assert is_technical_string("application/json", None, rules)


def test_generate_loc_key_strip_prefixes_default_empty():
    assert generate_loc_key("Hello world", "PWExport.lua", "$$$/T", set()).split("/")[2] == "PWExport"
    key = generate_loc_key("Hello world", "PWExport.lua", "$$$/T", set(), ["PW"])
    assert key.split("/")[2] == "Export"


def test_review_keys_loaded(tmp_path):
    _write_rules(str(tmp_path), {
        "display_functions": {"mkInfoRow": [1], "utils.handleError": [1, 2]},
        "display_properties": ["synopsis"],
        "review": {
            "translate": [{"file": "vtk_ui.lua", "text": "Encoding Settings"}],
            "ignore": [{"file": "sub\\PiwigoAPI.lua", "text": "rank ASC"}, {"text": "Accept"}],
        },
    })
    rules = load_plugin_rules(str(tmp_path))
    assert rules.display_functions == {"mkInfoRow": {1}, "utils.handleError": {1, 2}}
    assert rules.display_properties == {"synopsis"}
    assert rules.review_translate == [ReviewDecision("Encoding Settings", "vtk_ui.lua")]
    assert rules.review_ignore == [ReviewDecision("rank ASC", "sub/PiwigoAPI.lua"),
                                   ReviewDecision("Accept", None)]


def test_invalid_review_entries_are_skipped(tmp_path, capsys):
    _write_rules(str(tmp_path), {
        "display_functions": {"ok": [0], "bad": ["x"], "neg": [-1]},
        "review": {"translate": [{"file": "a.lua"}, {"text": "Kept text"}, "loose"],
                   "ignore": {"text": "not a list"}},
    })
    rules = load_plugin_rules(str(tmp_path))
    assert rules.display_functions == {"ok": {0}}
    assert rules.review_translate == [ReviewDecision("Kept text", None)]
    assert rules.review_ignore == []
    assert capsys.readouterr().out.strip()  # un avertissement par entrée invalide
    _write_rules(str(tmp_path), {"review": []})
    assert load_plugin_rules(str(tmp_path)).review_translate == []


def test_decision_matches():
    by_file = [ReviewDecision("Status", "A.lua")]
    assert decision_matches(by_file, "Status", "A.lua")
    assert decision_matches(by_file, "Status", "A.lua".replace("/", "\\"))
    assert not decision_matches(by_file, "Status", "B.lua")
    assert not decision_matches(by_file, "status", "A.lua")
    everywhere = [ReviewDecision("Status", None)]
    assert decision_matches(everywhere, "Status", "B.lua")
    assert decision_matches([ReviewDecision("X y", "d/A.lua")], "X y", "d\\A.lua")


def test_owner_matches():
    rules = {"mkInfoRow": {1}, "utils.handleError": {1}}
    assert owner_matches(rules, "mkInfoRow", 1)
    assert owner_matches(rules, "self:mkInfoRow", 1)
    assert owner_matches(rules, "ui.mkInfoRow", 1)
    assert not owner_matches(rules, "mkInfoRow", 0)
    assert owner_matches(rules, "utils.handleError", 1)
    assert not owner_matches(rules, "handleError", 1)
    assert not owner_matches(rules, None, 1)
    assert not owner_matches(rules, "mkInfoRow", None)


def test_ignore_functions_loaded(tmp_path):
    _write_rules(str(tmp_path), {"ignore_functions": {"utils.handleError": [0]}, "display_functions": {}})
    assert load_plugin_rules(str(tmp_path)).ignore_functions == {"utils.handleError": {0}}


def test_example_file_is_valid(toolkit_root):
    path = os.path.join(toolkit_root, "doc", "examples", RULES_FILE)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    assert "Piwigo Publisher" in data["ignore_exact"]
    assert data["strip_file_prefixes"] == ["PW", "Piwigo"]
