// Nom du fichier : app.js
//
// Description :
// Point d'entrée : charge l'état et les chaînes, puis affiche la vue courante.
// `navigate(view, params)` change de vue ("dashboard", "action", "translate", "review" ; les vues
// pas encore écrites affichent un message), `refreshState()` relit /api/state et redessine.
// Sans plugin valide, la page s'ouvre directement sur le volet de choix du plugin.
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "./api.js";
import { h, notify } from "./dom.js";
import { load, t } from "./i18n.js";
import { renderAction } from "./views/action.js";
import { renderDashboard } from "./views/dashboard.js";
import { renderExplorer } from "./views/explorer.js";
import { renderReview } from "./views/review.js";
import { renderTranslate } from "./views/translate.js";

export const app = { state: null, view: "dashboard", params: {}, picking: false };

const views = {
  dashboard: renderDashboard, action: renderAction, translate: renderTranslate, review: renderReview,
};

function context() {
  return {
    state: app.state,
    navigate,
    refreshState,
    loadState,
    goHome,
    startPicking,
    setLanguage,
    quit,
  };
}

function hasValidPlugin() {
  return Boolean(app.state && app.state.plugin && app.state.plugin.valid);
}

function render() {
  const root = document.getElementById("app");
  root.replaceChildren();
  document.title = t("app.title");
  if (app.state) document.documentElement.lang = app.state.ui_lang;
  if (app.picking || !hasValidPlugin()) {
    root.append(renderExplorer(context(), {
      cancellable: hasValidPlugin(),
      onDone: () => {
        app.picking = false;
        return refreshState();
      },
      onCancel: () => {
        app.picking = false;
        render();
      },
    }));
    return;
  }
  const view = views[app.view];
  if (view) {
    root.append(view(context(), app.params));
    return;
  }
  root.append(h("main", { class: "page" },
    h("p", { class: "placeholder" }, t("soon")),
    h("button", { type: "button", class: "btn", onclick: () => navigate("dashboard") }, t("back"))));
}

export function navigate(view, params = {}) {
  app.view = view;
  app.params = params;
  render();
}

// Relit /api/state sans redessiner (la vue affichée garde son contenu)
export async function loadState() {
  app.state = await get("/api/state");
  return app.state;
}

export async function refreshState() {
  await loadState();
  render();
}

// Retour au tableau de bord avec un état frais
async function goHome() {
  app.view = "dashboard";
  app.params = {};
  try {
    await refreshState();
  } catch (e) {
    notify(e.message, "error");
  }
}

function startPicking() {
  app.picking = true;
  render();
}

async function setLanguage(lang) {
  try {
    await post("/api/lang", { lang });
    await load();
    await refreshState();
  } catch (e) {
    notify(e.message, "error");
  }
}

async function quit() {
  try {
    await post("/api/quit");
  } catch (e) {
    // Refus du serveur (action en cours) : l'interface reste ouverte
    if (e.status) {
      notify(e.message, "error");
      return;
    }
    // Sinon le serveur a pu s'arrêter avant de répondre
  }
  document.getElementById("app").replaceChildren(h("p", { class: "placeholder" }, t("quit.done")));
}

async function start() {
  try {
    await load();
    await refreshState();
  } catch (e) {
    notify(e.message, "error");
  }
}

start();
