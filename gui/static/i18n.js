// Nom du fichier : i18n.js
//
// Description :
// Chaînes d'interface : chargement depuis /api/i18n, `t(key)` et `apply(root)` qui
// renseigne les éléments portant `data-i18n` (texte) ou `data-i18n-title` (infobulle).
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get } from "./api.js";

let strings = {};

export async function load() {
  strings = await get("/api/i18n");
  return strings;
}

export function t(key) {
  return Object.prototype.hasOwnProperty.call(strings, key) ? strings[key] : key;
}

export function apply(root) {
  for (const el of root.querySelectorAll("[data-i18n]")) {
    el.textContent = t(el.dataset.i18n);
  }
  for (const el of root.querySelectorAll("[data-i18n-title]")) {
    el.title = t(el.dataset.i18nTitle);
  }
}
