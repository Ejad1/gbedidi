// Socle commun : état, appels à l'API, suivi des tâches, lecteur, dessins, en-tête et navigation.
import { Player } from "./player.js";
export const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
export const S = { online: false, me: null, signup: false, cat: null, sys: null, voices: [], jobs: [], pid: null, proj: null, ui: {}, tour: 0, demande: {}, choix: {}, peaks: new Map(), suivi: null, frais: null };
export const P = new Player();

export const api = async (p, o = {}) => {
  if (o.json) o = { method: "POST", ...o, headers: { "Content-Type": "application/json" }, body: JSON.stringify(o.json) };
  let r; try { r = await fetch("/api" + p, o); } catch { throw new Error(S.online ? "Connexion perdue. Vérifiez votre réseau, puis réessayez." : "Le studio ne répond plus. Relancez-le, puis réessayez."); }
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && S.online && S.me && !p.startsWith("/auth")) { location.href = "/#/connexion"; location.reload(); return new Promise(() => {}); }
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Requête refusée : vérifiez les champs saisis."); return j;
};
export const toast = (m, e) => { const t = $("#toast"); t.textContent = m; t.className = "show" + (e ? " err" : ""); clearTimeout(toast.t); toast.t = setTimeout(() => t.className = "", e ? 9000 : 4200); };
export const guard = f => async (...a) => { try { return await f(...a); } catch (e) { console.error(e); toast(e.message, true); } };

/* ---------- mots ---------- */
export const NOTE = ["Do", "Do♯", "Ré", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "La♭", "La", "Si♭", "Si"], nn = m => NOTE[((Math.round(m) % 12) + 12) % 12] + " " + (Math.floor(Math.round(m) / 12) - 1);
export const NAME = { source: "Original", voix: "Voix isolée", nettoyee: "Nettoyée", amelioree: "Améliorée", convertie: "Convertie", retouche: "Retouchée", choeur: "Chœur", instrument: "Instrument", instrumental: "Instrumental", master: "Morceau final", acappella: "Voix seule", midi: "MIDI", arrangement: "Arrangement", essai: "Essai de version" };
export const INS = { piano: "Piano", clavier: "Clavier", orgue: "Orgue", guitare_acoustique: "Guitare acoustique", guitare_electrique: "Guitare électrique", guitare_jazz: "Guitare jazz", basse: "Basse", contrebasse: "Contrebasse", contrebasses: "Contrebasses", batterie: "Batterie", percussions: "Percussions africaines", cordes: "Cordes", nappe: "Nappe", choeur_synthe: "Chœur synthétique", flute: "Flûte", harpe: "Harpe", cor: "Cor", timbales: "Timbales", cuivres: "Cuivres", marimba: "Marimba", kalimba: "Kalimba" };
export const CHOIR = { doublage: "Doublage de la voix", tierce: "Une harmonie proche", duo: "Harmonies haute et basse", choeur_feminin: "Chœur féminin", choeur_masculin: "Chœur masculin", choeur_mixte: "Chœur mixte" };
export const OPS = { analyze: "Écoute", separate: "Séparation", clean: "Nettoyage", tune: "Interprétation", convert: "Changement de voix", choir: "Chœurs", accompany: "Accompagnement", mix: "Mixage", plan: "Création", dataset: "Préparation des enregistrements", train: "Entraînement", versions: "Comparaison des versions", edit: "Retouche", import: "Import" };
export const TYPES = { chant: "Chant seul", parole: "Voix parlée", chanson: "Chanson complète", musique: "Musique seule", autre: "Autre son" };
export const NIVEAU = { naturel: "Très légère", leger: "Douce", equilibre: "Équilibrée", prononce: "Précise" };
export const mm = t => `${String(Math.floor((t || 0) / 60)).padStart(2, "0")}:${String(Math.floor((t || 0) % 60)).padStart(2, "0")}`;
export const pct = x => Math.round(x * 100) + " %";
export const quand = t => { const s = Date.now() / 1e3 - t, j = Math.floor((new Date().setHours(0, 0, 0, 0) / 1e3 - t) / 86400) + 1; return s < 90 ? "à l'instant" : s < 3600 ? `il y a ${Math.round(s / 60)} min` : j <= 0 ? `il y a ${Math.round(s / 3600)} h` : j === 1 ? "hier" : j < 7 ? `il y a ${j} jours` : "le " + new Date(t * 1e3).toLocaleDateString("fr", { day: "numeric", month: "long", year: "numeric" }); };
// « Fm7 » -> « Fa m7 »
export const tonFr = s => String(s || "").replace(/^(Do|Ré|Mi|Fa|Sol|La|Si)b(?= |$)/, "$1♭").replace(/#/g, "♯");
export const accordFr = s => { const m = /^([A-G](?:b|#)?)(.*)$/.exec(s || ""); if (!m) return s || ""; const R = { C: "Do", D: "Ré", E: "Mi", F: "Fa", G: "Sol", A: "La", B: "Si" }; return R[m[1][0]] + (m[1][1] === "b" ? "♭" : m[1][1] === "#" ? "♯" : "") + (m[2] ? " " + m[2] : ""); };
export const pref = { get: () => { try { return { langues: ["Éwé"], glisses: true, ...JSON.parse(localStorage.prefs || "{}") }; } catch { return { langues: ["Éwé"], glisses: true }; } }, set: o => localStorage.prefs = JSON.stringify({ ...pref.get(), ...o }) };

/* ---------- icônes ---------- */
const I = { lire: '<path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/>', pause: '<path d="M8.5 6v12M15.5 6v12" stroke-width="3"/>', onde: '<path d="M4 10v4M8 6v12M12 9v6M16 4v16M20 10v4"/>', micro: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>', microoff: '<path d="m4 4 16 16M9 9v2a3 3 0 0 0 4.6 2.5M15 10.5V6a3 3 0 0 0-5.8-1M5.5 11.5a6.5 6.5 0 0 0 10.4 5.2M12 18v3"/>', etincelle: '<path d="M10 4.5 11.8 10l5.7 2-5.7 2L10 19.5 8.200 14l-5.700-2 5.700-2zM18.500 3.500v4M16.500 5.500h4"/>', note: '<circle cx="8" cy="17.500" r="2.800"/><path d="M10.800 17.500V4.500l6.700 2v4l-6.700-2"/>', groupe: '<circle cx="12" cy="8" r="2.700"/><path d="M6.500 18c0-3 2.400-5 5.500-5s5.500 2 5.500 5"/><circle cx="4.800" cy="10" r="1.800"/><circle cx="19.200" cy="10" r="1.800"/><path d="M2 16.500c0-1.800 1-3 2.700-3.200M22 16.500c0-1.800-1-3-2.700-3.200"/>', reglages: '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h7M15 17h5"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="13" cy="17" r="2"/>', voix: '<circle cx="10" cy="8" r="3.300"/><path d="M3.500 19.500c0-3.600 2.900-6 6.500-6s6.500 2.400 6.500 6M17 5.500a5 5 0 0 1 0 5M19.800 3.500a8.500 8.500 0 0 1 0 9"/>', personne: '<circle cx="12" cy="8.500" r="3.500"/><path d="M5 20c0-3.800 3.100-6.300 7-6.300s7 2.500 7 6.300"/>', historique: '<path d="M4 5v4.500h4.500M4.500 9.500a8 8 0 1 1-.6 4M12 8v4.500l3 2"/>', export: '<path d="M12 4v11M7.500 11 12 15.500 16.500 11M5 19.500h14"/>', fermer: '<path d="m6 6 12 12M18 6 6 18"/>', retour: '<path d="M19 12H5M11 6l-6 6 6 6"/>', suite: '<path d="M5 12h14M13 6l6 6-6 6"/>', plus: '<path d="M12 5v14M5 12h14"/>', cherche: '<circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/>', points: '<path d="M12 5.500v.01M12 12v.01M12 18.500v.01" stroke-width="3"/>', bas: '<path d="m6 9 6 6 6-6"/>', son: '<path d="M4 9.500v5h3.500L12 18.500v-13L7.500 9.500zM15.500 9a4.500 4.500 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11"/>', oeil: '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="3"/>', ok: '<circle cx="12" cy="12" r="9"/><path d="m8 12.500 2.700 2.700L16 9.500"/>', mail: '<rect x="3" y="5.500" width="18" height="13" rx="2.500"/><path d="m4 7.500 8 6 8-6"/>', horloge: '<circle cx="12" cy="12" r="8.500"/><path d="M12 7v5.500l3.500 2"/>', alerte: '<circle cx="12" cy="12" r="9"/><path d="M12 7.500v5M12 16v.01"/>', poubelle: '<path d="M5 7h14M10 7V4.500h4V7M7 7l.8 12.500h8.400L17 7"/>', sortie: '<path d="M10 4.500H5v15h5M14 8l4 4-4 4M18 12H9"/>', ordi: '<rect x="4" y="5" width="16" height="11" rx="2"/><path d="M2 19.500h20"/>', rec: '<circle cx="12" cy="12" r="6" fill="currentColor"/>', cle: '<circle cx="8" cy="15" r="4"/><path d="m11 12 8-8M16 7l3 3"/>' };
export const ic = (n, c = "") => `<svg class="ic ${c}" viewBox="0 0 24 24" aria-hidden="true">${I[n]}</svg>`;

/* ---------- projet ouvert ---------- */
export const VOICE = ["source", "voix", "nettoyee", "amelioree", "convertie", "retouche"], FIN = ["master", "acappella", "instrumental"], ECOUTE = ["master", "acappella", ...VOICE];
export const label = a => a.kind === "instrument" ? INS[a.label] || a.label : a.label;
export const A = id => S.proj?.assets.find(a => a.id === id), byKind = (...k) => (S.proj?.assets || []).filter(a => k.includes(a.kind));
export const source = () => byKind("source")[0], lead = () => A(S.ui.lead) || byKind(...VOICE).filter(a => a.kind !== "source").at(-1) || source(), arr = () => A(S.ui.arr) || byKind("arrangement").at(-1);
export const nature = () => source()?.meta.analysis?.nature?.type || "chant";
export const raw = a => a.kind === "source" ? a.id === source().id : a.op === "retouch" && !!A(a.parent) && raw(A(a.parent));      // l'original, ou l'original retouché à la main
export const actif = j => ["attente", "en cours"].includes(j.status), actifs = () => S.jobs.filter(j => j.project === S.pid && actif(j));
export async function ouvrir(id, neuf) {
  if (S.pid === id && S.proj && !neuf) return; const p = await api("/projects/" + id); if (S.pid !== id) { P.playing && P.pause(); P.pos = 0; S.zone = null; S.sel = null; S.chords = {}; S.arrData = null; }
  S.pid = id; S.proj = p; S.ui = p.state.ui || {}; S.ui.console ??= {}; for (const t of byKind("master").at(-1)?.params.tracks || []) { const { asset, ...k } = t; S.ui.console[asset] ??= k; }
  S.intent = await api(`/projects/${id}/intent`); S.sel ??= lead()?.id;
}
export const saveUI = () => { const id = S.pid; clearTimeout(saveUI.t); saveUI.t = setTimeout(() => S.pid === id && api("/projects/" + id, { method: "PATCH", json: { state: { ui: S.ui } } }).catch(() => {}), 400); };
export const finales = j => (j?.result?.assets || []).map(A).filter(a => a && ECOUTE.includes(a.kind));
export const versions = () => (S.proj?.jobs || []).filter(j => j.status === "terminée" && !["analyze", "versions"].includes(j.op) && finales(j).length);
// Résultat écouté par défaut : la version choisie dans l'historique, sinon la dernière produite.
export const resultat = () => A(S.ui.result) || finales(versions()[0]).at(-1) || byKind("master", "acappella").at(-1) || (lead()?.kind !== "source" ? lead() : null);
export const arrDe = a => { for (const t of a?.params.tracks || []) { const r = A(t.asset)?.meta.arrangement; if (r) return A(r); } return null; };
export const decalage = a => a && FIN.includes(a.kind) ? arrDe(a)?.meta.vocal_offset || 0 : 0;                // l'introduction musicale retarde la voix
// Base de l'assistant : l'original ou sa retouche manuelle ; une prise déjà travaillée dans le studio avancé si aucune demande n'a été faite.
export const base = () => { if (A(S.ui.base)) return A(S.ui.base); const l = lead(); if (!Object.keys(S.intent || {}).length && l && !raw(l)) { S.ui.base = l.id; saveUI(); return l; } return source(); };
export function adopter(j) {                                              // range dans la session ce qu'une tâche vient de produire
  const D = (j.result?.assets || []).map(A).filter(Boolean), v = D.filter(a => VOICE.includes(a.kind) && a.kind !== "source"), r = D.find(a => a.kind === "arrangement"), f = finales(j).at(-1);
  if (v.length) S.ui.lead = v.at(-1).id; if (r) { S.ui.arr = r.id; S.chords = {}; S.arrData = null; }
  for (const t of D.filter(a => a.op === "mixdown").at(-1)?.params.tracks || []) { const { asset, ...k } = t; if (Object.keys(k).length) S.ui.console[asset] = { ...(S.ui.console[asset] || {}), ...k }; }
  if (f && j.op !== "analyze") { S.ui.result = f.id; S.sel = f.id; } if (j.op === "edit" && D[0] && raw(D[0])) S.ui.base = D[0].id; if (D.length) saveUI();
}
export const demander = async o => { const r = await api(`/projects/${S.pid}/agent`, { json: { asset: base().id, llm: S.llm || null, execute: true, ...o } }); if (r.steps.length && o.execute !== false) { S.intent = r.state; poll(); } return r; };

/* ---------- tâches ---------- */
export async function poll() {
  clearTimeout(poll.t); let busy = false;
  try {
    const J = await api("/jobs"), prev = new Map(S.jobs.map(j => [j.id, j.status])); S.jobs = J; busy = J.some(actif); let fin = null;
    for (const j of J) if (prev.has(j.id) && prev.get(j.id) !== j.status && !actif(j)) {
      if (j.status === "erreur") toast(`${OPS[j.op]} : ${(j.error || "").split("\n")[0]}`, true); else if (j.status === "terminée" && j.op !== "analyze") toast(`${OPS[j.op]} : terminé${j.result?.cached ? ", déjà calculé" : ""}`);
      if (["dataset", "train"].includes(j.op)) { S.voices = await api("/voices"); S.formation?.(); }
      if (j.project === S.pid && S.proj && !fin) fin = j;
    }
    if (fin) { await ouvrir(S.pid, true); if (fin.status === "terminée") adopter(fin); S.frais?.(fin); }
    S.suivi?.(J);
  } catch (e) { console.error(e); }
  poll.t = setTimeout(poll, busy ? 1000 : 6000);
}
document.addEventListener("click", guard(async e => { const c = e.target.closest?.("[data-cancel]")?.dataset.cancel; if (c) { await api(`/jobs/${c}/cancel`, { method: "POST" }); toast("Annulé"); poll(); } }));
export function etape(j) {                                                 // message technique du moteur -> phrase simple
  const m = /^(\d+)\/(\d+) · (.*)$/.exec(j.message || ""), t = (m ? m[3] : j.message || "").toLowerCase(), D = [["nettoy", "Nous nettoyons la voix."], ["interpr", "Nous ajustons la justesse."], ["conversion", "Nous donnons le nouveau timbre."], ["voix", "Nous préparons la voix."], ["harmoni", "Les choristes entrent."], ["compos", "Nous composons l'accompagnement."], ["musical", "Nous écoutons la mélodie."], ["instrument", "Les instruments jouent."], ["sépar", "Nous séparons la voix des instruments."], ["mix", "Nous assemblons le tout."], ["master", "Dernière finition du son."], ["retouch", "Nous retouchons le son."], ["qualité", "Nous vérifions que les paroles sont intactes."], ["écoute", "Nous écoutons votre enregistrement."], ["analys", "Nous écoutons votre enregistrement."]];
  const s = (Date.now() / 1e3 - (j.started || Date.now() / 1e3)), reste = j.progress > .08 && s > 4 ? s / j.progress * (1 - j.progress) : null;
  return { phrase: j.status === "attente" ? "Votre création attend son tour." : (D.find(d => t.includes(d[0])) || [0, "Nous travaillons le son."])[1], ou: m ? `Étape ${m[1]} sur ${m[2]}` : "", reste: reste === null ? "" : reste < 45 ? "Encore moins d'une minute" : `Encore environ ${Math.round(reste / 60) || 1} min` };
}

/* ---------- dessins ---------- */
export const css = k => getComputedStyle(document.documentElement).getPropertyValue(k).trim();
export async function pics(id, n = 1200) { const k = id + n; if (!S.peaks.has(k)) S.peaks.set(k, api(`/assets/${id}/peaks?n=${n}`).catch(() => { S.peaks.delete(k); return null; })); return S.peaks.get(k); }
export function toile(cv) { const r = Math.min(2, devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight; if (!w) return null; if (cv.width !== Math.round(w * r) || cv.height !== Math.round(h * r)) { cv.width = Math.round(w * r); cv.height = Math.round(h * r); } const g = cv.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h); return { g, w, h }; }
export function barres(cv, pk, t = null, couleur = css("--primary")) {
  const o = toile(cv); if (!o || !pk) return; const { g, w, h } = o, pas = w < 500 ? 7 : 10, ep = w < 500 ? 3.500 : 4.500, n = Math.floor(w / pas), mx = Math.max(.02, ...pk), x0 = (w - (n - 1) * pas) / 2; g.lineCap = "round"; g.lineWidth = ep;
  for (let i = 0; i < n; i++) { let v = 0; for (let k = Math.floor(i / n * pk.length); k < Math.max(Math.floor(i / n * pk.length) + 1, (i + 1) / n * pk.length) && k < pk.length; k++) v = Math.max(v, pk[k]); const H = Math.max(.5, (v / mx) ** .85 * (h - ep - 4) / 2), x = x0 + i * pas; g.strokeStyle = couleur; g.globalAlpha = t === null || i / n <= t ? 1 : .5; g.beginPath(); g.moveTo(x, h / 2 - H); g.lineTo(x, h / 2 + H); g.stroke(); }
  g.globalAlpha = 1; if (t !== null) { g.strokeStyle = css("--secondary"); g.lineWidth = 2; g.beginPath(); g.moveTo(t * w, 0); g.lineTo(t * w, h); g.stroke(); }
}
// Portrait d'un son : des fils tendus sur son propre relief. Deux créations n'ont jamais la même image.
export function ruban(cv, pk, id = "", phase = 0) {
  const o = toile(cv); if (!o) return; const { g, w, h } = o; let s = 7; for (const c of id) s = (s * 31 + c.charCodeAt(0)) % 9973; const N = w < 140 ? 13 : 30, M = 72, mx = Math.max(.02, ...(pk || [1])), E = [];
  for (let i = 0; i <= M; i++) { let v = 0, n = 0; const c = i / M * ((pk?.length || 1) - 1), L = (pk?.length || 1) / 26; for (let k = Math.max(0, Math.floor(c - L)); k <= c + L && k < (pk?.length || 0); k++) { const p = Math.cos((k - c) / L * Math.PI / 2); v += pk[k] * p; n += p; } E.push(n ? v / n / mx : .35); }
  const m2 = Math.max(.05, ...E), a = 1.300 + s % 7 / 6, b = 2.100 + s % 11 / 5, G = g.createLinearGradient(0, 0, w, h * .4), inv = s % 2; G.addColorStop(0, inv ? "#78dec8" : "#a596f5"); G.addColorStop(.55, inv ? "#a596f5" : "#c3b8ff"); G.addColorStop(1, inv ? "#8b7be8" : "#78dec8");
  g.fillStyle = "#12142a"; g.fillRect(0, 0, w, h); g.strokeStyle = G; g.globalCompositeOperation = "lighter"; g.lineWidth = w < 140 ? .8 : 1.100;
  for (let k = 0; k < N; k++) { const u = k / (N - 1) * 2 - 1; g.globalAlpha = .16 + .5 * (1 - Math.abs(u)) ** 1.500; g.beginPath(); for (let i = 0; i <= M; i++) { const x = i / M, e = E[i] / m2, tw = Math.sin(x * Math.PI * b + s + phase + u * .9), y = h / 2 + Math.sin(x * Math.PI * 2 * a + s % 6 + phase * .6) * h * .17 + u * tw * e * h * .42; i ? g.lineTo(x * w, y) : g.moveTo(0, y); } g.stroke(); }
  g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
}
export const vignettes = r => $$("canvas[data-ruban]", r).forEach(async c => ruban(c, c.dataset.ruban ? await pics(c.dataset.ruban, 300) : null, c.dataset.graine || c.dataset.ruban));

/* ---------- écoute simple (extraits de voix, prises) ---------- */
const son = new Audio(); let bouton = null;
const repos = () => { if (bouton) { bouton.innerHTML = bouton.dataset.h; bouton.setAttribute("aria-pressed", "false"); bouton = null; } };
son.onended = repos; son.onerror = () => { if (bouton) { repos(); toast("Cet extrait n'est pas disponible.", true); } };
export function ecouter(b, url) { const meme = bouton === b; son.pause(); repos(); if (meme) return; P.playing && P.pause(); bouton = b; b.dataset.h = b.innerHTML; b.innerHTML = ic("pause") + (b.textContent.trim() ? "Arrêter" : ""); b.setAttribute("aria-pressed", "true"); son.src = url; son.play().catch(() => {}); }
export const taire = () => { son.pause(); repos(); };
export const extrait = v => v.kind === "base" && !v.meta.mix ? `sons/${v.id}.mp3` : `/api/voices/${v.id}/sample`;

/* ---------- cadre ---------- */
export const perime = t => t !== S.tour, aller = h => { if (location.hash === h) dispatchEvent(new HashChangeEvent("hashchange")); else location.hash = h; };
export const marque = (t = "Gbedidi") => `<a class="marque" href="#/" aria-label="Gbedidi, accueil"><img src="logo.svg" alt="">${t ? `<span>${t}</span>` : ""}</a>`;
export function entete(ici) {
  const L = [["creations", "Mes créations"], ["voix", "Mes voix"]]; $("#top").innerHTML = marque() + `<nav aria-label="Navigation principale">${L.map(([k, l]) => `<a href="#/${k}" ${k === ici ? 'aria-current="page"' : ""}>${l}</a>`).join("")}<a class="btn rond" href="#/compte" ${ici === "compte" ? 'aria-current="page"' : ""} aria-label="Compte et préférences">${ic("personne")}</a></nav>`;
}
export function page(html, titre) { $("#main").innerHTML = html; document.title = (titre ? titre + ", " : "") + "Gbedidi"; curseurs(); }
export const curseurs = (r = document) => $$("input[type=range]", r).forEach(i => { const f = () => i.style.setProperty("--v", (i.value - i.min) / (i.max - i.min) * 100 + "%"); f(); i.addEventListener("input", f); });
export function boite(html, titre) { const d = $("#dlg"); d.onclose = null; d.innerHTML = `<div class="rang entre" style="margin-bottom:18px;flex-wrap:nowrap"><h2 class="t-md">${titre}</h2><button class="rond nu" data-ferme aria-label="Fermer">${ic("fermer")}</button></div>${html}`; $("[data-ferme]", d).onclick = () => d.close(); if (!d.open) d.showModal(); curseurs(d); return d; }
export const confirmer = (titre, texte, oui) => new Promise(r => { const d = boite(`<p class="muted">${texte}</p><div class="rang" style="margin-top:24px"><button class="go" data-oui>${oui}</button><button class="haut" data-non>Annuler</button></div>`, titre); let v = false; $("[data-oui]", d).onclick = () => { v = true; d.close(); }; $("[data-non]", d).onclick = () => d.close(); d.onclose = () => r(v); });
export const saisir = (titre, valeur, oui) => new Promise(r => { const d = boite(`<form class="pile"><input name="v" maxlength="120" required aria-label="${titre}" value="${esc(valeur)}"><button class="go">${oui}</button></form>`, titre); let v = null; $("input", d).select(); $("form", d).onsubmit = e => { e.preventDefault(); v = $("input", d).value.trim(); d.close(); }; d.onclose = () => r(v); });
