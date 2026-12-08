// Nom du fichier : rows.js
//
// Description :
// Règles pures de l'éditeur de traduction, sans DOM : état affiché d'une ligne (modifiée,
// validée, à relire, à faire, OK), valeur validable, cibles de la validation en masse,
// contenu envoyé à l'enregistrement, validations conservées au rechargement et filtre par
// défaut. `edits` est un objet {clé: valeur saisie}, `validated` une Map {clé: valeur
// approuvée sans modification} : la valeur est retenue pour qu'une validation ne puisse
// jamais approuver un texte arrivé ensuite (réimport, rechargement).
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

// Valeur issue d'un export TRANSLATE : « [XX] → texte » (non traduite), comme côté serveur
const TRANSLATE_PREFIX = /^\[[^\]]+\]\s*→\s/;

// Une valeur vide ou préfixée resterait « à faire » une fois enregistrée : rien à valider
export function isValidatable(value) {
  return value.trim() !== "" && !TRANSLATE_PREFIX.test(value);
}

export function statusOf(row, edits, validated) {
  if (row.key in edits) return "changed";
  if (validated.has(row.key)) return "validated";
  return row.state;
}

export function needsAction(row, edits, validated) {
  const status = statusOf(row, edits, validated);
  return status === "review" || status === "todo";
}

// Jamais une ligne « à faire » : la validation en masse ne doit pas pouvoir approuver une
// valeur restée en anglais
export function bulkTargets(rows, edits, validated) {
  return rows
    .filter((row) => statusOf(row, edits, validated) === "review" && isValidatable(row.value))
    .map((row) => row.key);
}

// Une clé validée est renvoyée avec sa valeur actuelle : le serveur retire alors son marqueur
export function buildChanges(rows, edits, validated, escape) {
  const changes = {};
  for (const row of rows) {
    if (row.key in edits) changes[row.key] = escape(edits[row.key]);
    else if (validated.has(row.key)) changes[row.key] = escape(validated.get(row.key));
  }
  return changes;
}

// Après relecture du fichier : une validation n'est gardée que si la clé existe encore,
// n'est pas déjà OK, et porte toujours la valeur approuvée
export function keepValidated(rows, validated) {
  const kept = new Map();
  for (const row of rows) {
    if (validated.has(row.key) && row.state !== "ok" && row.value === validated.get(row.key)) {
      kept.set(row.key, row.value);
    }
  }
  return kept;
}

export function defaultFilter(rows) {
  if (rows.some((row) => row.state === "review")) return "review";
  if (rows.some((row) => row.state === "todo")) return "todo";
  return "all";
}
