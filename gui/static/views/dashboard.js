// Nom du fichier : dashboard.js
//
// Description :
// Façade : en-tête (titre, plugin courant, langue, quitter), quatre tuiles numérotées dans
// l'ordre du parcours (1 Préparer, avec ses options d'extraction ; 2 Trier ; 3 Mettre à jour ;
// 4 Traduire) et le bloc replié « Outils avancés » avec le formulaire de configuration. L'état
// du tri (/api/review) est lu une fois par affichage et partagé : textes à décider dans
// « Trier », textes triés en attente dans « Mettre à jour ». Une tuile qui attend une étape
// précédente est grisée et dit laquelle (« Traduire » tant que ses pourcentages ne comptent
// pas tout, « Mettre à jour » tant que le tri n'est pas fini) ; elle reste utilisable. Les actions passent par ctx.navigate.
//
// Date : 2026-12-15
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import { lostNotice } from "./steps.js";

function header(ctx) {
  const { state } = ctx;
  const select = h("select", {
    id: "ui-lang", class: "input", onchange: (event) => ctx.setLanguage(event.target.value),
  }, ...state.languages_available.map((code) =>
    h("option", { value: code, selected: code === state.ui_lang }, code)));
  return h("header", { class: "topbar" },
    h("h1", {}, t("app.title")),
    h("div", { class: "plugin-chip" },
      h("span", { class: "plugin-name", title: state.plugin.path }, state.plugin.name),
      h("button", {
        type: "button", class: "btn small", title: t("plugin.change"), onclick: ctx.startPicking,
      }, t("plugin.change.short"))),
    h("label", { for: "ui-lang", class: "lang-label" }, t("language")),
    select,
    h("button", { type: "button", class: "btn small", disabled: Boolean(state.busy), onclick: ctx.quit },
      h("span", { "aria-hidden": "true" }, "⏻ "), t("quit")));
}

// Tuile d'une étape du parcours : numéro en pastille devant le titre
function tile(step, title, description, ...rest) {
  const number = h("span", { class: "step-num", title: fmt(t("step.label"), { n: step }) },
    h("span", { class: "sr-only" }, fmt(t("step.label"), { n: step }), " : "),
    h("span", { "aria-hidden": "true" }, String(step)));
  return h("article", { class: "tile" }, h("h2", {}, number, title),
    h("p", { class: "muted" }, description), ...rest);
}

function prepareTile(ctx, plugin, openConfig, busy) {
  const done = h("p", { class: "note", id: "prepare-note" }, t("prepare.done"));
  const button = h("button", {
    type: "button", class: "btn big primary", disabled: plugin.prepared || busy,
    "aria-describedby": plugin.prepared ? "prepare-note" : false,
    onclick: () => ctx.navigate("action", { name: "prepare", params: {} }),
  }, h("span", { "aria-hidden": "true" }, "⚙ "), t("prepare.title"));
  return tile(1, t("prepare.title"), t("prepare.desc"), button, plugin.prepared ? done : null,
    h("details", {}, h("summary", {}, t("prepare.options")),
      extractorForm(busy),
      h("button", { type: "button", class: "btn small", onclick: openConfig }, t("config.title"))));
}

// Options de l'Extractor (fichiers exclus, longueur minimale, journaux ignorés), enregistrées dans la configuration
function extractorForm(busy) {
  const exclude = h("input", { type: "text", id: "opt-exclude_files", class: "input", autocomplete: "off" });
  const minLength = h("input", {
    type: "number", id: "opt-min_length", class: "input", min: "1", max: "50", step: "1", required: true,
  });
  const ignoreLog = h("input", { type: "checkbox", id: "opt-ignore_log" });
  const form = h("form", { class: "config-form" },
    h("div", { class: "field" }, h("label", { for: "opt-exclude_files" }, t("prepare.exclude")), exclude),
    h("div", { class: "field" }, h("label", { for: "opt-min_length" }, t("prepare.min_length")), minLength),
    h("div", { class: "field check" }, ignoreLog, h("label", { for: "opt-ignore_log" }, t("prepare.ignore_log"))),
    h("button", { type: "submit", class: "btn small primary", disabled: busy }, t("config.save")));

  get("/api/config").then((config) => {
    exclude.value = (config.exclude_files || []).join(", ");
    minLength.value = String(config.min_length ?? 3);
    ignoreLog.checked = config.ignore_log !== false;
  }).catch((e) => notify(e.message, "error"));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await post("/api/config", {
        exclude_files: exclude.value, min_length: Number(minLength.value), ignore_log: ignoreLog.checked,
      });
      notify(t("config.saved"), "ok");
    } catch (e) {
      notify(e.message, "error");
    }
  });
  return form;
}

function updateTile(ctx, plugin, review, busy) {
  const note = h("p", { class: "note", id: "update-note" }, t("update.disabled"));
  // Ce que cette étape ajoutera aux fichiers de langue : le même nombre que son analyse
  // (« N nouveaux textes »), avec sa provenance. Il diffère du nombre de textes triés : un
  // texte trié déjà traduit ailleurs reprend sa clé, et des textes reconnus d'office
  // (boutons, légendes de progression…) peuvent attendre aussi
  const waiting = h("p", { class: "note", role: "status", hidden: true });
  const reused = h("p", { class: "muted small-note", hidden: true });
  // Tri inachevé : l'étape attend la précédente (tuile grisée, mais toujours utilisable)
  const blocked = h("p", { class: "note tile-wait", role: "status", hidden: true });
  review.then((data) => {
    if (!data || !plugin.prepared) return;
    const c = data.counts;
    blocked.hidden = !c.texts;
    blocked.textContent = fmt(t("update.blocked"), { n: c.texts });
    article.classList.toggle("waiting", c.texts > 0);
    waiting.hidden = !c.new_keys;
    waiting.textContent = fmt(t("update.waiting"), { n: c.new_keys, r: c.new_from_review, a: c.new_auto });
    const same = Math.max((c.to_apply || 0) - c.new_from_review, 0);
    reused.hidden = !same;
    reused.textContent = fmt(t("update.reused"), { n: same });
  }, () => {});
  const button = h("button", {
    type: "button", class: "btn big primary", disabled: !plugin.prepared || busy,
    "aria-describedby": plugin.prepared ? false : "update-note",
    onclick: () => ctx.navigate("action", { name: "autosync", params: {} }),
  }, h("span", { "aria-hidden": "true" }, "↻ "), t("update.short"));
  const article = tile(3, t("update.title"), t("update.desc"), blocked, button,
    plugin.prepared ? null : note, waiting, reused);
  // Plugin non préparé : l'étape attend la première
  article.classList.toggle("waiting", !plugin.prepared);
  return article;
}

function translateTile(ctx, plugin, review, busy) {
  // Les pourcentages ne portent que sur les clés déjà dans les fichiers de langue : tant que
  // des textes sont à trier ou attendent l'étape 3, ils sont illusoires. La tuile est grisée
  // et dit quelle étape elle attend ; l'éditeur reste accessible
  const waiting = h("p", { class: "note tile-wait", role: "status", hidden: true });
  review.then((data) => {
    if (!data) return;
    const c = data.counts;
    // Textes à décider + clés que la mise à jour ajoutera (tri et reconnus d'office)
    const n = c.texts + (c.new_keys || 0);
    waiting.hidden = !n;
    waiting.textContent = fmt(t(c.texts ? "translate.wait_sort" : "translate.wait_update"), { n });
    article.classList.toggle("waiting", n > 0);
  }, () => {});
  const pills = plugin.languages.map((lang) => {
    const percent = lang.total ? Math.round((100 * lang.ok) / lang.total) : 0;
    return h("button", {
      type: "button", class: "pill", disabled: busy, onclick: () => ctx.navigate("translate", { lang: lang.code }),
    }, `${lang.code} · ${percent} %`);
  });
  const add = h("button", {
    type: "button", class: "pill add", disabled: busy,
    onclick: () => ctx.navigate("action", { name: "addlang", params: {} }),
  }, t("translate.add"));
  const article = tile(4, t("translate.title"), t("translate.desc"),
    waiting,
    h("div", { class: "pills" }, ...pills, add),
    plugin.languages.length ? null : h("p", { class: "note" }, t("translate.none")));
  return article;
}

// Étape 2 — textes incertains (#51) : ce qui reste à décider, et ce qui est décidé « à
// traduire » mais attend encore l'étape suivante pour entrer dans le plugin
function reviewTile(ctx, plugin, review, busy) {
  const status = h("p", { class: "muted", role: "status" }, busy ? t("busy") : t("review.loading"));
  const waiting = h("p", { class: "note", hidden: true });
  const button = h("button", {
    type: "button", class: "btn big", disabled: busy, onclick: () => ctx.navigate("review"),
  }, h("span", { "aria-hidden": "true" }, "⚑ "), t("review.title"));
  review.then((data) => {
    if (!data) return;
    // Textes distincts : un même texte écrit à plusieurs endroits ne se décide qu'une fois
    const n = data.counts.texts;
    status.className = n ? "warning" : "muted";
    status.textContent = n ? fmt(t("review.count"), { n }) : t("review.tile.done");
    if (n) button.classList.add("primary");
    const applied = data.counts.to_apply || 0;
    waiting.hidden = !applied;
    waiting.textContent = fmt(t(plugin.prepared ? "review.tile.waiting" : "review.tile.waiting_prepare"),
      { n: applied });
  }, (e) => {
    status.textContent = e.message;
  });
  return tile(2, t("review.title"), t("review.desc"), button, status, waiting);
}

const TEXT_KEYS = ["prefix", "lang", "temp_dir"];

function configForm() {
  const form = h("form", { class: "config-form" });
  const inputs = {};
  for (const [key, label] of [
    ["prefix", t("config.prefix")], ["lang", t("config.lang")], ["temp_dir", t("config.temp_dir")],
  ]) {
    inputs[key] = h("input", { type: "text", id: "cfg-" + key, class: "input", autocomplete: "off" });
    form.append(h("div", { class: "field" }, h("label", { for: "cfg-" + key }, label), inputs[key]));
  }
  inputs.auto_add_gitignore = h("input", { type: "checkbox", id: "cfg-auto_add_gitignore" });
  form.append(h("div", { class: "field check" }, inputs.auto_add_gitignore,
    h("label", { for: "cfg-auto_add_gitignore" }, t("config.auto_gitignore"))));
  form.append(h("button", { type: "submit", class: "btn primary" }, t("config.save")));

  get("/api/config").then((config) => {
    for (const key of TEXT_KEYS) inputs[key].value = config[key] ?? "";
    inputs.auto_add_gitignore.checked = Boolean(config.auto_add_gitignore);
  }).catch((e) => notify(e.message, "error"));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = { auto_add_gitignore: inputs.auto_add_gitignore.checked };
    for (const key of TEXT_KEYS) body[key] = inputs[key].value;
    try {
      await post("/api/config", body);
      notify(t("config.saved"), "ok");
    } catch (e) {
      notify(e.message, "error");
    }
  });
  return form;
}

function advanced(ctx, busy) {
  const tool = (label, name) => h("button", {
    type: "button", class: "btn", disabled: busy, onclick: () => ctx.navigate("action", { name, params: {} }),
  }, label);
  return h("details", { class: "advanced", id: "advanced" },
    h("summary", {}, t("advanced.title")),
    h("div", { class: "tools" },
      tool(t("tool.restore"), "restore"),
      tool(t("tool.revert"), "revert"),
      tool(t("tool.clean"), "delete_temp"),
      tool(t("tool.compare_versions"), "compare_versions"),
      tool(t("tool.compare_langs"), "compare_langs")),
    h("details", { id: "config-details", class: "config" },
      h("summary", {}, t("config.title")), configForm()));
}

export function renderDashboard(ctx) {
  const plugin = ctx.state.plugin;
  const busy = Boolean(ctx.state.busy);
  const openConfig = () => {
    document.getElementById("advanced").open = true;
    const config = document.getElementById("config-details");
    config.open = true;
    config.scrollIntoView({ block: "center" });
  };
  // État du tri, lu une fois pour les trois tuiles qui en parlent ; null pendant une action
  // (le serveur refuserait la lecture)
  const review = busy ? Promise.resolve(null) : get("/api/review");
  return h("main", { class: "page" },
    header(ctx),
    plugin.warning ? h("p", { class: "warning" }, plugin.warning) : null,
    lostNotice(plugin),
    busy ? h("p", { class: "note", role: "status" }, t("busy")) : null,
    h("section", { class: "tiles" },
      prepareTile(ctx, plugin, openConfig, busy), reviewTile(ctx, plugin, review, busy),
      updateTile(ctx, plugin, review, busy), translateTile(ctx, plugin, review, busy)),
    advanced(ctx, busy));
}
