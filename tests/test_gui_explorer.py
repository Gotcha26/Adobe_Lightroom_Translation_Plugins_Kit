import os

import pytest

from gui import explorer


def test_list_roots_not_empty():
    roots = explorer.list_roots()
    assert roots and all(os.path.isdir(r["path"]) for r in roots)


def test_list_dir_only_dirs_plugins_first(tmp_path):
    (tmp_path / "zeta").mkdir()
    (tmp_path / "Alpha.lrplugin").mkdir()
    (tmp_path / "beta").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "file.txt").write_text("x")
    res = explorer.list_dir(str(tmp_path))
    assert [e["name"] for e in res["entries"]] == ["Alpha.lrplugin", "beta", "zeta"]
    assert res["entries"][0]["is_plugin"] and not res["entries"][1]["is_plugin"]
    assert res["parent"] == os.path.dirname(str(tmp_path))


def test_list_dir_rejects_file(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    with pytest.raises(explorer.NotADirectory):
        explorer.list_dir(str(f))


def test_list_dir_root_has_no_parent():
    root = explorer.list_roots()[0]["path"]
    assert explorer.list_dir(root)["parent"] is None
