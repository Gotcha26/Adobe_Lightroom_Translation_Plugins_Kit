// Nom du fichier : rows.js
//
// Description :
// Règles pures de l'éditeur de traduction, sans DOM : état affiché d'une ligne (modifiée,
// validée, à relire, à faire, OK), valeur validable, cibles de la validation en masse,
// contenu envoyé à l'enregistrement, validations conservées au rechargement, filtre par
// défaut, ligne affichée par la vue et voisine à traiter. `edits` est un objet {clé: valeur
// saisie}, `validated` une Map {clé: valeur approuvée sans modification} : la valeur est
// retenue pour qu'une validation ne puisse jamais approuver un texte arrivé ensuite
// (réimport, rechargement).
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

// Texte de référence modifié depuis la traduction (SYNC) : signalé tant que la ligne attend
// une action, plus une fois saisie ou validée
export function showsRefChanged(row, edits, validated) {
  return Boolean(row.ref_changed) && needsAction(row, edits, validated);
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

// Ligne affichée selon la vue {filter, query (en minuscules), selected}. L'entrée ouverte
// (`selected`) ignore le filtre d'état : une frappe la fait passer « Modifiée », elle ne doit
// pas disparaître de « À faire » avant Entrée. La recherche, elle, s'applique toujours.
export function isShown(row, view, edits, validated) {
  if (row.key !== view.selected) {
    const status = statusOf(row, edits, validated);
    if (view.filter === "todo" && status !== "todo") return false;
    if (view.filter === "review" && status !== "review") return false;
    if (view.filter === "changed" && !(row.key in edits || validated.has(row.key))) return false;
  }
  if (!view.query) return true;
  const value = row.key in edits ? edits[row.key] : row.value;
  return [row.key, row.reference, value].some((text) => text.toLowerCase().includes(view.query));
}

// Clé de la prochaine ligne à traiter de `visible` dans le sens `step` (1 ou -1), en
// bouclant et sans jamais rendre `fromKey` ; absente de la liste, on part du début (step 1)
// ou de la fin (step -1). null s'il n'y en a aucune.
export function pendingNeighbour(visible, fromKey, step, edits, validated) {
  const n = visible.length;
  const found = visible.findIndex((row) => row.key === fromKey);
  const start = found >= 0 ? found : (step > 0 ? -1 : n);
  for (let i = 1; i <= n; i++) {
    const row = visible[(((start + step * i) % n) + n) % n];
    if (row.key !== fromKey && needsAction(row, edits, validated)) return row.key;
  }
  return null;
}
