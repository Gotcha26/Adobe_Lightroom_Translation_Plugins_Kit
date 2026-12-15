// Nom du fichier : review_rules.js
//
// Description :
// Règles pures (sans DOM) de la page « À vérifier » : décisions d'un texte sur tous ses
// endroits (une par fichier, ou une seule pour tout le plugin), lignes du tableau, filtres, tri,
// regroupement, sélection et raccourcis clavier. Testées sous Node par tests/js/review.test.mjs.
//
// Date : 2026-12-15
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

// Clé « fonction·rang » d'un endroit, "" s'il n'est pas un argument de fonction
function fnOf(place) {
  return place.owner != null && place.arg != null ? `${place.owner}·${place.arg}` : "";
}

// Ordre « naturel » : accents ignorés, nombres comparés par valeur (2 avant 10)
const collator = new Intl.Collator("fr", { sensitivity: "base", numeric: true });

// Une ligne par texte distinct : premier endroit, première fonction qui le reçoit. key (le
// texte) reste stable d'une relecture à l'autre, contrairement à id (renuméroté par le serveur)
export function rowsOf(data) {
  return data.texts.map((entry) => {
    const first = entry.places[0] || {};
    const owned = entry.places.find((place) => fnOf(place)) || null;
    return {
      id: entry.id, key: entry.text, text: entry.text, decision: entry.decision || null,
      owner: owned ? owned.owner : null, arg: owned ? owned.arg : null, fn: owned ? fnOf(owned) : "",
      file: first.file || "", line: first.line || 0,
      others: Math.max(entry.places.length - 1, 0), reason: entry.reason || null, entry,
    };
  });
}

// Filtres : recherche (texte, fichier ou fonction d'un endroit), décision, fichier, fonction.
// Les clés de keep (textes décidés pendant la session) passent toujours le filtre de décision.
export function filterRows(rows, filters, keep) {
  const needle = needleOf(filters.query);
  const decision = filters.decision || "all";
  return rows.filter((row) => {
    const places = row.entry.places;
    if (decision !== "all" && !(keep && keep.has(row.key))) {
      if ((row.decision || "pending") !== decision) return false;
    }
    if (filters.file && !places.some((place) => place.file === filters.file)) return false;
    if (filters.fn && !places.some((place) => fnOf(place) === filters.fn)) return false;
    if (needle && !row.text.toLowerCase().includes(needle)
      && !places.some((place) => place.file.toLowerCase().includes(needle)
        || fnOf(place).toLowerCase().includes(needle))) return false;
    return true;
  });
}

const DECISION_RANK = { translate: 1, ignore: 2, auto: 3 };

// Tri stable sur une copie : texte, fonction, endroit (fichier puis ligne) ou décision
export function sortRows(rows, sort) {
  const dir = sort.dir === -1 ? -1 : 1;
  const compare = {
    text: (a, b) => collator.compare(a.text, b.text),
    fn: (a, b) => collator.compare(a.fn, b.fn),
    where: (a, b) => collator.compare(a.file, b.file) || a.line - b.line,
    decision: (a, b) => (DECISION_RANK[a.decision] || 0) - (DECISION_RANK[b.decision] || 0),
  }[sort.key] || (() => 0);
  return rows.map((row, index) => [row, index])
    .sort(([a, i], [b, j]) => dir * compare(a, b) || i - j)
    .map(([row]) => row);
}

// Groupes de lignes (ordre des lignes conservé) : par fonction (sans fonction en dernier, avec
// le compteur de règle du serveur), par fichier, ou un seul groupe
export function groupRows(rows, by, functions) {
  const pendingOf = (list) => list.filter((row) => !row.decision).length;
  if (by === "none") {
    return [{ key: "*", label: "", rows, pending: pendingOf(rows), total: rows.length, rule: null }];
  }
  const keyOf = by === "file" ? (row) => row.file : (row) => row.fn;
  const groups = new Map();
  for (const row of rows) {
    const key = keyOf(row);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  const result = [...groups.entries()].map(([key, list]) => {
    let rule = null;
    if (by === "fn" && key) {
      const { owner, arg } = list[0];
      const server = (functions || []).find((group) => group.name === owner && group.arg === arg);
      rule = {
        name: owner, arg, pending: server ? server.count : pendingOf(list),
        defined: Boolean(server && server.defined), usage: (server && server.usage) || null,
      };
    }
    return { key, label: key, rows: list, pending: pendingOf(list), total: list.length, rule };
  });
  return result.sort((a, b) => (a.key === "") - (b.key === "") || collator.compare(a.key, b.key));
}

function uniqueSorted(values) {
  return [...new Set(values)].filter(Boolean).sort(collator.compare);
}

// Fichiers et fonctions de tous les endroits des lignes, triés (options des filtres)
export function fileOptions(rows) {
  return uniqueSorted(rows.flatMap((row) => row.entry.places.map((place) => place.file)));
}

export function fnOptions(rows) {
  return uniqueSorted(rows.flatMap((row) => row.entry.places.map(fnOf)));
}

// Décisions par fichier des lignes cochées et présentes dans rows (les lignes masquées par un
// filtre ne sont jamais visées)
export function selectionItems(rows, selected) {
  return rows.filter((row) => selected.has(row.key)).flatMap((row) => decisionItems(row.entry, false));
}

// Requêtes /api/review/decide pour donner une même décision à des lignes (null = à décider).
// Une décision « dans tout le plugin » (fichier absent, import IA ou saisie à la main) d'un de
// ces textes est d'abord retirée : sans fichier, review.ignore l'emporte sur tout le reste.
export function decisionRequests(rows, value, decided) {
  if (!value) {
    return [{ items: undoItems(rows.map((row) => ({ ...row.entry, decision: "any" }))), decision: "undo" }];
  }
  const texts = new Set(rows.map((row) => row.text));
  const wide = [...(decided.translate || []), ...(decided.ignore || [])]
    .filter((entry) => !entry.file && texts.has(entry.text))
    .map((entry) => ({ text: entry.text, file: null }));
  const items = rows.flatMap((row) => decisionItems(row.entry, false));
  return [...(wide.length ? [{ items: wide, decision: "undo" }] : []), { items, decision: value }];
}

// Vrai si écrire value (null = à décider) ne changerait rien pour la ligne. Un écarté d'office
// (« auto ») vaut déjà « Non » : ni « Non » ni « – » ne s'y écrivent, seul « Traduire »
export function sameDecision(row, value) {
  if (row.decision === "auto") return value === "ignore" || value === null;
  return (row.decision || null) === (value || null);
}

// Décision à remettre pour annuler : un écarté d'office revient à « aucune décision », ce qui
// le fait de nouveau écarter d'office à la relecture
export function restoreValue(row) {
  return row.decision === "auto" ? null : row.decision || null;
}

// Valeur d'un filtre gardée seulement si elle figure encore parmi les options ("" = tous)
export function keptOption(value, options) {
  return value && options.includes(value) ? value : "";
}

// Lignes des groupes dépliés, dans l'ordre affiché (sans regroupement, toutes)
export function openRows(groups, closed, by) {
  return groups.filter((group) => by === "none" || !closed.has(group.key)).flatMap((group) => group.rows);
}

const KEYS = {
  ArrowUp: "prev", k: "prev", ArrowDown: "next", j: "next",
  t: "translate", T: "translate", n: "ignore", N: "ignore",
  Delete: "reset", 0: "reset", " ": "toggle", Enter: "expand", "/": "search", "?": "help",
};

// Action d'une touche ; aucune dans un champ de saisie ni avec Ctrl (ou Alt, Cmd)
export function keyAction(key, { inField = false, ctrl = false } = {}) {
  if (inField || ctrl) return null;
  return Object.hasOwn(KEYS, key) ? KEYS[key] : null;
}

// Index déplacé de delta et borné à la liste ; -1 sur une liste vide
export function moveIndex(index, delta, length) {
  if (length <= 0) return -1;
  return Math.min(Math.max(index + delta, 0), length - 1);
}

// Blocs par fichier tirés de la saisie : entier >= 0 (partie entière ; vide, négatif ou
// illisible → 0, un seul fichier) — le serveur refuse tout autre nombre
export function chunkValue(text) {
  const value = Number.parseInt(String(text), 10);
  return Number.isFinite(value) && value > 0 ? value : 0;
}

// Textes à envoyer à l'agent de tri : ceux des lignes données encore à décider (les
// décidés et les écartés d'office ne repartent pas)
export function exportTexts(rows) {
  return rows.filter((row) => !row.decision).map((row) => row.text);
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
