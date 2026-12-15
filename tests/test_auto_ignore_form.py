"""Écart d'office (#51) : règles de forme des textes techniques à vérifier.
Un texte d'interface ne doit jamais être pris (garde-fous).
"""

import pytest

from tools.extractor.auto_ignore import FORM_KINDS, form_reason, owner_reason

TECHNICAL = [
    ("%.1f", "format"), ("%%%02X", "format"), ("%s=%s", "format"),
    ("%04d-%02d-%02d %02d:%02d", "format"), ("%d.%d.%d", "format"),
    ("LR_size_maxWidth", "identifier"), ("PWP_albumAssociation", "identifier"),
    ("piwigoSession_", "identifier"), ("_PLUGIN", "identifier"),
    ("%s/picture.php?/%s/category/%s", "path"), ("C:/Windows/py.exe", "path"),
    ("C:/Program Files (x86)/ffmpeg/bin/ffmpeg.exe", "path"),
    ("video/mp4", "mime"), ("video/x-msvideo", "mime"),
    (' --log-file "', "command"), (" --mode batch", "command"), (" 2>nul", "command"),
    (" 2>/dev/null", "command"), ('cmd /c "', "command"), ('" --mode check > "', "command"),
    ("{{title}}", "template"), ("<nil>", "template"),
    ("xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx", "template"),
    ("rank ASC", "sql"),
    # Codes de date (os.date, LrDate) ; commandes d'installation
    ("%Y-%m-%d %H:%M", "format"), ("%H:%M:%S", "format"), ("%Y%m%d-%H%M%S", "format"),
    ("winget install --id Gyan.FFmpeg", "command"), ("brew install ffmpeg", "command"),
]

UI_TEXTS = [
    "Dimensions", "On/Off", "Long Edge", "%d photo(s) removed from the album", " (id ", " MB)",
    "Error: Cannot connect to Piwigo server.", "Small (480p)", "Version:", "-- Generated: ",
    "Album -> Edit -> Sort order", "KwSynonyms", "FFmpeg",
    # Relecture finale : textes d'interface pris à tort par une première version des règles
    "Загрузка завершена", "保存する", "Où ?", "À %s", "Album/Category:", "Width/Height:",
    "Yes/No?", "KB/s:", "<none>", "<unknown>", 'Go to File > "Plug-in Manager"', "-none-",
    "Use --help for details", "Brew install guide", "Date: %Y",
]


@pytest.mark.parametrize("text,kind", TECHNICAL)
def test_form_reason_kinds(text, kind):
    assert kind in FORM_KINDS
    assert form_reason(text) == kind


@pytest.mark.parametrize("text", UI_TEXTS)
def test_form_reason_keeps_ui_text(text):
    assert form_reason(text) is None


def test_owner_reason_system_functions():
    # Arguments des fonctions système de Lua (os.*, io.*) : jamais des textes affichés
    assert owner_reason("os.getenv") == "system"
    assert owner_reason("os.date") == "system"
    assert owner_reason("io.open") == "system"
    assert owner_reason("LrDialogs.message") is None
    assert owner_reason("utils.os.helper") is None
    assert owner_reason(None) is None
