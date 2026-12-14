// Nom du fichier : review_rules.js
//
// Description :
// Règles pures (sans DOM) de la page « À vérifier » : regroupement des textes par fichier,
// règle proposée pour un texte (fonction + rang d'argument, ou propriété), filtre de la liste.
// Testées sous Node par tests/js/review.test.mjs.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

// [{file, items}] : fichiers triés par nom, textes triés par ligne puis colonne
export function groupByFile(items) {
  const byFile = new Map();
  for (const item of items) {
    if (!byFile.has(item.file)) byFile.set(item.file, []);
    byFile.get(item.file).push(item);
  }
  return [...byFile.keys()].sort().map((file) => ({
    file,
    items: byFile.get(file).slice().sort((a, b) => (a.line - b.line) || ((a.column || 0) - (b.column || 0))),
  }));
}

// Règle « toujours traduire » proposée pour un texte, ou null s'il n'a pas de propriétaire
export function ruleFor(item) {
  if (!item.owner) return null;
  if (item.arg === null || item.arg === undefined) return { kind: "property", name: item.owner };
  return { kind: "function", name: item.owner, arg: item.arg };
}

// Textes dont le texte ou le fichier contient la requête (casse ignorée) ; requête vide : tous
export function filterItems(items, query) {
  const needle = String(query || "").trim().toLowerCase();
  if (!needle) return items.slice();
  return items.filter((item) =>
    item.text.toLowerCase().includes(needle) || item.file.toLowerCase().includes(needle));
}
