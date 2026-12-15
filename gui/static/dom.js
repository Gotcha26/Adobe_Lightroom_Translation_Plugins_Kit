// Nom du fichier : dom.js
//
// Description :
// Petits utilitaires DOM : création d'éléments sans innerHTML (les chemins et noms
// venant du disque ne sont jamais interprétés comme du HTML) et message d'état.
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name.startsWith("on") && typeof value === "function") {
      el.addEventListener(name.slice(2), value);
    } else if (name === "class") {
      el.className = value;
    } else if (value === true) {
      el.setAttribute(name, "");
    } else {
      el.setAttribute(name, value);
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

// Remplace les {nom} d'un texte par les valeurs données
export function fmt(text, values = {}) {
  return String(text).replace(/\{(\w+)\}/g, (all, name) =>
    (Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : all));
}

export function notify(message, kind = "info") {
  const zone = document.getElementById("status");
  if (!zone) return;
  zone.textContent = message || "";
  zone.dataset.kind = kind;
}

// Zone nommée d'une barre d'outils (« Filtrer », « Actions ») : cadre et légende qui disent
// à quoi servent les commandes qu'elle regroupe. kind : "filters" ou "actions"
export function zone(kind, title, ...children) {
  return h("fieldset", { class: `zone zone-${kind}` }, h("legend", {}, title), ...children);
}
