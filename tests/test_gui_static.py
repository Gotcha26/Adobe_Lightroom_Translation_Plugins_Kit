"""
Nom du fichier : test_gui_static.py

Description :
Contrôles statiques de gui/static : aucune ressource externe, page d'entrée en module ES,
et toutes les clés `t('...')` utilisées existent dans UI_STRINGS.

Date : 2026-12-08
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr
"""

import glob
import os
import re

STATIC = os.path.join(os.path.dirname(__file__), "..", "gui", "static")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_no_external_resources():
    for path in glob.glob(os.path.join(STATIC, "**", "*.*"), recursive=True):
        text = _read(path)
        assert not re.search(r"https?://(?!127\.0\.0\.1|github\.com/Gotcha26)", text), path


def test_index_has_app_and_module_script():
    html = _read(os.path.join(STATIC, "index.html"))
    assert 'id="app"' in html and 'type="module"' in html and 'lang="fr"' in html


def test_explorer_picks_the_path_shown_in_the_field():
    js = _read(os.path.join(STATIC, "views", "explorer.js"))
    assert "current ||" not in js
    assert "pick(input.value.trim())" in js


def test_revert_is_offered_in_the_advanced_tools():
    source = _read(os.path.join(STATIC, "views", "dashboard.js"))
    assert 'tool(t("tool.revert"), "revert")' in source


def test_failed_action_offers_undo_from_any_known_backup():
    """Un revert échoué publie safety_backup_dir sans backup_dir : le bouton doit rester offert."""
    source = _read(os.path.join(STATIC, "views", "action.js"))
    assert "summary && summary.backup_dir ? undoButton" not in source
    assert "summary.backup_dir || summary.safety_backup_dir" in source


def test_translate_view_offers_the_ai_round_trip():
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    assert 't("tr.export")' in source and 't("tr.import")' in source
    assert "/export" in source and "/import" in source


def test_translate_view_has_review_filter():
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    for key in ("tr.filter.review", "tr.state.review", "tr.state.validated"):
        assert f't("{key}")' in source, key
    assert 'from "./rows.js"' in source
    css = _read(os.path.join(STATIC, "app.css"))
    assert ".state.review" in css and ".state.validated" in css


def test_translate_view_can_validate_a_row():
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    for key in ("tr.validate", "tr.unvalidate", "tr.validate.refused"):
        assert f't("{key}")' in source, key
    assert "buildChanges(" in source and "keepValidated(" in source


def test_unvalidating_a_row_clears_its_save_error():
    """Sinon le badge « Erreur » reste et « Enregistrer quand même » enregistre à vide."""
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    body = source.split("function unvalidateRow(row) {", 1)[1].split("\n  }\n", 1)[0]
    assert "delete st.errors[row.key]" in body


def test_translate_view_bulk_validates_visible_review_rows():
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    assert "bulkTargets(visibleRows()" in source
    assert 't("tr.bulk")' in source and 't("tr.bulk.confirm")' in source
    assert "window.confirm(" in source


def test_translate_view_has_no_side_panel():
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    assert "tr-panel" not in source and "drawPanel" not in source
    assert ".tr-panel" not in _read(os.path.join(STATIC, "app.css"))


def test_translate_view_edits_in_the_entry():
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    for needle in ("pendingNeighbour", "isShown", "tr-entry", 't("tr.origin.unknown")', '"Escape"'):
        assert needle in source, needle
    assert source.count("isComposing") >= 2


def test_translate_entry_survives_save_and_lets_text_be_selected():
    """Un enregistrement qui ne concerne pas l'entrée ouverte garde son textarea ; une
    sélection de texte n'ouvre pas l'entrée ; le bouton de valeur garde son texte visible
    dans son nom accessible (pas d'aria-label qui le masque)."""
    source = _read(os.path.join(STATIC, "views", "translate.js"))
    assert "drawTable(!openWritten)" in source
    # L'entrée gardée doit être encore affichée : sortie de la recherche (index -1), la liste
    # entière est redessinée au lieu de dupliquer les autres entrées autour d'elle
    kept = source.split("const kept = ", 1)[1].split(";", 1)[0]
    assert "index >= 0" in kept
    assert 'st.selected === null ? -1' in source
    assert "window.getSelection().isCollapsed" in source
    assert '"aria-label": `${t("tr.open")}' not in source


def test_translate_view_opens_the_source_viewer():
    """Les origines ouvrent le lecteur modal : chemin encodé (parse_qs changerait + en
    espace), coloration Lua, ligne déplacée ou introuvable annoncée, flash désactivable."""
    translate = _read(os.path.join(STATIC, "views", "translate.js"))
    assert 'from "./source.js"' in translate and "createSourceViewer" in translate
    source = _read(os.path.join(STATIC, "views", "source.js"))
    for needle in ('from "../lua.js"', "showModal", "/api/source", 't("src.moved")',
                   't("src.missing")', "encodeURIComponent"):
        assert needle in source, needle
    css = _read(os.path.join(STATIC, "app.css"))
    for needle in ("prefers-reduced-motion", ".src-line.flash", ".tok-loc-key"):
        assert needle in css, needle


def test_no_conditional_null_is_passed_to_replace_children():
    """replaceChildren est la méthode DOM : un null y devient le texte « null »,
    contrairement à l'aide h() qui l'ignore."""
    for path in glob.glob(os.path.join(STATIC, "**", "*.js"), recursive=True):
        # « : null); » termine un appel qui forme une instruction : replaceChildren ou
        # append. À l'intérieur d'un h(...), le null est filtré et la forme est sûre.
        assert ": null);" not in _read(path), path


def test_ai_round_trip_lives_only_in_the_translation_editor():
    """L'aller-retour IA se fait une seule fois, à la fin : dans l'éditeur de traduction, pas
    dans la page de tri."""
    translate = _read(os.path.join(STATIC, "views", "translate.js"))
    assert 'from "./ai_panel.js"' in translate
    assert "exportResult(" in translate and "sharedImportPanel(" in translate
    review = _read(os.path.join(STATIC, "views", "review.js"))
    for needle in ("ai_panel", "/api/review/export", "/api/review/import"):
        assert needle not in review, needle


def test_toolbars_name_their_filters_and_actions():
    """Tri et traduction : mêmes zones nommées « Filtrer » et « Actions »."""
    for name in ("translate.js", "review.js"):
        source = _read(os.path.join(STATIC, "views", name))
        assert 'zone("filters", t("zone.filters")' in source, name
        assert 'zone("actions", t("zone.actions")' in source, name
    css = _read(os.path.join(STATIC, "app.css"))
    assert ".zone-actions" in css and ".zone > legend" in css


def test_review_view_opens_the_source_viewer():
    """Le tri ouvre le même lecteur modal que la traduction, en repérant un texte brut ; le
    clavier du tableau se tait tant que le lecteur est ouvert."""
    review = _read(os.path.join(STATIC, "views", "review.js"))
    assert "createSourceViewer({" in review and "locate: locateText" in review
    assert "viewer.open(" in review and 'dialog[open]' in review
    assert 't("review.src.missing")' in review


def test_waiting_texts_are_announced_on_every_progress_display():
    """Des textes à trier ou en attente de « Mettre à jour » sont annoncés partout où un
    avancement est affiché : tuiles du tableau de bord, page de tri, éditeur de traduction."""
    dashboard = _read(os.path.join(STATIC, "views", "dashboard.js"))
    assert dashboard.count('get("/api/review")') == 1
    for key in ("review.tile.waiting", "review.tile.waiting_prepare", "update.waiting",
                "translate.wait_sort", "translate.wait_update", "update.blocked"):
        assert 't("%s")' % key in dashboard or '"%s"' % key in dashboard, key
    review = _read(os.path.join(STATIC, "views", "review.js"))
    assert "counts.to_apply" in review and "st.banner" not in review
    translate = _read(os.path.join(STATIC, "views", "translate.js"))
    assert 't("tr.waiting")' in translate and 'ctx.navigate("review")' in translate


def test_tile_waiting_for_a_previous_step_is_greyed():
    """Une tuile qui attend une étape précédente est grisée, la ligne qui dit laquelle ne
    l'est pas."""
    dashboard = _read(os.path.join(STATIC, "views", "dashboard.js"))
    assert dashboard.count('article.classList.toggle("waiting"') == 3
    css = _read(os.path.join(STATIC, "app.css"))
    assert ".tile.waiting > :not(.tile-wait)" in css


def test_action_view_opens_the_backup_folder():
    """Écran de confirmation (si le dossier existe déjà) et résumé : bouton vers le dossier de
    sauvegarde ; la carte de confirmation est centrée."""
    action = _read(os.path.join(STATIC, "views", "action.js"))
    assert action.count('t("action.open_backup")') == 2 and "analysis.backup_exists" in action
    css = _read(os.path.join(STATIC, "app.css"))
    assert re.search(r"\.confirm \{[^}]*margin: 0 auto;", css)
    # Progression et résumé suivent la même colonne centrée
    assert ".action-body { max-width: 760px; margin: 0 auto; }" in css


def test_translate_view_says_how_rows_become_translated():
    """« À relire » et « À faire » : la page explique valider puis enregistrer."""
    translate = _read(os.path.join(STATIC, "views", "translate.js"))
    for key in ("tr.hint.review", "tr.hint.todo", "tr.hint.save"):
        assert '"%s"' % key in translate, key
    from gui.api import UI_STRINGS
    assert {"tr.hint.review", "tr.hint.todo", "tr.hint.save"} <= set(UI_STRINGS)


def test_step_number_badge_does_not_reuse_the_action_step_class():
    """« .step » est la ligne d'une étape d'action en cours : la pastille de numéro des tuiles
    porte un autre nom, sinon elle déforme la liste des étapes."""
    dashboard = _read(os.path.join(STATIC, "views", "dashboard.js"))
    assert 'class: "step-num"' in dashboard and 'class: "step"' not in dashboard
    css = _read(os.path.join(STATIC, "app.css"))
    assert len(re.findall(r"^\.step \{", css, re.M)) == 1 and ".step-num {" in css


def test_dashboard_tiles_follow_the_workflow_order():
    dashboard = _read(os.path.join(STATIC, "views", "dashboard.js"))
    # rindex : l'appel dans renderDashboard, pas la définition de la tuile
    order = [dashboard.rindex(call) for call in (
        "prepareTile(ctx, plugin, openConfig", "reviewTile(ctx, plugin, review",
        "updateTile(ctx, plugin, review", "translateTile(ctx, plugin, review")]
    assert order == sorted(order)
    for step, title in ((1, "prepare.title"), (2, "review.title"), (3, "update.title"), (4, "translate.title")):
        assert 'tile(%d, t("%s")' % (step, title) in dashboard


def test_i18n_keys_used_in_js_exist_in_api():
    from gui.api import UI_STRINGS
    used = set()
    for path in glob.glob(os.path.join(STATIC, "**", "*.js"), recursive=True):
        used |= set(re.findall(r"""\bt\(\s*['"]([a-z0-9_.]+)['"]""", _read(path)))
    assert used and used <= set(UI_STRINGS), used - set(UI_STRINGS)
