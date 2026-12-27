// Nom du fichier : steps_rules.js
//
// Description :
// Règles pures du parcours en quatre étapes (1 Préparer, 2 Trier, 3 Mettre à jour, 4 Traduire) :
// état de chaque étape, étape suivante, langue à ouvrir. Sans import ni DOM : testées sous Node
// (tests/js/steps.test.mjs). plugin vient de /api/state, counts de /api/review (null : inconnu).
//
// Date : 2026-12-27
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

export const STEP_COUNT = 4;

function left(lang) {
  return Math.max(lang.total - lang.ok, 0);
}

// Traductions restantes, toutes langues installées
function toTranslate(plugin) {
  return plugin.languages.reduce((sum, lang) => sum + left(lang), 0);
}

// Vrai si l'étape 3 a quelque chose à faire entrer dans le plugin
function hasUpdate(counts) {
  return counts.new_keys > 0 || counts.to_apply > 0;
}

// État des quatre étapes. done : plus rien à y faire ; todo : nombre restant (0 : pas de nombre) ;
// enabled : ouvrable, avec les mêmes blocages que les tuiles du tableau de bord
export function stepStates(plugin, counts, current) {
  const known = Boolean(counts);
  const sorted = known && counts.texts === 0;
  const remaining = toTranslate(plugin);
  const upToDate = plugin.prepared && sorted && !hasUpdate(counts);
  const states = [
    { done: plugin.prepared, todo: 0, enabled: !plugin.prepared },
    { done: sorted, todo: known ? counts.texts : 0, enabled: true },
    { done: upToDate, todo: known && plugin.prepared ? counts.new_keys : 0, enabled: plugin.prepared },
    { done: upToDate && plugin.languages.length > 0 && remaining === 0, todo: remaining,
      enabled: plugin.languages.length > 0 },
  ];
  return states.map((state, index) => ({ n: index + 1, current: index + 1 === current, ...state }));
}

// Étape à proposer quand l'étape from est finie, ou null s'il n'y a rien à enchaîner
export function nextStep(from, plugin, counts) {
  const pending = Boolean(counts) && counts.texts > 0;
  const update = Boolean(counts) && plugin.prepared && hasUpdate(counts);
  const translate = plugin.languages.length > 0 && toTranslate(plugin) > 0;
  if (from === 1) return pending ? 2 : update ? 3 : translate ? 4 : null;
  if (from === 2) {
    if (!counts || pending) return null;
    if (!plugin.prepared) return 1;
    return update ? 3 : translate ? 4 : null;
  }
  if (from === 3) return translate ? 4 : pending ? 2 : null;
  return null;
}

// Langue à ouvrir : celle où il reste le plus à traduire, sinon la première ; null sans langue
export function languageToOpen(plugin) {
  const best = [...plugin.languages].sort((a, b) => left(b) - left(a))[0];
  return best ? best.code : null;
}

// Après le tri, mise à jour et ouverture de l'éditeur en un clic : seulement s'il y a une
// langue à traduire ensuite
export function canExpress(from, plugin, counts) {
  return from === 2 && nextStep(from, plugin, counts) === 3 && plugin.languages.length > 0;
}

// Mise à jour lancée depuis le tri : la confirmation est sautée sauf imprévu (action refusée,
// textes déjà traduits qui ont changé, textes apparus et pas encore triés)
export function skipsConfirm(analysis) {
  const changed = (analysis.details && analysis.details.changed) || [];
  return Boolean(analysis.allowed) && changed.length === 0 && !analysis.review_pending;
}
