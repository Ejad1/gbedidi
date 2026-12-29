"""Agent d'orchestration : phrase -> intention structurée -> plan d'opérations -> exécution vérifiée.

L'intention vient de règles (toujours disponibles) et, si Ollama tourne et que l'utilisateur l'active,
d'un petit LLM local. Le LLM ne fait que remplir l'intention : il ne choisit ni fichiers ni commandes."""
from __future__ import annotations
import json, re, unicodedata, urllib.request
from . import compose, harmony, store

DEFAULT = {"clean": True, "denoise": None, "tune": "leger", "vibrato": 1.0, "expression": 1.0, "voice": None, "gender": None, "strength": 1.0, "variants": 1,
           "choir": None, "style": None, "instruments": None, "bpm": None, "seed": 1, "console": {}, "separate": False, "semitones": None, "dereverb": None, "target": -14}

def norm(s): return "".join(c for c in unicodedata.normalize("NFD", s.lower().replace("œ", "oe").replace("’", "'")) if unicodedata.category(c) != "Mn")

STYLE = [("gospel_africain", r"gospel african|gospel d'?afrique|african gospel"), ("gospel_moderne", r"gospel"), ("worship", r"worship|louange|adoration"), ("acoustique", r"acousti"), ("jazz", r"jazz"),
         ("afrobeat", r"afro ?-?beat"), ("afropop", r"afro ?-?pop"), ("soul", r"\bsoul\b|r&b|rnb"), ("ballade", r"ballad"), ("orchestral", r"orchestr|symphon"), ("piano_solo", r"piano (solo|seul)|seulement (du |un |le )?piano"),
         ("traditionnel", r"tradition|agbadza|12/8")]
INST = {"piano": r"piano", "clavier": r"clavier|rhodes|synth", "orgue": r"orgue|organ|hammond", "guitare_acoustique": r"guitare (acoustique|seche|folk)|acoustic guitar", "guitare_electrique": r"guitare (electrique)?(?! ?(acoustique|seche|folk))|electric guitar",
        "basse": r"\bbasse?s?\b(?! continue)|\bbass\b", "batterie": r"batterie|drums?", "percussions": r"percu|djembe|tam-?tam|tambour|congas?", "cordes": r"cordes?|violons?|strings", "flute": r"flute", "kalimba": r"kalimba|sanza", "marimba": r"marimba|balafon", "cuivres": r"cuivres?|trompettes?|brass", "harpe": r"harpe|kora"}
CHOIR = [("choeur_feminin", r"(choeurs?|choristes?|choir) (de )?(femmes?|feminin)"), ("choeur_masculin", r"(choeurs?|choir) (d')?(hommes?|masculin)"), ("choeur_mixte", r"choeurs?|chorale|choir"), ("doublage", r"doublage|doubl(e|er) (la|ma) voix"), ("duo", r"harmoni(e|es|se|ser) vocal|harmonies|duo|deuxieme voix|seconde voix"), ("tierce", r"tierce")]
NEG = r"(?:sans|pas d[e']|pas l[ea']|enleve[rz]?|retire[rz]?|supprime[rz]?|coupe[rz]?|without|no)\s*(?:aucune?\s|l[ea]s?\s|l'|d[eu]s?\s|un[e]?\s|d')*"


def rules(text):
    """Extrait les seuls éléments mentionnés : utilisable aussi pour des retouches successives."""
    t = norm(text); d, why = {}, []
    neg = lambda rx: re.search(NEG + "(?:" + rx + ")", t)
    def put(k, v, w): d[k] = v; why.append(w)
    # justesse
    if re.search(r"\b(sans|pas de|ne) (?:[a-z']+ ){0,2}(corrig|correction)|\bne corrige", t) or neg("autotune"): put("tune", None, "aucune correction de justesse")
    elif re.search(r"corrig|justesse|fausses? notes?|autotune|correction|accorde", t):
        lv = "naturel" if re.search(r"naturellement|correction naturelle|tres legerement|a peine", t) else "leger" if re.search(r"leger|un peu|doucement|subtil", t) else \
             "prononce" if re.search(r"prononce|fort(ement)?|maximum|parfait|autotune|completement", t) else "equilibre"
        put("tune", lv, f"justesse : {lv}")
    # voix
    if re.search(r"(garde|conserve|garder|conserver)\w* (ma|sa|la) (propre )?voix|voix originale|sans changer (de|la|ma) voix", t): put("voice", None, "voix d'origine conservée"); d["gender"] = None
    else:
        for v in store.all("SELECT id,name,kind,meta FROM voices"):
            if len(v["name"]) > 2 and re.search(r"\b" + re.escape(norm(v["name"])) + r"\b", t): put("voice", v["id"], f"voix « {v['name']} »"); break
        if "voice" not in d:
            vt = re.sub(r"(choeurs?|choristes?|choir)( de| d')? ?\w+", "", t)
            if re.search(r"(voix|chanteu\w+|timbre|version)[^,.;]{0,25}(feminin|femme|femelle)|chanteuse|female|woman'?s? voice|feminis", vt): put("gender", "femme", "voix féminine")
            elif re.search(r"(voix|timbre|version)[^,.;]{0,25}(masculin|homme|male\b)|\b(male|man'?s?) voice|masculinis", vt): put("gender", "homme", "voix masculine")
    m = re.search(r"(\d|deux|trois|quatre|cinq|plusieurs)\s+(variantes?|versions?|interpretations?|propositions?)", t)
    if m: n = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "plusieurs": 3}.get(m[1]) or int(m[1]); put("variants", max(1, min(5, n)), f"{n} variantes")
    m = re.search(r"(\d{1,3}) ?% ?(de )?(conversion|force|timbre)|(conversion|force)\D{0,8}(\d{1,3}) ?%", t)
    if m: put("strength", min(100, int(m[1] or m[5])) / 100, "force de conversion")
    m = re.search(r"([+-]?\d+) demi-?tons?", t)
    if m: s = int(m[1]) * (-1 if re.search(r"baiss|descend|plus grave", t) and not m[1].startswith("-") else 1); put("semitones", s, f"transposition {s:+d}")
    # nettoyage
    if neg("nettoy|debruit|bruit") and not re.search(r"(enleve|retire|supprime|sans)\w* .{0,6}bruit", t): put("clean", False, "sans nettoyage")
    elif re.search(r"nettoi|nettoy|bruit|whatsapp|ameliore|restaur", t): put("clean", True, "nettoyage")
    if re.search(r"(beaucoup|fort|tres).{0,12}bruit", t): d["denoise"] = .8
    if re.search(r"reverb\w*|echo", t) and re.search(r"(reduire|reduis|enleve|retire|moins|supprime|sans)[^,.;]{0,20}(reverb|echo)", t): put("dereverb", .5, "réduction de réverbération")
    if re.search(r"(isole|extrai|separe)\w* .{0,12}(voix|chant|instrument)", t): put("separate", True, "séparation voix / instruments")
    if re.search(r"vibrato", t):
        v = 0.3 if re.search(r"(sans|moins|reduis|reduire|enleve)[^,.;]{0,12}vibrato", t) else 1.5; put("vibrato", v, "vibrato réduit" if v < 1 else "vibrato accentué")
    if re.search(r"(plus|davantage)[^,.;]{0,15}(expressi|emotion|nuance)", t): put("expression", 1.3, "plus d'expressivité")
    # choeurs
    for k, rx in CHOIR:
        if re.search(rx, t): put("choir", None if neg(rx) else k, "sans chœurs" if neg(rx) else f"chœurs : {k}"); break
    # accompagnement
    if re.search(r"a ?cap+el+a|" + NEG + r"(accompagnement|instrument|musique)", t): put("style", None, "a cappella"); d["instruments"] = None
    else:
        for k, rx in STYLE:
            if re.search(rx, t):
                if k == "gospel_moderne" and re.search(r"\bewe\b|\bmina\b|kabye|africain|togo|benin|ghana", t) and "moderne" not in t: k = "gospel_africain"
                put("style", k, f"style {compose.STYLES[k]['label']}"); break
        if "style" not in d and re.search(r"accompagn|instrumental|arrangement|orchestr|backing|musique", t) and not re.search(r"separe|isole", t): put("style", "?", "accompagnement")
        plus = [k for k, rx in INST.items() if re.search(rx, t) and not neg(rx)]; minus = [k for k, rx in INST.items() if neg(rx)]
        loud = {k: (3 if re.search(r"(plus (de |d'|fort\w* )?(la |le |les )?|monte[rz]? (la |le |les )?|augmente[rz]? (la |le |les )?)(" + INST[k] + ")", t) else -4 if re.search(r"(moins (de |d'|fort\w* )?(la |le |les )?|baisse[rz]? (la |le |les )?|diminue[rz]? (la |le |les )?)(" + INST[k] + ")", t) else 0) for k in INST}
        gains = {k: g for k, g in loud.items() if g}
        if gains: put("gains", gains, "niveaux : " + ", ".join(f"{k} {g:+d} dB" for k, g in gains.items()))
        plus = [k for k in plus if k not in gains]
        if d.get("style") == "piano_solo": plus = []
        add = bool(re.search(r"ajoute|rajoute|en plus|aussi", t)) and "style" not in d
        if plus: put("add" if add else "only", plus, ("ajout : " if add else "instruments : ") + ", ".join(plus))
        if minus: put("remove", minus, "sans " + ", ".join(minus))
    m = re.search(r"(\d{2,3}) ?bpm", t)
    if m: put("bpm", int(m[1]), f"tempo {m[1]}")
    if re.search(r"autre (accompagnement|arrangement|proposition|version)|differen(t|te) (accompagnement|arrangement)|recompose", t): put("reroll", True, "nouvelle composition")
    return d, why


FIELDS = {"gender": ["femme", "homme"], "tune": ["naturel", "leger", "equilibre", "prononce"], "style": [*compose.STYLES], "only": list(INST), "remove": list(INST), "choir": [*harmony.PRESETS]}
SCHEMA = {"type": "object", "properties": {"changes": {"type": "array", "maxItems": 6, "items": {"anyOf": [
    {"type": "object", "properties": {"quote": {"type": "string"}, "field": {"const": f}, "value": {"enum": v}}, "required": ["quote", "field", "value"]} for f, v in FIELDS.items()]}}}, "required": ["changes"]}


def llm_available():
    try: return [m["name"] for m in json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5))["models"] if "embed" not in m["name"]]
    except Exception: return []


def llm(text, model, timeout=120):
    """Demande au LLM local les changements voulus, chacun justifié par une citation exacte de la phrase."""
    sysm = ("Tu lis une demande de production musicale et tu listes les changements demandés. Pour chacun : quote = les mots exacts copiés de la demande, field, value. "
            "Aucun mot de la demande ne parle du sujet : n'ajoute rien. Une liste vide est une bonne réponse.\n"
            "gender : voix chantée souhaitée. tune : force de la correction de justesse. style : style d'accompagnement. only : instrument cité. remove : instrument à enlever. choir : choeurs ou harmonies.\n"
            "Exemple. Demande : une voix d'homme sur du jazz sans piano. Réponse : "
            '{"changes":[{"quote":"voix d\'homme","field":"gender","value":"homme"},{"quote":"jazz","field":"style","value":"jazz"},{"quote":"sans piano","field":"remove","value":"piano"}]}')
    b = json.dumps({"model": model, "stream": False, "think": False, "format": SCHEMA, "keep_alive": 0, "options": {"temperature": 0, "num_ctx": 2048},
                    "messages": [{"role": "system", "content": sysm}, {"role": "user", "content": "Demande : " + text}]}).encode()
    r = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/chat", b, {"Content-Type": "application/json"}), timeout=timeout))
    return grounded(text, json.loads(r["message"]["content"]).get("changes", []))


def grounded(text, changes):
    """Un petit LLM invente volontiers : on ne garde que ce qui cite la demande, une citation ne servant qu'une fois."""
    t, used, out = norm(text), set(), {}
    for c in changes:
        q, f, v = norm(str(c.get("quote", ""))).strip(" .,;!?'\""), c.get("field"), c.get("value")
        if len(q) < 3 or q not in t or q in used or v not in FIELDS.get(f, []): continue
        used.add(q)
        if f in ("only", "remove"): v in out.get(f, []) or out.setdefault(f, []).append(v)
        else: out.setdefault(f, v)
    return out


def merge(state, d):
    """Applique une retouche à l'intention courante : seul ce qui est mentionné change."""
    s = {**DEFAULT, **state, "console": dict(state.get("console", {}))}
    for k in DEFAULT:
        if k in d and k not in ("console",): s[k] = d[k]
    if d.get("gender"): s["voice"] = None
    if d.get("voice"): s["gender"] = None
    if d.get("style") == "?": s["style"] = state.get("style") or "gospel_africain"
    if d.get("style") not in (None, "?") and "only" not in d: s["instruments"] = None
    if (d.get("only") or d.get("add")) and "style" not in d and not s["style"]: s["style"] = "acoustique"
    if s["style"]:
        cur = s["instruments"] or list(compose.STYLES[s["style"]]["tracks"])
        if d.get("only"): cur = d["only"]
        if d.get("add"): cur = cur + [i for i in d["add"] if i not in cur]
        if d.get("remove"): cur = [i for i in cur if i not in d["remove"]] or cur
        s["instruments"] = None if cur == list(compose.STYLES[s["style"]]["tracks"]) else cur
    for k, g in d.get("gains", {}).items(): c = dict(s["console"].get(k, {})); c["delta"] = c.get("delta", 0) + g; s["console"][k] = c
    if d.get("reroll"): s["seed"] = s["seed"] + 1
    return s


def pick_voice(gender, analysis):
    """Meilleure voix locale du genre demandé : la mieux notée au catalogue pour la fidélité phonétique."""
    V = [v for v in store.all("SELECT * FROM voices") if v["meta"].get("gender") == gender]
    if not V: raise ValueError(f"Aucune voix « {gender} » dans la bibliothèque.")
    own = [v for v in V if v["kind"] == "personnalise"]
    return max(own or V, key=lambda v: v["meta"].get("score", 0))


def build(state, source, an=None, adv=None):
    """Intention -> plan. Les opérations inchangées sortent du cache."""
    S, cur = [], source; adv = adv or {}
    if state["separate"] or adv.get("separate"): S.append({"op": "separate", "as": "sep", "params": {"asset": cur}}); cur = "$sep.voix"
    if state["clean"]:
        S.append({"op": "clean", "as": "clean", "params": {"asset": cur, "denoise_amt": state["denoise"] if state["denoise"] is not None else adv.get("denoise", .5),
                  "dereverb_amt": state["dereverb"] if state["dereverb"] is not None else adv.get("dereverb", 0), "restore": adv.get("restore", 0)}}); cur = "$clean"
    if state["tune"] or state["style"]:            # même sans correction, un accompagnement exige une référence stable
        p = {"asset": cur, "level": state["tune"] or "naturel", "vibrato": state["vibrato"], "expression": state["expression"], "retune_to_440": bool(state["style"])}
        if not state["tune"]: p.update(correction=0, stability=0, dynamics=0, rhythm=0)
        S.append({"op": "tune", "as": "tune", "params": p}); cur = "$tune"
    v = state["voice"] or (pick_voice(state["gender"], an)["id"] if state["gender"] else None); dry = cur
    if v: S.append({"op": "convert", "as": "voice", "params": {"asset": cur, "voice": v, "strength": state["strength"], "variants": state["variants"], "semitones": state["semitones"]}}); cur = "$voice"
    tracks = [cur]
    if state["style"]:
        S.append({"op": "accompany", "as": "music", "params": {"asset": cur, "style": state["style"], "instruments": state["instruments"], "bpm": state["bpm"], "seed": state["seed"]}})
    if state["choir"]:
        p = {"asset": cur, "preset": state["choir"]}
        if state["style"]: p["arrangement"] = "$music.arrangement"
        S.append({"op": "choir", "as": "choir", "params": p})
    base = [cur] + (["$choir.tracks"] if state["choir"] else []); con = {}
    for k, c in state["console"].items(): con[k] = {"gain": compose.GM[k][2] + c["delta"]} if k in compose.GM else {}
    S.append({"op": "mix", "as": "acappella", "params": {"tracks": base, "label": "A cappella améliorée"}})
    if state["style"]:
        n = state["variants"] if v else 1
        S.append({"op": "mix", "as": "master", "params": {"tracks": base + ["$music.tracks"], "console": con, "target": state["target"], "label": "Morceau masterisé"}})
    return S


def interpret(pid, text, source, model=None):
    """Retourne {intent, state, steps, summary, engine}. N'exécute rien."""
    d, why = rules(text); eng = "règles"
    if model:
        try:
            l = llm(text, model); eng = f"règles + {model}"
            for k, v in l.items():                 # les règles, déterministes, priment en cas de conflit
                if k not in d and not (k in ("only", "remove") and ("only" in d or "add" in d or "remove" in d)): d[k] = v; why.append(f"{k} : {v} (LLM)")
        except Exception as e: why.append(f"LLM indisponible ({type(e).__name__}) : règles seules")
    if not d: return {"intent": {}, "steps": [], "summary": [], "engine": eng}
    P = store.project(pid); state = merge(P["state"].get("intent", {}), d); a = store.asset(source); an = a["meta"].get("analysis")
    return {"intent": d, "state": state, "steps": build(state, source, an, (an or {}).get("suggested")), "summary": why, "engine": eng}
