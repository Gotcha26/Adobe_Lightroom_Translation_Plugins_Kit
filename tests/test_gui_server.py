"""Tests du serveur HTTP local de la GUI web (jeton, statiques, routes d'état)."""

import http.client
import urllib.error
import urllib.request

import pytest

from tests.conftest import _call, write_extractor_session  # helpers partagés (tests/conftest.py)


def test_index_requires_key_then_sets_cookie(server):
    s, _, _ = _call(server, "GET", "/", key=False)
    assert s == 403
    req = urllib.request.Request(f"http://127.0.0.1:{server.port}/?key={server.token}")
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 200 and "lrtk_key=" in r.headers["Set-Cookie"]
        assert r.headers["Cache-Control"] == "no-store"


def test_api_refuses_without_key(server):
    assert _call(server, "GET", "/api/state", key=False)[0] == 403


def test_post_refuses_foreign_origin(server):
    assert _call(server, "POST", "/api/lang", {"lang": "en"}, origin="http://evil.test")[0] == 403


def test_static_traversal_is_404(server):
    assert _call(server, "GET", "/../pyproject.toml")[0] == 404


def test_state_without_plugin(server):
    s, body, _ = _call(server, "GET", "/api/state")
    assert s == 200 and body["plugin"] is None and body["busy"] is False
    assert body["ui_lang"] == "fr" and "en" in body["languages_available"]


def test_set_plugin_strips_quotes(server, plugin_dir):
    s, body, _ = _call(server, "POST", "/api/plugin", {"path": f'  "{plugin_dir}" '})
    assert s == 200 and body["valid"] and body["prepared"]
    assert [lang["code"] for lang in body["languages"]] == ["fr"]
    assert _call(server, "GET", "/api/state")[1]["plugin"]["path"] == body["path"]


def test_set_plugin_invalid_is_400(server, tmp_path):
    s, body, _ = _call(server, "POST", "/api/plugin", {"path": str(tmp_path / "nope")})
    assert s == 400 and body["error"]


def test_i18n_dictionary_and_lang_switch(server):
    s, fr, _ = _call(server, "GET", "/api/i18n")
    assert s == 200 and fr["prepare.title"] == "Préparer mon plugin"
    assert _call(server, "POST", "/api/lang", {"lang": "en"})[0] == 200
    assert _call(server, "GET", "/api/state")[1]["ui_lang"] == "en"
    assert _call(server, "POST", "/api/lang", {"lang": "xx"})[0] == 400


def test_fs_routes(server, tmp_path):
    assert _call(server, "GET", "/api/fs/roots")[1]["roots"]
    s, body, _ = _call(server, "GET", f"/api/fs/list?path={urllib.request.quote(str(tmp_path))}")
    assert s == 200 and body["path"]


def test_config_roundtrip(server):
    assert _call(server, "POST", "/api/config", {"prefix": "$$$/Gui"})[0] == 200
    assert _call(server, "GET", "/api/config")[1]["prefix"] == "$$$/Gui"
    assert _call(server, "POST", "/api/config", {"plugin_path": "x"})[0] == 400


def test_unknown_route_404(server):
    assert _call(server, "GET", "/api/nope")[0] == 404


def _raw(server, method, path, headers=None, body=b""):
    """Requête brute (http.client) pour les en-têtes que urllib refuse ou normalise."""
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    try:
        conn.putrequest(method, path)
        for name, value in (headers or {}).items():
            conn.putheader(name, value)
        conn.endheaders(body)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def test_wrong_token_is_403_and_cookie_auth_works(server):
    assert _raw(server, "GET", "/api/state", {"X-LRTK-Key": "faux"})[0] == 403
    assert _raw(server, "GET", "/api/state", {"Cookie": f"lrtk_key={server.token}"})[0] == 200
    assert _raw(server, "GET", "/api/state", {"Cookie": "lrtk_key=faux"})[0] == 403


def test_quit_refuses_foreign_origin(server):
    assert _call(server, "POST", "/api/quit", {}, origin="http://evil.test")[0] == 403


def test_localhost_origin_is_accepted(server):
    assert _call(server, "POST", "/api/lang", {"lang": "fr"}, origin=f"http://localhost:{server.port}")[0] == 200
    assert _call(server, "POST", "/api/lang", {"lang": "fr"}, origin=f"http://127.0.0.1:{server.port}")[0] == 200


@pytest.mark.parametrize("path", ["/%2e%2e/pyproject.toml", "/..%5cpyproject.toml", "/a\\..\\b.js",
                                  "/C:/x/a.js", "/D:/x/a.js"])
def test_static_traversal_variants_are_404(server, path):
    assert _raw(server, "GET", path)[0] == 404


@pytest.mark.parametrize("length", ["-1", "abc"])
def test_bad_content_length_is_400(server, length):
    status, _body = _raw(server, "POST", "/api/lang",
                         {"X-LRTK-Key": server.token, "Content-Length": length})
    assert status == 400


def test_non_ascii_key_is_403(server):
    assert _raw(server, "GET", "/api/state", {"X-LRTK-Key": "é"})[0] == 403
    assert _raw(server, "GET", "/?key=%C3%A9")[0] == 403


def test_i18n_in_english_then_back(server):
    assert _call(server, "POST", "/api/lang", {"lang": "en"})[0] == 200
    s, en, _ = _call(server, "GET", "/api/i18n")
    assert s == 200 and en["prepare.title"]
    assert _call(server, "POST", "/api/lang", {"lang": "fr"})[0] == 200
    assert _call(server, "GET", "/api/i18n")[1]["prepare.title"] == "Préparer mon plugin"


def test_handler_exception_is_generic_500(server):
    def boom(query, body):
        raise RuntimeError("secret interne")

    server.api._routes[("GET", "/api/state")] = boom
    s, body, _ = _call(server, "GET", "/api/state")
    assert s == 500 and body["error"] and "secret" not in body["error"]


def test_body_too_large_is_413(server):
    big = {"path": "x" * (1024 * 1024 + 10)}
    assert _call(server, "POST", "/api/plugin", big)[0] == 413


def test_serve_forever_returns_after_shutdown(toolkit_root, isolated_config):
    import threading

    from gui.server import GuiServer

    gui = GuiServer(toolkit_root, 0, False)
    gui.start()
    done = threading.Thread(target=gui.serve_forever, daemon=True)
    done.start()
    gui.shutdown()
    gui.shutdown()  # idempotent
    done.join(3)
    assert not done.is_alive()


def test_translation_rows_carry_their_origins(server, plugin_dir):
    from gui.translations import load_language

    # Clé = première clé de TranslatedStrings_fr.txt de la fixture ; session fabriquée la citant
    # dans ui/Dialog.lua ligne 12, rôle "tooltip"
    key = load_language(plugin_dir, "fr").rows[0].key
    write_extractor_session(plugin_dir, "20260101_000000", {"ui/Dialog.lua": [(12, "tooltip", key)]})
    _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    status, table, _ = _call(server, "GET", "/api/translations/fr")
    assert status == 200
    rows = table["rows"]
    row = next(r for r in rows if r["key"] == key)
    assert row["origins"] == [{"path": "ui/Dialog.lua", "line": 12, "role": "tooltip", "role_label": "infobulle"}]
    assert all(r["origins"] == [] for r in rows if r["key"] != key)
    # Indicateur « référence modifiée » transmis à la page (#49)
    assert all(r["ref_changed"] is False for r in rows)
