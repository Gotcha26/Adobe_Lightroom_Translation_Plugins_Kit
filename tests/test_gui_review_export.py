"""Aller-retour de tri avec un agent IA (#51) : export des textes à vérifier en blocs F
(fonctions) et T (textes), import des décisions, contrôles des blocs douteux.
"""

import json
import os
import re

import pytest

from gui.review import compute_review
from gui.review_export import (ReviewImportError, apply_review_import, read_review_import,
                               review_ai_dir, write_review_export)

RULES = ".i18n_kit.json"
SOURCE_A = ('utils.handleError(a, "Err one here")\n'
            'utils.handleError(a, "Err two here")\n'
            'return "Shared text"\n')
SOURCE_B = 'return "Shared text"\n'


@pytest.fixture
def plugin(plugin_dir):
    for name, source in (("A.lua", SOURCE_A), ("B.lua", SOURCE_B)):
        with open(os.path.join(plugin_dir, name), "w", encoding="utf-8") as f:
            f.write(source)
    return plugin_dir


def _export(plugin, chunk=150):
    result = write_review_export(plugin, compute_review(plugin, {}), chunk)
    texts = []
    for name in result["files"]:
        with open(os.path.join(result["dir"], name), encoding="utf-8") as f:
            texts.append(f.read())
    return result, texts


def _decide(text, block_id, decision):
    """Remplit la ligne DECISION du bloc block_id."""
    pattern = re.compile(r"(### " + re.escape(block_id) + r" .*?\nDECISION:)[^\n]*", re.S)
    filled, n = pattern.subn(lambda m: m.group(1) + " " + decision, text, count=1)
    assert n == 1, block_id
    return filled


def _rules(plugin):
    with open(os.path.join(plugin, RULES), encoding="utf-8") as f:
        return json.load(f)


def _block_id(text, needle):
    """Identifiant du bloc T dont la ligne TEXT contient needle."""
    for block in text.split("### ")[1:]:
        if needle in block and block.startswith("T"):
            return block.split()[0]
    raise AssertionError(needle)


def test_export_round_trip(plugin):
    result, (text,) = _export(plugin)
    assert result["blocks"] == 4 and result["dir"] == review_ai_dir(plugin)
    assert "### F1 utils.handleError arg 1 (2 texts)" in text
    shared = _block_id(text, '"Shared text"')
    text = _decide(_decide(text, "F1", "never"), shared, "translate")
    outcome = apply_review_import(plugin, read_review_import(plugin, [text]))
    assert (outcome["applied"], outcome["empty"], outcome["rejected"]) == (2, 2, [])
    data = _rules(plugin)
    assert data["ignore_functions"] == {"utils.handleError": [1]}
    assert data["review"]["translate"] == [{"file": "A.lua", "text": "Shared text"},
                                           {"file": "B.lua", "text": "Shared text"}]
    assert compute_review(plugin, {})["counts"]["pending"] == 0


def test_rewritten_text_is_rejected(plugin):
    _result, (text,) = _export(plugin)
    shared = _block_id(text, '"Shared text"')
    text = _decide(text, shared, "ignore").replace('TEXT: "Shared text"', 'TEXT: "Shared  text"')
    parsed = read_review_import(plugin, [text])
    assert [r["id"] for r in parsed["rejected"]] == [shared]
    outcome = apply_review_import(plugin, parsed)
    assert outcome["applied"] == 0
    assert "review" not in _rules(plugin)


def test_unknown_id_and_decision_rejected(plugin):
    _result, (text,) = _export(plugin)
    text = _decide(text, "F1", "sometimes")
    text += '\n### T99 (1 places)\nTEXT: "Ghost"\nDECISION: translate\n'
    parsed = read_review_import(plugin, [text])
    assert sorted(r["id"] for r in parsed["rejected"]) == ["F1", "T99"]


def test_stale_export_still_applies(plugin):
    from gui.review import set_decision
    _result, (text,) = _export(plugin)
    shared = _block_id(text, '"Shared text"')
    set_decision(plugin, "Shared text", "A.lua", "translate")
    text = _decide(text, shared, "translate")
    apply_review_import(plugin, read_review_import(plugin, [text]))
    assert _rules(plugin)["review"]["translate"] == [{"file": "A.lua", "text": "Shared text"},
                                                    {"file": "B.lua", "text": "Shared text"}]


def test_text_decision_beats_function(plugin):
    _result, (text,) = _export(plugin)
    one = _block_id(text, '"Err one here"')
    text = _decide(_decide(text, "F1", "always"), one, "ignore")
    apply_review_import(plugin, read_review_import(plugin, [text]))
    result = compute_review(plugin, {})
    assert result["counts"]["pending"] == 2  # "Shared text" (2 endroits) reste à vérifier
    data = _rules(plugin)
    assert data["review"]["ignore"] == [{"file": "A.lua", "text": "Err one here"}]
    # ... et l'inverse : fonction jamais traduite, texte à traduire
    _result, (text,) = _export(plugin)
    plugin_rules = {"ignore_functions": {"utils.handleError": [1]},
                    "review": {"translate": [{"file": "A.lua", "text": "Err two here"}]}}
    with open(os.path.join(plugin, RULES), "w", encoding="utf-8") as f:
        json.dump(plugin_rules, f)
    from tools.extractor.engine import LocalizableStringExtractor
    extractor = LocalizableStringExtractor(plugin, prefix="$$$/Test")
    extractor.extract_all()
    assert "Err two here" in [e.base_text for e in extractor.extracted]


def test_all_empty_writes_nothing(plugin):
    _result, (text,) = _export(plugin)
    path = os.path.join(plugin, RULES)
    before = (open(path, encoding="utf-8").read(), os.path.getmtime(path))
    outcome = apply_review_import(plugin, read_review_import(plugin, [text]))
    assert (outcome["applied"], outcome["empty"]) == (0, 4)
    assert (open(path, encoding="utf-8").read(), os.path.getmtime(path)) == before


def test_chunking(plugin):
    result, texts = _export(plugin, chunk=2)
    assert len(result["files"]) == 2 and len(texts) == 2
    filled = [_decide(texts[0], "F1", "always"), texts[1]]
    last = _block_id(texts[1], '"Shared text"')
    filled[1] = _decide(filled[1], last, "ignore")
    outcome = apply_review_import(plugin, read_review_import(plugin, filled))
    assert outcome["applied"] == 2


def test_text_without_export_header_is_refused(plugin):
    with pytest.raises(ReviewImportError):
        read_review_import(plugin, ["### T1 (1 places)\nTEXT: \"x\"\nDECISION: ignore\n"])


def test_function_block_with_changed_header_is_rejected(plugin):
    # Relecture finale : un en-tête F renommé ou permuté ne doit pas viser une autre fonction
    _result, (text,) = _export(plugin)
    text = _decide(text, "F1", "never").replace("### F1 utils.handleError arg 1", "### F1 logIt arg 1")
    parsed = read_review_import(plugin, [text])
    assert parsed["functions"] == []
    assert [r["id"] for r in parsed["rejected"]] == ["F1"]


def test_two_exports_pasted_together_use_their_own_manifest(plugin):
    _result, (first,) = _export(plugin)
    with open(os.path.join(plugin, "C.lua"), "w", encoding="utf-8") as f:
        f.write('logIt(a, "Log one here")\nlogIt(a, "Log two here")\nlogIt(a, "Log three here")\n')
    _result, (second,) = _export(plugin)
    assert "### F1 logIt arg 1" in second  # la numérotation F a changé entre les deux exports
    pasted = _decide(first, "F1", "always") + "\n" + _decide(second, "F1", "never")
    parsed = read_review_import(plugin, [pasted])
    assert sorted(parsed["functions"]) == [("logIt", 1, "ignore"), ("utils.handleError", 1, "display")]
    assert parsed["rejected"] == []


# --- Mineurs de la relecture finale ------------------------------------------

def test_bom_at_start_of_answer_is_accepted(plugin):
    _result, (text,) = _export(plugin)
    shared = _block_id(text, '"Shared text"')
    parsed = read_review_import(plugin, ["\ufeff" + _decide(text, shared, "ignore")])
    assert parsed["texts"] == [("Shared text", ["A.lua", "B.lua"], "ignore")]


@pytest.mark.parametrize("stamp", ["../../x", "x/../../x"])
def test_header_stamp_must_be_a_plain_name(plugin, stamp):
    # Un tampon détourné viserait un .json hors du manifeste attendu : ici un faux manifeste valide
    with open(os.path.join(review_ai_dir(plugin), "x.json"), "w", encoding="utf-8") as f:
        json.dump({"stamp": "x", "functions": {}, "texts": {"T1": {"text": "x", "files": ["A.lua"]}}}, f)
    with pytest.raises(ReviewImportError):
        read_review_import(plugin, ["# review export " + stamp + "\n### T1 (1 place)\nTEXT: \"x\"\nDECISION: ignore\n"])


def test_malformed_manifest_is_refused_cleanly(plugin):
    result, (text,) = _export(plugin)
    stamp = result["files"][0][len("REVIEW_"):-len(".ai.txt")]
    manifest = os.path.join(result["dir"], "review_%s.json" % stamp)
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"stamp": stamp}, f)
    with pytest.raises(ReviewImportError):
        read_review_import(plugin, [text])
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"stamp": stamp, "functions": {"F1": {"name": "", "arg": -1}}, "texts": {}}, f)
    parsed = read_review_import(plugin, [_decide(text, "F1", "never")])
    assert parsed["functions"] == [] and "F1" in [r["id"] for r in parsed["rejected"]]


def test_singular_counts_in_headers(plugin):
    _result, (text,) = _export(plugin)
    assert "(2 texts)" in text and "(1 place)" in text and "(2 places)" in text
    assert "(1 places)" not in text


def test_pasted_answers_never_overwrite_each_other(plugin):
    from gui.review_export import store_pasted
    first, second = store_pasted(plugin, "one"), store_pasted(plugin, "two")
    assert first != second
    assert open(first, encoding="utf-8").read() == "one" and open(second, encoding="utf-8").read() == "two"


def test_function_block_lists_every_text(plugin):
    with open(os.path.join(plugin, "C.lua"), "w", encoding="utf-8") as f:
        f.write("".join('logIt(a, "Log number %d here")\n' % n for n in range(1, 9)))
    _result, (text,) = _export(plugin)
    block = text.split("### F1 ")[1].split("###")[0]
    assert block.count('"Log number ') == 8 and "…" not in block


def test_export_skips_decided_texts(plugin):
    from gui.review import set_decision
    set_decision(plugin, "Err one here", "A.lua", "ignore")
    result, (text,) = _export(plugin)
    assert '"Err one here"' not in text and "(1 text)" in text
    assert result["blocks"] == 3  # F1 (1 texte restant), T « Err two here », T « Shared text »


def test_export_limited_to_given_texts(plugin):
    """Export des seules lignes affichées : un bloc T, et la fonction réduite à ce texte."""
    review = compute_review(plugin, {})
    result = write_review_export(plugin, review, 0, texts=["Err two here"])
    with open(os.path.join(result["dir"], result["files"][0]), encoding="utf-8") as f:
        text = f.read()
    assert result["blocks"] == 2 and '"Err one here"' not in text and '"Shared text"' not in text
    assert "(1 text)" in text
    # L'aller-retour reste valide
    block_id = _block_id(text, "Err two here")
    parsed = read_review_import(plugin, [_decide(text, block_id, "translate")])
    assert apply_review_import(plugin, parsed)["applied"] == 1


def test_export_of_no_displayed_text_has_no_block(plugin):
    result = write_review_export(plugin, compute_review(plugin, {}), 0, texts=[])
    assert result["blocks"] == 0


def test_export_header_names_plugin_folder(plugin):
    _result, (text,) = _export(plugin)
    lines = text.splitlines()
    assert lines[0].startswith("# review export ")
    assert "# Plugin folder: " + plugin in lines
    assert any("ASSISTED REVIEW" in line for line in lines[:6])
