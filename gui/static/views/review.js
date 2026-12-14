// Nom du fichier : review.js
//
// Description :
// Page « À vérifier » (#51) : textes du plugin que l'Extractor n'a su ni extraire ni écarter
// d'office. Onglets En attente / Décidés, filtre, groupes par fichier repliables avec actions
// groupées ; par texte : extrait de code colorié (chargé au dépli), Traduire, Ne pas traduire,
// « Toujours pour <fonction> » et portée « dans tout le plugin ». Les décisions sont écrites
// dans .i18n_kit.json par /api/review/* ; la liste est relue après chacune.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import { normalizeNewlines, splitLines, tokenizeLua } from "../lua.js";
import { filterItems, groupByFile, ruleFor } from "./review_rules.js";

// Lignes de code montrées avant et après le texte
const CONTEXT_BEFORE = 3;
const CONTEXT_AFTER = 2;

function ruleLabel(rule) {
  return rule.kind === "function"
    ? fmt(t("review.owner_fn"), { name: rule.name, arg: rule.arg })
    : `${rule.name} =`;
}

export function renderReview(ctx) {
  const st = { data: null, tab: "pending", query: "", banner: false, error: null, sending: false };
  // chemin → texte des fichiers déjà lus pour les extraits de code
  const sources = new Map();
  const root = h("main", { class: "page review" });
  const messageBox = h("div", { class: "rv-message", role: "status", tabindex: "-1" });
  const listBox = h("div", { class: "rv-list" });
  const search = h("input", {
    type: "search", class: "input", id: "rv-search", autocomplete: "off",
    placeholder: t("review.search"), "aria-label": t("review.search"),
    oninput: (event) => {
      st.query = event.target.value;
      drawList();
    },
  });
  const tabsBox = h("div", { class: "rv-tabs", role: "group" });

  const busy = () => Boolean(ctx.state.busy) || st.sending;

  async function load() {
    try {
      st.data = await get("/api/review");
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

  async function decide(items, decision) {
    if (await send("/api/review/decide", { items, decision })) {
      if (decision === "translate") st.banner = true;
      await load();
      messageBox.focus();
    } else {
      drawList();
    }
  }

  async function rule(r, remove) {
    const body = { kind: r.kind, name: r.name, arg: r.kind === "function" ? r.arg : null, remove };
    if (await send("/api/review/rule", body)) {
      if (!remove) st.banner = true;
      await load();
      messageBox.focus();
    } else {
      drawList();
    }
  }

  // -- extrait de code ----------------------------------------------------

  async function fillCode(box, item) {
    try {
      if (!sources.has(item.file)) {
        const data = await get("/api/source?path=" + encodeURIComponent(item.file));
        sources.set(item.file, data.text);
      }
      const lines = splitLines(tokenizeLua(normalizeNewlines(sources.get(item.file))));
      const first = Math.max(1, item.line - CONTEXT_BEFORE);
      const last = Math.min(lines.length, item.line + CONTEXT_AFTER);
      const rows = [];
      for (let n = first; n <= last; n += 1) {
        rows.push(h("span", { class: n === item.line ? "src-line target" : "src-line" },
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

  // -- dessin ---------------------------------------------------------------

  function drawTabs() {
    const counts = st.data ? st.data.counts : { pending: 0 };
    const tab = (id, label) => h("button", {
      type: "button", class: "btn small" + (st.tab === id ? " primary" : ""),
      "aria-pressed": String(st.tab === id),
      onclick: () => {
        st.tab = id;
        drawTabs();
        drawList();
      },
    }, label);
    tabsBox.replaceChildren(
      tab("pending", fmt(t("review.tab.pending"), { n: counts.pending })),
      tab("decided", t("review.tab.decided")));
  }

  function drawBanner() {
    if (!st.banner || !st.data) {
      messageBox.replaceChildren();
      return;
    }
    const prepared = st.data.prepared;
    messageBox.replaceChildren(h("p", { class: "note" },
      t(prepared ? "review.banner.update" : "review.banner.prepare"), " ",
      h("button", {
        type: "button", class: "btn small primary", disabled: busy(),
        onclick: () => ctx.navigate("action", { name: prepared ? "autosync" : "prepare", params: {} }),
      }, t(prepared ? "review.go.update" : "review.go.prepare"))));
  }

  function itemRow(item) {
    const r = ruleFor(item);
    const everywhere = h("input", { type: "checkbox", id: `rv-all-${item.file}-${item.line}-${item.column}` });
    const scope = () => (everywhere.checked ? null : item.file);
    const codeBox = h("div", { class: "rv-code-box" });
    const code = h("details", {
      class: "rv-snippet",
      ontoggle: (event) => {
        if (event.target.open && !codeBox.childElementCount) fillCode(codeBox, item);
      },
    }, h("summary", {}, t("review.show_code")), codeBox);
    const disabled = busy();
    return h("li", { class: "rv-item" },
      h("div", { class: "rv-head" },
        h("q", { class: "rv-text" }, item.text),
        h("span", { class: "muted" }, fmt(t("review.line"), { n: item.line })),
        r ? h("span", { class: "muted rv-owner" }, ruleLabel(r)) : null),
      code,
      h("div", { class: "rv-actions" },
        h("button", {
          type: "button", class: "btn small primary", disabled,
          onclick: () => decide([{ text: item.text, file: scope() }], "translate"),
        }, t("review.translate")),
        h("button", {
          type: "button", class: "btn small", disabled,
          onclick: () => decide([{ text: item.text, file: scope() }], "ignore"),
        }, t("review.ignore")),
        r ? h("button", {
          type: "button", class: "btn small", disabled, onclick: () => rule(r, false),
        }, fmt(t("review.always"), { name: ruleLabel(r) })) : null,
        h("span", { class: "rv-scope" }, everywhere,
          h("label", { for: everywhere.id }, t("review.everywhere")))));
  }

  function pendingList() {
    const items = filterItems(st.data.pending, st.query);
    if (!st.data.pending.length) return h("p", { class: "note" }, t("review.none"));
    if (!items.length) return h("p", { class: "note" }, t("review.no_match"));
    const disabled = busy();
    return h("div", {}, ...groupByFile(items).map((group) => {
      const targets = group.items.map((i) => ({ text: i.text, file: i.file }));
      return h("details", { class: "rv-group", open: true },
        h("summary", {}, h("span", { class: "rv-file" }, group.file), " ",
          h("span", { class: "muted" }, `(${group.items.length})`)),
        h("div", { class: "rv-bulk" },
          h("button", { type: "button", class: "btn small", disabled, onclick: () => decide(targets, "translate") },
            t("review.bulk.translate")),
          h("button", { type: "button", class: "btn small", disabled, onclick: () => decide(targets, "ignore") },
            t("review.bulk.ignore"))),
        h("ul", { class: "rv-items" }, ...group.items.map(itemRow)));
    }));
  }

  function decidedList() {
    const d = st.data.decided;
    const disabled = busy();
    const decisionRows = (entries) => entries.map((entry) => h("li", { class: "rv-item" },
      h("q", { class: "rv-text" }, entry.text), " ",
      h("span", { class: "muted" }, entry.file || t("review.all_files")), " ",
      h("button", {
        type: "button", class: "btn small", disabled,
        onclick: () => decide([{ text: entry.text, file: entry.file || null }], "undo"),
      }, t("review.undo"))));
    const functions = Object.entries(d.functions).flatMap(([name, args]) =>
      args.map((arg) => ({ kind: "function", name, arg })));
    const properties = d.properties.map((name) => ({ kind: "property", name }));
    const ruleRows = (rules) => rules.map((r) => h("li", { class: "rv-item" },
      h("code", {}, ruleLabel(r)), " ",
      h("button", { type: "button", class: "btn small", disabled, onclick: () => rule(r, true) },
        t("review.undo"))));
    // Section vide : false, retiré par filter(Boolean)
    const section = (title, rows) => rows.length > 0
      && h("section", { class: "rv-decided" }, h("h3", {}, title), h("ul", { class: "rv-items" }, ...rows));
    const sections = [
      section(t("review.decided.translate"), decisionRows(d.translate)),
      section(t("review.decided.ignore"), decisionRows(d.ignore)),
      section(t("review.decided.functions"), ruleRows(functions)),
      section(t("review.decided.properties"), ruleRows(properties)),
    ].filter(Boolean);
    return sections.length ? h("div", {}, ...sections) : h("p", { class: "note" }, t("review.decided.none"));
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
    listBox.replaceChildren(st.tab === "pending" ? pendingList() : decidedList());
  }

  function draw() {
    drawTabs();
    drawList();
  }

  // append (méthode DOM) écrirait « null » : enfants optionnels filtrés
  root.append(...[
    h("header", { class: "topbar" },
      h("button", { type: "button", class: "btn small", onclick: () => ctx.goHome() }, t("back")),
      h("h1", {}, t("review.title"))),
    h("p", { class: "muted" }, t("review.intro")),
    ctx.state.busy ? h("p", { class: "note", role: "status" }, t("busy")) : null,
    h("div", { class: "rv-toolbar" }, tabsBox, search),
    messageBox,
    listBox,
  ].filter(Boolean));
  draw();
  load();
  return root;
}
