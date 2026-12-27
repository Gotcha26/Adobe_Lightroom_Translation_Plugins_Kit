// Nom du fichier : steps.test.mjs
//
// Description :
// Tests des règles pures du parcours (gui/static/views/steps_rules.js) : étapes finies, nombres
// restants, étapes ouvrables, étape suivante, langue à ouvrir. Lancé par
// tests/test_gui_rows_js.py ; sort en erreur à la première assertion fausse.
//
// Date : 2026-12-27
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Chargé par une URL data: (voir rows.test.mjs)
const source = readFileSync(new URL("../../gui/static/views/steps_rules.js", import.meta.url), "utf-8");
const { stepStates, nextStep, languageToOpen, canExpress, skipsConfirm } = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const fr = (ok, total = 10) => ({ code: "fr", ok, total });
const plugin = (prepared, ...languages) => ({ prepared, languages });
const counts = (texts, new_keys = 0, to_apply = 0) => ({ texts, new_keys, to_apply });
const done = (states) => states.filter((s) => s.done).map((s) => s.n);
const todo = (states) => states.map((s) => s.todo);
const enabled = (states) => states.filter((s) => s.enabled).map((s) => s.n);

// Tout est fait : quatre étapes cochées ; Préparer ne se rouvre pas
let s = stepStates(plugin(true, fr(10)), counts(0), 3);
assert.deepEqual([done(s), todo(s), enabled(s)], [[1, 2, 3, 4], [0, 0, 0, 0], [2, 3, 4]]);
assert.deepEqual(s.filter((x) => x.current).map((x) => x.n), [3]);

// Textes à trier et nouvelles clés : 100 % en français n'est pas « fini »
s = stepStates(plugin(true, fr(10)), counts(25, 34), 2);
assert.deepEqual([done(s), todo(s)], [[1], [0, 25, 34, 0]]);

// Texte trié qui reprend une clé existante : rien de nouveau, mais l'étape 3 reste à faire
s = stepStates(plugin(true, fr(10)), counts(0, 0, 2), 2);
assert.deepEqual([done(s), todo(s)[2]], [[1, 2], 0]);

// Reste à traduire, toutes langues comptées
s = stepStates(plugin(true, fr(9), { code: "de", ok: 4, total: 10 }), counts(0), 4);
assert.deepEqual([done(s), todo(s)[3]], [[1, 2, 3], 7]);

// Plugin jamais préparé : Préparer et Trier seulement
s = stepStates(plugin(false), counts(3, 40), 1);
assert.deepEqual([done(s), todo(s), enabled(s)], [[], [0, 3, 0, 0], [1, 2]]);

// Tri inconnu (action en cours, erreur) : ni coche ni nombre sur ce qui en dépend
s = stepStates(plugin(true, fr(10)), null, 3);
assert.deepEqual([done(s), todo(s)], [[1], [0, 0, 0, 0]]);

// Étape suivante
assert.equal(nextStep(1, plugin(true), counts(5)), 2);
assert.equal(nextStep(1, plugin(true), counts(0, 2)), 3);
assert.equal(nextStep(1, plugin(true), counts(0)), null);
assert.equal(nextStep(2, plugin(true, fr(10)), counts(1, 5)), null);
assert.equal(nextStep(2, plugin(true, fr(10)), counts(0, 5)), 3);
assert.equal(nextStep(2, plugin(true, fr(10)), counts(0, 0, 1)), 3);
assert.equal(nextStep(2, plugin(false), counts(0, 5)), 1);
assert.equal(nextStep(2, plugin(true, fr(8)), counts(0)), 4);
assert.equal(nextStep(2, plugin(true, fr(10)), counts(0)), null);
assert.equal(nextStep(3, plugin(true, fr(8)), counts(3)), 4);
assert.equal(nextStep(3, plugin(true, fr(10)), counts(3)), 2);
assert.equal(nextStep(3, plugin(true, fr(8)), null), 4);
assert.equal(nextStep(4, plugin(true, fr(8)), counts(0)), null);

// Langue à ouvrir
assert.equal(languageToOpen(plugin(true, fr(9), { code: "de", ok: 4, total: 10 })), "de");
assert.equal(languageToOpen(plugin(true, fr(10))), "fr");
assert.equal(languageToOpen(plugin(true)), null);

// Raccourci « Mettre à jour et traduire »
assert.equal(canExpress(2, plugin(true, fr(10)), counts(0, 3)), true);
assert.equal(canExpress(2, plugin(true, fr(10)), counts(1, 3)), false);
assert.equal(canExpress(2, plugin(true), counts(0, 3)), false);
assert.equal(canExpress(2, plugin(false), counts(0, 3)), false);
assert.equal(canExpress(2, plugin(true, fr(8)), counts(0)), false);
const analysis = (over) => ({ allowed: true, review_pending: 0, details: { changed: [] }, ...over });
assert.equal(skipsConfirm(analysis({})), true);
assert.equal(skipsConfirm(analysis({ allowed: false })), false);
assert.equal(skipsConfirm(analysis({ review_pending: 2 })), false);
assert.equal(skipsConfirm(analysis({ details: { changed: ["$$$/A"] } })), false);

console.log("steps rules: ok");
