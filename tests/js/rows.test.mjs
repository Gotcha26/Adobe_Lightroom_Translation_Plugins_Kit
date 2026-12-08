// Nom du fichier : rows.test.mjs
//
// Description :
// Tests des règles pures de l'éditeur de traduction (gui/static/views/rows.js) : ligne
// validable, cibles de la validation en masse, contenu envoyé à l'enregistrement,
// validations conservées au rechargement, filtre par défaut. Lancé par
// tests/test_gui_rows_js.py ; sort en erreur à la première assertion fausse.
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Le dépôt n'a pas de package.json "type": "module" : avant Node 22, un .js est lu comme
// CommonJS. Le charger par une URL data: le traite en module ES quelle que soit la version.
const source = readFileSync(new URL("../../gui/static/views/rows.js", import.meta.url), "utf-8");
const {
  bulkTargets, buildChanges, defaultFilter, isValidatable, keepValidated, needsAction, statusOf,
} = await import("data:text/javascript;charset=utf-8," + encodeURIComponent(source));

const rows = [
  { key: "ok", state: "ok", value: "Exporter" },
  { key: "todo", state: "todo", value: "Export" },
  { key: "review", state: "review", value: "Envoyer" },
  { key: "prefixed", state: "review", value: "[EN] → OK" },
  { key: "empty", state: "review", value: "" },
];
const escape = (v) => v.replace(/\n/g, "\\n");

// isValidatable
assert.equal(isValidatable("OK"), true);
assert.equal(isValidatable("  "), false);
assert.equal(isValidatable(""), false);
assert.equal(isValidatable("[EN] → OK"), false);

// statusOf / needsAction
assert.equal(statusOf(rows[2], {}, new Map()), "review");
assert.equal(statusOf(rows[2], {}, new Map([["review", "Envoyer"]])), "validated");
assert.equal(statusOf(rows[2], { review: "x" }, new Map([["review", "Envoyer"]])), "changed");
assert.equal(needsAction(rows[0], {}, new Map()), false);
assert.equal(needsAction(rows[1], {}, new Map()), true);
assert.equal(needsAction(rows[2], {}, new Map([["review", "Envoyer"]])), false);

// bulkTargets : seulement les lignes « à relire » à vraie valeur, ni éditées ni validées
assert.deepEqual(bulkTargets(rows, {}, new Map()), ["review"]);
assert.deepEqual(bulkTargets(rows, { review: "Envoi" }, new Map()), []);
assert.deepEqual(bulkTargets(rows, {}, new Map([["review", "Envoyer"]])), []);

// buildChanges : l'édition l'emporte sur la valeur validée, et tout passe par escape
assert.deepEqual(buildChanges(rows, { review: "Neuf\nligne" }, new Map([["review", "Envoyer"]]), escape),
  { review: "Neuf\\nligne" });
assert.deepEqual(buildChanges(rows, {}, new Map([["review", "Envoyer"]]), escape), { review: "Envoyer" });
assert.deepEqual(buildChanges(rows, { todo: "Exporter" }, new Map(), escape), { todo: "Exporter" });

// keepValidated : une clé disparue ou devenue ok est abandonnée
assert.deepEqual([...keepValidated(rows,
  new Map([["review", "Envoyer"], ["gone", "x"], ["ok", "Exporter"]])).keys()], ["review"]);

// keepValidated : une valeur changée dans le fichier depuis la validation (réimport IA,
// rechargement après conflit) n'a jamais été vue : la validation est abandonnée
assert.deepEqual([...keepValidated(rows, new Map([["review", "Envoyer (ancienne IA)"]])).keys()], []);
// et une ligne validée sans changement garde sa valeur approuvée
assert.equal(keepValidated(rows, new Map([["todo", "Export"]])).get("todo"), "Export");

// buildChanges envoie la valeur approuvée, pas une autre
assert.deepEqual(buildChanges([{ key: "review", state: "review", value: "Autre" }], {},
  new Map([["review", "Envoyer"]]), escape), { review: "Envoyer" });

// defaultFilter
assert.equal(defaultFilter(rows), "review");
assert.equal(defaultFilter(rows.filter((r) => r.state !== "review")), "todo");
assert.equal(defaultFilter([rows[0]]), "all");

console.log("rows.js : OK");
