// Nom du fichier : review_rules.js
//
// Description :
// Règles pures (sans DOM) de la page « À vérifier » : décisions d'un texte sur tous ses
// endroits (une par fichier, ou une seule pour tout le plugin), filtres des vues par texte et
// par fonction. Testées sous Node par tests/js/review.test.mjs.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

// Décisions à envoyer pour un texte : une par fichier distinct de ses endroits (portée sûre),
// ou une seule sans fichier quand la case « dans tout le plugin » est cochée
export function decisionItems(entry, everywhere) {
  if (everywhere) return [{ text: entry.text, file: null }];
  const files = [];
  for (const place of entry.places) {
    if (!files.includes(place.file)) files.push(place.file);
  }
  return files.map((file) => ({ text: entry.text, file }));
}

function needleOf(query) {
  return String(query || "").trim().toLowerCase();
}

// Textes dont le texte ou le fichier d'un endroit contient la requête (casse ignorée)
export function filterTexts(texts, query) {
  const needle = needleOf(query);
  if (!needle) return texts.slice();
  return texts.filter((entry) => entry.text.toLowerCase().includes(needle)
    || entry.places.some((place) => place.file.toLowerCase().includes(needle)));
}

// Fonctions dont le nom ou un de leurs textes contient la requête (casse ignorée)
export function filterFunctions(functions, query) {
  const needle = needleOf(query);
  if (!needle) return functions.slice();
  return functions.filter((group) => group.name.toLowerCase().includes(needle)
    || group.items.some((item) => item.text.toLowerCase().includes(needle)));
}

// Blocs par fichier tirés de la saisie : entier >= 0 (partie entière ; vide, négatif ou
// illisible → 0, un seul fichier) — le serveur refuse tout autre nombre
export function chunkValue(text) {
  const value = Number.parseInt(String(text), 10);
  return Number.isFinite(value) && value > 0 ? value : 0;
}

// Action globale : une décision par fichier pour chaque texte encore à décider de la liste
export function bulkItems(entries) {
  return entries.filter((entry) => !entry.decision).flatMap((entry) => decisionItems(entry, false));
}

// Retour global : pour chaque texte décidé de la liste, ses décisions par fichier et celle
// « dans tout le plugin » (retirer une décision absente est sans effet)
export function undoItems(entries) {
  return entries.filter((entry) => entry.decision)
    .flatMap((entry) => [...decisionItems(entry, false), { text: entry.text, file: null }]);
}
