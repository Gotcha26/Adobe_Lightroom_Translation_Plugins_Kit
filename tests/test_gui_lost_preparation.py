"""Plugin préparé auparavant mais dont les fichiers de langue sont absents (autre branche Git) :
/api/state le signale avec la branche courante, pour ne pas tout retrier ou repréparer par erreur.
"""

import glob
import os

import pytest

from conftest import _call
from gui.git_info import current_branch


def _applicator_session(plugin_dir):
    from core.paths import get_i18n_kit_path
    backup = os.path.join(get_i18n_kit_path(plugin_dir), "2_Applicator", "20261227_120000", "backups")
    os.makedirs(backup)
    with open(os.path.join(backup, "Info.lua.bak"), "w", encoding="utf-8") as f:
        f.write("return {}\n")


def _remove_languages(plugin_dir):
    for path in glob.glob(os.path.join(plugin_dir, "TranslatedStrings_*.txt")):
        os.remove(path)


def _state(server, plugin_dir):
    status, body, _ = _call(server, "POST", "/api/plugin", {"path": plugin_dir})
    assert status == 200, body
    return _call(server, "GET", "/api/state")[1]["plugin"]


def test_lost_preparation_is_reported_with_the_branch(server, plugin_dir, tmp_path):
    _applicator_session(plugin_dir)
    _remove_languages(plugin_dir)
    git = os.path.join(plugin_dir, ".git")
    os.makedirs(git)
    with open(os.path.join(git, "HEAD"), "w", encoding="utf-8") as f:
        f.write("ref: refs/heads/main\n")
    plugin = _state(server, plugin_dir)
    assert (plugin["prepared"], plugin["lost_preparation"], plugin["branch"]) == (False, True, "main")


def test_nothing_to_report_when_prepared_or_never_prepared(server, plugin_dir):
    _applicator_session(plugin_dir)
    assert _state(server, plugin_dir)["lost_preparation"] is False   # préparé


def test_never_prepared_plugin_is_not_reported(server, plugin_dir):
    _remove_languages(plugin_dir)
    assert _state(server, plugin_dir)["lost_preparation"] is False   # aucune session


@pytest.mark.parametrize("head, expected", [
    ("ref: refs/heads/feat/i18n-traduction\n", "feat/i18n-traduction"),
    ("4847197aa0c1d2e3f405162738495a6b7c8d9e0f\n", None),   # HEAD détachée
    ("", None),
])
def test_branch_read_from_a_parent_repository(tmp_path, head, expected):
    plugin = tmp_path / "repo" / "x.lrplugin"
    plugin.mkdir(parents=True)
    (tmp_path / "repo" / ".git").mkdir()
    (tmp_path / "repo" / ".git" / "HEAD").write_text(head, encoding="utf-8")
    assert current_branch(str(plugin)) == expected


def test_branch_of_a_linked_worktree(tmp_path):
    target = tmp_path / "main" / ".git" / "worktrees" / "wt"
    target.mkdir(parents=True)
    (target / "HEAD").write_text("ref: refs/heads/essai\n", encoding="utf-8")
    work = tmp_path / "wt"
    work.mkdir()
    (work / ".git").write_text(f"gitdir: {target}\n", encoding="utf-8")
    assert current_branch(str(work)) == "essai"


def test_unreadable_git_data_gives_no_branch(tmp_path):
    (tmp_path / ".git").write_text("autre chose\n", encoding="utf-8")
    assert current_branch(str(tmp_path)) is None
