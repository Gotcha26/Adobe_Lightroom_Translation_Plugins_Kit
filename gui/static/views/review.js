// Nom du fichier : review.js
//
// Description :
// Page « À vérifier » (#51) : textes du plugin que l'Extractor n'a su ni extraire ni écarter
// d'office. Onglets Par fonction (décision en bloc : toujours / jamais traduire les textes
// passés à un argument), Par texte (une entrée par texte distinct, décision appliquée à tous
// ses endroits, par fichier ou pour tout le plugin) et Décidés (annulables). Panneaux
// « Exporter pour une IA » et « Importer une réponse » pour confier le tri à un agent. Les
// décisions sont écrites dans .i18n_kit.json par /api/review/* ; la liste est relue après.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import { normalizeNewlines, splitLines, tokenizeLua } from "../lua.js";
import { chunkValue, decisionItems, filterFunctions, filterTexts } from "./review_rules.js";

// Lignes de code montrées avant et après un endroit
const CONTEXT_BEFORE = 3;
const CONTEXT_AFTER = 2;

function functionLabel(name, arg) {
  return fmt(t("review.owner_fn"), { name, arg });
}

export function renderReview(ctx) {
  const st = {
    data: null, tab: "functions", query: "", banner: false, error: null, sending: false, panel: "",
    expanded: false,
    // Dernière décision (libellé + annulation), montrée dans le bandeau collant
    last: null,
    // Listes dépliées à la main, gardées ouvertes quand la liste est redessinée
    open: new Set(),
  };
  // chemin → texte des fichiers déjà lus pour les extraits de code
  const sources = new Map();
  const root = h("main", { class: "page review" });
  const messageBox = h("div", { class: "rv-message", role: "status", tabindex: "-1" });
  const panelBox = h("div", { class: "rv-panel", hidden: true });
  const listBox = h("div", { class: "rv-list" });
  const tabsBox = h("div", { class: "rv-tabs", role: "group" });
  const search = h("input", {
    type: "search", class: "input", id: "rv-search", autocomplete: "off",
    placeholder: t("review.search"), "aria-label": t("review.search"),
    oninput: (event) => {
      st.query = event.target.value;
      drawList();
    },
  });
  const exportButton = h("button", { type: "button", class: "btn small", onclick: () => togglePanel("export") },
    t("review.export"));
  const importButton = h("button", { type: "button", class: "btn small", onclick: () => togglePanel("import") },
    t("review.import"));

  // Tout déplier / tout replier : les listes de textes de chaque fonction
  const expandButton = h("button", {
    type: "button", class: "btn small",
    onclick: () => {
      st.expanded = !st.expanded;
      drawTabs();
      drawList();
    },
  });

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

  // Après une écriture : liste relue sans bouger la page (le texte décidé en sort, le reste
  // ne doit pas sauter), dernière décision affichée dans le bandeau collant avec « Annuler »
  async function afterWrite(ok, translated, last) {
    if (ok) {
      if (translated) st.banner = true;
      st.last = last;
      const y = window.scrollY;
      await load();
      window.scrollTo(0, y);
      messageBox.focus({ preventScroll: true });
    } else {
      drawList();
    }
  }

  async function decide(items, decision) {
    const last = decision === "undo" ? null : {
      label: fmt(t(decision === "translate" ? "review.last.translate" : "review.last.ignore"),
        { text: items[0].text }),
      undo: () => decide(items, "undo"),
    };
    await afterWrite(await send("/api/review/decide", { items, decision }), decision === "translate", last);
  }

  async function rule(kind, name, arg, mode, remove) {
    const body = { kind, name, arg: kind === "function" ? arg : null, mode, remove };
    const label = kind === "function" ? functionLabel(name, arg) : `${name} =`;
    const last = remove ? null : {
      label: fmt(t(mode === "display" ? "review.last.always" : "review.last.never"), { name: label }),
      undo: () => rule(kind, name, arg, mode, true),
    };
    await afterWrite(await send("/api/review/rule", body), !remove && mode === "display", last);
  }

  // Liste dépliable dont l'état ouvert survit aux redessins (clé stable : texte ou fonction)
  function remembered(key, attrs, ...children) {
    return h("details", {
      ...attrs,
      open: st.open.has(key) || (key.startsWith("fn:") && st.expanded),
      ontoggle: (event) => {
        if (event.target.open) st.open.add(key);
        else st.open.delete(key);
        if (attrs.ontoggle) attrs.ontoggle(event);
      },
    }, ...children);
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

  // -- onglets --------------------------------------------------------------

  function drawTabs() {
    const counts = st.data ? st.data.counts : { functions: 0, texts: 0 };
    const tab = (id, label) => h("button", {
      type: "button", class: "btn small" + (st.tab === id ? " primary" : ""),
      "aria-pressed": String(st.tab === id),
      onclick: () => {
        st.tab = id;
        drawTabs();
        drawList();
      },
    }, label);
    expandButton.hidden = st.tab !== "functions";
    expandButton.textContent = t(st.expanded ? "review.collapse_all" : "review.expand_all");
    expandButton.setAttribute("aria-pressed", String(st.expanded));
    tabsBox.replaceChildren(
      tab("functions", fmt(t("review.tab.functions"), { n: counts.functions })),
      tab("texts", fmt(t("review.tab.texts"), { n: counts.texts })),
      tab("decided", t("review.tab.decided")));
  }

  function drawBanner() {
    if (!st.data) {
      messageBox.replaceChildren();
      return;
    }
    const prepared = st.data.prepared;
    const lines = [
      st.last && h("p", { class: "rv-last" }, st.last.label, " ",
        h("button", { type: "button", class: "btn small", disabled: busy(), onclick: st.last.undo },
          t("review.undo"))),
      st.banner && h("p", { class: "note" },
        t(prepared ? "review.banner.update" : "review.banner.prepare"), " ",
        h("button", {
          type: "button", class: "btn small primary", disabled: busy(),
          onclick: () => ctx.navigate("action", { name: prepared ? "autosync" : "prepare", params: {} }),
        }, t(prepared ? "review.go.update" : "review.go.prepare"))),
    ].filter(Boolean);
    messageBox.replaceChildren(...lines);
  }

  // Décision déjà prise sur un texte : libellé + retour, à la place des boutons. Le retour
  // retire la décision par fichier comme celle « dans tout le plugin »
  function decidedTag(entry) {
    const undo = [...decisionItems(entry, false), { text: entry.text, file: null }];
    return h("span", { class: "rv-actions inline" },
      h("span", { class: "rv-state" },
        t(entry.decision === "translate" ? "review.state.translate" : "review.state.ignore")),
      h("button", { type: "button", class: "btn small", disabled: busy(), onclick: () => decide(undo, "undo") },
        t("review.undo")));
  }

  function functionsList() {
    const groups = filterFunctions(st.data.functions, st.query);
    if (!st.data.functions.length) return h("p", { class: "note" }, t("review.no_function"));
    if (!groups.length) return h("p", { class: "note" }, t("review.no_match"));
    const disabled = busy();
    const byId = new Map(st.data.texts.map((entry) => [entry.id, entry]));
    // Un texte de la fonction : décision sur ce texte seul, à tous ses endroits (par fichier) ;
    // décidé, il reste affiché grisé avec sa décision
    const itemRow = (item) => {
      const entry = byId.get(item.id);
      const others = entry ? entry.places.length - 1 : 0;
      let actions = null;
      if (entry && entry.decision) {
        actions = decidedTag(entry);
      } else if (entry) {
        actions = h("span", { class: "rv-actions inline" },
          h("button", {
            type: "button", class: "btn small", disabled,
            onclick: () => decide(decisionItems(entry, false), "translate"),
          }, t("review.translate")),
          h("button", {
            type: "button", class: "btn small", disabled,
            onclick: () => decide(decisionItems(entry, false), "ignore"),
          }, t("review.ignore")));
      }
      // h() ignore les enfants false / null
      // Trois colonnes alignées : texte, endroit, décision
      return h("li", { class: entry && entry.decision ? "rv-fn-text rv-done" : "rv-fn-text" },
        h("span", { class: "rv-col-text" }, h("q", {}, item.text)),
        h("span", { class: "rv-col-where muted" }, `${item.file}:${item.line}`,
          others > 0 && h("span", { class: "rv-more" }, fmt(t("review.places_more"), { n: others }))),
        h("span", { class: "rv-col-actions" }, actions));
    };
    // Boutons de la fonction sur sa ligne de titre, avec le nombre de textes qu'ils règlent
    return h("ul", { class: "rv-items" }, ...groups.map((group) => h("li", {
      class: group.count ? "rv-item" : "rv-item rv-done",
    },
      h("div", { class: "rv-head" },
        h("code", { class: "rv-owner" }, functionLabel(group.name, group.arg)),
        h("span", { class: "muted" }, fmt(t("review.fn.progress"), { n: group.count, total: group.total })),
        h("span", { class: "rv-actions inline" },
          h("button", {
            type: "button", class: "btn small primary", disabled: disabled || !group.count,
            onclick: () => rule("function", group.name, group.arg, "display", false),
          }, fmt(t("review.fn.always_n"), { n: group.count })),
          h("button", {
            type: "button", class: "btn small", disabled: disabled || !group.count,
            onclick: () => rule("function", group.name, group.arg, "ignore", false),
          }, fmt(t("review.fn.never_n"), { n: group.count })))),
      remembered(`fn:${group.name}:${group.arg}`, { class: "rv-snippet" },
        h("summary", {}, fmt(t("review.fn.texts"), { n: group.total })),
        h("ul", { class: "rv-examples rv-grid" },
          h("li", { class: "rv-fn-text rv-grid-head", "aria-hidden": "true" },
            h("span", {}, t("review.col.text")), h("span", {}, t("review.col.where")),
            h("span", { class: "rv-col-actions" }, t("review.col.decision"))),
          ...group.items.map(itemRow))))));
  }

  function textRow(entry) {
    const everywhere = h("input", { type: "checkbox", id: `rv-all-${entry.id}` });
    const placesBox = h("ul", { class: "rv-places" });
    const places = remembered(`tx:${entry.text}`, {
      class: "rv-snippet",
      ontoggle: (event) => {
        if (!event.target.open || placesBox.childElementCount) return;
        placesBox.append(...entry.places.map((place) => {
          const code = h("div", { class: "rv-code-box" });
          fillCode(code, place.file, place.line);
          return h("li", {},
            h("span", { class: "muted" }, `${place.file}:${place.line}`),
            place.owner ? h("span", { class: "muted rv-owner" }, " · ",
              place.arg === null ? `${place.owner} =` : functionLabel(place.owner, place.arg)) : null,
            code);
        }));
      },
    }, h("summary", {}, t("review.show_places")), placesBox);
    const disabled = busy();
    if (entry.decision) {
      return h("li", { class: "rv-item rv-done" },
        h("div", { class: "rv-head" },
          h("q", { class: "rv-text" }, entry.text),
          h("span", { class: "muted" }, fmt(t("review.places"), { n: entry.places.length })),
          decidedTag(entry)),
        places);
    }
    return h("li", { class: "rv-item" },
      h("div", { class: "rv-head" },
        h("q", { class: "rv-text" }, entry.text),
        h("span", { class: "muted" }, fmt(t("review.places"), { n: entry.places.length }))),
      places,
      h("div", { class: "rv-actions" },
        h("button", {
          type: "button", class: "btn small primary", disabled,
          onclick: () => decide(decisionItems(entry, everywhere.checked), "translate"),
        }, t("review.translate")),
        h("button", {
          type: "button", class: "btn small", disabled,
          onclick: () => decide(decisionItems(entry, everywhere.checked), "ignore"),
        }, t("review.ignore")),
        h("span", { class: "rv-scope" }, everywhere,
          h("label", { for: everywhere.id }, t("review.everywhere")))));
  }

  function textsList() {
    const entries = filterTexts(st.data.texts, st.query);
    if (!st.data.texts.length) return h("p", { class: "note" }, t("review.none"));
    if (!entries.length) return h("p", { class: "note" }, t("review.no_match"));
    return h("ul", { class: "rv-items" }, ...entries.map(textRow));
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
    const functionRows = (rules, mode) => Object.entries(rules).flatMap(([name, args]) =>
      args.map((arg) => h("li", { class: "rv-item" },
        h("code", {}, functionLabel(name, arg)), " ",
        h("button", {
          type: "button", class: "btn small", disabled, onclick: () => rule("function", name, arg, mode, true),
        }, t("review.undo")))));
    const propertyRows = d.properties.map((name) => h("li", { class: "rv-item" },
      h("code", {}, `${name} =`), " ",
      h("button", {
        type: "button", class: "btn small", disabled, onclick: () => rule("property", name, null, "display", true),
      }, t("review.undo"))));
    // Section vide : false, retiré par filter(Boolean)
    const section = (title, rows) => rows.length > 0
      && h("section", { class: "rv-decided" }, h("h3", {}, title), h("ul", { class: "rv-items" }, ...rows));
    const sections = [
      section(t("review.decided.translate"), decisionRows(d.translate)),
      section(t("review.decided.ignore"), decisionRows(d.ignore)),
      section(t("review.decided.functions"), functionRows(d.functions, "display")),
      section(t("review.decided.ignored_functions"), functionRows(d.ignored_functions, "ignore")),
      section(t("review.decided.properties"), propertyRows),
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
    const lists = { functions: functionsList, texts: textsList, decided: decidedList };
    listBox.replaceChildren(lists[st.tab]());
  }

  function draw() {
    drawTabs();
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
    h("div", { class: "rv-toolbar" }, tabsBox, expandButton, search, exportButton, importButton),
    panelBox,
    messageBox,
    listBox,
  ].filter(Boolean));
  draw();
  load();
  return root;
}
