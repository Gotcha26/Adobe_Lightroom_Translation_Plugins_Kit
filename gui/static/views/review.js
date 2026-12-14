// Nom du fichier : review.js
//
// Description :
// Page « À vérifier » (#51) : textes du plugin que l'Extractor n'a su ni extraire ni écarter
// d'office, présentés en un tableau unique type tableur. Une ligne par texte distinct ;
// filtres (recherche, décision, fichier, fonction), tri par colonne, regroupement (fonction,
// fichier ou aucun), décision par ligne (– / Traduire / Non, écrite par fichier), endroits et
// code dépliables sous la ligne. Regroupé par fonction, l'en-tête de groupe porte les règles
// « toujours / jamais traduire ». Panneaux « Exporter pour une IA » et « Importer une réponse ».
// Les décisions sont écrites dans .i18n_kit.json par /api/review/* ; la liste est relue après.
// Logique pure (lignes, filtres, tri, groupes) : review_rules.js.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import { normalizeNewlines, splitLines, tokenizeLua } from "../lua.js";
import {
  chunkValue, decisionItems, fileOptions, filterRows, fnOptions, groupRows, rowsOf, sortRows, undoItems,
} from "./review_rules.js";

// Lignes de code montrées avant et après un endroit
const CONTEXT_BEFORE = 3;
const CONTEXT_AFTER = 2;

// Colonnes du tableau : ☐ (sélection, Task 3), texte, fonction, endroit, décision, détail
const COLUMNS = 5;

function functionLabel(name, arg) {
  return fmt(t("review.owner_fn"), { name, arg });
}

// Libellé de la fonction d'une ligne : fonction (rang), propriété « nom = », ou rien
function ownerLabel(row) {
  if (row.fn) return functionLabel(row.owner, row.arg);
  const property = row.entry.places.find((place) => place.owner && place.arg == null);
  return property ? `${property.owner} =` : "";
}

export function renderReview(ctx) {
  const st = {
    data: null, rows: [], banner: false, error: null, sending: false, panel: "",
    // Filtres, tri et regroupement du tableau
    query: "", decision: "pending", file: "", fn: "",
    sort: { key: "text", dir: 1 }, group: "fn",
    // Lignes décidées pendant la session : restent affichées (grisées) jusqu'au prochain filtre
    keep: new Set(),
    // Groupes repliés à la main ; lignes dont les endroits et le code sont dépliés
    closed: new Set(), open: new Set(),
    // Dernière action (libellé + annulation), montrée dans le bandeau collant
    last: null,
  };
  // chemin → texte des fichiers déjà lus pour les extraits de code
  const sources = new Map();
  const root = h("main", { class: "page review" });
  const messageBox = h("div", { class: "rv-message", role: "status", tabindex: "-1" });
  const panelBox = h("div", { class: "rv-panel", hidden: true });
  const filtersBox = h("div", { class: "rv-filters" });
  const listBox = h("div", { class: "rv-list" });
  const search = h("input", {
    type: "search", class: "input", id: "rv-search", autocomplete: "off",
    placeholder: t("review.search"), "aria-label": t("review.search"),
    oninput: (event) => {
      st.query = event.target.value;
      filtersChanged();
    },
  });
  const exportButton = h("button", { type: "button", class: "btn small", onclick: () => togglePanel("export") },
    t("review.export"));
  const importButton = h("button", { type: "button", class: "btn small", onclick: () => togglePanel("import") },
    t("review.import"));

  const busy = () => Boolean(ctx.state.busy) || st.sending;

  async function load() {
    try {
      st.data = await get("/api/review");
      st.rows = rowsOf(st.data);
      st.error = null;
    } catch (e) {
      st.error = e.message;
    }
    draw();
  }

  async function send(path, body) {
    st.sending = true;
    drawList();
    try {
      await post(path, body);
      notify(t("review.saved"));
      return true;
    } catch (e) {
      notify(e.message, "error");
      return false;
    } finally {
      st.sending = false;
    }
  }

  // Ligne qui sert de repère pendant un redessin : celle visée, sinon la première visible
  function anchorRow(id) {
    const rows = [...listBox.querySelectorAll("tr[data-id]")];
    const row = (id && rows.find((tr) => tr.dataset.id === id))
      || rows.find((tr) => tr.getBoundingClientRect().bottom > 0);
    return row ? { id: row.dataset.id, top: row.getBoundingClientRect().top } : null;
  }

  // Redessin qui garde le repère à la même hauteur d'écran (le bandeau qui apparaît ou
  // disparaît au-dessus du tableau ne doit pas faire sauter la page)
  async function keepingPlace(id, redraw) {
    const anchor = anchorRow(id);
    const y = window.scrollY;
    await redraw();
    window.scrollTo(0, y);
    const row = anchor && listBox.querySelector(`tr[data-id="${CSS.escape(anchor.id)}"]`);
    if (row) window.scrollBy(0, row.getBoundingClientRect().top - anchor.top);
  }

  // Après une écriture : liste relue sans bouger la page (les lignes décidées restent en place,
  // grisées), dernière action affichée dans le bandeau collant avec « Annuler »
  async function afterWrite(ok, translated, last, id = null) {
    if (ok) {
      if (translated) st.banner = true;
      st.last = last;
      await keepingPlace(id, load);
      messageBox.focus({ preventScroll: true });
    } else {
      drawList();
    }
  }

  // Décision sur une ligne : par fichier ; « – » retire toute décision du texte. L'annulation
  // remet la décision d'avant.
  async function decideRow(row, decision) {
    if ((row.decision || null) === (decision || null)) return;
    const before = row.decision || null;
    const entry = row.entry;
    // Retrait : décisions par fichier et celle « dans tout le plugin » (import IA)
    const apply = (value) => send("/api/review/decide", value
      ? { items: decisionItems(entry, false), decision: value }
      : { items: undoItems([{ ...entry, decision: "any" }]), decision: "undo" });
    st.keep.add(row.id);
    const label = fmt(t(decision === "translate" ? "review.last.translate"
      : decision === "ignore" ? "review.last.ignore" : "review.last.reset"), { text: row.text });
    const last = {
      label,
      undo: async () => afterWrite(await apply(before), before === "translate", null, row.id),
    };
    await afterWrite(await apply(decision), decision === "translate", last, row.id);
  }

  async function rule(kind, name, arg, mode, remove, ids = []) {
    const body = { kind, name, arg: kind === "function" ? arg : null, mode, remove };
    const label = kind === "function" ? functionLabel(name, arg) : `${name} =`;
    for (const id of ids) st.keep.add(id);
    const last = remove ? null : {
      label: fmt(t(mode === "display" ? "review.last.always" : "review.last.never"), { name: label }),
      undo: () => rule(kind, name, arg, mode, true),
    };
    await afterWrite(await send("/api/review/rule", body), !remove && mode === "display", last);
  }

  // -- extraits de code -----------------------------------------------------

  async function fillCode(box, file, line) {
    try {
      if (!sources.has(file)) {
        const data = await get("/api/source?path=" + encodeURIComponent(file));
        sources.set(file, data.text);
      }
      const lines = splitLines(tokenizeLua(normalizeNewlines(sources.get(file))));
      const first = Math.max(1, line - CONTEXT_BEFORE);
      const last = Math.min(lines.length, line + CONTEXT_AFTER);
      const rows = [];
      for (let n = first; n <= last; n += 1) {
        rows.push(h("span", { class: n === line ? "src-line target" : "src-line" },
          h("span", { class: "src-num", "aria-hidden": "true" }, String(n)),
          h("span", { class: "src-code" }, ...lines[n - 1].map((token) => (token.type === "plain"
            ? token.text
            : h("span", { class: `tok-${token.type}` }, token.text))))));
      }
      box.replaceChildren(h("pre", { class: "rv-code" }, ...rows));
    } catch (e) {
      box.replaceChildren(h("p", { class: "warning" }, e.message));
    }
  }

  // Endroits d'un texte avec leur extrait de code
  function placesList(entry) {
    return h("ul", { class: "rv-places" }, ...entry.places.map((place) => {
      const code = h("div", { class: "rv-code-box" });
      fillCode(code, place.file, place.line);
      return h("li", {},
        h("span", { class: "muted" }, `${place.file}:${place.line}`),
        place.owner ? h("span", { class: "muted rv-owner" }, " · ",
          place.arg == null ? `${place.owner} =` : functionLabel(place.owner, place.arg)) : null,
        code);
    }));
  }

  // -- panneaux IA ----------------------------------------------------------

  function togglePanel(kind) {
    st.panel = st.panel === kind ? "" : kind;
    panelBox.hidden = !st.panel;
    exportButton.setAttribute("aria-expanded", String(st.panel === "export"));
    importButton.setAttribute("aria-expanded", String(st.panel === "import"));
    if (st.panel === "export") panelBox.replaceChildren(exportPanel());
    else if (st.panel === "import") panelBox.replaceChildren(importPanel());
    else panelBox.replaceChildren();
  }

  function exportPanel() {
    const chunk = h("input", { type: "number", id: "rv-chunk", class: "input", min: "0", step: "1", value: "150" });
    const result = h("div", { class: "rv-ai-result" });
    const sendButton = h("button", {
      type: "button", class: "btn primary",
      onclick: async () => {
        sendButton.disabled = true;
        try {
          const data = await post("/api/review/export", { chunk: chunkValue(chunk.value) });
          const path = h("input", { type: "text", class: "input", readonly: true, value: data.dir });
          result.replaceChildren(
            h("p", {}, fmt(t("review.export.done"), { n: data.files.length, blocks: data.blocks })),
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
        } catch (e) {
          result.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
        } finally {
          sendButton.disabled = false;
        }
      },
    }, t("review.export.send"));
    return h("div", {},
      h("p", { class: "muted" }, t("review.export.desc")),
      h("div", { class: "field" }, h("label", { for: "rv-chunk" }, t("review.export.chunk")), chunk),
      h("div", { class: "actions" }, sendButton),
      result);
  }

  function importPanel() {
    const area = h("textarea", {
      id: "rv-paste", class: "input tr-paste", rows: "10", placeholder: t("review.import.content"),
    });
    const result = h("div", { class: "rv-ai-result" });
    const sendButton = h("button", {
      type: "button", class: "btn primary",
      onclick: async () => {
        const typed = area.value.trim();
        if (!typed) return;
        // Des lignes qui sont toutes des chemins (aucune ne commence par #) : fichiers écrits par l'agent
        const lines = typed.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
        const looksLikePaths = lines.every((line) => !line.startsWith("#"));
        sendButton.disabled = true;
        try {
          const data = await post("/api/review/import", looksLikePaths ? { paths: lines } : { content: area.value });
          result.replaceChildren(
            h("p", {}, fmt(t("review.import.done"), {
              applied: data.applied, empty: data.empty, rejected: data.rejected.length,
            })),
            h("ul", { class: "rv-rejected" }, ...data.rejected.map((r) =>
              h("li", {}, fmt(t("review.import.rejected"), { id: r.id, reason: r.reason })))));
          if (data.applied) st.banner = true;
          await load();
        } catch (e) {
          result.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
        } finally {
          sendButton.disabled = false;
        }
      },
    }, t("review.import.send"));
    return h("div", {},
      h("label", { for: "rv-paste", class: "sr-only" }, t("review.import.content")),
      area,
      h("div", { class: "actions" }, sendButton),
      result);
  }

  // -- filtres --------------------------------------------------------------

  // Un filtre change : les lignes gardées pendant la session suivent de nouveau le filtre
  function filtersChanged() {
    st.keep.clear();
    drawList();
  }

  // Liste déroulante libellée ; la valeur courante est présélectionnée
  function choice(id, label, value, options, onchange) {
    const select = h("select", {
      id, class: "input",
      onchange: (event) => onchange(event.target.value),
    }, ...options.map(([v, text]) => h("option", { value: v, selected: v === value }, text)));
    return h("label", { class: "rv-filter", for: id }, h("span", {}, label), select);
  }

  function drawFilters() {
    const rows = st.rows;
    filtersBox.replaceChildren(
      choice("rv-f-decision", t("review.col.decision"), st.decision, [
        ["pending", t("review.opt.pending")],
        ["translate", t("review.decided.translate")],
        ["ignore", t("review.decided.ignore")],
        ["all", t("review.opt.all")],
      ], (value) => {
        st.decision = value;
        filtersChanged();
      }),
      choice("rv-f-file", t("review.filter.file"), st.file,
        [["", t("review.opt.all_files")], ...fileOptions(rows).map((file) => [file, file])], (value) => {
          st.file = value;
          filtersChanged();
        }),
      choice("rv-f-fn", t("review.col.fn"), st.fn,
        [["", t("review.opt.all_fns")], ...fnOptions(rows).map((fn) => [fn, fn])], (value) => {
          st.fn = value;
          filtersChanged();
        }),
      choice("rv-f-group", t("review.filter.group"), st.group, [
        ["fn", t("review.col.fn")],
        ["file", t("review.filter.file")],
        ["none", t("review.opt.no_group")],
      ], (value) => {
        st.group = value;
        drawList();
      }));
  }

  // -- bandeau ----------------------------------------------------------------

  function drawBanner() {
    if (!st.data) {
      messageBox.replaceChildren();
      return;
    }
    const prepared = st.data.prepared;
    const lines = [
      st.last && h("p", { class: "rv-last" }, st.last.label, " ",
        h("button", { type: "button", class: "btn small", disabled: busy(), onclick: st.last.undo },
          t("review.cancel"))),
      st.banner && h("p", { class: "note" },
        t(prepared ? "review.banner.update" : "review.banner.prepare"), " ",
        h("button", {
          type: "button", class: "btn small primary", disabled: busy(),
          onclick: () => ctx.navigate("action", { name: prepared ? "autosync" : "prepare", params: {} }),
        }, t(prepared ? "review.go.update" : "review.go.prepare"))),
    ].filter(Boolean);
    messageBox.replaceChildren(...lines);
  }

  // -- tableau ----------------------------------------------------------------

  // En-tête de colonne triable : un clic trie, un second inverse
  function sortHeader(key, label) {
    const active = st.sort.key === key;
    const ariaSort = active ? (st.sort.dir === 1 ? "ascending" : "descending") : "none";
    return h("th", { scope: "col", "aria-sort": ariaSort },
      h("button", {
        type: "button", class: "rv-sort",
        onclick: () => {
          st.sort = { key, dir: active ? -st.sort.dir : 1 };
          drawList();
        },
      }, label, active ? (st.sort.dir === 1 ? " ▲" : " ▼") : ""));
  }

  // Sélecteur à trois positions : – (à décider) / Traduire / Non
  function decisionSwitch(row, disabled) {
    const option = (value, text, label) => h("button", {
      type: "button", class: "rv-seg-btn", disabled,
      "aria-pressed": String((row.decision || null) === value), "aria-label": label,
      onclick: () => decideRow(row, value),
    }, text);
    return h("span", { class: "rv-seg", role: "group", "aria-label": t("review.col.decision") },
      option(null, "–", t("review.opt.pending")),
      option("translate", t("review.translate"), t("review.translate")),
      option("ignore", t("review.seg.no"), t("review.ignore")));
  }

  function rowLines(row, disabled) {
    const open = st.open.has(row.id);
    const owner = ownerLabel(row);
    const line = h("tr", { class: row.decision ? "rv-row rv-done" : "rv-row", "data-id": row.id },
      h("td", { class: "rv-c-text" }, h("q", {}, row.text)),
      h("td", { class: "rv-c-fn" }, owner && h("code", {}, owner)),
      h("td", { class: "rv-c-where muted" }, `${row.file}:${row.line}`,
        row.others > 0 && h("span", { class: "rv-more" }, fmt(t("review.places_more"), { n: row.others }))),
      h("td", { class: "rv-c-decision" }, decisionSwitch(row, disabled)),
      h("td", { class: "rv-c-more" },
        h("button", {
          type: "button", class: "btn small", "aria-expanded": String(open), title: t("review.show_places"),
          "aria-label": `${t("review.show_places")} : ${row.text}`,
          onclick: () => {
            if (open) st.open.delete(row.id);
            else st.open.add(row.id);
            drawList();
          },
        }, open ? "▾ " : "▸ ", t("review.code"))));
    if (!open) return [line];
    return [line, h("tr", { class: "rv-detail" }, h("td", { colspan: String(COLUMNS) }, placesList(row.entry)))];
  }

  function groupLines(group, disabled) {
    if (st.group === "none") return group.rows.flatMap((row) => rowLines(row, disabled));
    const closed = st.closed.has(group.key);
    let label = group.label;
    if (st.group === "fn") label = group.rule ? functionLabel(group.rule.name, group.rule.arg) : t("review.group.nofn");
    const fnRule = group.rule;
    const ids = group.rows.map((row) => row.id);
    const head = h("tr", { class: "rv-group" },
      h("td", { colspan: String(COLUMNS) },
        h("button", {
          type: "button", class: "rv-group-toggle", "aria-expanded": String(!closed),
          onclick: () => {
            if (closed) st.closed.delete(group.key);
            else st.closed.add(group.key);
            drawList();
          },
        }, closed ? "▸ " : "▾ ", st.group === "fn" && group.rule ? h("code", {}, label) : label),
        h("span", { class: "muted" }, " — ", fmt(t("review.fn.progress"), { n: group.pending, total: group.total })),
        fnRule && h("span", { class: "rv-actions inline" },
          h("button", {
            type: "button", class: "btn small primary", disabled: disabled || !fnRule.pending,
            onclick: () => rule("function", fnRule.name, fnRule.arg, "display", false, ids),
          }, fmt(t("review.fn.always_n"), { n: fnRule.pending })),
          h("button", {
            type: "button", class: "btn small", disabled: disabled || !fnRule.pending,
            onclick: () => rule("function", fnRule.name, fnRule.arg, "ignore", false, ids),
          }, fmt(t("review.fn.never_n"), { n: fnRule.pending })))));
    if (closed) return [head];
    return [head, ...group.rows.flatMap((row) => rowLines(row, disabled))];
  }

  // Lignes affichées : filtrées puis triées
  function shownRows() {
    const filters = { query: st.query, decision: st.decision, file: st.file, fn: st.fn };
    return sortRows(filterRows(st.rows, filters, st.keep), st.sort);
  }

  function drawList() {
    if (st.error) {
      listBox.replaceChildren(h("p", { class: "warning" }, st.error));
      return;
    }
    if (!st.data) {
      listBox.replaceChildren(h("p", { class: "muted" }, t("review.loading")));
      return;
    }
    drawBanner();
    if (!st.rows.length) {
      listBox.replaceChildren(h("p", { class: "note" }, t("review.none")));
      return;
    }
    const rows = shownRows();
    if (!rows.length) {
      listBox.replaceChildren(h("p", { class: "note" }, t("review.no_match")));
      return;
    }
    const disabled = busy();
    const groups = groupRows(rows, st.group, st.data.functions);
    listBox.replaceChildren(h("table", { class: "rv-table" },
      h("thead", {}, h("tr", {},
        sortHeader("text", t("review.col.text")),
        sortHeader("fn", t("review.col.fn")),
        sortHeader("where", t("review.col.where")),
        sortHeader("decision", t("review.col.decision")),
        h("th", { scope: "col" }, h("span", { class: "sr-only" }, t("review.show_places"))))),
      h("tbody", {}, ...groups.flatMap((group) => groupLines(group, disabled)))));
  }

  function draw() {
    drawFilters();
    drawList();
  }

  exportButton.setAttribute("aria-expanded", "false");
  importButton.setAttribute("aria-expanded", "false");
  // append (méthode DOM) écrirait « null » : enfants optionnels filtrés
  root.append(...[
    h("header", { class: "topbar" },
      h("button", { type: "button", class: "btn small", onclick: () => ctx.goHome() }, t("back")),
      h("h1", {}, t("review.title"))),
    h("p", { class: "muted" }, t("review.intro")),
    ctx.state.busy ? h("p", { class: "note", role: "status" }, t("busy")) : null,
    h("div", { class: "rv-toolbar" }, search, filtersBox, exportButton, importButton),
    panelBox,
    messageBox,
    listBox,
  ].filter(Boolean));
  draw();
  load();
  return root;
}
