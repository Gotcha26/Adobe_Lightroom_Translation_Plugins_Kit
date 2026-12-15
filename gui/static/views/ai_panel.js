// Nom du fichier : ai_panel.js
//
// Description :
// Briques de l'aller-retour avec une IA de l'éditeur de traduction (translate.js), seul
// endroit où il se fait — une fois, à la fin du parcours : résultat d'un export (phrase, chemin du
// dossier en lecture seule, Copier, Ouvrir le dossier) et panneau d'import (zone de collage
// qui accepte la réponse elle-même ou un chemin de fichier par ligne, bouton d'envoi,
// résultat ou erreur). La vue fournit ses routes et ses textes.
//
// Date : 2026-12-15
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { post } from "../api.js";
import { h, notify } from "../dom.js";
import { t } from "../i18n.js";

// Nœuds du résultat d'un export : message, chemin du dossier, Copier et Ouvrir
export function exportResult(dir, message) {
  const path = h("input", { type: "text", class: "input", readonly: true, value: dir });
  return [
    h("p", {}, message),
    path,
    h("div", { class: "actions" },
      h("button", {
        type: "button", class: "btn small",
        onclick: async () => {
          path.select();
          try {
            await navigator.clipboard.writeText(dir);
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
            await post("/api/open", { path: dir });
          } catch (e) {
            notify(e.message, "error");
          }
        },
      }, t("tr.import.open"))),
  ];
}

// Ce que l'utilisateur a collé : des chemins de fichiers (un par ligne, aucune ligne du
// format) → { paths }, sinon la réponse elle-même → { content }. null si la zone est vide.
// isContentLine(ligne) : vrai pour une ligne qui appartient au format de la réponse.
export function pastedPayload(text, isContentLine) {
  const lines = text.trim().split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (!lines.length) return null;
  return lines.some(isContentLine) ? { content: text } : { paths: lines };
}

// Panneau d'import. send({ paths } | { content }) applique la réponse et renvoie les nœuds
// du résultat ; une erreur qu'il laisse passer est affichée en alerte.
export function importPanel({ id, placeholder, sendLabel, isContentLine, send }) {
  const area = h("textarea", { id, class: "input tr-paste", rows: "10", placeholder });
  const result = h("div", { class: "tr-ai-result" });
  const button = h("button", {
    type: "button", class: "btn primary",
    onclick: async () => {
      const payload = pastedPayload(area.value, isContentLine);
      if (!payload) return;
      button.disabled = true;
      try {
        result.replaceChildren(...await send(payload));
      } catch (e) {
        result.replaceChildren(h("p", { class: "warning", role: "alert" }, e.message));
      } finally {
        button.disabled = false;
      }
    },
  }, sendLabel);
  return h("div", {},
    h("label", { for: id, class: "sr-only" }, placeholder),
    area,
    h("div", { class: "actions" }, button),
    result);
}
