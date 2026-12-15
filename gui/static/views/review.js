// Nom du fichier : review.js
//
// Description :
// Page « Trier » (#51), étape 2 du parcours : textes du plugin que l'Extractor n'a su ni
// extraire ni écarter d'office, présentés en un tableau unique type tableur. Une ligne par texte distinct ;
// filtres (recherche, décision, fichier, fonction), tri par colonne, regroupement (fonction,
// fichier ou aucun), décision par ligne (– / Traduire / Non, écrite par fichier), endroits et
// code dépliables sous la ligne. Regroupé par fonction, l'en-tête de groupe porte les règles
// « toujours / jamais traduire ». Panneaux « Exporter pour une IA » (lignes affichées) et
// « Importer une réponse », communs avec l'éditeur de traduction (ai_panel.js). Chaque endroit
// ouvre le lecteur de code modal (source.js). Tant que des textes décidés « à traduire » ne
// sont pas entrés dans le plugin, un rappel propose « Mettre à jour » (ou « Préparer »).
// Les décisions sont écrites dans .i18n_kit.json par /api/review/* ; la liste est relue après.
// Logique pure (lignes, filtres, tri, groupes) : review_rules.js.
//
// Date : 2026-12-15
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import { locateText, normalizeNewlines, splitLines, tokenizeLua } from "../lua.js";
import { exportResult, importPanel as sharedImportPanel } from "./ai_panel.js";
import {
  chunkValue, decisionRequests, exportTexts, fileOptions, filterRows, fnOptions, groupRows, keptOption, keyAction, moveIndex,
  openRows, restoreValue, rowsOf, sameDecision, sortRows,
} from "./review_rules.js";
import { createSourceViewer } from "./source.js";

// Lignes de code montrées avant et après un endroit
const CONTEXT_BEFORE = 3;
const CONTEXT_AFTER = 2;

// Colonnes du tableau : ☐, texte, fonction, endroit, décision, détail
const COLUMNS = 6;

// Raison lisible d'un écart d'office (mêmes libellés que le rapport d'extraction)
function reasonText(reason) {
  const where = `${reason.file}:${reason.line}`;
  if (["log", "compare", "unused"].includes(reason.kind)) {
    return fmt(t(`review.reason.${reason.kind}`), { fn: reason.function, where });
  }
  return t(`review.reason.${reason.kind}`);
}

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
    data: null, rows: [], error: null, sending: false, panel: "",
    // Filtres, tri et regroupement du tableau
    query: "", decision: "pending", file: "", fn: "",
    sort: { key: "text", dir: 1 }, group: "fn",
    // Lignes décidées pendant la session : restent affichées (grisées) jusqu'au prochain filtre
    keep: new Set(),
    // Groupes repliés à la main ; lignes dont les endroits et le code sont dépliés
    closed: new Set(), open: new Set(),
    // Lignes cochées ; décision proposée par défaut aux textes non tranchés affichés
    selected: new Set(), fallback: "ignore",
    // Dernière action (libellé + annulation), montrée dans le bandeau collant
    last: null,
    // Clavier : ligne active (clé), lignes parcourues dans l'ordre affiché, aide visible
    active: null, visible: [], help: false,
    // Numéro de la dernière relecture demandée
    seq: 0,
    // Lignes affichées (hors groupes repliés) ; textes annoncés par le panneau d'export ouvert
    shown: [], exported: "",
  };
  // Lecteur modal du code, le même que dans « Traduire » : ici la ligne est repérée par le
  // texte brut, faute de clé
  const viewer = createSourceViewer({
    locate: locateText, fallbackSelector: ".rv-list", missing: t("review.src.missing"),
  });
  // chemin → texte des fichiers déjà lus pour les extraits de code
  const sources = new Map();
  const root = h("main", { class: "page review" });
  const messageBox = h("div", { class: "rv-message", role: "status", tabindex: "-1" });
  const panelBox = h("div", { class: "rv-panel", hidden: true });
  const filtersBox = h("div", { class: "rv-filters" });
  // tabindex -1 : focus de repli du lecteur de code quand son lien d'ouverture a disparu
  const listBox = h("div", { class: "rv-list", tabindex: "-1" });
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
  const rulesButton = h("button", { type: "button", class: "btn small", onclick: () => togglePanel("rules") });
  // Barres d'action au-dessus du tableau : sélection, décision par défaut
  const actionsBox = h("div", { class: "rv-bars" });
  const helpBox = h("div", { class: "rv-help", hidden: true });
  const autoNote = h("p", { class: "note rv-auto-note", hidden: true });
  const helpButton = h("button", {
    type: "button", class: "btn small", "aria-expanded": "false", onclick: () => toggleHelp(),
  }, t("review.keys.button"));

  const busy = () => Boolean(ctx.state.busy) || st.sending;

  // Relecture de la liste ; une réponse plus ancienne que la dernière demandée est ignorée
  async function fetchData() {
    const seq = ++st.seq;
    try {
      const data = await get("/api/review");
      if (seq !== st.seq) return;
      st.data = data;
      st.rows = rowsOf(data);
      st.error = null;
    } catch (e) {
      if (seq === st.seq) st.error = e.message;
    }
  }

  async function load() {
    await fetchData();
    draw();
  }

  // Ligne qui sert de repère pendant un redessin : celle visée, sinon la première visible.
  // Trié par décision, la ligne visée change de place : la première visible sert de repère.
  function anchorRow(id) {
    const rows = [...listBox.querySelectorAll("tr[data-key]")];
    const target = st.sort.key === "decision" ? null : id;
    const row = (target && rows.find((tr) => tr.dataset.key === target))
      || rows.find((tr) => tr.getBoundingClientRect().bottom > 0);
    return row ? { id: row.dataset.key, top: row.getBoundingClientRect().top } : null;
  }

  // Redessin qui garde le repère à la même hauteur d'écran (le bandeau qui apparaît ou
  // disparaît au-dessus du tableau ne doit pas faire sauter la page)
  async function keepingPlace(id, redraw) {
    const anchor = anchorRow(id);
    const y = window.scrollY;
    await redraw();
    window.scrollTo(0, y);
    const row = anchor && listBox.querySelector(`tr[data-key="${CSS.escape(anchor.id)}"]`);
    if (row) window.scrollBy(0, row.getBoundingClientRect().top - anchor.top);
  }

  // Écriture puis relecture, verrouillées ensemble : rien d'autre ne part (clic ou touche)
  // avant que la liste relue soit affichée. La liste est relue même après un échec (une
  // première requête a pu passer). Dernière action dans le bandeau collant avec « Annuler ».
  async function write(path, bodies, last, id = null) {
    if (busy()) return false;
    st.sending = true;
    drawList();
    let ok = true;
    try {
      for (const body of bodies) await post(path, body);
      notify(t("review.saved"));
    } catch (e) {
      notify(e.message, "error");
      ok = false;
    }
    if (ok) st.last = last;
    await keepingPlace(id, async () => {
      await fetchData();
      st.sending = false;
      draw();
    });
    if (ok) messageBox.focus({ preventScroll: true });
    return ok;
  }

  const DECIDE = "/api/review/decide";

  // Décision sur une ligne : par fichier ; « – » retire toute décision du texte. L'annulation
  // remet la décision d'avant.
  async function decideRow(row, decision) {
    if (busy()) return false;
    if (sameDecision(row, decision)) return true;
    const before = restoreValue(row);
    st.keep.add(row.key);
    const label = fmt(t(decision === "translate" ? "review.last.translate"
      : decision === "ignore" ? "review.last.ignore" : "review.last.reset"), { text: row.text });
    const last = {
      label,
      undo: () => write(DECIDE, decisionRequests([row], before, st.data.decided), null, row.key),
    };
    return write(DECIDE, decisionRequests([row], decision, st.data.decided), last, row.key);
  }

  // Action groupée (sélection ou décision par défaut) : l'annulation remet chaque ligne dans
  // l'état d'avant, et seulement les lignes touchées. La sélection n'est vidée qu'après succès.
  async function decideRows(rows, value) {
    if (busy()) return;
    const touched = rows.filter((row) => !sameDecision(row, value));
    if (!touched.length) return;
    for (const row of touched) st.keep.add(row.key);
    const key = value === "translate" ? "review.last.bulk_translate"
      : value === "ignore" ? "review.last.bulk_ignore" : "review.last.bulk_reset";
    const last = {
      label: fmt(t(key), { n: touched.length }),
      undo: () => write(DECIDE, [null, "translate", "ignore"].flatMap((before) => {
        const group = touched.filter((row) => restoreValue(row) === before);
        return group.length ? decisionRequests(group, before, st.data.decided) : [];
      }), null),
    };
    const saved = new Set(st.selected);
    st.selected.clear();
    if (!await write(DECIDE, decisionRequests(touched, value, st.data.decided), last)) {
      st.selected = saved;
      drawList();
    }
  }

  async function rule(kind, name, arg, mode, remove, ids = []) {
    const body = { kind, name, arg: kind === "function" ? arg : null, mode, remove };
    const label = kind === "function" ? functionLabel(name, arg) : `${name} =`;
    for (const id of ids) st.keep.add(id);
    const last = remove ? null : {
      label: fmt(t(mode === "display" ? "review.last.always" : "review.last.never"), { name: label }),
      undo: () => rule(kind, name, arg, mode, true),
    };
    await write("/api/review/rule", [body], last);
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

  // Lien « fichier:ligne » qui ouvre le lecteur modal sur l'endroit index du texte ; ◂ ▸ y
  // parcourent ses autres endroits
  function placeLink(entry, index, label) {
    const origins = entry.places.map((place) => ({
      path: place.file, line: place.line,
      role_label: !place.owner ? "" : place.arg == null ? `${place.owner} =` : functionLabel(place.owner, place.arg),
    }));
    return h("button", {
      type: "button", class: "link", title: t("review.open_file"),
      onclick: (event) => {
        event.stopPropagation();
        viewer.open(origins, index, entry.text, event.currentTarget);
      },
    }, label);
  }

  // Endroits d'un texte avec leur extrait de code
  function placesList(entry) {
    return h("ul", { class: "rv-places" }, ...entry.places.map((place, index) => {
      const code = h("div", { class: "rv-code-box" });
      fillCode(code, place.file, place.line);
      return h("li", {},
        placeLink(entry, index, `${place.file}:${place.line}`),
        place.owner ? h("span", { class: "muted rv-owner" }, " · ",
          place.arg == null ? `${place.owner} =` : functionLabel(place.owner, place.arg)) : null,
        code);
    }));
  }

  // -- panneaux IA ----------------------------------------------------------

  function togglePanel(kind) {
    st.panel = st.panel === kind ? "" : kind;
    drawPanel();
  }

  const openShown = () => st.shown;

  // Le panneau d'export annonce les lignes affichées : il est redessiné quand cette liste
  // change (filtre, recherche, décision), et seulement alors, pour garder son résultat
  function refreshExport() {
    if (st.panel !== "export") return;
    const now = exportTexts(st.shown).join("\n");
    if (now !== st.exported) drawPanel();
  }

  function drawPanel() {
    st.exported = exportTexts(st.shown).join("\n");
    panelBox.hidden = !st.panel;
    exportButton.setAttribute("aria-expanded", String(st.panel === "export"));
    importButton.setAttribute("aria-expanded", String(st.panel === "import"));
    rulesButton.setAttribute("aria-expanded", String(st.panel === "rules"));
    if (st.panel === "export") panelBox.replaceChildren(exportPanel());
    else if (st.panel === "import") panelBox.replaceChildren(importPanel());
    else if (st.panel === "rules") panelBox.replaceChildren(rulesPanel());
    else panelBox.replaceChildren();
  }

  // -- règles -----------------------------------------------------------------

  // Règles en place : fonctions toujours / jamais traduites, propriétés ; chacune annulable
  function ruleEntries() {
    if (!st.data) return [];
    const d = st.data.decided;
    const functions = (rules, mode) => Object.entries(rules).flatMap(([name, args]) =>
      args.map((arg) => ({ kind: "function", name, arg, mode, label: functionLabel(name, arg) })));
    return [
      ...functions(d.functions, "display").map((r) => ({ ...r, title: t("review.decided.functions") })),
      ...functions(d.ignored_functions, "ignore").map((r) => ({ ...r, title: t("review.decided.ignored_functions") })),
      ...d.properties.map((name) => ({
        kind: "property", name, arg: null, mode: "display", label: `${name} =`, title: t("review.decided.properties"),
      })),
    ];
  }

  function rulesPanel() {
    const entries = ruleEntries();
    if (!entries.length) return h("p", { class: "note" }, t("review.decided.none"));
    const disabled = busy();
    const titles = [...new Set(entries.map((r) => r.title))];
    return h("div", {}, ...titles.map((title) => h("section", { class: "rv-rules" },
      h("h3", {}, title),
      h("ul", {}, ...entries.filter((r) => r.title === title).map((r) => h("li", {},
        h("code", {}, r.label), " ",
        h("button", {
          type: "button", class: "btn small", disabled,
          onclick: () => rule(r.kind, r.name, r.arg, r.mode, true),
        }, t("review.undo"))))))));
  }

  // Comme dans « Traduire » : l'export annonce et envoie les lignes affichées (filtres et
  // recherche compris), et parmi elles seulement les textes encore à décider
  function exportPanel() {
    const texts = exportTexts(openShown());
    const chunk = h("input", { type: "number", id: "rv-chunk", class: "input", min: "0", step: "1", value: "150" });
    const result = h("div", { class: "tr-ai-result" });
    const sendButton = h("button", {
      type: "button", class: "btn primary", disabled: texts.length === 0,
      onclick: async () => {
        sendButton.disabled = true;
        try {
          const data = await post("/api/review/export", { chunk: chunkValue(chunk.value), texts });
          result.replaceChildren(...exportResult(data.dir,
            fmt(t("review.export.done"), { n: data.files.length, blocks: data.blocks })));
        } catch (e) {
          result.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
        } finally {
          sendButton.disabled = false;
        }
      },
    }, t("review.export.send"));
    return h("div", {},
      h("p", { class: "muted" }, t("review.export.desc")),
      h("p", { class: texts.length ? "muted" : "note" }, fmt(t("review.export.rows"), { n: texts.length })),
      h("div", { class: "field" }, h("label", { for: "rv-chunk" }, t("review.export.chunk")), chunk),
      h("div", { class: "actions" }, sendButton),
      result);
  }

  function importPanel() {
    return sharedImportPanel({
      id: "rv-paste", placeholder: t("review.import.content"), sendLabel: t("review.import.send"),
      // Lignes du format : toutes commencent par # (en-tête, blocs ###). Sans aucune d'elles,
      // ce sont des chemins de fichiers écrits par un agent
      isContentLine: (line) => line.startsWith("#"),
      send: async (payload) => {
        const data = await post("/api/review/import", payload);
        await load();
        return [
          h("p", {}, fmt(t("review.import.done"), {
            applied: data.applied, empty: data.empty, rejected: data.rejected.length,
          })),
          h("ul", { class: "rv-rejected" }, ...data.rejected.map((r) =>
            h("li", {}, fmt(t("review.import.rejected"), { id: r.id, reason: r.reason })))),
        ];
      },
    });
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
    const files = fileOptions(rows);
    const fns = fnOptions(rows);
    // Une valeur disparue (tous ses textes réglés par une règle) ne doit pas filtrer en secret
    const file = keptOption(st.file, files);
    const fn = keptOption(st.fn, fns);
    if (file !== st.file || fn !== st.fn) {
      st.file = file;
      st.fn = fn;
      st.keep.clear();
    }
    filtersBox.replaceChildren(
      choice("rv-f-decision", t("review.col.decision"), st.decision, [
        ["pending", t("review.opt.pending")],
        ["translate", t("review.decided.translate")],
        ["ignore", t("review.decided.ignore")],
        ["auto", t("review.opt.auto")],
        ["all", t("review.opt.all")],
      ], (value) => {
        st.decision = value;
        filtersChanged();
      }),
      choice("rv-f-file", t("review.filter.file"), st.file,
        [["", t("review.opt.all_files")], ...files.map((value) => [value, value])], (value) => {
          st.file = value;
          filtersChanged();
        }),
      choice("rv-f-fn", t("review.col.fn"), st.fn,
        [["", t("review.opt.all_fns")], ...fns.map((value) => [value, value])], (value) => {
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

  // Nombre d'écartés d'office, avec un accès direct à leur filtre (masqué s'il n'y en a pas)
  function drawAutoNote() {
    const n = st.data ? st.data.counts.auto_ignored || 0 : 0;
    autoNote.hidden = !n;
    autoNote.replaceChildren(fmt(t("review.auto.count"), { n }), " ",
      h("button", {
        type: "button", class: "btn small",
        onclick: () => {
          st.decision = "auto";
          st.keep.clear();
          draw();
        },
      }, t("review.auto.show")));
  }

  function drawBanner() {
    if (!st.data) {
      messageBox.replaceChildren();
      return;
    }
    const prepared = st.data.prepared;
    // Textes décidés « à traduire » mais pas encore entrés dans le plugin : le rappel reste
    // tant qu'il y en a, même en revenant sur la page plus tard
    const waiting = st.data.counts.to_apply || 0;
    const lines = [
      st.last && h("p", { class: "rv-last" }, st.last.label, " ",
        h("button", { type: "button", class: "btn small", disabled: busy(), onclick: st.last.undo },
          t("review.cancel"))),
      waiting > 0 && h("p", { class: "note" },
        fmt(t(prepared ? "review.banner.update" : "review.banner.prepare"), { n: waiting }), " ",
        h("button", {
          type: "button", class: "btn small primary", disabled: busy(),
          onclick: () => ctx.navigate("action", { name: prepared ? "autosync" : "prepare", params: {} }),
        }, t(prepared ? "review.go.update" : "review.go.prepare"))),
    ].filter(Boolean);
    messageBox.replaceChildren(...lines);
    // Hauteur du bandeau collant : l'en-tête du tableau se colle dessous, et la ligne active
    // amenée à l'écran au clavier ne passe sous aucun des deux
    root.style.setProperty("--rv-top", `${messageBox.offsetHeight}px`);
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

  // Sélecteur à trois positions : – (à décider) / Traduire / Non. Écarté d'office : « Non »
  // est l'état, seul « Traduire » (rattrapage) reste cliquable
  function decisionSwitch(row, disabled) {
    const auto = row.decision === "auto";
    const option = (value, text, label) => h("button", {
      type: "button", class: "rv-seg-btn", disabled: disabled || (auto && value !== "translate"),
      "aria-pressed": String(sameDecision(row, value) && (value !== null || !auto)), "aria-label": label,
      onclick: () => decideRow(row, value),
    }, text);
    return h("span", { class: "rv-seg", role: "group", "aria-label": t("review.col.decision") },
      option(null, "–", t("review.opt.pending")),
      option("translate", t("review.translate"), t("review.translate")),
      option("ignore", t("review.seg.no"), t("review.ignore")));
  }

  function rowLines(row, disabled) {
    const open = st.open.has(row.key);
    const owner = ownerLabel(row);
    const classes = ["rv-row", row.decision && "rv-done", st.active === row.key && "rv-active"].filter(Boolean);
    const line = h("tr", {
      class: classes.join(" "), "data-key": row.key,
      // Un clic dans la ligne la rend active pour le clavier
      onclick: () => setActive(row.key, false),
    },
      h("td", { class: "rv-c-check" }, h("input", {
        type: "checkbox", checked: st.selected.has(row.key), "aria-label": fmt(t("review.sel.row"), { text: row.text }),
        onchange: (event) => {
          if (event.target.checked) st.selected.add(row.key);
          else st.selected.delete(row.key);
          drawList();
        },
      })),
      h("td", { class: "rv-c-text" }, h("q", {}, row.text),
        row.decision === "auto" && row.reason && h("span", { class: "rv-reason" }, reasonText(row.reason))),
      h("td", { class: "rv-c-fn" }, owner && h("code", {}, owner)),
      h("td", { class: "rv-c-where muted" }, placeLink(row.entry, 0, `${row.file}:${row.line}`),
        row.others > 0 && h("span", { class: "rv-more" }, fmt(t("review.places_more"), { n: row.others }))),
      h("td", { class: "rv-c-decision" }, decisionSwitch(row, disabled)),
      h("td", { class: "rv-c-more" },
        h("button", {
          type: "button", class: "btn small", "aria-expanded": String(open), title: t("review.show_places"),
          "aria-label": `${t("review.show_places")} : ${row.text}`,
          onclick: () => {
            if (open) st.open.delete(row.key);
            else st.open.add(row.key);
            drawList();
          },
        }, open ? "▾ " : "▸ ", t("review.code"))));
    if (!open) return [line];
    return [line, h("tr", { class: "rv-detail" }, h("td", { colspan: String(COLUMNS) }, placesList(row.entry)))];
  }

  // Règles d'une fonction. Prudence : pour une fonction du plugin, « Ne jamais traduire » est le
  // bouton principal ; pour une fonction de Lua ou du SDK (string.format…), aucun bouton n'est
  // mis en avant : une règle y viserait d'un coup des dizaines de vrais messages
  function ruleButtons(fnRule, ids, disabled) {
    const off = disabled || !fnRule.pending;
    const never = h("button", {
      type: "button", class: fnRule.defined ? "btn small primary" : "btn small", disabled: off,
      onclick: () => rule("function", fnRule.name, fnRule.arg, "ignore", false, ids),
    }, fmt(t("review.fn.never_n"), { n: fnRule.pending }));
    const always = h("button", {
      type: "button", class: "btn small", disabled: off,
      onclick: () => rule("function", fnRule.name, fnRule.arg, "display", false, ids),
    }, fmt(t("review.fn.always_n"), { n: fnRule.pending }));
    return h("span", { class: "rv-actions inline" }, ...(fnRule.defined ? [never, always] : [always, never]));
  }

  function groupLines(group, disabled) {
    if (st.group === "none") return group.rows.flatMap((row) => rowLines(row, disabled));
    const closed = st.closed.has(group.key);
    let label = group.label;
    if (st.group === "fn") label = group.rule ? functionLabel(group.rule.name, group.rule.arg) : t("review.group.nofn");
    const fnRule = group.rule;
    const ids = group.rows.map((row) => row.key);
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
        fnRule && fnRule.usage && fnRule.usage.kind === "ui" && h("span", { class: "rv-proof" },
          fmt(t("review.fn.shown"), { where: `${fnRule.usage.file}:${fnRule.usage.line}` })),
        fnRule && ruleButtons(fnRule, ids, disabled)));
    if (closed) return [head];
    return [head, ...group.rows.flatMap((row) => rowLines(row, disabled))];
  }

  // Lignes affichées : filtrées puis triées
  function shownRows() {
    const filters = { query: st.query, decision: st.decision, file: st.file, fn: st.fn };
    return sortRows(filterRows(st.rows, filters, st.keep), st.sort);
  }

  // Barre de la sélection : seulement les lignes cochées encore affichées. Vide, elle garde sa
  // place (invisible) pour que cocher la première case ne fasse pas sauter le tableau
  function selectionBar(rows, disabled) {
    const chosen = rows.filter((row) => st.selected.has(row.key));
    const empty = !chosen.length;
    const button = (label, value, primary) => h("button", {
      type: "button", class: primary ? "btn small primary" : "btn small", disabled: disabled || empty,
      onclick: () => decideRows(chosen, value),
    }, label);
    return h("div", { class: empty ? "rv-bar rv-selection rv-empty" : "rv-bar rv-selection", "aria-hidden": empty ? "true" : null },
      h("span", {}, fmt(t("review.sel.count"), { n: chosen.length })),
      button(t("review.translate"), "translate", true),
      button(t("review.ignore"), "ignore", false),
      button(t("review.sel.reset"), null, false),
      h("button", {
        type: "button", class: "btn small", disabled: empty,
        onclick: () => {
          st.selected.clear();
          drawList();
        },
      }, t("review.sel.clear")));
  }

  // Décision par défaut : pour les textes non tranchés affichés, avec confirmation
  function fallbackBar(rows, disabled) {
    const open = rows.filter((row) => !row.decision);
    const select = h("select", {
      id: "rv-fallback", class: "input",
      onchange: (event) => {
        st.fallback = event.target.value;
      },
    },
    // Prudence : « Ne pas traduire » proposé en premier et par défaut
    h("option", { value: "ignore", selected: st.fallback === "ignore" }, t("review.ignore")),
    h("option", { value: "translate", selected: st.fallback === "translate" }, t("review.translate")));
    return h("div", { class: "rv-bar" },
      h("label", { for: "rv-fallback" }, fmt(t("review.default.label"), { n: open.length })),
      select,
      h("button", {
        type: "button", class: "btn small", disabled: disabled || !open.length,
        onclick: () => {
          const label = t(st.fallback === "translate" ? "review.translate" : "review.ignore");
          if (!window.confirm(fmt(t("review.default.confirm"), { decision: label, n: open.length }))) return;
          decideRows(open, st.fallback);
        },
      }, t("review.default.apply")));
  }

  // Case d'en-tête : coche ou décoche toutes les lignes affichées
  function selectAllBox(rows) {
    const count = rows.filter((row) => st.selected.has(row.key)).length;
    const box = h("input", {
      type: "checkbox", checked: count > 0 && count === rows.length, "aria-label": t("review.sel.all"),
      onchange: (event) => {
        for (const row of rows) {
          if (event.target.checked) st.selected.add(row.key);
          else st.selected.delete(row.key);
        }
        drawList();
      },
    });
    box.indeterminate = count > 0 && count < rows.length;
    return box;
  }

  function drawList() {
    rulesButton.textContent = fmt(t("review.rules"), { n: ruleEntries().length });
    if (st.panel === "rules") drawPanel();
    if (st.error) {
      // Bandeau gardé : « Annuler » reste accessible si la relecture échoue après une écriture
      drawBanner();
      actionsBox.replaceChildren();
      listBox.replaceChildren(h("p", { class: "warning" }, st.error));
      return;
    }
    if (!st.data) {
      listBox.replaceChildren(h("p", { class: "muted" }, t("review.loading")));
      return;
    }
    drawBanner();
    drawAutoNote();
    if (!st.rows.length) {
      st.shown = [];
      refreshExport();
      actionsBox.replaceChildren();
      listBox.replaceChildren(h("p", { class: "note" }, t("review.none")));
      return;
    }
    const rows = shownRows();
    const disabled = busy();
    const groups = groupRows(rows, st.group, st.data.functions);
    // Lignes affichées : hors groupes repliés. Elles seules sont visées par la sélection, la
    // décision par défaut, la case d'en-tête et le parcours au clavier.
    const open = openRows(groups, st.closed, st.group);
    st.visible = open.map((row) => row.key);
    st.shown = open;
    refreshExport();
    actionsBox.replaceChildren(fallbackBar(open, disabled), selectionBar(open, disabled));
    if (!rows.length) {
      listBox.replaceChildren(h("p", { class: "note" }, t("review.no_match")));
      return;
    }
    listBox.replaceChildren(h("table", { class: "rv-table" },
      h("thead", {}, h("tr", {},
        h("th", { scope: "col", class: "rv-c-check" }, selectAllBox(open)),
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

  // -- clavier ----------------------------------------------------------------

  // Ligne active : surlignée sans redessiner le tableau, amenée à l'écran si demandé
  function setActive(key, reveal) {
    st.active = key;
    for (const tr of listBox.querySelectorAll("tr.rv-active")) tr.classList.remove("rv-active");
    const tr = key && listBox.querySelector(`tr[data-key="${CSS.escape(key)}"]`);
    if (!tr) return;
    tr.classList.add("rv-active");
    if (reveal) tr.scrollIntoView({ block: "nearest" });
  }

  const KEY_HELP = [
    ["↑ ↓ · k j", "review.keys.move"], ["T", "review.keys.translate"], ["N", "review.keys.ignore"],
    [null, "review.keys.reset", "review.keys.reset_key"], [null, "review.keys.toggle", "review.keys.space"],
    [null, "review.keys.expand", "review.keys.enter"], ["/", "review.keys.search"], ["?", "review.keys.help"],
  ];

  function toggleHelp() {
    st.help = !st.help;
    helpBox.hidden = !st.help;
    helpButton.setAttribute("aria-expanded", String(st.help));
    helpBox.replaceChildren(h("dl", {}, ...KEY_HELP.flatMap(([keys, text, keyName]) => [
      h("dt", {}, h("kbd", {}, keys || t(keyName))),
      h("dd", {}, t(text)),
    ])));
  }

  // Champ de saisie : les touches y écrivent ; une case à cocher n'en est pas un
  function isField(target) {
    if (!target || !target.tagName) return false;
    const tag = target.tagName.toLowerCase();
    if (tag === "textarea" || tag === "select" || target.isContentEditable) return true;
    return tag === "input" && !["checkbox", "radio", "button", "submit"].includes(target.type);
  }

  function activeRow() {
    return st.rows.find((row) => row.key === st.active) || null;
  }

  function onKey(event) {
    // Vue quittée : l'écouteur se retire de lui-même
    if (!root.isConnected) {
      document.removeEventListener("keydown", onKey);
      return;
    }
    // Lecteur de code ouvert : les touches sont pour lui, pas pour le tableau derrière
    if (document.querySelector("dialog[open]")) return;
    const action = keyAction(event.key, {
      inField: isField(event.target), ctrl: event.ctrlKey || event.metaKey || event.altKey,
    });
    if (!action) return;
    // Entrée ou Espace sur un bouton ou une case : leur effet natif
    const tag = event.target && event.target.tagName ? event.target.tagName.toLowerCase() : "";
    if ((action === "expand" || action === "toggle") && (tag === "button" || tag === "input")) return;
    event.preventDefault();
    const index = st.visible.indexOf(st.active);
    const row = activeRow();
    if (action === "prev" || action === "next") {
      const next = moveIndex(index, action === "next" ? 1 : -1, st.visible.length);
      setActive(next >= 0 ? st.visible[next] : null, true);
    } else if (action === "search") {
      search.focus();
    } else if (action === "help") {
      toggleHelp();
    } else if (!row || index < 0) {
      // Pas de ligne active affichée : rien à décider, cocher ou déplier
    } else if (action === "translate" || action === "ignore" || action === "reset") {
      if (busy()) return;
      const value = action === "reset" ? null : action;
      // Décider puis passer à la suivante (sauf « à décider » : on reste sur la ligne)
      if (action !== "reset") st.active = st.visible[moveIndex(index, 1, st.visible.length)];
      // Échec d'écriture : la ligne active reste celle qu'on voulait décider
      decideRow(row, value).then((ok) => setActive(ok ? st.active : row.key, true));
    } else if (action === "toggle") {
      if (st.selected.has(row.key)) st.selected.delete(row.key);
      else st.selected.add(row.key);
      drawList();
    } else if (action === "expand") {
      if (st.open.has(row.key)) st.open.delete(row.key);
      else st.open.add(row.key);
      drawList();
      setActive(row.key, true);
    }
  }
  document.addEventListener("keydown", onKey);

  exportButton.setAttribute("aria-expanded", "false");
  importButton.setAttribute("aria-expanded", "false");
  // append (méthode DOM) écrirait « null » : enfants optionnels filtrés
  root.append(...[
    h("header", { class: "topbar" },
      h("button", { type: "button", class: "btn small", onclick: () => ctx.goHome() }, t("back")),
      h("h1", {}, t("review.title"))),
    h("p", { class: "muted" }, t("review.intro")),
    autoNote,
    ctx.state.busy ? h("p", { class: "note", role: "status" }, t("busy")) : null,
    h("div", { class: "rv-toolbar" }, search, filtersBox, rulesButton, helpButton, exportButton, importButton),
    helpBox,
    panelBox,
    messageBox,
    actionsBox,
    listBox,
  ].filter(Boolean));
  draw();
  load();
  return root;
}
