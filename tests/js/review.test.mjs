// Nom du fichier : review.test.mjs
//
// Description :
// Tests des règles pures de la page « À vérifier » (gui/static/views/review_rules.js) :
// décisions d'un texte sur tous ses endroits, lignes du tableau, filtres, tri, groupes,
// sélection, raccourcis clavier.
// Lancé par tests/test_gui_rows_js.py ; sort en erreur à la première assertion fausse.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../../gui/static/views/review_rules.js", import.meta.url), "utf-8");
const {
  bulkItems, chunkValue, decisionItems, decisionRequests, exportTexts, filterRows, fileOptions, fnOptions, groupRows,
  keyAction, keptOption, moveIndex, openRows, restoreValue, rowsOf, sameDecision, selectionItems, sortRows, undoItems,
} = await import("data:text/javascript;charset=utf-8," + encodeURIComponent(source));

const shared = {
  id: "T3", text: "Shared text",
  places: [{ file: "A.lua", line: 3 }, { file: "A.lua", line: 9 }, { file: "B.lua", line: 1 }],
};

// decisionItems : une décision par fichier distinct, ou une seule pour tout le plugin
assert.deepEqual(decisionItems(shared, false), [
  { text: "Shared text", file: "A.lua" }, { text: "Shared text", file: "B.lua" }]);
assert.deepEqual(decisionItems(shared, true), [{ text: "Shared text", file: null }]);

// Jeu fictif : 5 textes, 2 fichiers, 2 fonctions dont un texte (T3) reçu par les deux, 1 décidé
const p = (file, line, owner = null, arg = null) => ({ file, line, owner, arg });
const data = {
  texts: [
    { id: "T1", text: "Fermer", decision: null, places: [p("A.lua", 10, "mkInfoRow", 0)] },
    { id: "T2", text: "Durée", decision: null, places: [p("B.lua", 5)] },
    { id: "T3", text: "Éditer", decision: null,
      places: [p("A.lua", 3, "LrDialogs.message", 1), p("B.lua", 8, "mkInfoRow", 0)] },
    { id: "T4", text: "Annuler", decision: "translate", places: [p("B.lua", 2), p("B.lua", 20)] },
    { id: "T5", text: "zoom", decision: null, places: [p("A.lua", 7, "mkInfoRow", 0)] },
  ],
  // count du serveur : textes à décider reçus par la fonction (T1, T3, T5 pour mkInfoRow)
  functions: [
    { name: "mkInfoRow", arg: 0, count: 3, total: 3, items: [] },
    { name: "LrDialogs.message", arg: 1, count: 1, total: 1, items: [] },
  ],
};
const ids = (list) => list.map((row) => row.id);

// rowsOf : une ligne par texte, premier endroit, première fonction, autres endroits
const rows = rowsOf(data);
assert.equal(rows.length, 5);
assert.equal(rows[0].fn, "mkInfoRow·0");
assert.equal(rows[1].fn, "");
assert.equal(rows[2].fn, "LrDialogs.message·1");
assert.deepEqual([rows[2].file, rows[2].line, rows[2].others], ["A.lua", 3, 1]);
assert.equal(rows[3].others, 1);
assert.equal(rows[3].decision, "translate");
assert.equal(rows[0].entry, data.texts[0]);
// key : le texte, stable d'une relecture à l'autre (les ids T1… sont renumérotés par le serveur)
assert.equal(rows[2].key, "Éditer");

// filterRows : décision (avec keep), recherche sur texte / fichier / fonction, fichier, fonction
const all = { query: "", decision: "all", file: "", fn: "" };
assert.deepEqual(ids(filterRows(rows, { ...all, decision: "pending" }, new Set())), ["T1", "T2", "T3", "T5"]);
assert.deepEqual(ids(filterRows(rows, { ...all, decision: "pending" }, new Set(["Annuler"]))),
  ["T1", "T2", "T3", "T4", "T5"]);
assert.deepEqual(ids(filterRows(rows, { ...all, decision: "translate" }, new Set())), ["T4"]);
assert.deepEqual(ids(filterRows(rows, { ...all, decision: "ignore" }, new Set())), []);
assert.deepEqual(ids(filterRows(rows, { ...all, query: "DUR" }, new Set())), ["T2"]);
assert.deepEqual(ids(filterRows(rows, { ...all, query: "b.lua" }, new Set())), ["T2", "T3", "T4"]);
assert.deepEqual(ids(filterRows(rows, { ...all, query: "lrdialogs" }, new Set())), ["T3"]);
assert.deepEqual(ids(filterRows(rows, { ...all, file: "A.lua" }, new Set())), ["T1", "T3", "T5"]);
assert.deepEqual(ids(filterRows(rows, { ...all, fn: "mkInfoRow·0" }, new Set())), ["T1", "T3", "T5"]);
assert.equal(filterRows(rows, { ...all, query: "  " }, new Set()).length, 5);

// sortRows : texte avec accents, ordre inverse, endroit = fichier puis ligne, stabilité
assert.deepEqual(ids(sortRows(rows, { key: "text", dir: 1 })), ["T4", "T2", "T3", "T1", "T5"]);
assert.deepEqual(ids(sortRows(rows, { key: "text", dir: -1 })), ["T5", "T1", "T3", "T2", "T4"]);
assert.deepEqual(ids(sortRows(rows, { key: "where", dir: 1 })), ["T3", "T5", "T1", "T4", "T2"]);
assert.deepEqual(ids(sortRows(rows, { key: "decision", dir: 1 })), ["T1", "T2", "T3", "T5", "T4"]);
assert.deepEqual(ids(sortRows(rows, { key: "fn", dir: 1 })), ["T2", "T4", "T3", "T1", "T5"]);
assert.deepEqual(ids(rows), ["T1", "T2", "T3", "T4", "T5"]); // tri sans effet sur l'entrée
// ordre naturel : « label 2 » avant « label 10 »
assert.deepEqual(sortRows([{ id: "a", text: "label 10" }, { id: "b", text: "label 2" }], { key: "text", dir: 1 })
  .map((row) => row.id), ["b", "a"]);

// groupRows : par fonction (sans fonction en dernier, compteur de règle du serveur), fichier, aucun
const byFn = groupRows(rows, "fn", data.functions);
assert.deepEqual(byFn.map((g) => g.key), ["LrDialogs.message·1", "mkInfoRow·0", ""]);
assert.deepEqual(ids(byFn[1].rows), ["T1", "T5"]);
assert.deepEqual([byFn[1].pending, byFn[1].total], [2, 2]);
assert.deepEqual(byFn[1].rule, { name: "mkInfoRow", arg: 0, pending: 3, defined: false, usage: null });
// defined et usage viennent du groupe serveur
const withUsage = groupRows(rows, "fn", [{ ...data.functions[0], defined: true, usage: { kind: "ui", why: "ui", file: "A.lua", line: 9 } }]);
assert.deepEqual([withUsage[1].rule.defined, withUsage[1].rule.usage.line], [true, 9]);
assert.deepEqual([byFn[2].pending, byFn[2].total, byFn[2].rule], [1, 2, null]);
const byFile = groupRows(rows, "file", data.functions);
assert.deepEqual(byFile.map((g) => [g.key, g.label, ids(g.rows), g.rule]),
  [["A.lua", "A.lua", ["T1", "T3", "T5"], null], ["B.lua", "B.lua", ["T2", "T4"], null]]);
const none = groupRows(rows, "none", data.functions);
assert.deepEqual(none.map((g) => [g.key, g.rows.length, g.pending, g.total]), [["*", 5, 4, 5]]);

// fileOptions / fnOptions : tous les endroits, triés, sans fonction vide
assert.deepEqual(fileOptions(rows), ["A.lua", "B.lua"]);
assert.deepEqual(fnOptions(rows), ["LrDialogs.message·1", "mkInfoRow·0"]);

// selectionItems : seulement les lignes cochées ET affichées, par fichier
const shown = filterRows(rows, { ...all, file: "A.lua" }, new Set());
assert.deepEqual(selectionItems(shown, new Set(["Fermer", "Durée"])), [{ text: "Fermer", file: "A.lua" }]);
assert.deepEqual(selectionItems(rows, new Set(["Éditer"])),
  [{ text: "Éditer", file: "A.lua" }, { text: "Éditer", file: "B.lua" }]);

// bulkItems sur les lignes filtrées : seulement les non tranchés affichés
const bShown = filterRows(rows, { ...all, file: "B.lua" }, new Set());
assert.deepEqual(bulkItems(bShown.map((row) => row.entry)), [
  { text: "Durée", file: "B.lua" }, { text: "Éditer", file: "A.lua" }, { text: "Éditer", file: "B.lua" }]);

// keyAction : touches, inactives dans un champ ou avec Ctrl
assert.equal(keyAction("t", { inField: true }), null);
assert.equal(keyAction("t", {}), "translate");
assert.equal(keyAction("T", {}), "translate");
assert.equal(keyAction("n", {}), "ignore");
assert.equal(keyAction("ArrowDown", {}), "next");
assert.equal(keyAction("j", {}), "next");
assert.equal(keyAction("ArrowUp", {}), "prev");
assert.equal(keyAction("k", {}), "prev");
assert.equal(keyAction("Delete", {}), "reset");
assert.equal(keyAction("0", {}), "reset");
assert.equal(keyAction(" ", {}), "toggle");
assert.equal(keyAction("Enter", {}), "expand");
assert.equal(keyAction("/", {}), "search");
assert.equal(keyAction("?", {}), "help");
assert.equal(keyAction("s", { ctrl: true }), null);
assert.equal(keyAction("x", {}), null);

// decisionRequests : une décision « dans tout le plugin » du texte est retirée d'abord, sinon
// elle l'emporterait sur les décisions par fichier (review.ignore sans fichier gagne toujours)
const decided = { translate: [], ignore: [{ text: "Fermer", file: null }, { text: "Durée", file: "B.lua" }] };
assert.deepEqual(decisionRequests([rows[0], rows[1]], "translate", decided), [
  { items: [{ text: "Fermer", file: null }], decision: "undo" },
  { items: [{ text: "Fermer", file: "A.lua" }, { text: "Durée", file: "B.lua" }], decision: "translate" },
]);
assert.deepEqual(decisionRequests([rows[1]], "ignore", decided), [
  { items: [{ text: "Durée", file: "B.lua" }], decision: "ignore" },
]);
// null = à décider : un seul retrait, par fichier et pour tout le plugin
assert.deepEqual(decisionRequests([rows[1]], null, decided), [
  { items: [{ text: "Durée", file: "B.lua" }, { text: "Durée", file: null }], decision: "undo" },
]);

// keptOption : une valeur de filtre disparue des options revient à « tous »
assert.equal(keptOption("mkInfoRow·0", ["mkInfoRow·0"]), "mkInfoRow·0");
assert.equal(keptOption("gone·1", ["mkInfoRow·0"]), "");
assert.equal(keptOption("", []), "");

// openRows : lignes des groupes dépliés seulement (un groupe replié n'est pas « affiché »)
assert.deepEqual(ids(openRows(byFn, new Set(["mkInfoRow·0"]), "fn")), ["T3", "T2", "T4"]);
assert.deepEqual(ids(openRows(none, new Set(["*"]), "none")), ["T1", "T2", "T3", "T4", "T5"]);

// Écartés d'office (decision « auto », raison) : filtre dédié, jamais « à décider »
const autoData = {
  texts: [
    ...data.texts,
    { id: "T6", text: "%.1f", decision: "auto", reason: { kind: "format", function: null, file: null, line: null },
      places: [p("A.lua", 30, "string.format", 0)] },
  ],
  functions: data.functions,
};
const autoRows = rowsOf(autoData);
assert.deepEqual(autoRows[5].reason, { kind: "format", function: null, file: null, line: null });
assert.equal(autoRows[0].reason, null);
assert.deepEqual(ids(filterRows(autoRows, { ...all, decision: "auto" }, new Set())), ["T6"]);
assert.deepEqual(ids(filterRows(autoRows, { ...all, decision: "pending" }, new Set())), ["T1", "T2", "T3", "T5"]);
assert.equal(filterRows(autoRows, all, new Set()).length, 6);
assert.deepEqual(ids(sortRows(autoRows, { key: "decision", dir: 1 })), ["T1", "T2", "T3", "T5", "T4", "T6"]);
assert.deepEqual(bulkItems([autoRows[5].entry]), []);

// sameDecision / restoreValue : un écarté d'office vaut « Non » (rien à écrire pour Non ou –),
// et « Annuler » le ramène à « aucune décision » (il redevient écarté d'office)
const autoRow = autoRows[5];
assert.equal(sameDecision(autoRow, "ignore"), true);
assert.equal(sameDecision(autoRow, null), true);
assert.equal(sameDecision(autoRow, "translate"), false);
assert.equal(sameDecision(autoRows[3], "translate"), true);
assert.equal(sameDecision(autoRows[0], null), true);
assert.equal(restoreValue(autoRow), null);
assert.equal(restoreValue(autoRows[3]), "translate");

// moveIndex : borné, -1 sur une liste vide
assert.equal(moveIndex(0, -1, 3), 0);
assert.equal(moveIndex(2, 1, 3), 2);
assert.equal(moveIndex(0, 1, 3), 1);
assert.equal(moveIndex(-1, 1, 3), 0);
assert.equal(moveIndex(0, 1, 0), -1);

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

// exportTexts : seuls les textes encore à décider des lignes données partent chez l'agent
assert.deepEqual(exportTexts([
  { text: "Open", decision: null }, { text: "Yes", decision: "translate" },
  { text: "No", decision: "ignore" }, { text: "Auto", decision: "auto" }, { text: "Open 2", decision: null },
]), ["Open", "Open 2"]);
assert.deepEqual(exportTexts([]), []);

console.log("review rules: ok");
