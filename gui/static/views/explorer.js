// Nom du fichier : explorer.js
//
// Description :
// Volet de choix du plugin : champ de chemin et bouton « Parcourir », liste des racines puis
// des sous-dossiers (les dossiers reconnus comme plugins sont mis en avant), « Choisir ce
// dossier » qui enregistre le plugin via POST /api/plugin.
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { h, notify } from "../dom.js";
import { t } from "../i18n.js";

export function renderExplorer(ctx, { cancellable, onDone, onCancel }) {
  const input = h("input", {
    type: "text", id: "explorer-path", class: "input", autocomplete: "off", spellcheck: "false",
  });
  const list = h("ul", { class: "fs-list" });
  const choose = h("button", { type: "button", class: "btn primary", disabled: true }, t("explorer.choose"));

  function setCurrent(path) {
    input.value = path;
    choose.disabled = !path;
  }

  function entryRow(label, path, { plugin = false, up = false } = {}) {
    const open = h("button", {
      type: "button", class: "fs-entry" + (plugin ? " is-plugin" : ""),
      onclick: () => browse(path),
    }, h("span", { "aria-hidden": "true" }, up ? "↑ " : "📁 "), label);
    const children = [open];
    if (plugin) {
      children.push(h("span", { class: "badge" }, t("explorer.plugin")));
      children.push(h("button", {
        type: "button", class: "btn small", onclick: () => pick(path),
      }, t("explorer.choose")));
    }
    return h("li", {}, ...children);
  }

  async function showRoots() {
    setCurrent("");
    const data = await get("/api/fs/roots");
    list.replaceChildren(
      h("li", { class: "fs-heading" }, t("explorer.roots")),
      ...data.roots.map((root) => entryRow(root.name, root.path)),
    );
  }

  async function browse(path) {
    notify("");
    try {
      if (!path) {
        await showRoots();
        return;
      }
      const data = await get("/api/fs/list?path=" + encodeURIComponent(path));
      setCurrent(data.path);
      const rows = [];
      if (data.parent) rows.push(entryRow(t("explorer.up"), data.parent, { up: true }));
      for (const entry of data.entries) {
        rows.push(entryRow(entry.name, entry.path, { plugin: entry.is_plugin }));
      }
      if (!data.entries.length) rows.push(h("li", { class: "fs-heading" }, t("explorer.empty")));
      list.replaceChildren(...rows);
    } catch (e) {
      notify(e.message, "error");
    }
  }

  async function pick(path) {
    try {
      await post("/api/plugin", { path });
      notify("");
      await onDone();
    } catch (e) {
      notify(e.message, "error");
    }
  }

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") browse(input.value.trim());
  });
  input.addEventListener("input", () => {
    choose.disabled = !input.value.trim();
  });
  choose.addEventListener("click", () => pick(input.value.trim()));

  const actions = [choose];
  if (cancellable) {
    actions.push(h("button", { type: "button", class: "btn", onclick: onCancel }, t("explorer.cancel")));
  }

  const panel = h("main", { class: "page explorer" },
    h("h1", {}, t("explorer.title")),
    h("div", { class: "path-row" },
      h("label", { for: "explorer-path", class: "sr-only" }, t("explorer.path")),
      input,
      h("button", { type: "button", class: "btn", onclick: () => browse(input.value.trim()) }, t("explorer.browse"))),
    list,
    h("div", { class: "actions" }, ...actions));

  const start = ctx.state && ctx.state.plugin && ctx.state.plugin.path;
  const plugin = ctx.state && ctx.state.plugin;
  browse(start ? parentOf(start) : "").then(() => {
    if (plugin && !plugin.valid) notify(plugin.warning || t("plugin.invalid"), "error");
  });
  return panel;
}

function parentOf(path) {
  const cut = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\"));
  return cut > 0 ? path.slice(0, cut) : "";
}
