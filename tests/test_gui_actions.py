import os
from gui import actions, jobs

def _unprepared(plugin_dir):
    for n in os.listdir(plugin_dir):
        if n.startswith("TranslatedStrings_"):
            os.remove(os.path.join(plugin_dir, n))
    return plugin_dir

def test_is_prepared(plugin_dir):
    assert actions.is_prepared(plugin_dir)
    assert not actions.is_prepared(_unprepared(plugin_dir))

def test_prepare_refused_on_prepared_plugin(plugin_dir, isolated_config):
    res = actions.analyze("prepare", plugin_dir)
    assert res["allowed"] is False and res["reason"]

def test_prepare_analyze_leaves_no_session(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    res = actions.analyze("prepare", p)
    assert res["allowed"] and res["details"]["files"]
    assert any("LOC" in line for line in res["lines"])
    assert not os.path.isdir(os.path.join(p, "__i18n_tmp__")) or not os.listdir(os.path.join(p, "__i18n_tmp__"))

def test_prepare_run_installs_reference(plugin_dir, isolated_config):
    p = _unprepared(plugin_dir)
    m = jobs.JobManager()
    job = m.wait(m.start("prepare", actions.runner("prepare", p)).id, timeout=60)
    assert job.status == "done", job.error
    assert [s["label"] for s in job.steps] == ["Extraction", "Pose des clés LOC",
                                               "Installation du fichier de langue de référence", "Rapport"]
    assert os.path.isfile(os.path.join(p, "TranslatedStrings_en.txt"))
    assert job.summary["replacements"] > 0 and os.path.isdir(job.summary["report_dir"])

def test_autosync_analyze_counts(plugin_dir, isolated_config):
    res = actions.analyze("autosync", plugin_dir)
    assert res["allowed"] and len(res["lines"]) == 4
    assert isinstance(res["details"]["added"], list)

def test_autosync_run_reports_todo_per_language(plugin_dir, isolated_config):
    m = jobs.JobManager()
    job = m.wait(m.start("autosync", actions.runner("autosync", plugin_dir)).id, timeout=120)
    assert job.status == "done", job.error
    assert "fr" in job.summary["todo"] and job.summary["errors"] == []

def test_unknown_action():
    import pytest
    with pytest.raises(actions.UnknownAction):
        actions.analyze("nope", ".")
