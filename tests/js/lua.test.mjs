// Nom du fichier : lua.test.mjs
//
// Description :
// Tests du colorieur Lua et de la localisation de clé (gui/static/lua.js) : découpage en
// jetons (commentaires, chaînes, mots-clés, nombres, clés $$$/), aller-retour exact sur les
// fichiers de la fixture, découpage par ligne, normalisation des fins de ligne et
// recherche de la ligne d'une clé. Lancé par tests/test_gui_rows_js.py ; sort en erreur à
// la première assertion fausse.
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Chargement par une URL data: pour être lu comme module ES quelle que soit la version de
// Node (voir rows.test.mjs).
const source = readFileSync(new URL("../../gui/static/lua.js", import.meta.url), "utf-8");
const { locateKey, locateText, normalizeNewlines, splitLines, tokenizeLua } = await import(
  "data:text/javascript;charset=utf-8," + encodeURIComponent(source));

const FIXTURES = ["PWExport.lua", "ui/Dialog.lua", "api/Dialog.lua"];
const fixture = (f) => readFileSync(new URL("../fixtures/plugin.lrplugin/" + f, import.meta.url), "utf-8");

// tokenizeLua
const kinds = (src) => tokenizeLua(src).map((t) => [t.type, t.text]);
assert.deepEqual(kinds(""), []);
assert.deepEqual(kinds("local x = 1"), [["keyword", "local"], ["plain", " x = "], ["number", "1"]]);
assert.deepEqual(kinds("localx"), [["plain", "localx"]]);
assert.deepEqual(kinds("-- note\nreturn"), [["comment", "-- note"], ["plain", "\n"], ["keyword", "return"]]);
assert.deepEqual(kinds("--[==[ a\n]] b ]==] x"), [["comment", "--[==[ a\n]] b ]==]"], ["plain", " x"]]);
assert.deepEqual(kinds(`"a\\"b" .. 'c'`), [["string", `"a\\"b"`], ["plain", " .. "], ["string", "'c'"]]);
assert.deepEqual(kinds("[[x\ny]]"), [["string", "[[x\ny]]"]]);
assert.deepEqual(kinds('LOC "$$$/A/B=Hi"'), [["plain", "LOC "], ["loc-key", '"$$$/A/B=Hi"']]);
for (const n of ["0x1F", "3.14", "1e-3", ".5"]) assert.deepEqual(kinds(n), [["number", n]]);
assert.deepEqual(kinds("a1"), [["plain", "a1"]]);
assert.deepEqual(kinds('"abc\nx'), [["string", '"abc'], ["plain", "\nx"]]);
assert.deepEqual(kinds("[[abc"), [["string", "[[abc"]]);
// l'opérateur de concaténation n'est jamais coupé par un nombre qui suit
assert.deepEqual(kinds("s..10"), [["plain", "s.."], ["number", "10"]]);
assert.deepEqual(kinds("..."), [["plain", "..."]]);
// une barre oblique inverse devant le \n prolonge la chaîne sur la ligne suivante
assert.deepEqual(kinds('"a\\\nb"'), [["string", '"a\\\nb"']]);

// aucune boucle sans consommation : cas limites qui doivent rendre exactement leur texte
for (const edge of ["-", "--", "[", "[=", "[=x", "a[b]", "--[=", "--[==[x", '"a\\', "'\\", "0x", "1e", "..", "x.y"]) {
  assert.equal(tokenizeLua(edge).map((t) => t.text).join(""), edge, `aller-retour : ${edge}`);
}

// aller-retour exact sur les fichiers de la fixture
for (const f of FIXTURES) {
  const text = fixture(f);
  assert.equal(tokenizeLua(text).map((t) => t.text).join(""), text, `aller-retour : ${f}`);
}

// splitLines
const lines = splitLines(tokenizeLua("a\n--[[x\ny]]"));
assert.deepEqual(lines.map((l) => l.map((t) => [t.type, t.text])),
  [[["plain", "a"]], [["comment", "--[[x"]], [["comment", "y]]"]]]);
assert.deepEqual(splitLines(tokenizeLua("a\n")).map((l) => l.length), [1, 0]);
assert.deepEqual(splitLines(tokenizeLua("")), [[]]);
// invariant sur les fichiers de la fixture : autant de lignes que text.split("\n")
for (const f of FIXTURES) {
  const text = normalizeNewlines(fixture(f));
  assert.equal(splitLines(tokenizeLua(text)).length, text.split("\n").length, `lignes : ${f}`);
}

// normalizeNewlines / locateKey
assert.equal(normalizeNewlines("a\r\nb\rc"), "a\nb\nc");
const src = normalizeNewlines('x\r\nLOC "$$$/A/BC=1"\r\nLOC "$$$/A/B=2"\r\n').split("\n");
assert.deepEqual(locateKey(src, "$$$/A/B", 3), { line: 3, status: "exact" });
assert.deepEqual(locateKey(src, "$$$/A/B", 2), { line: 3, status: "moved" });   // pas le préfixe BC
assert.deepEqual(locateKey(src, "$$$/A/Z", 2), { line: 2, status: "missing" });
assert.deepEqual(locateKey(src, "$$$/A/Z", 99), { line: src.length, status: "missing" });
assert.deepEqual(locateKey(["'$$$/K=1'", "", "'$$$/K=2'"], "$$$/K", 2), { line: 1, status: "moved" });
// la clé exacte après un préfixe sur la même ligne
assert.deepEqual(locateKey(['f(LOC "$$$/A/BC=1", LOC "$$$/A/B=2")'], "$$$/A/B", 1), { line: 1, status: "exact" });
assert.deepEqual(locateKey([], "$$$/A/B", 5), { line: 1, status: "missing" });
// clé vide : jamais trouvée, et sans boucle infinie
assert.deepEqual(locateKey(["a=1"], "", 1), { line: 1, status: "missing" });

// locateText : texte brut du code (page de tri)
const raw = ['return "Hello there"', "x = 1", 'log("Hello there")', 'say("He said \\"hi\\"")'];
assert.deepEqual(locateText(raw, "Hello there", 3), { line: 3, status: "exact" });
assert.deepEqual(locateText(raw, "Hello there", 2), { line: 1, status: "moved" });
assert.deepEqual(locateText(raw, "Gone", 2), { line: 2, status: "missing" });
assert.deepEqual(locateText(raw, 'He said "hi"', 1), { line: 4, status: "moved" });
assert.deepEqual(locateText(raw, "", 1), { line: 1, status: "missing" });

console.log("lua.js : OK");
