// Démarrage et navigation. Chaque écran a son adresse : le bouton retour du navigateur fonctionne partout.
import { $, S, P, api, toast, poll, taire, aller, page, marque, actif } from "./base.js";
import { accueil, demande, plan, creation, espace, depot } from "./creer.js";
import { accords, notes } from "./affiner.js";
import { creations, voix } from "./bibliotheque.js";
import { studio, formation, systeme, toggle } from "./studio.js";
import { porte, compte } from "./compte.js";
import { presentation, installer } from "./site.js";
import { micro } from "./micro.js";

const PUBLIC = { decouvrir: presentation, installer, connexion: t => porte(t, "connexion"), inscription: t => porte(t, "inscription"), oubli: t => porte(t, "oubli") };
const PRIVE = { "": accueil, creations, voix, compte, micro, formation, etat: systeme }, PROJET = { "": espace, demande, plan, creation, accords, notes, studio };
let jeton = null, pret = false;
async function route() {
  const t = ++S.tour, [, a = "", b, c = ""] = location.hash.split("?")[0].split("/"); document.title = "Gbedidi, le studio de votre voix"; S.suivi = S.frais = S.formation = null; if (P.playing) P.pause(); taire(); if ($("#dlg").open) $("#dlg").close(); document.body.dataset.ecran = a || "accueil"; scrollTo(0, 0);
  try {
    if (jeton) { const [k, v] = jeton; jeton = null; return porte(t, k, v); }
    if (S.online && !S.me) return PUBLIC[a] ? await PUBLIC[a](t) : a ? aller("#/connexion") : await presentation(t);
    if (S.online && ["connexion", "inscription", "oubli"].includes(a)) return aller("#/");
    if (S.online && ["formation", "etat"].includes(a) || !S.online && ["connexion", "inscription", "oubli"].includes(a)) return aller("#/");
    if (a === "projet" && /^[0-9a-f]{12}$/.test(b || "") && PROJET[c]) return await PROJET[c](t, b);
    const f = PRIVE[a] || PUBLIC[a]; if (!f) return aller("#/"); await f(t);
  } catch (e) { console.error(e); if (t !== S.tour) return; $("#top").innerHTML = marque(); page(`<div class="milieu"><h1 class="t-xl">${/introuvable/i.test(e.message) ? "Cette page n'existe plus" : "Cet écran n'a pas pu s'ouvrir"}</h1><p class="lead"></p><a class="btn go big" href="#/creations">Mes créations</a></div>`); $("#main .lead").textContent = e.message; }
}
addEventListener("hashchange", () => { if (/^#(confirmer|motdepasse)=/.test(location.hash)) return location.reload(); if (!pret) return; route(); $("#main").focus({ preventScroll: true }); });
addEventListener("keydown", e => { if (e.code !== "Space" || /INPUT|TEXTAREA|SELECT|BUTTON|A|SUMMARY/.test(e.target.tagName) || $("#dlg").open) return; const b = $("#lire") || $("#play"); if (b) { e.preventDefault(); b.click(); } });
(async () => {
  const m = /^#(confirmer|motdepasse)=([\w-]+)/.exec(location.hash); if (m) { jeton = [m[1], m[2]]; history.replaceState(null, "", "/"); }                  // le jeton ne reste ni dans l'adresse ni dans l'historique
  try {
    const s = await api("/session"); Object.assign(S, { online: s.online, me: s.user, signup: s.signup, contact: s.contact }); document.body.classList.toggle("online", s.online); if (s.online) P.format = "flac";      // moitié moins à télécharger, sans perte
    if (!s.online || s.user) { [S.cat, S.voices, S.sys, S.jobs] = await Promise.all([api("/catalog"), api("/voices"), api("/system"), api("/jobs")]); depot(); poll(); }
    pret = true; await route();
  } catch (e) { console.error(e); page(`<div class="milieu"><h1 class="t-xl">Le studio ne répond pas</h1><p class="lead">Rechargez la page dans un instant.</p></div>`); toast(e.message, true); }
})();
