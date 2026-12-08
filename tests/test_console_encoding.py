"""Un outil lancé directement ne plante pas sur une console non UTF-8.

Une console Windows (cp1252) ne sait pas écrire `✓` : l'Extractor lancé en
`python -m tools.extractor.main` s'arrêtait sur UnicodeEncodeError.
"""

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("module", [
    "tools.extractor.main",
    "tools.applicator.main",
    "tools.translator.main",
])
def test_tool_runs_on_cp1252_console(module, plugin_dir, toolkit_root):
    args = [sys.executable, "-m", module]
    if module == "tools.translator.main":
        args += ["install", "--help"]
    else:
        args += ["--plugin-path", plugin_dir, "--prefix", "$$$/Test", "--yes"]
        if module == "tools.applicator.main":
            args.remove("--prefix")
            args.remove("$$$/Test")
            args.append("--dry-run")
    result = subprocess.run(
        args, cwd=toolkit_root, capture_output=True, stdin=subprocess.DEVNULL, timeout=120,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    stderr = result.stderr.decode("utf-8", errors="replace")
    assert "UnicodeEncodeError" not in stderr, stderr
