// Nom du fichier : review.test.mjs
//
// Description :
// Tests des règles pures de la page « À vérifier » (gui/static/views/review_rules.js) :
// regroupement par fichier, règle proposée pour un texte, filtre. Lancé par
// tests/test_gui_rows_js.py ; sort en erreur à la première assertion fausse.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../../gui/static/views/review_rules.js", import.meta.url), "utf-8");
const { filterItems, groupByFile, ruleFor } =
  await import("data:text/javascript;charset=utf-8," + encodeURIComponent(source));

const items = [
  { file: "vtk_ui.lua", line: 94, text: "Encoding Settings", owner: "sectionHeader", arg: 1 },
  { file: "PiwigoAPI.lua", line: 12, text: "rank ASC", owner: null, arg: null },
  { file: "vtk_ui.lua", line: 19, text: "Small (480p)", owner: "hint", arg: null },
];

// groupByFile : fichiers triés, lignes triées dans chaque fichier
const groups = groupByFile(items);
assert.deepEqual(groups.map((g) => g.file), ["PiwigoAPI.lua", "vtk_ui.lua"]);
assert.deepEqual(groups[1].items.map((i) => i.line), [19, 94]);
assert.deepEqual(groupByFile([]), []);

// ruleFor : fonction (nom + rang), propriété, ou rien
assert.deepEqual(ruleFor(items[0]), { kind: "function", name: "sectionHeader", arg: 1 });
assert.deepEqual(ruleFor(items[2]), { kind: "property", name: "hint" });
assert.equal(ruleFor(items[1]), null);

// filterItems : texte ou fichier, insensible à la casse ; requête vide = tout
assert.deepEqual(filterItems(items, "encod").map((i) => i.text), ["Encoding Settings"]);
assert.deepEqual(filterItems(items, "PIWIGO").map((i) => i.text), ["rank ASC"]);
assert.equal(filterItems(items, "  ").length, 3);
assert.equal(filterItems(items, "zzz").length, 0);

console.log("review rules: ok");
