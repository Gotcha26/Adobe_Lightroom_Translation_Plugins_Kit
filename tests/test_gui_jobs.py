import sys

import pytest

from gui import jobs


def _drain(job):
    out = []
    while not job.events.empty():
        out.append(job.events.get_nowait())
    return out


def test_job_runs_steps_and_captures_output():
    def runner(ctx):
        ctx.step("Un")
        print("\x1b[32mvert\x1b[0m ok")
        ctx.step("Deux")
        return {"n": 2}
    m = jobs.JobManager()
    job = m.wait(m.start("test", runner).id, timeout=5)
    assert job.status == "done" and job.summary == {"n": 2}
    assert [s["status"] for s in job.steps] == ["done", "done"]
    ev = _drain(job)
    assert {"type": "log", "line": "vert ok"} in ev
    assert ev[-1]["type"] == "done" and ev[-1]["status"] == "done"


def test_job_failure_releases_lock():
    def bad(ctx):
        ctx.step("Boum")
        raise RuntimeError("plugin disparu")
    m = jobs.JobManager()
    job = m.wait(m.start("bad", bad).id, timeout=5)
    assert job.status == "failed" and job.error == "plugin disparu"
    assert job.steps[-1]["status"] == "failed"
    assert _drain(job)[-1]["type"] == "done"
    ok = m.wait(m.start("ok", lambda ctx: {}).id, timeout=5)
    assert ok.status == "done"


def test_second_job_refused_while_running():
    import threading
    gate = threading.Event()
    m = jobs.JobManager()
    job = m.start("slow", lambda ctx: (gate.wait(5), {})[1])
    with pytest.raises(jobs.Busy):
        m.start("other", lambda ctx: {})
    gate.set()
    m.wait(job.id, timeout=5)
    assert job.status == "done"


def test_input_inside_job_raises_eof_not_blocks():
    m = jobs.JobManager()
    before = sys.stdin
    job = m.wait(m.start("in", lambda ctx: input("?")).id, timeout=5)
    assert job.status == "failed"
    assert sys.stdin is before  # restauré


def test_partial_last_line_flushed_and_snapshot_serialisable():
    import json
    m = jobs.JobManager()
    job = m.wait(m.start("p", lambda ctx: print("fin sans saut", end="") or {}).id, timeout=5)
    assert {"type": "log", "line": "fin sans saut"} in _drain(job)
    assert json.dumps(job.snapshot())
    assert m.get(job.id) is job
    with pytest.raises(KeyError):
        m.wait("inconnu", timeout=1)
