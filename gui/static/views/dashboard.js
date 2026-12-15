// Nom du fichier : dashboard.js
//
// Description :
// Façade : en-tête (titre, plugin courant, langue, quitter), quatre grandes tuiles
// (Préparer, avec ses options d'extraction ; Mettre à jour ; Traduire ; À vérifier) et le bloc replié « Outils avancés » avec le
// formulaire de configuration. Les actions passent par ctx.navigate (vues de la tâche suivante).
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";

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

function tile(title, description, ...rest) {
  return h("article", { class: "tile" }, h("h2", {}, title), h("p", { class: "muted" }, description), ...rest);
}

function prepareTile(ctx, plugin, openConfig, busy) {
  const done = h("p", { class: "note", id: "prepare-note" }, t("prepare.done"));
  const button = h("button", {
    type: "button", class: "btn big primary", disabled: plugin.prepared || busy,
    "aria-describedby": plugin.prepared ? "prepare-note" : false,
    onclick: () => ctx.navigate("action", { name: "prepare", params: {} }),
  }, h("span", { "aria-hidden": "true" }, "⚙ "), t("prepare.title"));
  return tile(t("prepare.title"), t("prepare.desc"), button, plugin.prepared ? done : null,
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

function updateTile(ctx, plugin, busy) {
  const note = h("p", { class: "note", id: "update-note" }, t("update.disabled"));
  const button = h("button", {
    type: "button", class: "btn big primary", disabled: !plugin.prepared || busy,
    "aria-describedby": plugin.prepared ? false : "update-note",
    onclick: () => ctx.navigate("action", { name: "autosync", params: {} }),
  }, h("span", { "aria-hidden": "true" }, "↻ "), t("update.short"));
  return tile(t("update.title"), t("update.desc"), button, plugin.prepared ? null : note);
}

function translateTile(ctx, plugin, busy) {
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
  return tile(t("translate.title"), t("translate.desc"),
    h("div", { class: "pills" }, ...pills, add),
    plugin.languages.length ? null : h("p", { class: "note" }, t("translate.none")));
}

// Textes à vérifier (#51) : compteur lu à l'affichage, sans bloquer le reste de la page
function reviewTile(ctx, busy) {
  const count = h("p", { class: "muted", role: "status" }, busy ? t("busy") : t("review.loading"));
  const button = h("button", {
    type: "button", class: "btn big", disabled: busy, onclick: () => ctx.navigate("review"),
  }, h("span", { "aria-hidden": "true" }, "⚑ "), t("review.title"));
  if (!busy) {
    get("/api/review").then((data) => {
      // Textes distincts : un même texte écrit à plusieurs endroits ne se décide qu'une fois
      const n = data.counts.texts;
      count.className = n ? "warning" : "muted";
      count.textContent = n ? fmt(t("review.count"), { n }) : t("review.none");
    }, (e) => {
      count.textContent = e.message;
    });
  }
  return tile(t("review.title"), t("review.desc"), button, count);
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
  return h("main", { class: "page" },
    header(ctx),
    plugin.warning ? h("p", { class: "warning" }, plugin.warning) : null,
    busy ? h("p", { class: "note", role: "status" }, t("busy")) : null,
    h("section", { class: "tiles" },
      prepareTile(ctx, plugin, openConfig, busy), updateTile(ctx, plugin, busy),
      translateTile(ctx, plugin, busy), reviewTile(ctx, busy)),
    advanced(ctx, busy));
}
