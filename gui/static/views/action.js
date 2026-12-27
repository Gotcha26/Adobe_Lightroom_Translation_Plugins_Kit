// Nom du fichier : action.js
//
// Description :
// Déroulé d'une action : formulaire des paramètres manquants, analyse puis boîte de
// confirmation (détail dépliable), exécution suivie en direct (Server-Sent Events) avec
// liste d'étapes, journal technique replié, puis résumé et boutons de suite (dont
// « Annuler (restaurer) », qui vise la sauvegarde propre à l'action terminée ou échouée).
//
// Date : 2026-12-14
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { get, post } from "../api.js";
import { fmt, h, notify } from "../dom.js";
import { t } from "../i18n.js";
import { pageHeader } from "./steps.js";
import { skipsConfirm } from "./steps_rules.js";

// Flux SSE en cours (fermé quand on quitte la vue ou à la fin du job)
let stream = null;
// Sondage de secours en cours
let pollTimer = null;

function closeStream() {
  clearTimeout(pollTimer);
  pollTimer = null;
  if (stream) {
    stream.close();
    stream = null;
  }
}

const TITLES = {
  prepare: () => t("prepare.title"),
  autosync: () => t("update.title"),
  addlang: () => t("tool.addlang"),
  restore: () => t("tool.restore"),
  revert: () => t("tool.revert"),
  delete_temp: () => t("tool.clean"),
  compare_versions: () => t("tool.compare_versions"),
  compare_langs: () => t("tool.compare_langs"),
};

// Place de chaque action : étape du parcours, sinon outil (0). desc : à quoi elle sert ; next : ce
// qui vient ensuite, ou l'effet de l'outil sur le plugin
const PLACES = {
  prepare: { step: 1, desc: () => t("prepare.desc"), next: () => t("path.next.prepare") },
  autosync: { step: 3, desc: () => t("update.desc"), next: () => t("path.next.update") },
  addlang: { step: 0, desc: () => t("tool.addlang.desc"), next: () => t("tool.addlang.effect") },
  restore: { step: 0, desc: () => t("tool.restore.desc"), next: () => t("tool.restore.effect") },
  revert: { step: 0, desc: () => t("tool.revert.desc"), next: () => t("tool.revert.effect") },
  delete_temp: { step: 0, desc: () => t("tool.clean.desc"), next: () => t("tool.clean.effect") },
  compare_versions: { step: 0, desc: () => t("tool.compare_versions.desc"), next: () => t("tool.compare.effect") },
  compare_langs: { step: 0, desc: () => t("tool.compare_langs.desc"), next: () => t("tool.compare.effect") },
};

// Libellés des nombres du résumé (clés présentes dans l'API)
const SUMMARY_LABELS = {
  added: () => t("sum.added"),
  changed: () => t("sum.changed"),
  errors: () => t("sum.errors"),
  strings: () => t("sum.strings"),
  files: () => t("sum.files"),
  replacements: () => t("sum.replacements"),
  installed: () => t("sum.installed"),
  restored: () => t("sum.restored"),
  removed: () => t("sum.removed"),
  deleted: () => t("sum.deleted"),
  bytes: () => t("sum.bytes"),
  lang: () => t("sum.lang"),
  file: () => t("sum.file"),
};

const STEP_LABELS = {
  running: () => t("step.running"),
  done: () => t("step.done"),
  failed: () => t("step.failed"),
};

function field(label, input, id) {
  return h("div", { class: "field" }, h("label", { for: id }, label), input);
}

function listOf(items) {
  return h("ul", { class: "detail-list" }, ...items.map((item) => h("li", {}, item)));
}

export function renderAction(ctx, params) {
  const name = params.name;
  let actionParams = params.params || {};
  // Lancée depuis la fin du tri : sans confirmation (sauf imprévu), puis ouverture de l'éditeur.
  // Consommé tout de suite : un nouvel affichage de la vue ne relance rien
  let express = Boolean(params.express);
  params.express = false;
  const body = h("div", { class: "action-body" });
  const title = (TITLES[name] || (() => name))();
  const place = PLACES[name] || { step: 0, desc: () => "", next: () => "" };
  const head = pageHeader(ctx, {
    step: place.step, title, desc: place.desc(), next: place.next(),
    place: name === "addlang" ? t("path.out_of_steps") : t("path.tool"),
    leave: (go) => {
      closeStream();
      go();
    },
  });
  const root = h("main", { class: "page action" }, head.el, body);
  closeStream();

  function fail(error) {
    head.setRunning(false);
    notify(error.message, "error");
    body.replaceChildren(
      h("p", { class: "warning", role: "alert" }, error.message),
      h("button", { type: "button", class: "btn", onclick: () => ctx.goHome() }, t("close")));
  }

  // -- paramètres manquants ----------------------------------------------

  function needsForm() {
    if (name === "addlang") return !actionParams.lang;
    if (name === "restore") return !actionParams.backup_dir;
    if (name === "revert") return !actionParams.remove_langs;
    if (name === "compare_versions") return !(actionParams.old && actionParams.new);
    if (name === "compare_langs") return !(actionParams.lang1 && actionParams.lang2);
    return false;
  }

  async function showForm() {
    const form = h("form", { class: "config-form" });
    const submit = h("button", { type: "submit", class: "btn primary" }, t("form.continue"));
    const cancel = h("button", { type: "button", class: "btn", onclick: () => ctx.goHome() }, t("cancel"));
    let collect = () => ({});
    if (name === "addlang") {
      const input = h("input", {
        type: "text", id: "p-lang", class: "input", autocomplete: "off", maxlength: "12", required: true,
      });
      form.append(field(t("form.lang"), input, "p-lang"));
      collect = () => ({ lang: input.value.trim() });
    } else if (name === "restore") {
      const data = await get("/api/backups");
      if (!data.sources.length) {
        body.replaceChildren(h("p", { class: "muted" }, t("restore.none")), cancel);
        return;
      }
      const select = h("select", { id: "p-backup", class: "input" },
        ...data.sources.map((s) => h("option", { value: s.path }, fmt(t("restore.option"),
          { label: s.label, date: s.date, n: s.files }))));
      form.append(field(t("form.backup"), select, "p-backup"));
      collect = () => ({ backup_dir: select.value });
    } else if (name === "revert") {
      // Les fichiers signés par le kit sont cochés ; les autres ont pu être écrits à la
      // main ou livrés par l'auteur du plugin, et restent au choix de l'utilisateur
      const data = await get("/api/revert");
      const boxes = [];
      form.append(h("p", { class: "muted" }, t("form.langs")));
      for (const lang of data.langs) {
        const id = "p-lang-" + lang.name;
        const box = h("input", { type: "checkbox", id, value: lang.name, checked: lang.generated });
        boxes.push(box);
        form.append(h("div", { class: "field check" }, box, h("label", { for: id },
          lang.generated ? lang.name : fmt(t("form.lang_unsigned"), { file: lang.name }))));
      }
      collect = () => ({ remove_langs: boxes.filter((box) => box.checked).map((box) => box.value) });
    } else if (name === "compare_versions") {
      const old = h("input", { type: "text", id: "p-old", class: "input", required: true, autocomplete: "off" });
      const neu = h("input", { type: "text", id: "p-new", class: "input", required: true, autocomplete: "off" });
      form.append(field(t("form.old"), old, "p-old"), field(t("form.new"), neu, "p-new"));
      collect = () => ({ old: old.value.trim(), new: neu.value.trim() });
    } else if (name === "compare_langs") {
      const codes = ctx.state.plugin.languages.map((l) => l.code);
      const make = (id, selected) => h("select", { id, class: "input" },
        ...codes.map((code) => h("option", { value: code, selected: code === selected }, code)));
      const one = make("p-lang1", codes[0]);
      const two = make("p-lang2", codes[1] || codes[0]);
      form.append(field(t("form.lang1"), one, "p-lang1"), field(t("form.lang2"), two, "p-lang2"));
      collect = () => ({ lang1: one.value, lang2: two.value });
    }
    form.append(h("div", { class: "actions" }, submit, cancel));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      actionParams = collect();
      analyze();
    });
    body.replaceChildren(form);
    const first = form.querySelector("input, select");
    if (first) first.focus();
  }

  // -- analyse et confirmation -------------------------------------------

  async function analyze() {
    body.replaceChildren(h("p", { class: "muted" }, t("action.analyzing")));
    try {
      const analysis = await post(`/api/actions/${name}/analyze`, { params: actionParams });
      if (express && root.isConnected && skipsConfirm(analysis)) {
        start(analysis);
        return;
      }
      express = false;
      showConfirm(analysis);
    } catch (e) {
      fail(e);
    }
  }

  // Bouton qui ouvre un dossier du plugin dans l'explorateur de fichiers du système
  function openFolderButton(path, label, enabled = true) {
    return h("button", {
      type: "button", class: "btn", disabled: !enabled,
      title: enabled ? path : t("action.open_backup.later"),
      onclick: async (event) => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
          await post("/api/open", { path });
        } catch (e) {
          notify(e.message, "error");
        } finally {
          button.disabled = false;
        }
      },
    }, label);
  }

  function showConfirm(analysis) {
    const detail = h("div", { class: "detail", hidden: true });
    const files = analysis.details && analysis.details.files || [];
    const added = analysis.details && analysis.details.added || [];
    const changed = analysis.details && analysis.details.changed || [];
    if (files.length) detail.append(h("h3", {}, t("action.files")), listOf(files));
    if (added.length) detail.append(h("h3", {}, t("sum.added")), listOf(added));
    if (changed.length) detail.append(h("h3", {}, t("sum.changed")), listOf(changed));
    const hasDetail = files.length + added.length + changed.length > 0;

    if (!analysis.allowed) {
      body.replaceChildren(h("section", { class: "confirm", role: "alertdialog", "aria-labelledby": "confirm-title" },
        h("h2", { id: "confirm-title" }, analysis.title),
        h("p", { class: "warning" }, analysis.reason),
        h("button", { type: "button", class: "btn", onclick: () => ctx.goHome() }, t("close"))));
      return;
    }
    const toggle = h("button", {
      type: "button", class: "btn", "aria-expanded": "false",
      onclick: () => {
        detail.hidden = !detail.hidden;
        toggle.setAttribute("aria-expanded", String(!detail.hidden));
      },
    }, t("action.details"));
    const apply = h("button", {
      type: "button", class: "btn primary", disabled: ctx.state.busy, onclick: () => start(analysis, apply),
    }, t("action.apply"));
    body.replaceChildren(h("section", { class: "confirm", role: "dialog", "aria-labelledby": "confirm-title" },
      h("h2", { id: "confirm-title" }, analysis.title),
      listOf(analysis.lines || []),
      analysis.review_pending ? h("p", { class: "note" }, h("button", {
        type: "button", class: "btn small", onclick: () => ctx.navigate("review"),
      }, t("review.open"))) : null,
      analysis.backup_dir && !(analysis.lines || []).some((line) => line.includes(analysis.backup_dir))
        ? h("p", { class: "muted" }, t("action.backup"), " ", h("code", {}, analysis.backup_dir)) : null,
      detail,
      h("div", { class: "actions" },
        h("button", { type: "button", class: "btn", onclick: () => ctx.goHome() }, t("cancel")),
        hasDetail ? toggle : null,
        analysis.backup_dir
          ? openFolderButton(analysis.backup_dir, t("action.open_backup"), Boolean(analysis.backup_exists)) : null,
        apply)));
    apply.focus();
  }

  // -- exécution -----------------------------------------------------------

  let starting = false;

  async function start(analysis, applyButton) {
    // Un second clic pendant le démarrage ne doit ni relancer ni remplacer la vue
    if (starting) return;
    starting = true;
    if (applyButton) {
      applyButton.disabled = true;
      applyButton.textContent = t("action.starting");
    }
    let jobId;
    try {
      jobId = (await post(`/api/actions/${name}/run`, { params: actionParams })).job_id;
    } catch (e) {
      fail(e);
      return;
    }
    ctx.state.busy = true;
    head.setRunning(true);
    const stepList = h("ol", { class: "steps", "aria-live": "polite" });
    const log = h("pre", { class: "log" });
    const logBox = h("details", { class: "log-box" }, h("summary", {}, t("action.log")), log);
    const result = h("div", { class: "result" });
    const noteBox = h("div", { class: "poll-note" });
    body.replaceChildren(h("h2", {}, analysis.title), stepList, noteBox, logBox, result);

    const drawSteps = (steps) => stepList.replaceChildren(...steps.map((step) => h("li", { class: "step " + step.status },
      h("span", { class: "step-mark", "aria-hidden": "true" },
        step.status === "done" ? "✓" : step.status === "failed" ? "✗" : "…"),
      h("span", {}, step.label),
      h("span", { class: "sr-only" }, ` : ${STEP_LABELS[step.status] ? STEP_LABELS[step.status]() : step.status}`))));
    drawSteps([]);

    let finished = false;
    const finish = async (status, summary, error) => {
      if (finished) return;
      finished = true;
      closeStream();
      noteBox.replaceChildren();
      await head.refresh();
      if (status === "failed") {
        logBox.open = true;
        // Échec après écriture : la sauvegarde connue permet d'annuler tout de suite.
        // undoParams choisit la bonne (backup_dir, ou safety_backup_dir pour restore et
        // revert, qui ne publient que celle-ci) et rend null quand rien n'est annulable.
        const undo = summary && (summary.backup_dir || summary.safety_backup_dir)
          ? undoButton(summary, analysis) : null;
        result.replaceChildren(h("p", { class: "warning", role: "alert" }, error || t("action.failed")),
          h("div", { class: "actions" }, undo,
            h("button", { type: "button", class: "btn", onclick: () => ctx.goHome() }, t("dashboard.back"))));
        notify(error || t("action.failed"), "error");
        return;
      }
      notify(t("action.done"), "ok");
      const lang = express ? mostToDo(summary) : null;
      // Vue quittée entre-temps : ne pas ramener l'utilisateur ailleurs
      if (lang && root.isConnected) {
        ctx.navigate("translate", { lang, updated: { added: summary.added, backup_dir: summary.backup_dir } });
        return;
      }
      showSummary(result, summary || {}, analysis);
    };

    // Job inconnu du serveur (redémarré entre-temps) : inutile d'insister, on affiche l'erreur
    const lost = (e) => {
      if (finished) return;
      finished = true;
      closeStream();
      noteBox.replaceChildren();
      fail(e);
    };

    // Sondage de secours quand le flux SSE est perdu (arrêt dès la fin du job ou si la vue disparaît)
    const poll = async () => {
      if (finished || !body.isConnected) return;
      try {
        const snap = await get(`/api/jobs/${jobId}`);
        drawSteps(snap.steps || []);
        if (snap.status !== "running") {
          finish(snap.status, snap.summary, snap.error);
          return;
        }
      } catch (e) {
        if (e.status === 404) {
          lost(e);
          return;
        }
        // Autre erreur : nouvel essai au prochain tour
      }
      pollTimer = setTimeout(poll, 1500);
    };

    // État courant d'abord : un job déjà terminé n'a pas besoin du flux
    try {
      const snap = await get(`/api/jobs/${jobId}`);
      drawSteps(snap.steps || []);
      if (snap.status !== "running") {
        finish(snap.status, snap.summary, snap.error);
        return;
      }
    } catch (e) {
      if (e.status === 404) {
        lost(e);
        return;
      }
      // Le flux ci-dessous ou le sondage prendra le relais
    }

    stream = new EventSource(`/api/jobs/${jobId}/events`);
    stream.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        return;
      }
      if (data.type === "step") drawSteps(data.steps);
      else if (data.type === "log") log.append(document.createTextNode(data.line + "\n"));
      else if (data.type === "done") finish(data.status, data.summary, data.error);
    };
    stream.onerror = () => {
      if (finished) return;
      closeStream();
      noteBox.replaceChildren(h("p", { class: "note", role: "status" }, t("action.polling")));
      poll();
    };
  }

  // -- annulation ------------------------------------------------------------

  // Paramètres de la restauration qui annule l'action terminée, ou null si rien n'est annulable.
  // Restaurer : la copie de sûreté prise juste avant ; Préparer : sa session Applicator et le
  // fichier de langue installé à retirer ; sinon la sauvegarde du résumé, à défaut la plus récente.
  function undoParams(summary, analysis) {
    if (name === "restore" || name === "revert") {
      return summary.safety_backup_dir ? { backup_dir: summary.safety_backup_dir } : null;
    }
    if (summary.backup_dir) {
      const params = { backup_dir: summary.backup_dir };
      if (name === "prepare" && Array.isArray(summary.installed) && summary.installed.length) {
        params.remove_installed = summary.installed;
      }
      return params;
    }
    return analysis.backup_dir ? {} : null;
  }

  function undoButton(summary, analysis) {
    const params = undoParams(summary, analysis);
    if (!params) return null;
    return h("button", {
      type: "button", class: "btn",
      onclick: async () => {
        if (params.backup_dir) {
          ctx.navigate("action", { name: "restore", params });
          return;
        }
        try {
          const data = await get("/api/backups");
          const latest = data.sources[0];
          ctx.navigate("action", { name: "restore", params: latest ? { backup_dir: latest.path } : {} });
        } catch (e) {
          notify(e.message, "error");
        }
      },
    }, t("result.undo"));
  }

  // Langue où il reste le plus à traduire d'après le résumé, ou null
  function mostToDo(summary) {
    const todo = Object.entries((summary && summary.todo) || {}).filter(([, n]) => n > 0);
    return todo.length ? todo.sort((a, b) => b[1] - a[1])[0][0] : null;
  }

  // -- résumé --------------------------------------------------------------

  function showSummary(result, summary, analysis) {
    const numbers = h("dl", { class: "summary" });
    for (const [key, labelOf] of Object.entries(SUMMARY_LABELS)) {
      if (summary[key] === undefined || summary[key] === null) continue;
      const value = Array.isArray(summary[key]) ? summary[key].length : summary[key];
      numbers.append(h("dt", {}, labelOf()), h("dd", {}, String(value)));
    }
    const todo = summary.todo && typeof summary.todo === "object" ? Object.entries(summary.todo) : [];
    for (const [code, n] of todo) {
      numbers.append(h("dt", {}, fmt(t("result.todo"), { lang: code })), h("dd", {}, String(n)));
    }
    const buttons = h("div", { class: "actions" });
    const best = todo.filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1])[0];
    const nextLang = best ? best[0] : summary.lang;
    // Étape du parcours : la suite mène à l'étape suivante ; outil : à la langue concernée
    const proceed = place.step ? head.continueButton() : null;
    if (proceed) {
      buttons.append(proceed);
    } else if (nextLang && !place.step) {
      buttons.append(h("button", {
        type: "button", class: "btn primary",
        onclick: () => ctx.navigate("translate", { lang: nextLang }),
      }, fmt(t("result.translate_now"), { lang: nextLang })));
    }
    // Le chemin reste visible : le bouton « Ouvrir le rapport » ouvre le dossier, il ne le dévoile pas
    const reportBox = h("div", { class: "report", hidden: !summary.report_dir });
    if (summary.report_dir) {
      const input = h("input", {
        type: "text", id: "report-path", class: "input", readonly: true, value: summary.report_dir,
        "aria-label": t("result.report_path"),
      });
      reportBox.append(input, h("button", {
        type: "button", class: "btn small",
        onclick: async () => {
          input.select();
          try {
            await navigator.clipboard.writeText(summary.report_dir);
          } catch (e) {
            document.execCommand("copy");
          }
          notify(t("copied"), "ok");
        },
      }, t("copy")));
      buttons.append(h("button", {
        type: "button", class: "btn",
        onclick: async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          try {
            await post("/api/open", { path: summary.report_dir });
          } catch (e) {
            // Échec de l'ouverture : le chemin affiché reste la porte de sortie
            notify(e.message, "error");
            input.select();
          } finally {
            button.disabled = false;
          }
        },
      }, t("result.report")));
    }
    // Toutes les actions ne redonnent pas leur dossier dans le résumé : celui de l'analyse sert alors
    const backupDir = summary.backup_dir || analysis.backup_dir;
    if (backupDir) buttons.append(openFolderButton(backupDir, t("action.open_backup")));
    const undo = undoButton(summary, analysis);
    if (undo) buttons.append(undo);
    buttons.append(h("button", { type: "button", class: "btn", onclick: () => ctx.goHome() }, t("dashboard.back")));
    result.replaceChildren(h("h3", {}, t("action.done")), numbers, reportBox, buttons);
  }

  if (needsForm()) showForm().catch(fail);
  else analyze();
  return root;
}
