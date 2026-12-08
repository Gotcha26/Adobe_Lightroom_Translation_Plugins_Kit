// Nom du fichier : translate.js
//
// Description :
// Éditeur de traduction d'une langue : tableau (clé, référence, traduction, état) avec
// recherche et filtres (À faire, À relire, Modifiées, Tout), volet d'édition d'une entrée
// (jetons requis, Précédente / Suivante à traiter, Valider ou Entrée : approuve la valeur
// même inchangée), enregistrement versionné (conflit 409, jetons manquants avec
// « Enregistrer quand même »), annulation via la sauvegarde et garde-fou avant fermeture.
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import {
  buildChanges, bulkTargets, defaultFilter, isValidatable, keepValidated, needsAction, statusOf,
} from "./rows.js";

// Nombre de modifications non enregistrées de la vue affichée (garde-fou beforeunload)
let unsaved = 0;

// Saut de ligne saisi (Maj + Entrée, collage) → séquence \n du fichier de langue, comme côté serveur
function escapeNewlines(value) {
  return value.replace(/\r\n|\r|\n/g, "\\n");
}
window.addEventListener("beforeunload", (event) => {
  if (unsaved > 0) {
    event.preventDefault();
    event.returnValue = "";
  }
});

export function renderTranslate(ctx, params) {
  const lang = params.lang;
  const st = {
    rows: [], version: "", edits: {}, validated: new Map(), errors: {}, selected: null,
    filter: "todo", query: "", message: null, loaded: false,
  };
  let saving = false;
  const root = h("main", { class: "page translate" });
  const toolbar = h("div", { class: "tr-toolbar" });
  const messageBox = h("div", { class: "tr-message", role: "status" });
  const tableBox = h("div", { class: "tr-table-wrap" });
  const bulkBox = h("span", { class: "tr-bulk" });
  const panel = h("aside", { class: "tr-panel", "aria-label": t("tr.panel.title"), hidden: true });
  // Panneaux de l'aller-retour avec une IA, dépliés par les boutons de la barre d'outils
  const aiBox = h("div", { class: "tr-ai", hidden: true });
  const search = h("input", {
    type: "search", class: "input", id: "tr-search", autocomplete: "off", placeholder: t("tr.search"),
    oninput: (event) => {
      st.query = event.target.value.trim().toLowerCase();
      drawTable();
    },
  });

  const valueOf = (row) => (row.key in st.edits ? st.edits[row.key] : row.value);
  const status = (row) => statusOf(row, st.edits, st.validated);
  const isTodo = (row) => status(row) === "todo";
  const isReview = (row) => status(row) === "review";
  const isChanged = (row) => row.key in st.edits || st.validated.has(row.key);
  const pending = (row) => needsAction(row, st.edits, st.validated);
  const missingOf = (row) => {
    const value = escapeNewlines(valueOf(row));
    return row.tokens.filter((token) => !value.includes(token));
  };
  const counts = () => ({
    todo: st.rows.filter(isTodo).length,
    review: st.rows.filter(isReview).length,
    changed: st.rows.filter(isChanged).length,
    all: st.rows.length,
  });

  function setUnsaved() {
    unsaved = st.rows.filter(isChanged).length;
  }

  function back() {
    if (unsaved > 0 && !window.confirm(t("tr.leave"))) return;
    unsaved = 0;
    ctx.goHome();
  }

  function visibleRows() {
    return st.rows.filter((row) => {
      if (st.filter === "todo" && !isTodo(row)) return false;
      if (st.filter === "review" && !isReview(row)) return false;
      if (st.filter === "changed" && !isChanged(row)) return false;
      if (!st.query) return true;
      return [row.key, row.reference, valueOf(row)].some((text) => text.toLowerCase().includes(st.query));
    });
  }

  function stateOf(row) {
    if (row.key in st.errors) return ["error", t("tr.state.error")];
    const labels = {
      changed: t("tr.state.changed"), validated: t("tr.state.validated"),
      review: t("tr.state.review"), todo: t("tr.state.todo"), ok: t("tr.state.ok"),
    };
    const current = status(row);
    return [current, labels[current]];
  }

  function drawToolbar() {
    const c = counts();
    const done = c.all - c.todo - c.review;
    const percent = c.all ? Math.round((100 * done) / c.all) : 0;
    const filter = (id, label, n) => h("button", {
      type: "button", class: "btn small" + (st.filter === id ? " primary" : ""),
      "aria-pressed": String(st.filter === id),
      onclick: () => {
        st.filter = id;
        drawToolbar();
        drawTable();
      },
    }, `${label} (${n})`);
    const forceKeys = Object.keys(st.errors);
    drawBulk();
    toolbar.replaceChildren(
      h("div", { class: "tr-filters" },
        filter("todo", t("tr.filter.todo"), c.todo),
        filter("review", t("tr.filter.review"), c.review),
        filter("changed", t("tr.filter.changed"), c.changed),
        filter("all", t("tr.filter.all"), c.all)),
      h("label", { for: "tr-search", class: "sr-only" }, t("tr.search")),
      search,
      h("div", { class: "tr-progress" },
        h("progress", { max: Math.max(c.all, 1), value: done, "aria-label": t("tr.progress.label") }),
        h("span", { class: "muted" }, fmt(t("tr.progress"), { ok: done, total: c.all, percent })
          + (c.review ? ` · ${fmt(t("tr.progress.review"), { n: c.review })}` : ""))),
      h("div", { class: "tr-save" },
        bulkBox,
        forceKeys.length ? h("button", {
          type: "button", class: "btn", disabled: ctx.state.busy || saving,
          onclick: () => save(forceKeys),
        }, t("tr.save.force")) : null,
        h("button", {
          type: "button", class: "btn primary", disabled: ctx.state.busy || saving || c.changed === 0,
          onclick: () => save([]),
        }, fmt(t("tr.save"), { n: c.changed }))),
      h("div", { class: "tr-ai-buttons" },
        h("button", {
          type: "button", class: "btn", disabled: ctx.state.busy || saving,
          onclick: () => toggleAi("export"),
        }, t("tr.export")),
        h("button", {
          type: "button", class: "btn", disabled: ctx.state.busy || saving,
          onclick: () => toggleAi("import"),
        }, t("tr.import"))));
  }

  // Bouton de validation en masse : il compte les lignes affichées, donc suit la table
  // (recherche comprise) sans redessiner la barre, qui ferait perdre le focus à la recherche
  function drawBulk() {
    const keys = bulkTargets(visibleRows(), st.edits, st.validated);
    bulkBox.replaceChildren(...(keys.length ? [h("button", {
      type: "button", class: "btn", disabled: ctx.state.busy || saving,
      onclick: () => validateMany(keys),
    }, fmt(t("tr.bulk"), { n: keys.length }))] : []));
  }

  function drawMessage() {
    const m = st.message;
    if (!m) {
      messageBox.replaceChildren();
      return;
    }
    messageBox.className = "tr-message " + (m.kind || "");
    messageBox.replaceChildren(h("span", {}, m.text));
    if (m.action) {
      messageBox.append(h("button", { type: "button", class: "link", onclick: m.action.run }, m.action.label));
    }
  }

  function setMessage(text, kind, action) {
    st.message = text ? { text, kind, action } : null;
    drawMessage();
    notify(text || "", kind === "error" ? "error" : "ok");
  }

  function drawTable() {
    refreshAi();
    drawBulk();
    const rows = visibleRows();
    if (!rows.length) {
      tableBox.replaceChildren(h("p", { class: "placeholder" }, t("tr.empty")));
      return;
    }
    const body = h("tbody", {}, ...rows.map((row) => {
      const [stateClass, stateLabel] = stateOf(row);
      return h("tr", {
        class: "tr-row" + (row.key === st.selected ? " selected" : "") + (row.key in st.errors ? " has-error" : ""),
        "data-key": row.key,
        onclick: () => select(row.key, true),
      },
        h("th", { scope: "row", class: "tr-key" },
          h("button", {
            type: "button", class: "link", "aria-label": `${t("tr.open")} ${row.key}`,
            onclick: (event) => {
              event.stopPropagation();
              select(row.key, true);
            },
          }, row.key)),
        h("td", { class: "tr-ref" }, row.reference),
        h("td", { class: "tr-val" }, valueOf(row)),
        h("td", {}, h("span", { class: "state " + stateClass }, stateLabel)));
    }));
    tableBox.replaceChildren(h("table", { class: "tr-table" },
      h("thead", {}, h("tr", {},
        h("th", { scope: "col" }, t("tr.col.key")), h("th", { scope: "col" }, t("tr.col.ref")),
        h("th", { scope: "col" }, t("tr.col.value")), h("th", { scope: "col" }, t("tr.col.state")))),
      body));
  }

  // -- volet d'édition --------------------------------------------------

  let textarea = null;
  let tokenBox = null;

  function drawTokens(row) {
    const missing = new Set(missingOf(row));
    tokenBox.replaceChildren(...row.tokens.map((token) => h("li", {
      class: "token" + (missing.has(token) ? " missing" : ""),
    }, h("code", {}, token), missing.has(token) ? h("span", { class: "token-flag" }, ` ${t("tr.missing")}`) : null)));
    tokenBox.hidden = row.tokens.length === 0;
  }

  function nextTodo(from) {
    const index = st.rows.findIndex((row) => row.key === from);
    for (let step = 1; step <= st.rows.length; step++) {
      const row = st.rows[(index + step + st.rows.length) % st.rows.length];
      if (pending(row) && row.key !== from) return row;
    }
    return null;
  }

  function prevTodo(from) {
    const index = st.rows.findIndex((row) => row.key === from);
    for (let step = 1; step <= st.rows.length; step++) {
      const row = st.rows[(index - step + st.rows.length * 2) % st.rows.length];
      if (pending(row) && row.key !== from) return row;
    }
    return null;
  }

  function onEdit(row, value) {
    if (value === row.value) delete st.edits[row.key];
    else st.edits[row.key] = value;
    delete st.errors[row.key];
    setUnsaved();
    drawTokens(row);
    drawToolbar();
    drawTable();
  }

  // Approuve la valeur affichée, même identique à celle du fichier : l'enregistrement
  // renverra la clé telle quelle et le serveur retirera son marqueur. Une valeur vide ou
  // « [XX] → » est refusée : elle resterait « à faire » au rechargement.
  function validateRow(row, refusal) {
    if (!isValidatable(valueOf(row))) {
      refusal.hidden = false;
      return;
    }
    if (!(row.key in st.edits) && row.state !== "ok") st.validated.set(row.key, row.value);
    setUnsaved();
    drawToolbar();
    const next = nextTodo(row.key);
    if (next) {
      select(next.key, true);
    } else {
      drawPanel(true);
      drawTable();
    }
  }

  // Validation en masse des lignes « à relire » affichées : la confirmation dit franchement
  // qu'elles ne seront pas relues, la relecture humaine étant la garantie de l'import IA
  function validateMany(keys) {
    if (!window.confirm(fmt(t("tr.bulk.confirm"), { n: keys.length }))) return;
    const byKey = new Map(st.rows.map((row) => [row.key, row]));
    for (const key of keys) st.validated.set(key, byKey.get(key).value);
    setUnsaved();
    drawToolbar();
    drawTable();
    drawPanel();
  }

  function unvalidateRow(row) {
    st.validated.delete(row.key);
    delete st.errors[row.key];
    setUnsaved();
    drawToolbar();
    drawPanel(true);
    drawTable();
  }

  function drawPanel(focus) {
    const row = st.rows.find((r) => r.key === st.selected);
    root.classList.toggle("panel-open", Boolean(row));
    if (!row) {
      panel.hidden = true;
      panel.replaceChildren();
      return;
    }
    panel.hidden = false;
    const refusal = h("p", { class: "warning", role: "alert", hidden: true }, t("tr.validate.refused"));
    textarea = h("textarea", {
      id: "tr-value", class: "input", rows: "5", spellcheck: "true", lang,
      oninput: (event) => {
        refusal.hidden = true;
        onEdit(row, event.target.value);
      },
      onkeydown: (event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          validateRow(row, refusal);
        }
      },
    });
    const validated = st.validated.has(row.key);
    const validateButton = h("button", {
      type: "button", class: "btn primary",
      onclick: () => (validated ? unvalidateRow(row) : validateRow(row, refusal)),
    }, validated ? t("tr.unvalidate") : t("tr.validate"));
    textarea.value = valueOf(row);
    tokenBox = h("ul", { class: "tokens", "aria-label": t("tr.tokens") });
    drawTokens(row);
    const prev = prevTodo(row.key);
    const next = nextTodo(row.key);
    panel.replaceChildren(...[
      h("div", { class: "tr-panel-head" },
        h("h2", {}, t("tr.panel.title")),
        h("button", {
          type: "button", class: "btn small",
          onclick: () => {
            st.selected = null;
            drawPanel();
            drawTable();
          },
        }, t("tr.close"))),
      h("p", { class: "muted" }, t("tr.panel.key")),
      h("p", { class: "tr-panel-key" }, h("code", {}, row.key)),
      h("p", { class: "muted" }, t("tr.panel.ref")),
      h("p", { class: "tr-panel-ref" }, row.reference),
      h("label", { for: "tr-value", class: "muted" }, t("tr.panel.value")),
      textarea,
      refusal,
      h("p", { class: "muted small-note" }, t("tr.enter.hint")),
      row.tokens.length ? h("p", { class: "muted" }, t("tr.tokens")) : null,
      tokenBox,
      h("div", { class: "actions" },
        validateButton,
        h("button", {
          type: "button", class: "btn", disabled: !prev, onclick: () => prev && select(prev.key, true),
        }, t("tr.prev")),
        h("button", {
          type: "button", class: "btn", disabled: !next, onclick: () => next && select(next.key, true),
        }, t("tr.next"))),
    ].filter(Boolean));
    if (focus) textarea.focus();
  }

  function select(key, focus) {
    st.selected = key;
    drawPanel(focus);
    drawTable();
    const line = tableBox.querySelector(`tr[data-key="${CSS.escape(key)}"]`);
    if (line) line.scrollIntoView({ block: "nearest" });
  }

  // -- chargement, enregistrement, annulation -----------------------------

  // Envoi en cours : Enregistrer, Enregistrer quand même et Annuler sont désactivés
  function setSaving(value) {
    saving = value;
    drawToolbar();
    for (const button of messageBox.querySelectorAll("button")) button.disabled = value;
  }

  // Relit le fichier ; les modifications locales sont conservées et réappliquées quand
  // leur clé existe encore (retourne le nombre de modifications qui n'ont pu l'être).
  async function load() {
    const data = await get("/api/translations/" + encodeURIComponent(lang));
    const previous = st.edits;
    const previousValidated = st.validated;
    const selected = st.selected;
    st.rows = data.rows;
    st.version = data.version;
    st.corpora = data.corpora || [];
    st.edits = {};
    st.errors = {};
    let lost = 0;
    for (const [key, value] of Object.entries(previous)) {
      const row = st.rows.find((r) => r.key === key);
      if (!row) lost += 1;
      else if (value !== row.value) st.edits[key] = value;
    }
    // Une validation n'a plus d'objet si la clé a disparu ou est déjà OK dans le fichier
    st.validated = keepValidated(st.rows, previousValidated);
    st.selected = st.rows.some((r) => r.key === selected) ? selected : null;
    // Premier chargement, ou filtre « à faire » / « à relire » devenu vide : le plus utile
    const emptied = (st.filter === "todo" && !st.rows.some(isTodo))
      || (st.filter === "review" && !st.rows.some(isReview));
    if (!st.loaded || emptied) st.filter = defaultFilter(st.rows);
    st.loaded = true;
    setUnsaved();
    drawToolbar();
    drawTable();
    drawPanel();
    return lost;
  }

  async function reload() {
    try {
      st.message = null;
      drawMessage();
      const lost = await load();
      if (lost) setMessage(fmt(t("tr.lost"), { n: lost }), "error");
    } catch (e) {
      setMessage(e.message, "error");
    }
  }

  async function save(force) {
    if (saving) return;
    setSaving(true);
    const sent = { ...st.edits };
    // Modifications, plus les lignes validées telles quelles ; valeurs telles qu'écrites
    // dans le fichier : les sauts de ligne deviennent \n
    const changes = buildChanges(st.rows, sent, new Map(st.validated), escapeNewlines);
    try {
      const result = await post("/api/translations/" + encodeURIComponent(lang),
        { version: st.version, changes, force });
      st.version = result.version;
      const errors = result.errors || {};
      for (const row of st.rows) {
        if (row.key in changes && !(row.key in errors)) {
          row.value = changes[row.key];
          row.state = "ok";
          // Une frappe faite pendant l'envoi reste une modification en attente
          if (st.edits[row.key] === sent[row.key]) delete st.edits[row.key];
          st.validated.delete(row.key);
        }
      }
      st.errors = errors;
      setUnsaved();
      // Le volet ouvert affiche la valeur enregistrée (\n au lieu du saut de ligne saisi)
      if (st.selected && st.selected in changes && !(st.selected in st.edits)) drawPanel();
      const failed = Object.keys(errors).length;
      if (failed) {
        setMessage(fmt(t("tr.errors"), { n: failed }), "error");
      } else if (result.saved > 0) {
        const backup = result.backup_dir;
        setMessage(fmt(t("tr.saved"), { dir: backup }), "ok",
          { label: t("tr.undo"), run: () => undo(backup) });
      }
      if (failed && result.saved > 0) {
        const backup = result.backup_dir;
        setMessage(`${fmt(t("tr.errors"), { n: failed })} · ${fmt(t("tr.saved"), { dir: backup })}`, "error",
          { label: t("tr.undo"), run: () => undo(backup) });
      }
    } catch (e) {
      if (e.status === 409) {
        st.message = null;
        messageBox.className = "tr-message error";
        messageBox.replaceChildren(h("span", {}, t("tr.stale")),
          h("button", { type: "button", class: "btn small", onclick: reload }, t("tr.reload")));
        notify(t("tr.stale"), "error");
      } else {
        setMessage(e.message, "error");
      }
    } finally {
      setSaving(false);
      drawTable();
    }
  }

  async function undo(backupDir) {
    if (saving) return;
    setSaving(true);
    try {
      await post(`/api/translations/${encodeURIComponent(lang)}/restore`, { backup_dir: backupDir });
      const lost = await load();
      setMessage(lost ? fmt(t("tr.lost"), { n: lost }) : t("tr.undone"), lost ? "error" : "ok");
    } catch (e) {
      setMessage(e.message, "error");
    } finally {
      setSaving(false);
    }
  }


  // -- aller-retour avec une IA ---------------------------------------------

  // Le serveur ne connaît ni le filtre actif ni la recherche en cours : la page envoie donc
  // la liste des clés affichées, jamais un nom de filtre.
  function exportPanel() {
    const rows = visibleRows();
    const chunk = h("input", {
      type: "number", id: "tr-chunk", class: "input", min: "0", max: "5000", step: "10", value: "150",
    });
    const corpora = h("input", { type: "checkbox", id: "tr-corpora" });
    const hasCorpora = Boolean(st.corpora && st.corpora.length);
    if (!hasCorpora) corpora.disabled = true;
    const result = h("div", { class: "tr-ai-result" });
    const send = h("button", {
      type: "button", class: "btn primary", disabled: rows.length === 0,
      onclick: async () => {
        send.disabled = true;
        try {
          const data = await post(`/api/translations/${encodeURIComponent(lang)}/export`, {
            keys: rows.map((row) => row.key),
            chunk: Number(chunk.value) || 0,
            with_corpora: corpora.checked,
          });
          const path = h("input", { type: "text", class: "input", readonly: true, value: data.dir });
          result.replaceChildren(
            h("p", {}, fmt(t("tr.export.done"), { n: data.files.length })),
            path,
            h("div", { class: "actions" },
              h("button", {
                type: "button", class: "btn small",
                onclick: async () => {
                  path.select();
                  try {
                    await navigator.clipboard.writeText(data.dir);
                  } catch (e) {
                    document.execCommand("copy");
                  }
                  notify(t("copied"), "ok");
                },
              }, t("copy")),
              h("button", {
                type: "button", class: "btn small",
                onclick: async () => {
                  try {
                    await post("/api/open", { path: data.dir });
                  } catch (e) {
                    notify(e.message, "error");
                  }
                },
              }, t("tr.import.open"))));
          // h() ignore un null, pas replaceChildren : le warning est ajouté à part
          if (data.degraded) {
            result.append(h("p", { class: "warning" }, t("tr.export.degraded")));
          }
        } catch (e) {
          result.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
        } finally {
          send.disabled = false;
        }
      },
    }, t("tr.export.send"));
    return h("div", {},
      h("p", { class: "muted" }, fmt(t("tr.export.rows"), { n: rows.length })),
      h("div", { class: "field" }, h("label", { for: "tr-chunk" }, t("tr.export.chunk")), chunk),
      h("div", { class: "field check" }, corpora,
        h("label", { for: "tr-corpora" },
          hasCorpora ? t("tr.export.corpora") : t("tr.export.corpora_none"))),
      h("div", { class: "actions" }, send),
      result);
  }

  function importPanel() {
    const area = h("textarea", {
      id: "tr-paste", class: "input tr-paste", rows: "10", placeholder: t("tr.import.content"),
    });
    const result = h("div", { class: "tr-ai-result" });
    const send = h("button", {
      type: "button", class: "btn primary",
      onclick: async () => {
        const typed = area.value.trim();
        if (!typed) return;
        // Un agent écrit des fichiers : des lignes qui sont toutes des chemins (aucune ligne
        // du format, qui commence par [ ou #) sont envoyées comme tels, pas comme contenu
        const lines = typed.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
        const looksLikePaths = lines.length > 0
          && lines.every((line) => !line.startsWith("[") && !line.startsWith("#"));
        send.disabled = true;
        try {
          const data = await post(`/api/translations/${encodeURIComponent(lang)}/import`,
            looksLikePaths
              ? { paths: lines, version: st.version }
              : { content: area.value, version: st.version });
          result.replaceChildren(h("p", {}, fmt(t("tr.import.done"), {
            applied: data.applied, unchanged: data.unchanged,
            empty: data.empty, rejected: data.rejected.length,
          })));
          // Les valeurs importées sont marquées à relire : la table montre ces lignes-là
          st.filter = "review";
          await reload();
        } catch (e) {
          if (e.status === 409) {
            result.replaceChildren(h("span", {}, t("tr.stale")),
              h("button", { type: "button", class: "btn small", onclick: reload }, t("tr.reload")));
          } else {
            result.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
          }
        } finally {
          send.disabled = false;
        }
      },
    }, t("tr.import.send"));
    return h("div", {},
      h("label", { for: "tr-paste", class: "sr-only" }, t("tr.import.content")),
      area,
      h("div", { class: "actions" }, send),
      result);
  }

  function toggleAi(build) {
    const already = aiBox.dataset.kind === build;
    aiBox.dataset.kind = already ? "" : build;
    aiBox.hidden = already;
    aiBox.replaceChildren(already ? "" : (build === "export" ? exportPanel() : importPanel()));
  }

  // Le panneau d'export annonce et envoie les lignes affichées : changer de filtre ou de
  // recherche pendant qu'il est ouvert doit le redessiner, sinon il exporte l'ancienne vue
  function refreshAi() {
    if (aiBox.dataset.kind === "export" && !aiBox.hidden) {
      aiBox.replaceChildren(exportPanel());
    }
  }

  root.append(
    h("header", { class: "topbar" },
      h("button", { type: "button", class: "btn small", onclick: back }, t("dashboard.back")),
      h("h1", {}, fmt(t("tr.title"), { lang }))),
    toolbar, aiBox, messageBox,
    h("div", { class: "tr-layout" }, tableBox, panel));
  drawToolbar();
  reload();
  return root;
}
