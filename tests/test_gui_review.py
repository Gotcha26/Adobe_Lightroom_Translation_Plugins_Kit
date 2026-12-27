"""Page « À vérifier » de la GUI (#51) : calcul en mémoire, décisions écrites dans
.i18n_kit.json, routes /api/review*, compteur dans l'analyse de Préparer / Mettre à jour.
"""

import json
import os

import pytest

from gui.review import RulesFileError, compute_review, set_decision, set_decisions, set_rule
from tests.conftest import _call

RULES = ".i18n_kit.json"
CASE04 = "Case04 returned status text"


def _add_lua(plugin, name="Review.lua", source='return "%s"\n' % CASE04):
    with open(os.path.join(plugin, name), "w", encoding="utf-8") as f:
        f.write(source)


def _rules(plugin):
    with open(os.path.join(plugin, RULES), encoding="utf-8") as f:
        return json.load(f)


def test_compute_review_lists_pending_without_session(plugin_dir):
    _add_lua(plugin_dir)
    result = compute_review(plugin_dir, {})
    assert result["counts"]["pending"] == 1
    item = result["pending"][0]
    assert (item["file"], item["line"], item["text"]) == ("Review.lua", 1, CASE04)
    assert result["prepared"] is True
    assert not os.path.exists(os.path.join(plugin_dir, "__i18n_tmp__"))


def test_decision_round_trip_keeps_other_keys(plugin_dir):
    _add_lua(plugin_dir)
    before = list(_rules(plugin_dir))
    set_decision(plugin_dir, CASE04, "Review.lua", "translate")
    data = _rules(plugin_dir)
    assert list(data)[:len(before)] == before
    assert data["review"]["translate"] == [{"file": "Review.lua", "text": CASE04}]
    result = compute_review(plugin_dir, {})
    assert result["counts"]["pending"] == 0
    assert result["decided"]["translate"] == [{"file": "Review.lua", "text": CASE04}]
    # Changer d'avis remplace la décision, « undo » la retire
    set_decision(plugin_dir, CASE04, "Review.lua", "ignore")
    assert _rules(plugin_dir)["review"] == {"translate": [], "ignore": [{"file": "Review.lua", "text": CASE04}]}
    set_decision(plugin_dir, CASE04, "Review.lua", "undo")
    assert compute_review(plugin_dir, {})["counts"]["pending"] == 1


def test_everywhere_decision_and_bulk(plugin_dir):
    _add_lua(plugin_dir, "A.lua", 'return "Shared text here"\nreturn "Other text here"\n')
    _add_lua(plugin_dir, "B.lua", 'return "Shared text here"\n')
    set_decision(plugin_dir, "Shared text here", None, "ignore")
    assert _rules(plugin_dir)["review"]["ignore"] == [{"text": "Shared text here"}]
    assert [i["text"] for i in compute_review(plugin_dir, {})["pending"]] == ["Other text here"]
    set_decisions(plugin_dir, [("Other text here", "A.lua")], "translate")
    counts = compute_review(plugin_dir, {})["counts"]
    assert (counts["pending"], counts["translate"], counts["ignore"]) == (0, 1, 1)


def test_rules_function_and_property(plugin_dir):
    _add_lua(plugin_dir, source='mkInfoRow(f, "Server version")\nhint = "Typed hint text"\n')
    pending = compute_review(plugin_dir, {})["pending"]
    assert {(i["owner"], i["arg"]) for i in pending} == {("mkInfoRow", 1), ("hint", None)}
    set_rule(plugin_dir, "function", "mkInfoRow", 1, remove=False)
    set_rule(plugin_dir, "property", "hint", None, remove=False)
    data = _rules(plugin_dir)
    assert data["display_functions"] == {"mkInfoRow": [1]}
    assert data["display_properties"] == ["hint"]
    result = compute_review(plugin_dir, {})
    assert result["counts"]["pending"] == 0
    assert result["decided"]["functions"] == {"mkInfoRow": [1]}
    set_rule(plugin_dir, "function", "mkInfoRow", 1, remove=True)
    assert "mkInfoRow" not in _rules(plugin_dir).get("display_functions", {})


def test_set_rule_ignore_mode(plugin_dir):
    _add_lua(plugin_dir, source='mkInfoRow(f, "Server version")\n')
    set_rule(plugin_dir, "function", "mkInfoRow", 1, remove=False)
    set_rule(plugin_dir, "function", "mkInfoRow", 1, remove=False, mode="ignore")
    data = _rules(plugin_dir)
    assert data["ignore_functions"] == {"mkInfoRow": [1]}
    assert "mkInfoRow" not in data.get("display_functions", {})
    result = compute_review(plugin_dir, {})
    assert result["counts"]["pending"] == 0
    assert result["decided"]["ignored_functions"] == {"mkInfoRow": [1]}
    set_rule(plugin_dir, "function", "mkInfoRow", 1, remove=True, mode="ignore")
    assert "mkInfoRow" not in _rules(plugin_dir).get("ignore_functions", {})


def test_groups_by_function_and_by_text(plugin_dir):
    _add_lua(plugin_dir, "A.lua", 'utils.handleError(a, "Err one here")\n'
             'utils.handleError(a, "Err two here")\nreturn "Shared text"\n')
    _add_lua(plugin_dir, "B.lua", 'return "Shared text"\n')
    result = compute_review(plugin_dir, {})
    assert [(f["name"], f["arg"], f["count"]) for f in result["functions"]] == [("utils.handleError", 1, 2)]
    items = result["functions"][0]["items"]
    assert [(i["id"], i["text"], i["file"], i["line"]) for i in items] == [
        ("T1", "Err one here", "A.lua", 1), ("T2", "Err two here", "A.lua", 2)]
    texts = result["texts"]
    assert [t["text"] for t in texts] == ["Err one here", "Err two here", "Shared text"]
    assert [t["id"] for t in texts] == ["T1", "T2", "T3"]
    assert [(p["file"], p["line"]) for p in texts[2]["places"]] == [("A.lua", 3), ("B.lua", 1)]
    assert result["counts"]["texts"] == 3 and result["counts"]["functions"] == 1
    assert result["counts"]["pending"] == 4


def test_unreadable_rules_file_is_left_intact(plugin_dir):
    path = os.path.join(plugin_dir, RULES)
    with open(path, "w", encoding="utf-8") as f:
        f.write("{ not json")
    with pytest.raises(RulesFileError):
        set_decision(plugin_dir, CASE04, None, "ignore")
    with open(path, encoding="utf-8") as f:
        assert f.read() == "{ not json"


def test_hand_written_entry_with_bad_file_is_kept(plugin_dir):
    with open(os.path.join(plugin_dir, RULES), "w", encoding="utf-8") as f:
        json.dump({"review": {"ignore": [{"text": CASE04, "file": 5}]}}, f)
    set_decision(plugin_dir, CASE04, "Review.lua", "translate")
    review = _rules(plugin_dir)["review"]
    assert review["ignore"] == [{"text": CASE04, "file": 5}]
    assert review["translate"] == [{"file": "Review.lua", "text": CASE04}]


def test_locked_rules_file_is_refused_clearly(plugin_dir, monkeypatch):
    path = os.path.join(plugin_dir, RULES)
    with open(path, encoding="utf-8") as f:
        before = f.read()

    def locked(src, dst):
        raise PermissionError(13, "locked")
    monkeypatch.setattr(os, "replace", locked)
    with pytest.raises(RulesFileError):
        set_decision(plugin_dir, CASE04, None, "ignore")
    with open(path, encoding="utf-8") as f:
        assert f.read() == before
    assert [n for n in os.listdir(plugin_dir) if n.endswith(".tmp")] == []


def test_missing_rules_file_is_created(plugin_dir):
    os.remove(os.path.join(plugin_dir, RULES))
    set_decision(plugin_dir, CASE04, "Review.lua", "ignore")
    assert _rules(plugin_dir) == {"review": {"translate": [], "ignore": [{"file": "Review.lua", "text": CASE04}]}}


# --- Routes ------------------------------------------------------------------

def test_review_routes(server, plugin_dir):
    assert _call(server, "GET", "/api/review")[0] == 400
    _add_lua(plugin_dir)
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    status, body, _ = _call(server, "GET", "/api/review")
    assert status == 200 and body["counts"]["pending"] == 1
    assert _call(server, "POST", "/api/review/decide", {"text": CASE04, "decision": "nope"})[0] == 400
    assert _call(server, "POST", "/api/review/decide", {"decision": "ignore"})[0] == 400
    status, body, _ = _call(server, "POST", "/api/review/decide",
                            {"text": CASE04, "file": "Review.lua", "decision": "translate"})
    assert status == 200 and body == {"ok": True}
    status, _body, _ = _call(server, "POST", "/api/review/decide",
                             {"items": [{"text": CASE04, "file": "Review.lua"}], "decision": "undo"})
    assert status == 200
    assert _call(server, "POST", "/api/review/rule",
                 {"kind": "function", "name": "mkInfoRow", "arg": 1, "remove": False})[0] == 200
    assert _call(server, "POST", "/api/review/rule", {"kind": "macro", "name": "x"})[0] == 400
    assert _call(server, "POST", "/api/review/rule",
                 {"kind": "function", "name": "mkInfoRow", "arg": 1, "mode": "ignore"})[0] == 200
    assert _rules(plugin_dir)["ignore_functions"] == {"mkInfoRow": [1]}
    assert _call(server, "POST", "/api/review/rule",
                 {"kind": "function", "name": "mkInfoRow", "arg": 1, "mode": "nope"})[0] == 400
    # La lecture ne prend pas le verrou : une analyse ou un enregistrement en cours ne la bloque
    # pas, et elle ne bloque rien ; seule une action qui tourne la refuse
    with server.jobs.exclusive():
        assert _call(server, "GET", "/api/review")[0] == 200
        assert _call(server, "POST", "/api/review/decide",
                     {"text": CASE04, "file": None, "decision": "ignore"})[0] == 409
    original = server.jobs.current
    server.jobs.current = lambda: object()
    try:
        assert _call(server, "GET", "/api/review")[0] == 409
    finally:
        server.jobs.current = original
    with open(os.path.join(plugin_dir, RULES), "w", encoding="utf-8") as f:
        f.write("{ not json")
    assert _call(server, "POST", "/api/review/decide",
                 {"text": CASE04, "file": None, "decision": "ignore"})[0] == 422


def test_analysis_reports_pending_count(server, plugin_dir):
    _add_lua(plugin_dir)
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    status, ana, _ = _call(server, "POST", "/api/actions/autosync/analyze")
    assert status == 200 and ana["review_pending"] == 1 and ana["allowed"]
    for name in os.listdir(plugin_dir):
        if name.startswith("TranslatedStrings_"):
            os.remove(os.path.join(plugin_dir, name))
    status, ana, _ = _call(server, "POST", "/api/actions/prepare/analyze")
    assert status == 200 and ana["review_pending"] == 1 and ana["allowed"]


def test_review_export_import_routes(server, plugin_dir, tmp_path):
    _add_lua(plugin_dir)
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    assert _call(server, "POST", "/api/review/export", {"chunk": -1})[0] == 400
    status, body, _ = _call(server, "POST", "/api/review/export", {"chunk": 0})
    assert status == 200 and len(body["files"]) == 1 and body["blocks"] == 1
    path = os.path.join(body["dir"], body["files"][0])
    with open(path, encoding="utf-8") as f:
        text = f.read().replace("DECISION:", "DECISION: ignore")
    # Collage
    status, result, _ = _call(server, "POST", "/api/review/import", {"content": text})
    assert status == 200 and result["applied"] == 1 and result["rejected"] == []
    assert _rules(plugin_dir)["review"]["ignore"] == [{"file": "Review.lua", "text": CASE04}]
    assert any(n.startswith("IMPORT_") for n in os.listdir(body["dir"]))
    # Chemin de fichier
    answer = tmp_path / "answer.ai.txt"
    answer.write_text(text.replace("DECISION: ignore", "DECISION: translate"), encoding="utf-8")
    status, result, _ = _call(server, "POST", "/api/review/import", {"paths": [str(answer)]})
    assert status == 200 and _rules(plugin_dir)["review"]["translate"] == [{"file": "Review.lua", "text": CASE04}]
    assert _call(server, "POST", "/api/review/import", {"paths": [str(tmp_path / "nope.txt")]})[0] == 400
    assert _call(server, "POST", "/api/review/import", {})[0] == 400
    assert _call(server, "POST", "/api/review/import", {"content": "no header"})[0] == 400
    with server.jobs.exclusive():
        assert _call(server, "POST", "/api/review/import", {"content": text})[0] == 409
    with open(os.path.join(plugin_dir, RULES), "w", encoding="utf-8") as f:
        f.write("{ not json")
    assert _call(server, "POST", "/api/review/import", {"content": text})[0] == 422


def test_function_list_is_exhaustive(plugin_dir):
    calls = "".join('utils.handleError(a, "Error number %d here")\n' % n for n in range(1, 9))
    _add_lua(plugin_dir, "A.lua", calls)
    group = compute_review(plugin_dir, {})["functions"][0]
    assert group["count"] == 8 and len(group["items"]) == 8


def test_pending_count_is_distinct_texts(server, plugin_dir):
    _add_lua(plugin_dir, "A.lua", 'return "Shared text"\n')
    _add_lua(plugin_dir, "B.lua", 'return "Shared text"\n')
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    status, ana, _ = _call(server, "POST", "/api/actions/autosync/analyze")
    assert status == 200 and ana["review_pending"] == 1


def test_decided_texts_stay_listed_but_not_counted(plugin_dir):
    _add_lua(plugin_dir, "A.lua", 'mkInfoRow("One label")\nmkInfoRow("Two label")\nmkInfoRow("Three label")\n')
    set_decision(plugin_dir, "Two label", "A.lua", "translate")
    set_decision(plugin_dir, "Three label", "A.lua", "ignore")
    result = compute_review(plugin_dir, {})
    group = result["functions"][0]
    assert (group["count"], group["total"]) == (1, 3)
    assert [(i["text"], i["decision"]) for i in group["items"]] == [
        ("One label", None), ("Two label", "translate"), ("Three label", "ignore")]
    assert [(t["text"], t["decision"]) for t in result["texts"]] == [
        ("One label", None), ("Two label", "translate"), ("Three label", "ignore")]
    assert result["counts"]["texts"] == 1 and result["counts"]["pending"] == 1


def test_counts_to_apply(plugin_dir):
    """Textes décidés « à traduire » encore en clair dans le code : comptés une fois chacun."""
    _add_lua(plugin_dir, "A.lua", 'return "Shared text here"\nreturn "Other text here"\n')
    _add_lua(plugin_dir, "B.lua", 'return "Shared text here"\n')
    assert compute_review(plugin_dir, {})["counts"]["to_apply"] == 0
    set_decision(plugin_dir, "Shared text here", "A.lua", "translate")
    set_decision(plugin_dir, "Shared text here", "B.lua", "ignore")
    counts = compute_review(plugin_dir, {})["counts"]
    assert counts["to_apply"] == 1 and counts["texts"] == 1
    set_decision(plugin_dir, "Other text here", "A.lua", "translate")
    assert compute_review(plugin_dir, {})["counts"]["to_apply"] == 2


def test_counts_new_keys_by_origin(plugin_dir):
    """Ce que la mise à jour ajoutera : clés dues au tri, clés reconnues d'office ; un texte
    trié qui a déjà une clé dans le code n'en crée pas."""
    base = compute_review(plugin_dir, {})["counts"]
    _add_lua(plugin_dir, "New.lua", 'LrDialogs.message("Brand new dialog text")\n'
                                    'return "Sorted text one"\n')
    counts = compute_review(plugin_dir, {})["counts"]
    assert counts["update_files"] == base["update_files"] + 1
    assert counts["new_auto"] == base["new_auto"] + 1 and counts["new_from_review"] == base["new_from_review"]
    set_decision(plugin_dir, "Sorted text one", "New.lua", "translate")
    counts = compute_review(plugin_dir, {})["counts"]
    assert counts["new_from_review"] == base["new_from_review"] + 1
    assert counts["new_keys"] == counts["new_auto"] + counts["new_from_review"]
    # Même texte qu'un appel LOC existant : décidé « traduire », il reprend la clé
    _add_lua(plugin_dir, "Loc.lua", 'local a = LOC "$$$/Plugin/Loc/AlreadyThere=Already there"\n'
                                    'return "Already there"\n')
    set_decision(plugin_dir, "Already there", "Loc.lua", "translate")
    after = compute_review(plugin_dir, {})["counts"]
    assert after["to_apply"] == counts["to_apply"] + 1
    assert after["new_from_review"] == counts["new_from_review"]


def test_update_analysis_says_where_new_texts_come_from(plugin_dir, isolated_config):
    """L'analyse de « Mettre à jour » détaille tri / reconnus d'office dès qu'une décision de
    tri y contribue : sinon son total diffère sans explication du nombre de textes triés."""
    from gui import actions
    assert len(actions.analyze("autosync", plugin_dir)["lines"]) == 4
    _add_lua(plugin_dir)
    set_decision(plugin_dir, CASE04, "Review.lua", "translate")
    lines = actions.analyze("autosync", plugin_dir)["lines"]
    assert len(lines) == 5 and "1 issu(s) de vos décisions de tri" in lines[1]


def test_review_export_route_takes_displayed_texts(server, plugin_dir):
    _add_lua(plugin_dir, "A.lua", 'return "Shared text here"\nreturn "Other text here"\n')
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    assert _call(server, "POST", "/api/review/export", {"texts": "Other text here"})[0] == 400
    assert _call(server, "POST", "/api/review/export", {"texts": [1]})[0] == 400
    status, body, _ = _call(server, "POST", "/api/review/export", {"chunk": 0, "texts": ["Other text here"]})
    assert status == 200 and body["blocks"] == 1
