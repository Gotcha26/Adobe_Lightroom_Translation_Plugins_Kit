// Nom du fichier : lua.js
//
// Description :
// Colorieur Lua et localisation de clé pour le lecteur de source, sans DOM ni dépendance :
// normalisation des fins de ligne, découpage d'un texte Lua en jetons (commentaires,
// chaînes, mots-clés Lua 5.1, nombres, clés $$$/ et texte brut) dont la concaténation
// redonne exactement le texte, répartition des jetons par ligne, et recherche de la ligne
// où une clé de traduction est définie (exacte, déplacée ou introuvable).
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

const KEYWORDS = new Set([
  "and", "break", "do", "else", "elseif", "end", "false", "for", "function", "if", "in",
  "local", "nil", "not", "or", "repeat", "return", "then", "true", "until", "while",
]);

const isDigit = (c) => c >= "0" && c <= "9";
const isHex = (c) => isDigit(c) || (c >= "a" && c <= "f") || (c >= "A" && c <= "F");
const isWordStart = (c) => (c >= "a" && c <= "z") || (c >= "A" && c <= "Z") || c === "_";
const isWord = (c) => isWordStart(c) || isDigit(c);

// \r\n et \r isolé deviennent \n
export function normalizeNewlines(text) {
  return text.replace(/\r\n?/g, "\n");
}

// Niveau d'un crochet long ouvrant `[`, `[=`… `[` à la position i (nombre de `=`), -1 sinon
function longOpenLevel(text, i) {
  if (text[i] !== "[") return -1;
  let j = i + 1;
  while (text[j] === "=") j++;
  return text[j] === "[" ? j - i - 1 : -1;
}

// Fin (exclusive) d'un bloc long ouvert en i au niveau donné ; non fermé → fin du texte
function longEnd(text, i, level) {
  const close = "]" + "=".repeat(level) + "]";
  const at = text.indexOf(close, i + level + 2);
  return at < 0 ? text.length : at + close.length;
}

// Fin (exclusive) d'une chaîne courte ouverte en i ; non terminée → s'arrête avant le \n
function shortStringEnd(text, i) {
  const quote = text[i];
  let j = i + 1;
  while (j < text.length) {
    const c = text[j];
    if (c === "\\") j = Math.min(j + 2, text.length);
    else if (c === quote) return j + 1;
    else if (c === "\n") return j;
    else j++;
  }
  return j;
}

// Fin (exclusive) d'un nombre commençant en i (chiffre, ou `.` suivi d'un chiffre)
function numberEnd(text, i) {
  let j = i;
  if (text[j] === "0" && (text[j + 1] === "x" || text[j + 1] === "X")) {
    j += 2;
    while (j < text.length && isHex(text[j])) j++;
    return j;
  }
  while (isDigit(text[j])) j++;
  if (text[j] === ".") {
    j++;
    while (isDigit(text[j])) j++;
  }
  if (text[j] === "e" || text[j] === "E") {
    const k = text[j + 1] === "+" || text[j + 1] === "-" ? j + 2 : j + 1;
    if (isDigit(text[k])) {
      j = k;
      while (isDigit(text[j])) j++;
    }
  }
  return j;
}

// Découpe un texte Lua en jetons {type, text} ; chaque branche consomme au moins un caractère
export function tokenizeLua(text) {
  const tokens = [];
  let plain = "";
  const push = (type, value) => {
    if (plain) {
      tokens.push({ type: "plain", text: plain });
      plain = "";
    }
    tokens.push({ type, text: value });
  };
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    let end;
    if (c === "-" && text[i + 1] === "-") {
      const level = longOpenLevel(text, i + 2);
      if (level >= 0) end = longEnd(text, i + 2, level);
      else {
        end = text.indexOf("\n", i);
        if (end < 0) end = text.length;
      }
      push("comment", text.slice(i, end));
    } else if (c === '"' || c === "'") {
      end = shortStringEnd(text, i);
      push(text.startsWith("$$$/", i + 1) ? "loc-key" : "string", text.slice(i, end));
    } else if (c === "[" && longOpenLevel(text, i) >= 0) {
      end = longEnd(text, i, longOpenLevel(text, i));
      push("string", text.slice(i, end));
    } else if (c === "." && text[i + 1] === ".") {
      // `..` et `...` restent entiers : `s..10` est une concaténation suivie de 10
      end = i + 2;
      while (text[end] === ".") end++;
      plain += text.slice(i, end);
    } else if (isDigit(c) || (c === "." && isDigit(text[i + 1]))) {
      end = numberEnd(text, i);
      push("number", text.slice(i, end));
    } else if (isWordStart(c)) {
      end = i + 1;
      while (end < text.length && isWord(text[end])) end++;
      const word = text.slice(i, end);
      if (KEYWORDS.has(word)) push("keyword", word);
      else plain += word;
    } else {
      end = i + 1;
      plain += c;
    }
    i = end;
  }
  if (plain) tokens.push({ type: "plain", text: plain });
  return tokens;
}

// Répartit les jetons par ligne : les jetons multi-lignes sont coupés sur \n, qui n'apparaît
// dans aucun jeton rendu ; une ligne par élément de text.split("\n")
export function splitLines(tokens) {
  const lines = [[]];
  for (const token of tokens) {
    const parts = token.text.split("\n");
    parts.forEach((part, k) => {
      if (k > 0) lines.push([]);
      if (part) lines[lines.length - 1].push({ type: token.type, text: part });
    });
  }
  return lines;
}

// Vrai si une occurrence de la clé dans la ligne est suivie de `=`, `"` ou `'`
function definesKey(line, key) {
  // clé vide : indexOf("", n) ne dépasse jamais la longueur, la boucle ne finirait pas
  if (!key) return false;
  for (let at = line.indexOf(key); at >= 0; at = line.indexOf(key, at + 1)) {
    const next = line[at + key.length];
    if (next === "=" || next === '"' || next === "'") return true;
  }
  return false;
}

// Ligne (1-based) de la clé : exacte, sinon la plus proche (égalité → la plus haute),
// sinon introuvable avec la ligne indiquée ramenée dans le fichier
function locate(lines, line, matches) {
  if (line >= 1 && line <= lines.length && matches(lines[line - 1])) {
    return { line, status: "exact" };
  }
  let best = -1;
  for (let n = 1; n <= lines.length; n++) {
    if (matches(lines[n - 1]) && (best < 0 || Math.abs(n - line) < Math.abs(best - line))) {
      best = n;
    }
  }
  if (best > 0) return { line: best, status: "moved" };
  return { line: Math.min(Math.max(line, 1), Math.max(1, lines.length)), status: "missing" };
}

export function locateKey(lines, key, line) {
  return locate(lines, line, (text) => definesKey(text, key));
}

// Ligne (1-based) d'un texte brut du code (page de tri, sans clé) : même contrat que
// locateKey. Le texte est cherché tel quel, ou sous sa forme échappée en Lua
export function locateText(lines, text, line) {
  if (!text) return locate(lines, line, () => false);
  const escaped = text.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, "\\n");
  return locate(lines, line, (code) => code.includes(text) || code.includes(escaped));
}
