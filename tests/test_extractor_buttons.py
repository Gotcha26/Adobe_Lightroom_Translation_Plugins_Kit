"""Libellés de boutons : traduits quand ils sont affichés, même s'ils figurent parmi
les mots ignorés ailleurs ('Close', 'Cancel'… servent aussi d'identifiants).
"""

import pytest

from tests.test_extractor_positions import _texts


@pytest.mark.parametrize("source, expected", [
    ('LrDialogs.presentModalDialog { actionVerb = "Close" }\n', ["Close"]),
    ('local r = LrDialogs.confirm("Import albums", "Really do it", "Import", "Cancel")\n',
     ["Cancel", "Import", "Import albums", "Really do it"]),
    ('local r = LrDialogs.confirm(\n    "Reset all",\n    "Cannot be undone",\n'
     "    'Reset',\n    \"Cancel\")\n",
     ["Cancel", "Cannot be undone", "Reset", "Reset all"]),
    ('if r == "cancel" then end\n', []),
    ('LrDialogs.message("Upload done", "All good", "info")\n', ["All good", "Upload done"]),
    ('LrDialogs.presentModalDialog { title = x, cancelVerb = "< exclude >" }\n', []),
])
def test_button_labels(tmp_path, source, expected):
    assert _texts(tmp_path, source) == expected
