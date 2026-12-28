"use strict";
/* Onglet Carnets : captures et notes prises en jouant. Visible seulement si le compte écrit des tests. */
(() => {
  let carnets = [];
  let ouvert = "";
  let vue = "biblio";
  let dessin = "";
  let raccourcisLus = false;
  const brouillons = new Map(); // réponses en cours : l'écran se redessine pendant la frappe

  const creer = (balise, classe, texte) => {
    const n = document.createElement(balise);
    if (classe) n.className = classe;
    if (texte !== undefined) n.textContent = texte;
    return n;
  };
  const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;
  const poids = (o) => (o >= 1e9 ? `${(o / 1e9).toFixed(1).replace(".", ",")} Go` : `${Math.max(1, Math.round(o / 1e6))} Mo`);
  const image = (c, id, mini) => `/api/carnets/image?k=${encodeURIComponent(c.key)}&i=${id}${mini ? "&m=1" : ""}`;
  const duree = (m) => (m < 1 ? "0 min" : formaterMinutes(m));

  function montrer(v) {
    vue = v;
    el("vue-carnets").hidden = v !== "carnets";
    el("vue-biblio").hidden = v === "carnets";
    document.querySelector(".stats-grid").style.display = v === "carnets" ? "none" : "";
    el("free-panel").style.display = v === "carnets" ? "none" : "";
    el("soir-panel").style.display = v === "carnets" ? "none" : "";
    for (const b of el("onglets").querySelectorAll("button")) {
      const ici = b.dataset.vue === v;
      b.setAttribute("aria-pressed", String(ici));
      b.className = `btn ${ici ? "btn-pri" : "btn-sec"}`;
    }
    if (v === "carnets") lire();
  }

  function etats(c) {
    const boite = creer("div", "carnet-etats");
    const e = c.etat || {};
    const ajouter = (texte, lien) => {
      const n = creer(lien ? "a" : "span", lien ? "is-ok" : "", texte);
      if (lien) { n.href = lien; n.target = "_blank"; n.rel = "noopener noreferrer"; }
      boite.appendChild(n);
    };
    if (e.test === "publie") ajouter("Test publié", e.test_url);
    else ajouter(e.test === "brouillon" ? "Test en brouillon" : "Test à écrire");
    if ((c.questions || []).length) ajouter(pluriel(c.questions.length, "question"));
    if (e.short) ajouter("Short publié", e.short);
    else ajouter(c.no_short ? "Pas de short" : "Short à venir");
    return boite;
  }

  function carte(c) {
    const d = creer("div", `carnet${c.key === ouvert ? " is-on" : ""}`);
    const derniere = c.captures[c.captures.length - 1];
    const img = creer(derniere ? "img" : "span", derniere ? "" : "carnet-sans");
    if (derniere) { img.src = image(c, derniere.id, true); img.alt = ""; }
    const milieu = creer("div");
    const nom = creer("button", "carnet-nom", c.title);
    nom.type = "button";
    nom.title = c.title;
    nom.setAttribute("aria-expanded", String(c.key === ouvert));
    // Toute la carte ouvre le carnet, sauf ses autres boutons et ses liens.
    d.addEventListener("click", (ev) => {
      const b = ev.target.closest("button, a");
      if (b && b !== nom) return;
      ouvert = b && ouvert === c.key ? "" : c.key;
      rendre(true);
      if (b) [...el("carnets-liste").querySelectorAll(".carnet-nom")].find((x) => x.textContent === c.title)?.focus();
    });
    milieu.append(nom, creer("span", "carnet-meta", `${duree(c.minutes)}, ${pluriel(c.notes.length, "note")}, ${pluriel(c.captures.length, "capture")}`), etats(c));
    const droite = creer("div", "carnet-droite");
    const vider = creer("button", `btn btn-sm ${c.a_vider ? "btn-pri" : "btn-sec"}`, "Vider");
    vider.type = "button";
    vider.setAttribute("aria-label", `Vider ${c.title}`);
    vider.addEventListener("click", () => demanderVider(c));
    droite.append(creer("strong", "", poids(c.octets)), vider);
    d.append(img, milieu, droite);
    if (c.a_vider) d.appendChild(creer("div", "carnet-alerte", c.no_short || !(c.etat || {}).short ? "Test publié : vous pouvez vider." : "Test et short publiés : vous pouvez vider."));
    return d;
  }

  /* La partie est finie : ce que seul le joueur sait. Une réponse devient une note du carnet. */
  function questions(c) {
    const boite = creer("div", "questions");
    boite.appendChild(creer("h3", "", "Votre partie"));
    for (const x of c.questions) {
      const f = creer("form");
      const cap = c.captures.find((y) => y.play === x.play);
      if (cap) {
        const i = creer("img");
        i.src = image(c, cap.id, true);
        i.alt = "";
        f.appendChild(i);
      }
      const l = creer("label");
      const q = creer("span", "", x.q.replace(/ (?=[?!:;»])/g, "\u00a0").replace(/« /g, "«\u00a0"));
      q.append(" ", creer("small", "", duree(x.play)));
      const champ = creer("input");
      champ.type = "text";
      champ.maxLength = 400;
      champ.dataset.q = x.q;
      champ.value = brouillons.get(x.q) || "";
      l.append(q, champ);
      const b = creer("button", "btn btn-sec", "Garder");
      b.disabled = !champ.value.trim();
      champ.addEventListener("input", () => { brouillons.set(x.q, champ.value); b.disabled = !champ.value.trim(); });
      f.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        if (!champ.value.trim() || b.dataset.envoi) return;
        b.dataset.envoi = "1";
        const r = await apiPost("/api/carnets/repondre", { key: c.key, q: x.q, texte: champ.value });
        delete b.dataset.envoi;
        if (r.ok) brouillons.delete(x.q);
        if (!recevoir(r)) return;
        afficherToast("Réponse gardée dans vos notes.");
        const suivant = el("carnet-ouvert").querySelector(".questions input");
        if (suivant) suivant.focus();
      });
      f.append(l, b);
      boite.appendChild(f);
    }
    return boite;
  }

  function detail(c) {
    const a = el("carnet-ouvert");
    const enCours = document.activeElement && document.activeElement.dataset.q;
    a.hidden = !c;
    a.textContent = "";
    if (!c) return;
    const h = creer("h2", "", c.title);
    h.title = c.title;
    a.append(h, creer("span", "carnet-meta", `${duree(c.minutes)}, ${poids(c.octets)}`));
    if ((c.questions || []).length) a.appendChild(questions(c));
    // Notes et captures d'une même minute de jeu vont ensemble, du plus récent au plus ancien.
    const moments = new Map();
    for (const n of c.notes) (moments.get(n.play) || moments.set(n.play, { n: [], c: [] }).get(n.play)).n.push(n);
    for (const x of c.captures) (moments.get(x.play) || moments.set(x.play, { n: [], c: [] }).get(x.play)).c.push(x);
    const fil = creer("div", "fil");
    for (const [play, m] of [...moments].sort((x, y) => y[0] - x[0])) {
      const art = creer("article");
      const corps = creer("div");
      for (const n of m.n) {
        const p = creer("p", "", n.text);
        if (n.ia) p.appendChild(creer("em", "", "IA"));
        corps.appendChild(p);
      }
      if (m.c.length) {
        const vig = creer("div", "vig");
        for (const x of m.c) {
          const lien = creer("a");
          lien.href = image(c, x.id);
          lien.target = "_blank";
          const i = creer("img");
          i.src = image(c, x.id, true);
          i.alt = `Capture à ${duree(x.play)}`;
          i.loading = "lazy";
          lien.appendChild(i);
          vig.appendChild(lien);
        }
        corps.appendChild(vig);
      }
      art.append(creer("time", "", duree(play)), corps);
      fil.appendChild(art);
    }
    const pied = creer("div", "carnet-pied");
    const l = creer("label");
    const coche = creer("input");
    coche.type = "checkbox";
    coche.checked = Boolean(c.no_short);
    coche.addEventListener("change", async () => recevoir(await apiPost("/api/carnets/short", { key: c.key, no_short: coche.checked })));
    l.append(coche, "Pas de short");
    pied.appendChild(l);
    if ((c.etat || {}).test !== "publie") {
      const b = creer("button", "btn btn-pri", "Écrire le test");
      b.type = "button";
      b.addEventListener("click", async () => {
        b.disabled = true;
        afficherToast("Envoi du carnet au site…");
        const r = await apiPost("/api/carnets/ecrire", { key: c.key });
        b.disabled = false;
        afficherToast(r.ok ? "Le Studio s'ouvre dans votre navigateur." : r.error, r.ok ? "ok" : "err");
        lire();
      });
      pied.appendChild(b);
    }
    a.append(fil, pied);
    if (enCours) [...a.querySelectorAll("[data-q]")].find((x) => x.dataset.q === enCours)?.focus();
  }

  function rendre(forcer) {
    const cle = JSON.stringify([carnets, ouvert]);
    if (!forcer && cle === dessin) return; // rien de neuf : on garde le défilement et le focus
    dessin = cle;
    const total = carnets.reduce((s, c) => s + c.octets, 0);
    el("carnets-total").textContent = "";
    if (carnets.length) el("carnets-total").append(creer("b", "", poids(total)), " sur ce PC");
    const liste = el("carnets-liste");
    liste.textContent = "";
    if (!carnets.length) liste.appendChild(creer("div", "empty-msg", "Lancez un jeu : vos captures et vos notes arriveront ici."));
    for (const c of carnets) liste.appendChild(carte(c));
    detail(carnets.find((c) => c.key === ouvert));
    const n = carnets.filter((c) => c.a_vider).length;
    el("onglet-n").hidden = n === 0;
    el("onglet-n").textContent = String(n);
    el("onglet-n").title = "À vider";
  }

  function recevoir(r) {
    if (!r.ok) { afficherToast(r.error || "Erreur.", "err"); return false; }
    carnets = r.carnets || [];
    const err = el("carnets-erreur");
    err.textContent = r.erreur ? `Pas envoyé au site : ${r.erreur}` : "";
    err.hidden = !r.erreur;
    const ref = el("rac-refuses");
    ref.hidden = !(r.refuses || []).length;
    ref.textContent = `Déjà pris par un autre logiciel : ${(r.refuses || []).join(", ")}.`;
    const auto = dernierEtat && dernierEtat.config && dernierEtat.config.carnet_auto;
    if (auto && r.ia === false) el("carnets-aide").textContent = "L'IA du site ne répond pas (clé absente ou limite du jour) : captures gardées sans annotation.";
    const g = r.regard;
    const dernier = el("carnets-regard");
    dernier.hidden = !auto || !g;
    if (auto && g) {
      const dit = { gardée: "image gardée", écartée: "image écartée par l'IA", semblable: "même image que la précédente", plein: "60 images gardées, c'est le maximum", erreur: "échec" };
      dernier.textContent = `Dernier regard à ${new Date(g.at * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}, ${g.title} : ${dit[g.quoi] || g.quoi.replace(/^rien : /, "")}`.replace(/\.?$/, ".");
    }
    if (r.ouvrir) { ouvert = r.ouvrir; if (vue !== "carnets") montrer("carnets"); }
    rendre(false);
    return true;
  }

  async function lire() {
    try { recevoir(await (await fetch("/api/carnets")).json()); } catch (e) { /* le bandeau d'app.js le dit déjà */ }
  }

  function demanderVider(c) {
    el("vider-titre").textContent = `Vider ${c.title} ?`;
    el("vider-texte").textContent = `${pluriel(c.captures.length, "capture")} et ${pluriel(c.notes.length, "note")} (${poids(c.octets)}) vont dans la corbeille Windows.`;
    el("vider-oui").onclick = async () => {
      el("vider-dialog").close();
      if (recevoir(await apiPost("/api/carnets/vider", { key: c.key }))) afficherToast(`${c.title} : dans la corbeille.`);
    };
    el("vider-dialog").showModal();
  }

  document.addEventListener("etat", (ev) => {
    const cfg = ev.detail.config || {};
    el("onglets").hidden = !cfg.carnets_ok;
    el("active-carnet").hidden = !cfg.carnets_ok || !ev.detail.active_game;
    if (!cfg.carnets_ok) { if (vue === "carnets") montrer("biblio"); return; }
    for (const b of document.querySelectorAll("[data-auto]")) b.setAttribute("aria-checked", String(Boolean(b.dataset.auto) === Boolean(cfg.carnet_auto)));
    el("carnets-aide").textContent = cfg.carnet_auto
      ? "Jouez : l'IA regarde l'écran du jeu toutes les 3 minutes, garde les bonnes images et les annote. Vos raccourcis marchent aussi."
      : `En jeu : ${cfg.raccourci_capture} pour une capture, ${cfg.raccourci_note} pour une note.`;
    el("btn-capture").title = cfg.raccourci_capture;
    el("btn-note").title = cfg.raccourci_note;
    if (!raccourcisLus) {
      el("rac-capture").value = cfg.raccourci_capture;
      el("rac-note").value = cfg.raccourci_note;
      raccourcisLus = true;
    }
    lire();
  });

  for (const b of el("onglets").querySelectorAll("button")) b.addEventListener("click", () => montrer(b.dataset.vue));
  for (const b of document.querySelectorAll("[data-auto]")) {
    b.addEventListener("click", async () => { if (recevoir(await apiPost("/api/carnets/mode", { auto: Boolean(b.dataset.auto) }))) chargerEtat(); });
  }
  for (const [id, action] of [["btn-capture", "capture"], ["btn-note", "note"]]) {
    el(id).addEventListener("click", async () => {
      const r = await apiPost(`/api/carnets/${action}`);
      if (!r.ok) afficherToast(r.error, "err");
      lire();
    });
  }
  el("vider-non").addEventListener("click", () => el("vider-dialog").close());
  window.addEventListener("focus", () => { if (!el("onglets").hidden) lire(); });
  for (const id of ["rac-capture", "rac-note"]) {
    el(id).addEventListener("keydown", (ev) => {
      if (["Tab", "Escape"].includes(ev.key)) return;
      ev.preventDefault();
      const code = ev.code.replace(/^(Key|Digit)/, "");
      const touche = ev.code.startsWith("Key") ? ev.key.toUpperCase() : code;
      if (!/^([A-Z0-9]|F([1-9]|1[0-2]))$/.test(touche)) return;
      ev.target.value = [ev.ctrlKey && "Ctrl", ev.altKey && "Alt", ev.shiftKey && "Maj", touche].filter(Boolean).join("+");
    });
  }
  el("form-raccourcis").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (recevoir(await apiPost("/api/carnets/raccourcis", { capture: el("rac-capture").value, note: el("rac-note").value }))) {
      afficherToast("Raccourcis enregistrés.");
      chargerEtat();
    }
  });
})();
