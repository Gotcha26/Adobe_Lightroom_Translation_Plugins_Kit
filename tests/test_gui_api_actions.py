"""Tests des routes d'actions (analyse, lancement, flux SSE) et de traductions de la GUI web."""

import json
import os
import urllib.request

from tests.conftest import _call


def _sse(server, job_id):
    req = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/jobs/{job_id}/events")
    req.add_header("X-LRTK-Key", server.token)
    events = []
    with urllib.request.urlopen(req, timeout=120) as r:
        assert r.headers["Content-Type"].startswith("text/event-stream")
        for raw in r:
            line = raw.decode().rstrip("\n")
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                events.append(ev)
                if ev["type"] == "done":
                    break
    return events


def test_analyze_then_run_autosync_streams_steps(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    s, ana, _ = _call(server, "POST", "/api/actions/autosync/analyze")
    assert s == 200 and ana["allowed"] and len(ana["lines"]) == 4
    # Avant toute action, le dossier de sauvegarde n'existe pas : la page n'offre pas de l'ouvrir
    assert ana["backup_dir"] and ana["backup_exists"] is False
    # Les langues citées sont celles déjà installées, pas un choix fait ici
    assert "déjà installées (fr)" in ana["lines"][0]
    s, body, _ = _call(server, "POST", "/api/actions/autosync/run")
    assert s == 202
    events = _sse(server, body["job_id"])
    assert events[-1]["status"] == "done", events[-1]
    assert _call(server, "POST", "/api/actions/autosync/analyze")[1]["backup_exists"] is True
    assert any(e["type"] == "step" for e in events)
    s, snap, _ = _call(server, "GET", f"/api/jobs/{body['job_id']}")
    assert s == 200 and snap["status"] == "done"
    # Job terminé : la reconnexion rejoue l'état courant puis la fin
    replay = _sse(server, body["job_id"])
    assert replay[0]["type"] == "step" and replay[-1]["type"] == "done"


def test_run_refused_when_not_allowed(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    assert _call(server, "POST", "/api/actions/prepare/run")[0] == 409


def test_actions_need_plugin(server):
    assert _call(server, "POST", "/api/actions/autosync/analyze")[0] == 400
    assert _call(server, "POST", "/api/actions/nope/analyze")[0] == 404


def test_jobs_unknown_and_events_need_key(server):
    assert _call(server, "GET", "/api/jobs/zzz")[0] == 404
    assert _call(server, "GET", "/api/jobs/zzz/events")[0] == 404
    assert _call(server, "GET", "/api/jobs/zzz/events", key=False)[0] == 403


def test_backups_needs_plugin_then_lists(server, plugin_dir):
    assert _call(server, "GET", "/api/backups")[0] == 400
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    s, body, _ = _call(server, "GET", "/api/backups")
    assert s == 200 and isinstance(body["sources"], list)


def test_revert_info_needs_plugin_then_lists(server, plugin_dir):
    assert _call(server, "GET", "/api/revert")[0] == 400
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    status, body, _h = _call(server, "GET", "/api/revert")
    assert status == 200
    assert body["files"] == 0
    names = [lang["name"] for lang in body["langs"]]
    assert "TranslatedStrings_fr.txt" in names
    assert all(isinstance(lang["generated"], bool) for lang in body["langs"])


def test_translations_get_save_conflict_restore(server, plugin_dir):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    s, table, _ = _call(server, "GET", "/api/translations/fr")
    assert s == 200 and table["total"] > 0
    key = table["rows"][0]["key"]
    s, res, _ = _call(server, "POST", "/api/translations/fr",
                      {"version": table["version"], "changes": {key: "Bonjour"}, "force": []})
    assert s == 200 and res["saved"] == 1 and res["backup_dir"]
    s, _, _ = _call(server, "POST", "/api/translations/fr",
                    {"version": table["version"], "changes": {key: "Encore"}, "force": []})
    assert s == 409
    s, back, _ = _call(server, "POST", "/api/translations/fr/restore", {"backup_dir": res["backup_dir"]})
    assert s == 200 and back["version"]
    safety = os.path.join(back["backup_dir"], "TranslatedStrings_fr.txt.bak")
    assert os.path.isfile(safety)
    with open(safety, encoding="utf-8") as f:
        assert "Bonjour" in f.read()  # état d'avant la restauration
    assert _call(server, "GET", "/api/translations/fr")[1]["rows"][0]["value"] == table["rows"][0]["value"]
    assert _call(server, "GET", "/api/translations/de")[0] == 404


def test_translations_bad_requests(server, plugin_dir, tmp_path):
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    table = _call(server, "GET", "/api/translations/fr")[1]
    assert _call(server, "GET", "/api/translations/..%2Fx")[0] == 404
    assert _call(server, "POST", "/api/translations/fr", {"changes": {}})[0] == 400
    assert _call(server, "POST", "/api/translations/fr",
                 {"version": table["version"], "changes": {"__nope__": "x"}, "force": []})[0] == 400
    # restauration hors du dossier temporaire du plugin : refusée
    assert _call(server, "POST", "/api/translations/fr/restore", {"backup_dir": str(tmp_path)})[0] == 400
    assert _call(server, "POST", "/api/translations/fr/restore", {})[0] == 400


def test_restore_refused_without_bak_in_temp_folder(server, plugin_dir):
    from core.paths import get_i18n_kit_path

    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    empty = os.path.join(get_i18n_kit_path(plugin_dir), "empty_session")
    os.makedirs(empty)
    s, _body, _h = _call(server, "POST", "/api/translations/fr/restore", {"backup_dir": empty})
    assert s == 400
    # un .bak vide (non analysable comme fichier de langue) est refusé lui aussi
    with open(os.path.join(empty, "TranslatedStrings_fr.txt.bak"), "w", encoding="utf-8"):
        pass
    assert _call(server, "POST", "/api/translations/fr/restore", {"backup_dir": empty})[0] == 400


def _target_lang(server, plugin_dir):
    """Plugin choisi, et code d'une langue cible installée (la référence est exclue)."""
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    languages = _call(server, "GET", "/api/state")[1]["plugin"]["languages"]
    assert languages, "le plugin de test doit avoir une langue cible"
    return languages[0]["code"]


def test_export_then_import_round_trip(server, plugin_dir):
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    keys = [row["key"] for row in table["rows"]][:3]
    status, body, _h = _call(server, "POST", f"/api/translations/{lang}/export",
                             {"keys": keys, "chunk": 0, "with_corpora": False})
    assert status == 200 and body["rows"] == 3 and len(body["files"]) == 1
    filled = "\n".join(f"[KEY] {key}\n[FR] \u2192 Traduction {n}" for n, key in enumerate(keys))
    status, body, _h = _call(server, "POST", f"/api/translations/{lang}/import",
                             {"content": filled, "version": table["version"]})
    assert status == 200, body
    assert body["applied"] == 3
    rows = {r["key"]: r for r in _call(server, "GET", f"/api/translations/{lang}")[1]["rows"]}
    assert rows[keys[0]]["value"] == "Traduction 0"
    assert rows[keys[0]]["state"] == "review"


def test_import_refuses_a_stale_version(server, plugin_dir):
    lang = _target_lang(server, plugin_dir)
    key = _call(server, "GET", f"/api/translations/{lang}")[1]["rows"][0]["key"]
    assert _call(server, "POST", f"/api/translations/{lang}/import",
                 {"content": f"[KEY] {key}\n[FR] \u2192 X", "version": "0:0"})[0] == 409


def test_import_reports_an_unknown_key_instead_of_failing(server, plugin_dir):
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    body = _call(server, "POST", f"/api/translations/{lang}/import",
                 {"content": "[KEY] $$$/Absente\n[FR] \u2192 X", "version": table["version"]})[1]
    assert body["applied"] == 0 and body["rejected"][0]["key"] == "$$$/Absente"


def test_export_needs_known_keys(server, plugin_dir):
    lang = _target_lang(server, plugin_dir)
    assert _call(server, "POST", f"/api/translations/{lang}/export",
                 {"keys": ["$$$/Absente"], "chunk": 0, "with_corpora": False})[0] == 400


def test_config_accepts_an_existing_corpora_dir_and_rejects_a_missing_one(server, tmp_path):
    existing = str(tmp_path)
    assert _call(server, "POST", "/api/config", {"corpora_dirs": [existing]})[0] == 200
    assert _call(server, "GET", "/api/config")[1]["corpora_dirs"] == [existing]
    assert _call(server, "POST", "/api/config", {"corpora_dirs": ["Z:/nulle/part"]})[0] == 400


def test_import_treats_a_re_escaped_quote_as_unchanged(server, plugin_dir):
    """L'en-tête demande à l'IA d'écrire \\" ; une valeur déjà validée ne doit pas repasser à faire."""
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    row = next(r for r in table["rows"] if '"' in r["value"])
    escaped = row["value"].replace('"', '\\"')
    body = _call(server, "POST", f"/api/translations/{lang}/import",
                 {"content": f"[KEY] {row['key']}\n[{lang.upper()}] → {escaped}",
                  "version": table["version"]})[1]
    assert body["unchanged"] == 1 and body["applied"] == 0
    after = {r["key"]: r for r in _call(server, "GET", f"/api/translations/{lang}")[1]["rows"]}
    assert after[row["key"]]["state"] == row["state"]


def test_import_rejects_only_the_entry_carrying_a_control_character(server, plugin_dir):
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    good, bad = table["rows"][0]["key"], table["rows"][1]["key"]
    content = (f"[KEY] {good}\n[{lang.upper()}] → Correcte\n"
               f"[KEY] {bad}\n[{lang.upper()}] → Trier\tpar date\n")
    status, body, _h = _call(server, "POST", f"/api/translations/{lang}/import",
                             {"content": content, "version": table["version"]})
    assert status == 200, body
    assert body["applied"] == 1
    assert [r["key"] for r in body["rejected"]] == [bad]


def test_import_refuses_an_entry_whose_placeholder_is_lost(server, plugin_dir):
    import os

    key = "$$$/Test/WithToken"
    for name, value in (("en", "Copied %1 photos"), ("fr", "Copied %1 photos")):
        path = os.path.join(plugin_dir, f"TranslatedStrings_{name}.txt")
        if os.path.isfile(path):
            with open(path, "a", encoding="utf-8") as f:
                f.write(f'"{key}={value}"\n')
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    row = next(r for r in table["rows"] if r["key"] == key)
    assert row["tokens"] == ["%1"]
    body = _call(server, "POST", f"/api/translations/{lang}/import",
                 {"content": f"[KEY] {key}\n[{lang.upper()}] → sans jeton",
                  "version": table["version"]})[1]
    assert body["applied"] == 0
    assert [r["key"] for r in body["rejected"]] == [key]


def test_import_counts_empty_and_unchanged_separately(server, plugin_dir):
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    rows = table["rows"]
    content = (f"[KEY] {rows[0]['key']}\n[{lang.upper()}] → {rows[0]['value']}\n"
               f"[KEY] {rows[1]['key']}\n[{lang.upper()}] → \n")
    body = _call(server, "POST", f"/api/translations/{lang}/import",
                 {"content": content, "version": table["version"]})[1]
    assert body["unchanged"] == 1 and body["empty"] == 1 and body["applied"] == 0


def test_import_accepts_a_file_path(server, plugin_dir, tmp_path):
    lang = _target_lang(server, plugin_dir)
    table = _call(server, "GET", f"/api/translations/{lang}")[1]
    key = table["rows"][0]["key"]
    source = tmp_path / "revenu.txt"
    source.write_text(f"[KEY] {key}\n[{lang.upper()}] → Depuis un fichier\n", encoding="utf-8")
    body = _call(server, "POST", f"/api/translations/{lang}/import",
                 {"paths": [str(source)], "version": table["version"]})[1]
    assert body["applied"] == 1
    after = {r["key"]: r for r in _call(server, "GET", f"/api/translations/{lang}")[1]["rows"]}
    assert after[key]["value"] == "Depuis un fichier"
