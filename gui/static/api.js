// Nom du fichier : api.js
//
// Description :
// Client fetch de l'API locale. L'authentification repose sur le cookie `lrtk_key`
// (HttpOnly, posé par le serveur) : aucun en-tête à ajouter. Une réponse en erreur est
// convertie en exception portant le message `error` du serveur.
//
// Date : 2026-12-08
// GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
// Auteur : Julien Moreau julien-moreau.fr contact@julien-moreau.fr

import { t } from "./i18n.js";

async function request(method, path, body) {
  const options = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch (e) {
    throw new Error(t("error.network"));
  }
  let data = null;
  try {
    data = await response.json();
  } catch (e) {
    data = null;
  }
  if (!response.ok) {
    const error = new Error((data && data.error) || `${t("error")} ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

export function get(path) {
  return request("GET", path);
}

export function post(path, body) {
  return request("POST", path, body === undefined ? {} : body);
}
