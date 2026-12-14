// Nom du fichier : review.test.mjs
//
// Description :
// Tests des règles pures de la page « À vérifier » (gui/static/views/review_rules.js) :
// décisions d'un texte sur tous ses endroits, filtres des vues par texte et par fonction.
// Lancé par tests/test_gui_rows_js.py ; sort en erreur à la première assertion fausse.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../../gui/static/views/review_rules.js", import.meta.url), "utf-8");
const { bulkItems, chunkValue, decisionItems, filterFunctions, filterTexts, undoItems } =
  await import("data:text/javascript;charset=utf-8," + encodeURIComponent(source));

const shared = {
  id: "T3", text: "Shared text",
  places: [{ file: "A.lua", line: 3 }, { file: "A.lua", line: 9 }, { file: "B.lua", line: 1 }],
};
const texts = [
  { id: "T1", text: "Encoding Settings", places: [{ file: "vtk_ui.lua", line: 94 }] },
  { id: "T2", text: "rank ASC", places: [{ file: "PiwigoAPI.lua", line: 12 }] },
  shared,
];
const functions = [
  { name: "utils.handleError", arg: 1, count: 1, items: [{ id: "T7", text: "Cannot connect", file: "a.lua", line: 3 }] },
  { name: "mkInfoRow", arg: 0, count: 1, items: [{ id: "T8", text: "Server version", file: "b.lua", line: 8 }] },
];

// decisionItems : une décision par fichier distinct, ou une seule pour tout le plugin
assert.deepEqual(decisionItems(shared, false), [
  { text: "Shared text", file: "A.lua" }, { text: "Shared text", file: "B.lua" }]);
assert.deepEqual(decisionItems(shared, true), [{ text: "Shared text", file: null }]);

// filterTexts : texte ou fichier d'un endroit, casse ignorée ; requête vide = tout
assert.deepEqual(filterTexts(texts, "encod").map((e) => e.id), ["T1"]);
assert.deepEqual(filterTexts(texts, "B.LUA").map((e) => e.id), ["T3"]);
assert.equal(filterTexts(texts, "  ").length, 3);

// filterFunctions : nom de fonction ou un de ses textes
assert.deepEqual(filterFunctions(functions, "handle").map((f) => f.name), ["utils.handleError"]);
assert.deepEqual(filterFunctions(functions, "server").map((f) => f.name), ["mkInfoRow"]);
assert.equal(filterFunctions(functions, "").length, 2);

// chunkValue : entier >= 0 tiré de la saisie (1.5 → 1, vide ou négatif → 0 = tout)
assert.equal(chunkValue("150"), 150);
assert.equal(chunkValue("1.5"), 1);
assert.equal(chunkValue("1,9"), 1);
assert.equal(chunkValue(""), 0);
assert.equal(chunkValue("-3"), 0);
assert.equal(chunkValue("abc"), 0);

// bulkItems : décisions par fichier pour chaque texte encore à décider de la liste
const mixed = [
  { id: "T1", text: "Open", decision: null, places: [{ file: "A.lua" }, { file: "B.lua" }] },
  { id: "T2", text: "Done", decision: "ignore", places: [{ file: "A.lua" }] },
  { id: "T3", text: "Next", decision: null, places: [{ file: "C.lua" }] },
];
assert.deepEqual(bulkItems(mixed), [
  { text: "Open", file: "A.lua" }, { text: "Open", file: "B.lua" }, { text: "Next", file: "C.lua" }]);
assert.deepEqual(bulkItems([]), []);

// undoItems : pour chaque texte décidé, ses décisions par fichier et « tout le plugin »
assert.deepEqual(undoItems(mixed), [{ text: "Done", file: "A.lua" }, { text: "Done", file: null }]);

console.log("review rules: ok");
