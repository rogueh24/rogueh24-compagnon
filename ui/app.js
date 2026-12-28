"use strict";

let dernierEtat = null;
let configChargee = false;
let afficherTousJeux = false;
const LIMITE_RENDU_JEUX = 150;

const el = (id) => document.getElementById(id);

function afficherToast(message, type = "ok") {
  const t = el("toast");
  t.textContent = message;
  t.className = "toast " + (type === "err" ? "is-err" : "is-ok");
  t.hidden = false;
  clearTimeout(afficherToast._timer);
  afficherToast._timer = setTimeout(() => { t.hidden = true; }, 6000);
}

function formaterMinutes(min) {
  const m = Number(min) || 0;
  if (m <= 0) return "—";
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  const r = m % 60;
  return r ? `${h} h ${String(r).padStart(2, "0")}` : `${h} h`;
}

function formaterChrono(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const pad = (x) => String(x).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(r)}` : `${pad(m)}:${pad(r)}`;
}

async function apiPost(url, payload = {}) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return resp.json();
}

let renommageEnCours = false;

function renommerJeu(j, titleSpan) {
  renommageEnCours = true;
  const input = document.createElement("input");
  input.type = "text";
  input.className = "rename-input";
  input.value = j.title;
  input.maxLength = 120;
  input.setAttribute("aria-label", "Nouveau nom du jeu");
  titleSpan.replaceWith(input);
  input.focus();
  input.select();
  let fini = false;
  const terminer = async (enregistrer) => {
    if (fini) return;
    fini = true;
    renommageEnCours = false;
    if (enregistrer && input.value.trim() !== j.title) {
      const res = await apiPost("/api/jeux/renommer", { key: j.key, title: input.value.trim() });
      if (res.ok) {
        renderEtat(res);
        afficherToast("Nom enregistré.", "ok");
        return;
      }
      afficherToast(res.error || "Renommage impossible.", "err");
    }
    renderJeux();
  };
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); terminer(true); }
    if (ev.key === "Escape") terminer(false);
  });
  input.addEventListener("blur", () => terminer(true));
}

function renderDossiers(cfg) {
  const liste = el("dossiers-liste");
  liste.textContent = "";
  const dossiers = (cfg && cfg.dossiers_jeux) || [];
  el("dossiers-aide").hidden = dossiers.length > 0;
  for (const chemin of dossiers) {
    const li = document.createElement("li");
    const txt = document.createElement("span");
    txt.className = "dossier-chemin";
    txt.textContent = chemin;
    txt.title = chemin;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn btn-sec btn-sm";
    b.textContent = "Retirer";
    b.addEventListener("click", async () => {
      b.disabled = true;
      const res = await apiPost("/api/dossiers/retirer", { path: chemin });
      if (res.ok) renderEtat(res);
      else afficherToast(res.error || "Erreur.", "err");
    });
    li.append(txt, b);
    liste.appendChild(li);
  }
}

function renderJeux() {
  if (renommageEnCours) return;
  const cont = el("games-list");
  cont.textContent = "";
  if (!dernierEtat) return;

  const q = el("search").value.trim().toLowerCase();
  const installMode = el("filter-install") ? el("filter-install").value : "all";
  const store = el("filter-store").value;
  const testedOnly = el("filter-tested").checked;

  const filtres = (dernierEtat.games || []).filter((j) => {
    const estInst = j.installed !== false;
    if (installMode === "installed" && !estInst) return false;
    if (installMode === "uninstalled" && estInst) return false;
    if (store !== "all" && j.store !== store) return false;
    if (testedOnly && !j.rh24_test) return false;
    if (q && !String(j.title || "").toLowerCase().includes(q)) return false;
    return true;
  });

  if (filtres.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-msg";
    empty.textContent = "Aucun jeu ne correspond à ce filtre.";
    cont.appendChild(empty);
    return;
  }

  const visibles = afficherTousJeux ? filtres : filtres.slice(0, LIMITE_RENDU_JEUX);

  for (const j of visibles) {
    const estInst = j.installed !== false;
    const row = document.createElement("div");
    row.className = "game-row" + (j.playing_now ? " is-playing" : "") + (!estInst ? " is-uninstalled" : "");

    const main = document.createElement("div");
    main.className = "game-main";

    const titleLine = document.createElement("div");
    titleLine.className = "game-title-line";

    const tag = document.createElement("span");
    tag.className = "store-tag";
    tag.textContent = j.store === "perso" ? "Perso" : j.store;
    titleLine.appendChild(tag);

    if (!estInst) {
      const lib = document.createElement("span");
      lib.className = "lib-tag";
      lib.textContent = "Bibliothèque";
      titleLine.appendChild(lib);
    }

    const title = document.createElement("span");
    title.className = "game-title";
    title.textContent = j.title;
    titleLine.appendChild(title);

    if (j.rh24_test) {
      const a = document.createElement("a");
      a.className = "test-badge";
      a.href = j.rh24_test.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      const noteTxt = j.rh24_test.note != null && j.rh24_test.note !== "" ? `${j.rh24_test.note}/10` : "Test";
      a.textContent = noteTxt;
      titleLine.appendChild(a);
    }

    const meta = document.createElement("div");
    meta.className = "game-meta";
    const morceaux = [j.store === "perso" ? j.install_dir : `ID ${j.store_id}`, `Temps : ${formaterMinutes(j.playtime_total_minutes)}`];
    if (j.playing_now) morceaux.push("En cours");
    meta.textContent = morceaux.join(" · ");

    main.appendChild(titleLine);
    main.appendChild(meta);

    const actions = document.createElement("div");
    actions.className = "game-actions";
    const boutons = [
      ["playing", "En cours"],
      ["done", "Terminé"],
    ];
    for (const [st, lbl] of boutons) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-sec btn-sm";
      b.textContent = lbl;
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const res = await apiPost("/api/sync", { game_key: j.key, status: st });
          if (res.ok) {
            if (res.unmatched_count > 0) {
              afficherToast(`« ${j.title} » n'est pas encore dans votre backlog en ligne.`, "err");
            } else {
              afficherToast(`« ${j.title} » mis à jour (${lbl}).`, "ok");
            }
          } else {
            afficherToast(res.error || "Erreur de synchro.", "err");
          }
          chargerEtat();
        } finally {
          b.disabled = false;
        }
      });
      actions.appendChild(b);
    }
    if (j.store === "perso") {
      const r = document.createElement("button");
      r.type = "button";
      r.className = "btn btn-sec btn-sm";
      r.textContent = "Renommer";
      r.addEventListener("click", () => renommerJeu(j, title));
      actions.prepend(r);
    }

    row.appendChild(main);
    row.appendChild(actions);
    cont.appendChild(row);
  }

  if (filtres.length > visibles.length) {
    const more = document.createElement("button");
    more.type = "button";
    more.className = "btn btn-sec btn-more";
    more.textContent = `Tout afficher (${filtres.length - visibles.length} de plus)`;
    more.addEventListener("click", () => {
      afficherTousJeux = true;
      renderJeux();
    });
    cont.appendChild(more);
  }
}

let gratuitsAffiches = "";

function renderGratuits(offres, biblioComplete) {
  const liste = [...(offres || [])].sort((a, b) => Number(a.owned) - Number(b.owned));
  // L'état revient toutes les quelques secondes : on ne redessine que s'il change (sinon le focus se perd).
  const cle = JSON.stringify([liste, biblioComplete]);
  if (cle === gratuitsAffiches) return;
  gratuitsAffiches = cle;
  el("free-panel").hidden = liste.length === 0;
  const cont = el("free-list");
  cont.textContent = "";
  for (const o of liste) {
    const row = document.createElement("div");
    row.className = "game-row" + (o.owned ? " is-owned" : "");
    const main = document.createElement("div");
    main.className = "game-main";
    const ligne = document.createElement("div");
    ligne.className = "game-title-line";
    const titre = document.createElement("span");
    titre.className = "game-title";
    titre.textContent = o.title;
    titre.title = o.title;
    const boutique = document.createElement("span");
    boutique.className = "store-tag";
    boutique.textContent = o.store;
    ligne.append(titre, boutique);
    const meta = document.createElement("div");
    meta.className = "game-meta";
    // Sans les jeux non installés, la liste est incomplète : on n'affirme rien.
    const etatJeu = o.owned ? "Vous l’avez" : biblioComplete ? "Pas dans votre bibliothèque" : "";
    const fin = o.end ? `jusqu’au ${new Date(o.end * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}` : "";
    meta.textContent = [etatJeu, fin].filter(Boolean).join(" · ") || "Durée limitée";
    main.append(ligne, meta);
    row.appendChild(main);
    if (!o.owned) {
      const a = document.createElement("a");
      a.className = "btn btn-pri btn-sm";
      a.href = o.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "Récupérer";
      a.setAttribute("aria-label", `Récupérer ${o.title}`);
      row.appendChild(a);
    }
    cont.appendChild(row);
  }
}

function renderEtat(data) {
  dernierEtat = data;
  if (data.version && el("app-ver")) {
    el("app-ver").textContent = `v${data.version}`;
  }
  el("count-total").textContent = String(data.total || 0);
  el("count-steam").textContent = String((data.counts && data.counts.steam) || 0);
  el("count-epic").textContent = String((data.counts && data.counts.epic) || 0);
  el("count-gog").textContent = String((data.counts && data.counts.gog) || 0);
  const autres =
    ((data.counts && data.counts.xbox) || 0) +
    ((data.counts && data.counts.ubisoft) || 0) +
    ((data.counts && data.counts.ea) || 0) +
    ((data.counts && data.counts.playnite) || 0) +
    ((data.counts && data.counts.battlenet) || 0) +
    ((data.counts && data.counts.humble) || 0) +
    ((data.counts && data.counts.rockstar) || 0) +
    ((data.counts && data.counts.perso) || 0);
  if (el("count-autres")) {
    el("count-autres").textContent = String(autres);
  }
  el("count-tests").textContent = String(data.matched_tests || 0);
  el("count-tests-site").textContent = data.tests_count ? `/ ${data.tests_count}` : "";

  const banner = el("active-banner");
  if (data.active_game) {
    banner.classList.add("is-playing");
    el("active-title").textContent = data.active_game.title;
    el("active-meta").textContent = `${data.active_game.store.toUpperCase()} · ${data.active_game.exe_name}`;
    el("active-timer").textContent = formaterChrono(data.active_game.elapsed_seconds);
  } else {
    banner.classList.remove("is-playing");
    el("active-title").textContent = "Aucun jeu en cours détecté";
    el("active-meta").textContent = "Surveillance locale : Steam, Epic, GOG, Playnite, Xbox, Ubisoft et EA";
    el("active-timer").textContent = "00:00";
  }

  // « Ce soir » attend le premier scan, puis se refait quand un jeu démarre ou se ferme.
  const pour = data.last_scan ? `scan ${data.active_game ? data.active_game.key || data.active_game.title : ""}` : "";
  if (pour !== soirPour) { soirPour = pour; chargerSoir(); }

  renderHistorique(data.history);
  renderGratuits(data.free_games, !data.config || data.config.include_uninstalled !== false);

  el("info-catalog").textContent = data.tests_count ? `${data.tests_count} tests en cache` : "indisponible";
  if (data.last_sync) {
    if (data.last_sync.ok) {
      el("info-sync").textContent = resumeSync(data.last_sync);
      const lien = el("info-sync-choix");
      if (lien) {
        lien.hidden = !(data.last_sync.auto_add === "" && data.last_sync.unmatched_count > 0);
        lien.href = data.last_sync.backlog_url || "https://rogueh24.fr/backlog/";
      }
    } else {
      el("info-sync").textContent = `erreur : ${data.last_sync.error || "?"}`;
    }
  }
  // Bloc OBS : seulement si le pont est allumé ou si un dock répond (option du propriétaire).
  const obsVisible = Boolean(data.obs_visible);
  for (const id of ["obs-bloc", "btn-obs-test", "info-obs-row", "aide-obs"]) {
    el(id).hidden = !obsVisible;
  }
  el("aide-carnets").hidden = !(data.config && data.config.carnets_ok);
  let numAide = 0;
  for (const tag of document.querySelectorAll(".aide-card:not([hidden]) .aide-tag")) {
    numAide += 1;
    tag.textContent = String(numAide);
  }
  if (data.last_obs) {
    el("info-obs").textContent = data.last_obs.message || (data.last_obs.ok ? "OK" : "erreur");
  }

  if (!configChargee && data.config) {
    el("cfg-site-url").value = data.config.site_url || "https://rogueh24.fr";
    el("cfg-username").value = data.config.username || "";
    if (el("cfg-include-uninstalled")) {
      el("cfg-include-uninstalled").checked = data.config.include_uninstalled !== false;
    }
    el("cfg-auto-sync").checked = Boolean(data.config.auto_sync);
    el("cfg-autostart").checked = Boolean(data.config.autostart);
    el("cfg-obs-bridge").checked = Boolean(data.config.obs_bridge);
    el("cfg-obs-url").value = data.config.obs_dock_url || "http://127.0.0.1:8771";
    configChargee = true;
  }
  if (data.config) {
    el("pwd-status").textContent = data.config.has_password ? "enregistré" : "non défini";
    renderAuthState(data.config);
    renderDossiers(data.config);
  }

  renderJeux();
  document.dispatchEvent(new CustomEvent("etat", { detail: data }));
}

function renderAuthState(cfg) {
  const boxOff = el("auth-state-off");
  const boxOn = el("auth-state-on");
  const badge = el("auth-user-badge");
  if (!boxOff || !boxOn || !badge) return;
  if (cfg && cfg.has_token) {
    boxOff.hidden = true;
    boxOn.hidden = false;
    badge.textContent = `Connecté : ${cfg.auth_user || "Membre"}`;
  } else {
    boxOff.hidden = false;
    boxOn.hidden = true;
  }
}

/* « Ce soir » : quatre jeux, installés ou non, selon le temps choisi ; « Autres » montre les quatre suivants. */
let soirJeux = [];
let soirDebut = 0;
let soirMinutes = 120;
let soirDemande = 0;
let soirPour = "";

function renderSoir() {
  el("soir-panel").hidden = soirJeux.length === 0 && !el("soir-installes").checked;
  el("soir-autres").hidden = soirJeux.length <= 4;
  const cont = el("soir-list");
  cont.textContent = "";
  for (const j of soirJeux.slice(soirDebut, soirDebut + 4)) {
    const carte = document.createElement("button");
    carte.type = "button";
    carte.className = "soir-carte";
    carte.setAttribute("aria-label", `${j.installed ? "Lancer" : "Ouvrir"} ${j.title}. ${j.reason}`);
    const visuel = document.createElement("span");
    visuel.className = "soir-visuel";
    visuel.textContent = j.title.charAt(0).toUpperCase();
    if (j.cover) {
      const img = document.createElement("img");
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      img.addEventListener("error", () => img.remove());
      img.src = j.cover;
      visuel.appendChild(img);
    }
    if (j.installed) {
      const la = document.createElement("span");
      la.className = "soir-la";
      la.textContent = "Installé";
      visuel.appendChild(la);
    }
    const raison = document.createElement("span");
    raison.className = "soir-raison";
    raison.textContent = j.reason;
    const titre = document.createElement("span");
    titre.className = "soir-titre";
    titre.textContent = j.title;
    titre.title = j.title;
    carte.append(visuel, titre, raison);
    carte.addEventListener("click", async () => {
      carte.disabled = true;
      try {
        const r = await apiPost("/api/lancer", { key: j.key });
        if (!r.ok) afficherToast(r.error || "Lancement impossible.", "err");
        else afficherToast(({
          folder: `Dossier de ${j.title} ouvert.`,
          install: `${j.title} : à installer dans la boutique ouverte.`,
          backlog: `${j.title} est dans votre backlog.`,
          none: `${j.title} : à installer depuis ${j.store === "perso" ? "votre dossier" : j.store.toUpperCase()}.`,
        })[r.opened] || `${j.title} se lance.`, "ok");
      } catch (e) {
        afficherToast("Lancement impossible.", "err");
      } finally {
        setTimeout(() => { carte.disabled = false; }, 4000); // un double clic ne lance pas le jeu deux fois
      }
    });
    cont.appendChild(carte);
  }
}

async function chargerSoir() {
  const numero = ++soirDemande;
  try {
    const r = await apiPost("/api/soir", { minutes: soirMinutes, installed: el("soir-installes").checked });
    if (numero !== soirDemande) return; // une autre durée a été choisie entre-temps
    soirJeux = r.games || [];
    soirDebut = 0;
    renderSoir();
  } catch (e) { /* le panneau reste comme il est */ }
}

for (const b of el("soir-temps").querySelectorAll("button")) {
  b.addEventListener("click", () => {
    soirMinutes = Number(b.dataset.min);
    for (const x of el("soir-temps").children) x.setAttribute("aria-checked", String(x === b));
    chargerSoir();
  });
}
el("soir-installes").addEventListener("change", chargerSoir);
el("soir-autres").addEventListener("click", () => {
  soirDebut = soirDebut + 4 < soirJeux.length ? soirDebut + 4 : 0;
  renderSoir();
});

async function chargerEtat() {
  try {
    const resp = await fetch("/api/etat");
    const data = await resp.json();
    renderEtat(data);
  } catch (e) {
    afficherToast("Impossible de joindre le serveur local.", "err");
  }
}

el("search").addEventListener("input", () => { afficherTousJeux = false; renderJeux(); });
if (el("filter-install")) el("filter-install").addEventListener("change", () => { afficherTousJeux = false; renderJeux(); });
el("filter-store").addEventListener("change", () => { afficherTousJeux = false; renderJeux(); });
el("filter-tested").addEventListener("change", () => { afficherTousJeux = false; renderJeux(); });

el("btn-theme").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme");
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
});

el("btn-scan").addEventListener("click", async () => {
  const btn = el("btn-scan");
  btn.disabled = true;
  try {
    const data = await apiPost("/api/scanner", { refresh_tests: true });
    renderEtat(data);
    afficherToast(`Scan terminé : ${data.total} jeu(x) détecté(s).`, "ok");
  } finally {
    btn.disabled = false;
  }
});

function resumeSync(r) {
  let t = `${r.updated} maj · ${r.unchanged} inchangés`;
  if (r.queued > 0) t += ` · ${r.queued} en cours d'ajout au backlog`;
  const reste = r.unmatched_count - (r.queued || 0);
  if (reste > 0) t += ` · ${reste} hors backlog`;
  return t;
}

el("btn-sync-all").addEventListener("click", async () => {
  const btn = el("btn-sync-all");
  btn.disabled = true;
  try {
    const res = await apiPost("/api/sync", {});
    if (res.ok) {
      let msg = `Synchro OK : ${resumeSync(res)}.`;
      if (res.auto_add === "" && res.unmatched_count > 0) {
        msg += " Pour les ajouter au backlog, choisissez « Joués » ou « Tous » sur votre page Backlog.";
      }
      afficherToast(msg, "ok");
    } else {
      afficherToast(res.error || "Échec de la synchro.", "err");
    }
    chargerEtat();
  } finally {
    btn.disabled = false;
  }
});

el("form-config").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const payload = {
    site_url: el("cfg-site-url").value.trim(),
    username: el("cfg-username").value.trim(),
    app_password: el("cfg-password").value,
    include_uninstalled: el("cfg-include-uninstalled") ? el("cfg-include-uninstalled").checked : true,
    auto_sync: el("cfg-auto-sync").checked,
    autostart: el("cfg-autostart").checked,
    obs_bridge: el("cfg-obs-bridge").checked,
    obs_dock_url: el("cfg-obs-url").value.trim(),
  };
  const res = await apiPost("/api/config", payload);
  if (res.ok) {
    el("cfg-password").value = "";
    el("pwd-status").textContent = res.config.has_password ? "enregistré" : "non défini";
    afficherToast("Réglages enregistrés en local.", "ok");
    chargerEtat();
  } else {
    afficherToast(res.error || "Erreur d'enregistrement.", "err");
  }
});

el("btn-ping").addEventListener("click", async () => {
  const res = await apiPost("/api/ping", {});
  if (res.ok) {
    afficherToast(`Connecté à ${res.site_name} en tant que ${res.display_name} (${res.backlog_count} jeux au backlog).`, "ok");
  } else {
    afficherToast(res.error || "Connexion impossible.", "err");
  }
});

el("btn-dossier-ajouter").addEventListener("click", async () => {
  const b = el("btn-dossier-ajouter");
  b.disabled = true;
  try {
    const res = await apiPost("/api/dossiers/ajouter", {});
    if (res.ok) {
      renderEtat(res);
      const n = (res.counts && res.counts.perso) || 0;
      afficherToast(`Dossier ajouté : ${n} jeu${n > 1 ? "x" : ""} perso détecté${n > 1 ? "s" : ""}.`, "ok");
    } else if (res.error !== "Aucun dossier choisi.") {
      afficherToast(res.error || "Erreur.", "err");
    }
  } finally {
    b.disabled = false;
  }
});

el("btn-obs-test").addEventListener("click", async () => {
  const res = await apiPost("/api/obs/tester", {});
  afficherToast(res.message || (res.ok ? "OBS OK" : "OBS indisponible"), res.ok ? "ok" : "err");
  chargerEtat();
});

const authBtn = el("btn-auth-browser");
if (authBtn) {
  authBtn.addEventListener("click", async () => {
    authBtn.disabled = true;
    try {
      const siteUrl = el("cfg-site-url").value.trim();
      if (siteUrl) {
        await apiPost("/api/config", { site_url: siteUrl });
      }
      const res = await apiPost("/api/auth/start", { open_browser: true });
      if (res.ok) {
        afficherToast("Navigateur ouvert : validez Google One Tap puis cliquez « Autoriser ».", "ok");
        setTimeout(chargerEtat, 2000);
        setTimeout(chargerEtat, 5000);
      } else {
        afficherToast(res.error || "Impossible d'ouvrir la connexion.", "err");
      }
    } finally {
      authBtn.disabled = false;
    }
  });
}

const logoutBtn = el("btn-auth-logout");
if (logoutBtn) {
  logoutBtn.addEventListener("click", async () => {
    logoutBtn.disabled = true;
    try {
      const res = await apiPost("/api/auth/logout", {});
      if (res.ok && res.config) {
        renderAuthState(res.config);
        afficherToast("Compte déconnecté et jeton révoqué.", "ok");
      } else {
        afficherToast(res.error || "Erreur lors de la déconnexion.", "err");
      }
      chargerEtat();
    } finally {
      logoutBtn.disabled = false;
    }
  });
}

const aideDlg = el("aide-dialog");
function ouvrirAide() {
  if (!aideDlg) return;
  if (typeof aideDlg.showModal === "function") {
    aideDlg.showModal();
  } else {
    aideDlg.setAttribute("open", "open");
  }
}
function fermerAide() {
  if (!aideDlg) return;
  if (typeof aideDlg.close === "function") {
    aideDlg.close();
  } else {
    aideDlg.removeAttribute("open");
  }
}
if (el("btn-aide")) el("btn-aide").addEventListener("click", ouvrirAide);
if (el("btn-aide-close")) el("btn-aide-close").addEventListener("click", fermerAide);
if (el("btn-aide-ok")) el("btn-aide-ok").addEventListener("click", fermerAide);
if (aideDlg) {
  aideDlg.addEventListener("click", (ev) => {
    if (ev.target === aideDlg) fermerAide();
  });
}

window.addEventListener("focus", chargerEtat);

const params = new URLSearchParams(window.location.search);
if (params.get("theme") === "dark" || params.get("theme") === "light") {
  document.documentElement.setAttribute("data-theme", params.get("theme"));
}

function renderHistorique(hist) {
  const weekEl = el("history-week");
  const listEl = el("history-list");
  if (!weekEl || !listEl) return;
  const h = hist || { week_minutes: 0, week_sessions: 0, recent: [] };
  const dur = h.week_minutes > 0 ? formaterMinutes(h.week_minutes) : "0 min";
  const nb = h.week_sessions || 0;
  weekEl.textContent = `${dur} · ${nb} sess. / 7 j`;

  listEl.textContent = "";
  const items = (h.recent || []).slice(0, 5);
  if (items.length === 0) {
    const li = document.createElement("li");
    li.className = "history-empty";
    li.textContent = "Aucune session enregistrée.";
    listEl.appendChild(li);
    return;
  }
  for (const s of items) {
    const li = document.createElement("li");
    const t = document.createElement("span");
    t.className = "h-title";
    t.textContent = s.title || s.key;
    t.title = t.textContent;
    const d = document.createElement("span");
    d.className = "h-dur";
    d.textContent = formaterMinutes(s.minutes);
    li.appendChild(t);
    li.appendChild(d);
    listEl.appendChild(li);
  }
}

async function verifierMiseAJour(forcer = false) {
  try {
    const resp = await fetch(forcer ? "/api/update/verifier" : "/api/update");
    const data = await resp.json();
    const info = el("info-maj");
    if (info && data) {
      if (!data.ok) info.textContent = "vérification impossible (hors ligne ?)";
      else if (data.update_available) info.textContent = `v${data.latest} disponible`;
      else info.textContent = `à jour (v${data.current})`;
    }
    if (forcer && data && data.ok && !data.update_available) {
      afficherToast(`Le Compagnon est à jour (v${data.current}).`, "ok");
    } else if (forcer && data && !data.ok) {
      afficherToast("Impossible de vérifier les mises à jour (connexion ?).", "err");
    }
    const banner = el("update-banner");
    if (banner && data && data.update_available && data.latest) {
      el("update-text").textContent = `Nouvelle version v${data.latest} disponible (actuelle : v${data.current}).`;
      el("update-link").href = data.url || "https://github.com/rogueh24/rogueh24-compagnon/releases/latest";
      const btnInst = el("btn-update-install");
      if (btnInst) {
        btnInst.hidden = !data.can_auto_update;
      }
      banner.hidden = false;
    }
  } catch (e) {
    // Vérification silencieuse : aucune erreur affichée hors ligne
  }
}

const btnUpdCheck = el("btn-update-check");
if (btnUpdCheck) {
  btnUpdCheck.addEventListener("click", async () => {
    btnUpdCheck.disabled = true;
    await verifierMiseAJour(true);
    btnUpdCheck.disabled = false;
    const banner = el("update-banner");
    if (banner && !banner.hidden) banner.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
}

const btnUpd = el("btn-update-install");
if (btnUpd) {
  btnUpd.addEventListener("click", async () => {
    btnUpd.disabled = true;
    afficherToast("Téléchargement et vérification SHA-256…", "ok");
    try {
      const res = await apiPost("/api/update/install", {});
      if (res.ok) {
        afficherToast("Mise à jour prête, redémarrage…", "ok");
      } else {
        afficherToast(res.error || "Échec de la mise à jour automatique.", "err");
        btnUpd.disabled = false;
      }
    } catch (e) {
      afficherToast("Erreur lors de la mise à jour.", "err");
      btnUpd.disabled = false;
    }
  });
}

chargerEtat();
verifierMiseAJour();
setInterval(chargerEtat, 5000);
