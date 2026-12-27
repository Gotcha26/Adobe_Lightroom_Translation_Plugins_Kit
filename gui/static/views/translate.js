// Nom du fichier : translate.js
//
// Description :
// Éditeur de traduction d'une langue : liste d'entrées pleine largeur (clé, origines, état ;
// référence | traduction) avec recherche et filtres (À faire, À relire, Modifiées, Tout).
// Une entrée s'édite sur place : clic ou bouton de sa traduction, textarea, jetons requis,
// Valider ou Entrée (approuve la valeur même inchangée et ouvre la suivante à traiter),
// Précédente / Suivante à traiter parmi les lignes affichées, Fermer ou Échap. L'entrée
// ouverte reste affichée même sortie du filtre d'état. Enregistrement versionné (conflit
// 409, jetons manquants avec « Enregistrer quand même »), annulation via la sauvegarde et
// garde-fou avant fermeture. Les origines d'une clé ouvrent le lecteur de code (source.js).
// Panneaux d'export et d'import IA communs avec la page de tri (ai_panel.js). Une note en
// tête signale les textes encore à trier ou en attente de « Mettre à jour », absents d'ici.
//
// Date : 2026-12-15
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify, zone } from "../dom.js";
import { t } from "../i18n.js";
import {
  buildChanges, bulkTargets, defaultFilter, isShown, isValidatable, keepValidated, pendingNeighbour,
  showsRefChanged, statusOf,
} from "./rows.js";
import { exportResult, importPanel as sharedImportPanel } from "./ai_panel.js";
import { createSourceViewer } from "./source.js";
import { pageHeader } from "./steps.js";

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
  // Lecteur du code d'origine, avec son cache de fichiers pour la durée de la vue
  const viewer = createSourceViewer();
  const root = h("main", { class: "page translate" });
  const toolbar = h("div", { class: "tr-toolbar" });
  const messageBox = h("div", { class: "tr-message", role: "status" });
  // tabindex -1 : focus de repli quand l'élément à focaliser n'est plus affiché
  const tableBox = h("div", { class: "tr-table-wrap", tabindex: "-1" });
  const bulkBox = h("span", { class: "tr-bulk" });
  // Panneaux de l'aller-retour avec une IA, dépliés par les boutons de la barre d'outils
  const aiBox = h("div", { class: "tr-ai", hidden: true });
  // Mode d'emploi du filtre affiché : comment faire passer ses lignes à « Traduite »
  const hintBox = h("p", { class: "muted tr-hint", hidden: true });
  // Textes du plugin absents de cette liste : encore à trier, ou triés mais pas entrés dans
  // le plugin (étapes 2 et 3). Lecture non bloquante ; en cas d'échec, pas de note
  const waitingBox = h("p", { class: "note tr-waiting", role: "status", hidden: true });
  const head = pageHeader(ctx, {
    step: 4, title: fmt(t("tr.title"), { lang }), desc: t("path.desc.translate"), next: t("path.next.translate"),
    leave: (go) => leaveTo(go),
  });
  head.ready.then((counts) => {
    if (!counts) return;
    // Textes à décider + clés que la mise à jour ajoutera (tri et reconnus d'office)
    const n = counts.texts + (counts.new_keys || 0);
    if (!n) return;
    waitingBox.hidden = false;
    waitingBox.replaceChildren(fmt(t("tr.waiting"), { n }), " ",
      h("button", { type: "button", class: "btn small", onclick: () => goReview() }, t("tr.waiting.go")));
  });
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

  // Garde-fou de toute sortie (retour, étapes du parcours, page de tri) : modifications en attente
  function leaveTo(go) {
    if (unsaved > 0 && !window.confirm(t("tr.leave"))) return;
    unsaved = 0;
    go();
  }

  function goReview() {
    leaveTo(() => ctx.navigate("review"));
  }

  // st porte la vue {filter, query, selected} : l'entrée ouverte reste affichée hors filtre d'état
  function visibleRows() {
    return st.rows.filter((r) => isShown(r, st, st.edits, st.validated));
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
    drawHint(c);
    // Mêmes zones nommées que la page de tri : ce qui choisit les lignes, puis ce qui agit
    toolbar.replaceChildren(
      zone("filters", t("zone.filters"),
        h("div", { class: "zone-row" },
          h("div", { class: "tr-filters" },
            filter("todo", t("tr.filter.todo"), c.todo),
            filter("review", t("tr.filter.review"), c.review),
            filter("changed", t("tr.filter.changed"), c.changed),
            filter("all", t("tr.filter.all"), c.all)),
          h("label", { for: "tr-search", class: "sr-only" }, t("tr.search")),
          search)),
      h("div", { class: "tr-progress" },
        h("progress", { max: Math.max(c.all, 1), value: done, "aria-label": t("tr.progress.label") }),
        h("span", { class: "muted" }, fmt(t("tr.progress"), { ok: done, total: c.all, percent })
          + (c.review ? ` · ${fmt(t("tr.progress.review"), { n: c.review })}` : ""))),
      zone("actions", t("zone.actions"), h("div", { class: "zone-row" },
        bulkBox,
        forceKeys.length ? h("button", {
          type: "button", class: "btn", disabled: ctx.state.busy || saving,
          onclick: () => save(forceKeys),
        }, t("tr.save.force")) : null,
        h("button", {
          type: "button", class: "btn primary", disabled: ctx.state.busy || saving || c.changed === 0,
          onclick: () => save([]),
        }, fmt(t("tr.save"), { n: c.changed })),
        h("span", { class: "zone-sep", "aria-hidden": "true" }),
        h("button", {
          type: "button", class: "btn", disabled: ctx.state.busy || saving,
          onclick: () => toggleAi("export"),
        }, t("tr.export")),
        h("button", {
          type: "button", class: "btn", disabled: ctx.state.busy || saving,
          onclick: () => toggleAi("import"),
        }, t("tr.import")))));
  }

  // « À relire » et « À faire » ne se vident que par une validation suivie d'un enregistrement :
  // la page le dit, et rappelle d'enregistrer dès que des lignes validées attendent
  function drawHint(c) {
    const key = c.changed > 0 ? "tr.hint.save"
      : st.filter === "review" && c.review > 0 ? "tr.hint.review"
        : st.filter === "todo" && c.todo > 0 ? "tr.hint.todo" : "";
    hintBox.hidden = !key;
    hintBox.className = key === "tr.hint.save" ? "note tr-hint" : "muted tr-hint";
    hintBox.textContent = key ? fmt(t(key), { n: c.changed }) : "";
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

  // -- liste d'entrées, édition dans l'entrée ------------------------------

  // Éléments de l'entrée ouverte que la frappe met à jour sans redessiner la liste
  let opened = null;

  const entryOf = (key) => tableBox.querySelector(`li.tr-entry[data-key="${CSS.escape(key)}"]`);

  // Origines de la clé, chacune ouvrant le lecteur de code : la première en lien (nom de base
  // et ligne, chemin et rôle en infobulle), les autres dans un « +N » dépliable
  function drawOrigins(row) {
    const origins = row.origins || [];
    if (!origins.length) return h("span", { class: "tr-origins muted" }, t("tr.origin.unknown"));
    const roleOf = (o) => o.role_label || o.role || "";
    const link = (i, label, title) => h("button", {
      type: "button", class: "link", title,
      onclick: (event) => viewer.open(origins, i, row.key, event.currentTarget),
    }, label);
    const first = origins[0];
    const firstRole = roleOf(first);
    const more = origins.length > 1 ? h("details", { class: "tr-origins-more" },
      h("summary", {}, fmt(t("tr.origin.more"), { n: origins.length - 1 })),
      h("ul", {}, ...origins.slice(1).map((o, k) => {
        const label = `${o.path}:${o.line}` + (roleOf(o) ? ` — ${roleOf(o)}` : "");
        return h("li", {}, link(k + 1, label, label));
      }))) : null;
    return h("span", { class: "tr-origins" },
      link(0, `${first.path.split("/").pop()}:${first.line}`, first.path + (firstRole ? ` — ${firstRole}` : "")),
      more);
  }

  // badge : <span class="tr-states"> contenant le signal « référence modifiée » puis l'état
  function drawBadge() {
    const flag = h("span", { class: "flag ref-changed", title: t("tr.flag.refChanged.hint") },
      t("tr.flag.refChanged"));
    return h("span", { class: "tr-states" }, flag, h("span", {}));
  }

  function setBadge(badge, row) {
    const [flag, state] = badge.children;
    const [stateClass, stateLabel] = stateOf(row);
    state.className = "state " + stateClass;
    state.textContent = stateLabel;
    flag.hidden = !showsRefChanged(row, st.edits, st.validated);
  }

  function drawTokens(row, tokenBox) {
    const missing = new Set(missingOf(row));
    tokenBox.replaceChildren(...row.tokens.map((token) => h("li", {
      class: "token" + (missing.has(token) ? " missing" : ""),
    }, h("code", {}, token), missing.has(token) ? h("span", { class: "token-flag" }, ` ${t("tr.missing")}`) : null)));
    tokenBox.hidden = row.tokens.length === 0;
  }

  // Met à jour l'entrée ouverte sans la redessiner : badge, erreur, Précédente / Suivante
  function refreshOpened() {
    const { row } = opened;
    setBadge(opened.badge, row);
    opened.entry.classList.toggle("has-error", row.key in st.errors);
    const visible = visibleRows();
    opened.prev.disabled = !pendingNeighbour(visible, row.key, -1, st.edits, st.validated);
    opened.next.disabled = !pendingNeighbour(visible, row.key, 1, st.edits, st.validated);
  }

  // keepOpen : l'entrée ouverte reste le même nœud (historique d'annulation, hauteur
  // redimensionnée, défilement et composition IME du textarea conservés) ; seules les
  // autres entrées sont redessinées autour d'elle
  function drawTable(keepOpen = false) {
    refreshAi();
    drawBulk();
    // Seule la recherche peut exclure l'entrée ouverte : elle se referme alors
    const current = st.rows.find((r) => r.key === st.selected);
    if (!current || !isShown(current, st, st.edits, st.validated)) st.selected = null;
    const rows = visibleRows();
    // Gardée seulement si elle est encore ouverte ET affichée : sortie de la recherche, la
    // liste est redessinée en entier (sinon index -1 dupliquerait les autres entrées)
    const index = st.selected === null ? -1 : rows.indexOf(current);
    const kept = keepOpen && index >= 0 && opened && opened.row === current && opened.entry.isConnected
      ? opened : null;
    if (kept) {
      for (const other of [...kept.entry.parentElement.children]) {
        if (other !== kept.entry) other.remove();
      }
      kept.entry.before(...rows.slice(0, index).map(drawEntry));
      kept.entry.after(...rows.slice(index + 1).map(drawEntry));
      refreshOpened();
      return;
    }
    // Redessin complet pendant la frappe (valeur ouverte enregistrée) : curseur restitué
    const active = document.activeElement;
    const typing = active && active.id === "tr-value" && tableBox.contains(active)
      ? { key: active.closest("li").dataset.key, start: active.selectionStart, end: active.selectionEnd }
      : null;
    opened = null;
    if (!rows.length) {
      tableBox.replaceChildren(h("p", { class: "placeholder" }, t("tr.empty")));
      return;
    }
    tableBox.replaceChildren(h("ul", { class: "tr-list" }, ...rows.map(drawEntry)));
    if (typing && opened && opened.row.key === typing.key) {
      opened.textarea.focus({ preventScroll: true });
      opened.textarea.setSelectionRange(typing.start, typing.end);
    }
  }

  function drawEntry(row) {
    const isOpen = row.key === st.selected;
    const badge = drawBadge();
    setBadge(badge, row);
    const val = h("div", { class: "tr-val", role: "group", "aria-label": t("tr.col.value") });
    const entry = h("li", {
      class: "tr-entry" + (isOpen ? " open" : "") + (row.key in st.errors ? " has-error" : ""),
      "data-key": row.key,
      // Un clic dans l'entrée déjà ouverte ne fait rien : le redessin perdrait curseur et sélection
      // Fin d'une sélection de texte à la souris (copier la référence) : ce n'est pas une ouverture
      onclick: (event) => {
        if (row.key === st.selected) return;
        if (event.target.closest("a, button, textarea, summary, details")) return;
        if (!window.getSelection().isCollapsed) return;
        open(row.key);
      },
      onkeydown: isOpen ? (event) => {
        if (event.key === "Escape" && !event.isComposing) {
          event.preventDefault();
          close(row.key);
        }
      } : null,
    },
      h("div", { class: "tr-entry-head" }, h("code", { class: "tr-key" }, row.key), drawOrigins(row), badge),
      h("div", { class: "tr-entry-body" },
        h("div", { class: "tr-ref", role: "group", "aria-label": t("tr.col.ref") }, row.reference),
        val));
    if (isOpen) {
      drawEditor(row, entry, badge, val);
    } else {
      // Nom accessible = préfixe masqué + texte visible (WCAG 2.5.3, le nom contient le libellé)
      val.append(h("button", { type: "button", class: "tr-val-show", onclick: () => open(row.key) },
        h("span", { class: "sr-only" }, `${t("tr.open")} ${row.key} : `), valueOf(row)));
    }
    return entry;
  }

  function drawEditor(row, entry, badge, val) {
    const refusal = h("p", { class: "warning", role: "alert", hidden: true }, t("tr.validate.refused"));
    const textarea = h("textarea", {
      id: "tr-value", class: "input", rows: "3", spellcheck: "true", lang,
      "aria-label": `${t("tr.col.value")} ${row.key}`,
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
    textarea.value = valueOf(row);
    const tokenBox = h("ul", { class: "tokens", "aria-label": t("tr.tokens") });
    drawTokens(row, tokenBox);
    const validated = st.validated.has(row.key);
    // Grisés par refreshOpened() quand aucune voisine affichée n'est à traiter
    const prev = h("button", {
      type: "button", class: "btn", onclick: () => moveFrom(row.key, -1, visibleRows()),
    }, t("tr.prev"));
    const next = h("button", {
      type: "button", class: "btn", onclick: () => moveFrom(row.key, 1, visibleRows()),
    }, t("tr.next"));
    val.append(
      textarea,
      refusal,
      tokenBox,
      h("p", { class: "muted small-note" }, t("tr.enter.hint")),
      h("div", { class: "actions" },
        h("button", {
          type: "button", class: "btn primary",
          onclick: () => (validated ? unvalidateRow(row) : validateRow(row, refusal)),
        }, validated ? t("tr.unvalidate") : t("tr.validate")),
        prev, next,
        h("button", { type: "button", class: "btn", onclick: () => close(row.key) }, t("tr.close"))));
    opened = { row, entry, badge, textarea, tokenBox, prev, next };
    refreshOpened();
  }

  function open(key) {
    st.selected = key;
    drawTable();
    if (!opened) {
      tableBox.focus();
      return;
    }
    opened.textarea.focus({ preventScroll: true });
    opened.entry.scrollIntoView({ block: "nearest" });
  }

  // Referme l'entrée ; le focus va sur sa traduction si elle est encore affichée (elle a pu
  // quitter le filtre en devenant « Modifiée »), sinon sur la liste
  function close(key) {
    st.selected = null;
    drawTable();
    const entry = entryOf(key);
    const button = entry && entry.querySelector("button.tr-val-show");
    (button || tableBox).focus();
  }

  // Ouvre la voisine à traiter de `key` dans `visible`, liste prise avant que la ligne courante
  // ne change d'état (une ligne validée quitte « À relire ») ; sans voisine, referme
  function moveFrom(key, step, visible) {
    const target = pendingNeighbour(visible, key, step, st.edits, st.validated);
    if (target) open(target);
    else close(key);
  }

  // La frappe ne redessine que l'entrée ouverte (badge, jetons, erreur) : jamais la liste,
  // qui ferait perdre curseur et sélection
  function onEdit(row, value) {
    if (value === row.value) delete st.edits[row.key];
    else st.edits[row.key] = value;
    delete st.errors[row.key];
    setUnsaved();
    drawToolbar();
    if (opened && opened.row === row) {
      refreshOpened();
      drawTokens(row, opened.tokenBox);
    }
  }

  // Approuve la valeur affichée, même identique à celle du fichier : l'enregistrement
  // renverra la clé telle quelle et le serveur retirera son marqueur. Une valeur vide ou
  // « [XX] → » est refusée : elle resterait « à faire » au rechargement.
  function validateRow(row, refusal) {
    if (!isValidatable(valueOf(row))) {
      refusal.hidden = false;
      return;
    }
    const visible = visibleRows();
    if (!(row.key in st.edits) && row.state !== "ok") st.validated.set(row.key, row.value);
    setUnsaved();
    drawToolbar();
    moveFrom(row.key, 1, visible);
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
  }

  function unvalidateRow(row) {
    st.validated.delete(row.key);
    delete st.errors[row.key];
    setUnsaved();
    drawToolbar();
    drawTable();
    (opened ? opened.textarea : tableBox).focus();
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
    // L'entrée ouverte n'est redessinée que si sa valeur vient d'être écrite
    let openWritten = false;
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
          if (row.key === st.selected) openWritten = true;
        }
      }
      st.errors = errors;
      setUnsaved();
      // L'entrée ouverte écrite affiche la valeur enregistrée (\n au lieu du saut de ligne
      // saisi) et « Valider » au lieu de « Retirer la validation » : le finally la redessine
      if (result.saved > 0) head.refresh();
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
      drawTable(!openWritten);
    }
  }

  async function undo(backupDir) {
    if (saving) return;
    setSaving(true);
    try {
      await post(`/api/translations/${encodeURIComponent(lang)}/restore`, { backup_dir: backupDir });
      const lost = await load();
      head.refresh();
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
          result.replaceChildren(
            ...exportResult(data.dir, fmt(t("tr.export.done"), { n: data.files.length })));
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
    return sharedImportPanel({
      id: "tr-paste", placeholder: t("tr.import.content"), sendLabel: t("tr.import.send"),
      // Lignes du format : [KEY], [XX] et commentaires #. Sans aucune d'elles, ce sont des
      // chemins de fichiers écrits par un agent
      isContentLine: (line) => line.startsWith("[") || line.startsWith("#"),
      send: async (payload) => {
        let data;
        try {
          data = await post(`/api/translations/${encodeURIComponent(lang)}/import`,
            { ...payload, version: st.version });
        } catch (e) {
          if (e.status !== 409) throw e;
          return [h("span", {}, t("tr.stale")),
            h("button", { type: "button", class: "btn small", onclick: reload }, t("tr.reload"))];
        }
        // Les valeurs importées sont marquées à relire : la table montre ces lignes-là
        st.filter = "review";
        await reload();
        return [h("p", {}, fmt(t("tr.import.done"), {
          applied: data.applied, unchanged: data.unchanged,
          empty: data.empty, rejected: data.rejected.length,
        }))];
      },
    });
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
    head.el, waitingBox, toolbar, hintBox, aiBox, messageBox,
    tableBox);
  drawToolbar();
  const updated = params.updated;
  reload().then(() => {
    // Arrivée par « Mettre à jour et traduire » : dire ce qui vient d'être fait, et l'annuler.
    // Un message de chargement (erreur) passe avant
    if (!updated || st.message) return;
    const undoUpdate = {
      label: t("result.undo"),
      run: () => leaveTo(() => ctx.navigate("action", { name: "restore", params: { backup_dir: updated.backup_dir } })),
    };
    // La liste montre tout ce qui reste à faire : dire combien de textes attendaient déjà
    const older = counts().todo - updated.added;
    setMessage(fmt(t(older > 0 ? "tr.updated.more" : "tr.updated"), { n: updated.added, m: older }), "ok",
      updated.backup_dir && undoUpdate);
  });
  return root;
}
