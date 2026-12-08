"""
Nom du fichier : test_gui_sources.py

Description :
Lecture confinée d'un fichier Lua du plugin (gui.sources) : un test par règle — chemin qui
sort du plugin, chemin absolu, octet nul, lecteur ou flux NTFS, fichier non Lua ou absent,
taille plafonnée, UTF-8 invalide remplacé, lien symbolique vers l'extérieur.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr
"""

import os

import pytest

from gui import sources


def _status(plugin, rel):
    """Statut de `SourceRefused`, ou 200 si la lecture réussit."""
    try:
        sources.read_plugin_source(plugin, rel)
    except sources.SourceRefused as e:
        return e.status
    return 200


def _write_bytes(path, data):
    with open(path, "wb") as f:
        f.write(data)


def test_reads_a_lua_file_of_a_subfolder(plugin_dir):
    with open(os.path.join(plugin_dir, "ui", "Dialog.lua"), encoding="utf-8", newline="") as f:
        expected = f.read()
    assert sources.read_plugin_source(plugin_dir, "ui/Dialog.lua") == expected


def test_keeps_crlf_line_endings(plugin_dir):
    _write_bytes(os.path.join(plugin_dir, "crlf.lua"), b"a = 1\r\nb = 2\r\n")
    assert sources.read_plugin_source(plugin_dir, "crlf.lua") == "a = 1\r\nb = 2\r\n"


@pytest.mark.parametrize("rel", ["../outside.lua", "ui/../../outside.lua"])
def test_refuses_a_path_leaving_the_plugin(plugin_dir, rel):
    _write_bytes(os.path.join(os.path.dirname(plugin_dir), "outside.lua"), b"x = 1\n")
    assert _status(plugin_dir, rel) == 400


def test_refuses_an_absolute_path_even_inside_the_plugin(plugin_dir):
    assert _status(plugin_dir, os.path.join(plugin_dir, "PWExport.lua")) == 400


@pytest.mark.parametrize("rel", ["", "/PWExport.lua", "\\PWExport.lua"])
def test_refuses_empty_and_rooted_paths(plugin_dir, rel):
    assert _status(plugin_dir, rel) == 400


@pytest.mark.parametrize("rel", ["a\x00.lua", "C:PWExport.lua", "PWExport.lua:x.lua"])
def test_refuses_nul_bytes_drives_and_streams(plugin_dir, rel):
    assert _status(plugin_dir, rel) == 400


@pytest.mark.parametrize("rel", ["TranslatedStrings_fr.txt", "missing.lua", "ui"])
def test_only_existing_lua_files_are_readable(plugin_dir, rel):
    assert _status(plugin_dir, rel) == 404


def test_extension_case_is_ignored(plugin_dir):
    _write_bytes(os.path.join(plugin_dir, "Upper.LUA"), b"x = 1\n")
    assert sources.read_plugin_source(plugin_dir, "Upper.LUA") == "x = 1\n"


def test_refuses_a_file_over_the_size_cap(plugin_dir):
    _write_bytes(os.path.join(plugin_dir, "big.lua"), b"-" * (sources.MAX_SOURCE_BYTES + 1))
    assert _status(plugin_dir, "big.lua") == 413


def test_a_file_at_the_size_cap_is_readable(plugin_dir):
    _write_bytes(os.path.join(plugin_dir, "cap.lua"), b"-" * sources.MAX_SOURCE_BYTES)
    assert len(sources.read_plugin_source(plugin_dir, "cap.lua")) == sources.MAX_SOURCE_BYTES


def test_invalid_utf8_is_replaced_not_fatal(plugin_dir):
    _write_bytes(os.path.join(plugin_dir, "bad.lua"), b"x = '\xff'\n")
    assert "�" in sources.read_plugin_source(plugin_dir, "bad.lua")


def test_refuses_a_symlink_pointing_outside(plugin_dir, tmp_path):
    target = tmp_path / "elsewhere.lua"
    target.write_bytes(b"x = 1\n")
    try:
        os.symlink(str(target), os.path.join(plugin_dir, "link.lua"))
    except (OSError, NotImplementedError):
        pytest.skip("création de lien symbolique non autorisée sur ce poste")
    assert _status(plugin_dir, "link.lua") == 400


def test_refusal_carries_a_message(plugin_dir):
    with pytest.raises(sources.SourceRefused) as exc:
        sources.read_plugin_source(plugin_dir, "missing.lua")
    assert exc.value.message and str(exc.value) == exc.value.message
