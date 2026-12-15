// Nom du fichier : source.js
//
// Description :
// Lecteur modal du code d'origine d'une clé de traduction : <dialog> natif (Échap ferme, le
// focus revient au lien d'origine), fichier Lua entier colorié avec numéros de ligne en
// gouttière, ligne visée centrée, surlignée et brièvement flashée. La ligne est vérifiée
// dans le fichier tel qu'il est aujourd'hui (déplacée ou introuvable : annoncé). Plusieurs
// origines : ◂ ▸ pour passer de l'une à l'autre sans fermer. Un lecteur par vue
// (traduction ou tri), avec son cache des fichiers lus ; le tri y repère un texte brut au
// lieu d'une clé (createSourceViewer({ locate: locateText })).
//
// Date : 2026-12-15
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get } from "../api.js";
import { fmt, h } from "../dom.js";
import { t } from "../i18n.js";
import { locateKey, normalizeNewlines, splitLines, tokenizeLua } from "../lua.js";

// Une ligne de fichier : numéro en gouttière (hors sélection et lecteurs d'écran) + jetons
function drawLine(tokens, n) {
  return h("span", { class: "src-line" },
    h("span", { class: "src-num", "aria-hidden": "true" }, String(n)),
    h("span", { class: "src-code" },
      ...tokens.map((token) => (token.type === "plain"
        ? token.text
        : h("span", { class: `tok-${token.type}` }, token.text)))));
}

// locate(lignes, clé, ligne) : repérage de la ligne (clé de traduction par défaut ; la page de
// tri passe locateText, ses textes n'ayant pas de clé). fallbackSelector : conteneur qui
// reprend le focus quand le lien d'ouverture a disparu. missing : message « introuvable »
export function createSourceViewer({
  locate = locateKey, fallbackSelector = ".tr-table-wrap", missing = null,
} = {}) {
  // chemin → texte ; seules les lectures réussies y entrent (une erreur est retentée)
  const cache = new Map();
  // Numéro de la dernière lecture demandée : une réponse plus ancienne est ignorée
  let request = 0;

  async function read(path) {
    if (!cache.has(path)) {
      // encodeURIComponent : parse_qs changerait + en espace et couperait sur & ou #
      const data = await get("/api/source?path=" + encodeURIComponent(path));
      cache.set(path, data.text);
    }
    return cache.get(path);
  }

  async function open(origins, index, key, opener) {
    // La liste a pu être redessinée pendant l'ouverture (enregistrement) : repli sur elle
    const fallback = opener.closest(fallbackSelector);
    let current = index;
    // En-tête construit une fois : ◂ ▸ gardent le focus d'un emplacement à l'autre
    const title = h("h2", { id: "src-title" });
    const lineInfo = h("span", { class: "muted" });
    const role = h("span", { class: "muted" });
    const count = h("span", { class: "muted" });
    const step = (delta) => show((current + delta + origins.length) % origins.length);
    const nav = origins.length > 1 ? h("span", { class: "src-nav" },
      h("button", {
        type: "button", class: "btn small", title: t("src.prev"), "aria-label": t("src.prev"),
        onclick: () => step(-1),
      }, "◂"),
      count,
      h("button", {
        type: "button", class: "btn small", title: t("src.next"), "aria-label": t("src.next"),
        onclick: () => step(1),
      }, "▸")) : null;
    const close = h("button", { type: "button", class: "btn small src-close", onclick: () => dialog.close() }, t("src.close"));
    const head = h("header", { class: "src-head" }, title, lineInfo, role, nav, close);
    const body = h("div", { class: "src-body" });
    const dialog = h("dialog", { class: "src-dialog", "aria-labelledby": "src-title" }, head, body);
    dialog.addEventListener("close", () => {
      request += 1;
      dialog.remove();
      const target = opener.isConnected ? opener : fallback;
      if (target) target.focus();
    });
    document.body.append(dialog);
    dialog.showModal();
    // Focus initial sur Fermer, pas sur ◂ : un Entrée réflexe ne change pas d'emplacement
    close.focus();

    async function show(i) {
      current = i;
      const origin = origins[i];
      const id = ++request;
      title.textContent = origin.path;
      lineInfo.textContent = fmt(t("src.line"), { n: origin.line });
      role.textContent = origin.role_label || "";
      role.hidden = !origin.role_label;
      count.textContent = fmt(t("src.count"), { i: i + 1, n: origins.length });
      // Jamais le corps d'un autre fichier sous l'en-tête courant pendant la lecture
      body.replaceChildren();
      let text;
      try {
        text = normalizeNewlines(await read(origin.path));
      } catch (e) {
        if (id === request) body.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
        return;
      }
      if (id !== request) return;
      const lines = splitLines(tokenizeLua(text));
      const found = locate(text.split("\n"), key, origin.line);
      const rendered = lines.map((tokens, k) => drawLine(tokens, k + 1));
      const target = rendered[found.line - 1];
      target.classList.add("target");
      if (found.status !== "missing") target.classList.add("flash");
      const notes = [];
      if (found.status === "moved") {
        notes.push(h("p", { class: "note" }, fmt(t("src.moved"), { from: origin.line, to: found.line })));
      } else if (found.status === "missing") {
        notes.push(h("p", { class: "warning", role: "alert" }, missing || t("src.missing")));
      }
      // Largeur de la gouttière : nombre de chiffres du dernier numéro
      const pre = h("pre", { class: "src", style: `--src-digits: ${String(lines.length).length}` }, ...rendered);
      body.replaceChildren(...notes, pre);
      requestAnimationFrame(() => target.scrollIntoView({ block: "center" }));
    }

    await show(index);
  }

  return { open };
}
