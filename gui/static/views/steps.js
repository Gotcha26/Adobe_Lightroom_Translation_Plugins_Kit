// Nom du fichier : steps.js
//
// Description :
// En-tête commun aux écrans ouverts depuis le tableau de bord : retour, nom du plugin, parcours
// des quatre étapes (étape en cours, ✓ quand il n'y a plus rien à y faire, nombre restant, clic
// pour l'ouvrir), puis place de l'écran, titre, à quoi il sert et ce qui vient ensuite. Un
// outil hors parcours (step 0) le dit, avec son effet sur le plugin.
//
// Date : 2026-12-27
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get } from "../api.js";
import { fmt, h } from "../dom.js";
import { t } from "../i18n.js";
import { STEP_COUNT, canExpress, languageToOpen, nextStep, stepStates } from "./steps_rules.js";

const LABELS = [
  () => t("prepare.short"), () => t("review.title"), () => t("update.short"), () => t("translate.title"),
];

// Plugin déjà préparé dont les fichiers de langue ont disparu : le plus souvent une autre branche
// Git. Prévenir avant de tout retrier ou repréparer ; null s'il n'y a rien à signaler
export function lostNotice(plugin) {
  if (!plugin.lost_preparation) return null;
  return h("div", { class: "lost-notice", role: "alert" },
    h("p", {}, h("strong", {}, t("lost.title")), " ",
      plugin.branch && fmt(t("lost.branch"), { branch: plugin.branch })),
    h("p", {}, t("lost.help")));
}

function openStep(ctx, plugin, n) {
  if (n === 1) ctx.navigate("action", { name: "prepare", params: {} });
  else if (n === 2) ctx.navigate("review");
  else if (n === 3) ctx.navigate("action", { name: "autosync", params: {} });
  else ctx.navigate("translate", { lang: languageToOpen(plugin) });
}

// Options : step (1 à 4, 0 hors parcours), place (hors parcours : « Outil avancé »…), title, desc,
// next (ce qui vient ensuite, ou effet d'un outil), leave(go) (garde-fou avant de quitter
// l'écran), fetchCounts (false : l'écran donne lui-même l'état du tri par setCounts).
export function pageHeader(ctx, options) {
  const { step, title, desc, next, place = "", leave = (go) => go(), fetchCounts = true } = options;
  let plugin = ctx.state.plugin;
  let counts = null;
  let running = Boolean(ctx.state.busy);

  const list = h("ol", { class: "path-steps" });
  const more = h("div", { class: "path-more" });

  function draw() {
    list.replaceChildren(...stepStates(plugin, counts, step).map((s) => {
      const mark = s.done ? h("span", { class: "path-done" }, h("span", { "aria-hidden": "true" }, "✓"),
        h("span", { class: "sr-only" }, t("path.done"))) : null;
      const todo = !s.done && s.todo
        ? h("span", { class: "path-todo", title: fmt(t("path.todo"), { n: s.todo }) }, String(s.todo)) : null;
      return h("li", { class: s.current ? "current" : "", "aria-current": s.current ? "step" : false },
        h("button", {
          type: "button", disabled: s.current || running || !s.enabled,
          onclick: () => leave(() => openStep(ctx, plugin, s.n)),
        }, h("span", { class: "step-num", "aria-hidden": "true" }, String(s.n)),
        h("span", {}, h("span", { class: "sr-only" }, fmt(t("step.label"), { n: s.n }), " : "), LABELS[s.n - 1]()),
        mark, todo));
    }));
    // Trier n'a pas d'écran de fin : la suite est proposée ici dès que tout est décidé
    if (step !== 2 || running) more.replaceChildren();
    else if (canExpress(step, plugin, counts)) more.replaceChildren(...expressButton());
    else more.replaceChildren(...[continueButton()].filter(Boolean));
  }

  // Fin du tri : mettre à jour et ouvrir l'éditeur en un clic ; ce qui sera écrit est annoncé
  function expressButton() {
    return [
      h("button", {
        type: "button", class: "btn primary", "aria-describedby": "express-note",
        onclick: () => leave(() => ctx.navigate("action", { name: "autosync", params: {}, express: true })),
      }, t("path.express")),
      h("span", { class: "muted", id: "express-note" },
        fmt(t("path.express.note"), { n: counts.new_keys, m: counts.update_files })),
    ];
  }

  // Bouton vers l'étape suivante, ou null s'il n'y a rien à enchaîner
  function continueButton() {
    const n = nextStep(step, plugin, counts);
    if (!n) return null;
    return h("button", {
      type: "button", class: "btn primary", onclick: () => leave(() => openStep(ctx, plugin, n)),
    }, fmt(t("path.continue"), { step: LABELS[n - 1]() }));
  }

  // Lecture non bloquante ; en cas d'échec ou d'action en cours, ni ✓ ni nombre
  async function loadCounts() {
    try {
      counts = running ? null : (await get("/api/review")).counts;
    } catch (e) {
      counts = null;
    }
    draw();
    return counts;
  }

  draw();
  const ready = fetchCounts ? loadCounts() : Promise.resolve(null);
  const el = h("header", { class: "page-head" },
    h("div", { class: "page-head-top" },
      h("button", { type: "button", class: "btn small", onclick: () => leave(() => ctx.goHome()) }, t("dashboard.back")),
      h("span", { class: "muted", title: plugin.path }, plugin.name)),
    h("nav", { "aria-label": t("path.label") }, list),
    h("p", { class: "page-place" }, step ? fmt(t("path.place"), { n: step, total: STEP_COUNT }) : place),
    h("h1", {}, title),
    desc && h("p", { class: "muted" }, desc),
    next && h("p", { class: "page-next" }, next),
    more,
    lostNotice(plugin));

  return {
    el,
    ready,
    continueButton,
    setCounts(value) {
      counts = value;
      draw();
    },
    // Pendant une action, le parcours est visible mais inactif
    setRunning(value) {
      running = value;
      draw();
    },
    // Après une écriture : état du plugin et du tri relus
    async refresh() {
      try {
        const state = await ctx.loadState();
        plugin = state.plugin;
        running = Boolean(state.busy);
      } catch (e) {
        // L'état sera relu au retour sur le tableau de bord
      }
      return loadCounts();
    },
  };
}
