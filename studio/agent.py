"""Agent d'orchestration : phrase -> intention structurée -> plan d'opérations -> exécution vérifiée.

L'intention vient de règles (toujours disponibles) et, si Ollama tourne et que l'utilisateur l'active,
d'un petit LLM local. Le LLM ne fait que remplir l'intention : il ne choisit ni fichiers ni commandes."""
from __future__ import annotations
import json, re, unicodedata, urllib.request
from . import compose, harmony, store

DEFAULT = {"clean": True, "denoise": None, "tune": "leger", "vibrato": 1.0, "expression": 1.0, "voice": None, "gender": None, "strength": 1.0, "variants": 1,
           "choir": None, "style": None, "instruments": None, "bpm": None, "seed": 1, "console": {}, "separate": False, "semitones": None, "dereverb": None, "target": -14, "edits": [], "presence": 0, "chords": None, "notes": None}

def norm(s): return "".join(c for c in unicodedata.normalize("NFD", s.lower().replace("œ", "oe").replace("’", "'")) if unicodedata.category(c) != "Mn")

STYLE = [("gospel_africain", r"gospel african|gospel d'?afrique|african gospel"), ("gospel_moderne", r"gospel"), ("worship", r"worship|louange|adoration"), ("acoustique", r"acousti"), ("jazz", r"jazz"),
         ("afrobeat", r"afro ?-?beat"), ("afropop", r"afro ?-?pop"), ("soul", r"\bsoul\b|r&b|rnb"), ("ballade", r"ballad"), ("orchestral", r"orchestr|symphon"), ("piano_solo", r"piano (solo|seul)|seulement (du |un |le )?piano"),
         ("traditionnel", r"tradition|agbadza|12/8")]
INST = {"piano": r"piano", "clavier": r"clavier|rhodes|synth", "orgue": r"orgue|organ|hammond", "guitare_acoustique": r"guitare (acoustique|seche|folk)|acoustic guitar", "guitare_electrique": r"guitare (electrique)?(?! ?(acoustique|seche|folk))|electric guitar",
        "basse": r"\bbasse?s?\b(?! continue)|\bbass\b", "batterie": r"batterie|drums?", "percussions": r"percu|djembe|tam-?tam|tambour|congas?", "cordes": r"cordes?|violons?|strings", "flute": r"flute", "kalimba": r"kalimba|sanza", "marimba": r"marimba|balafon", "cuivres": r"cuivres?|trompettes?|brass", "harpe": r"harpe|kora"}
CHOIR = [("choeur_feminin", r"(choeurs?|choristes?|choir) (de )?(femmes?|feminin)"), ("choeur_masculin", r"(choeurs?|choir) (d')?(hommes?|masculin)"), ("choeur_mixte", r"choeurs?|chorale|choir"), ("doublage", r"doublage|doubl(e|er) (la|ma) voix"), ("duo", r"harmoni(e|es|se|ser) vocal|harmonies|duo|deuxieme voix|seconde voix"), ("tierce", r"tierce")]
NEG = r"(?:sans|pas d[e']|pas l[ea']|enleve[rz]?|retire[rz]?|supprime[rz]?|coupe[rz]?|without|no)\s*(?:aucune?\s|l[ea]s?\s|l'|d[eu]s?\s|un[e]?\s|d')*"


def seconds(s):
    """« 1 min 20 », « 1:20 », « 80 s », « 10 premières secondes » -> secondes."""
    m = re.fullmatch(r"\s*(?:(\d+)\s*(?:min\w*|m|:)\s*)?(\d+(?:[.,]\d+)?)?\s*(?:s|sec\w*)?\s*", s or "")
    return None if not m or not (m[1] or m[2]) else int(m[1] or 0) * 60 + float((m[2] or "0").replace(",", "."))


T_ = r"(\d+ ?(?:min\w*|:) ?\d*(?:[.,]\d+)?|\d+(?:[.,]\d+)?) ?(?:s\b|sec\w*)?"
def edits(t):
    """Retouches de montage demandées en clair, dans l'ordre d'application."""
    E, why = [], []
    def add(w, **s): E.append(s); why.append(w)
    CUT = r"\b(?:coupe|enleve|retire|supprime|efface)\w*"
    num = lambda x: float(x.replace(",", "."))
    m = re.search(CUT + r"[^,.;]{0,20}?(?:de|entre) " + T_ + r" ?(?:a|et|jusqu'a) " + T_, t)
    if m and (b := seconds(m[2])) and (a := seconds(m[1])) is not None and b > a: add(f"coupe de {a:g} à {b:g} s", do="couper", start=a, end=b)
    m = re.search(r"\b(?:garde|conserve|extrai)\w*[^,.;]{0,20}?(?:de|entre) " + T_ + r" ?(?:a|et|jusqu'a) " + T_, t)
    if m and (b := seconds(m[2])) and (a := seconds(m[1])) is not None and b > a: add(f"garde de {a:g} à {b:g} s", do="garder", start=a, end=b)
    m = re.search(CUT + r"[^,.;]{0,8}?(\d+(?:[.,]\d+)?) premieres? sec", t)
    if m: add(f"coupe les {m[1]} premières secondes", do="couper", start=0, end=num(m[1]))
    m = re.search(CUT + r"[^,.;]{0,8}?(\d+(?:[.,]\d+)?) dernieres? sec", t)
    if m: add(f"coupe les {m[1]} dernières secondes", do="couper", last=num(m[1]))
    if re.search(r"(?:enleve|supprime|retire|coupe|raccourci|reduis)\w* (?:tous )?(?:les |ces )?(?:silences?|blancs?|pauses?)", t): add("silences raccourcis", do="silences", min=.6, keep=.25)
    m = re.search(r"\b(accelere|ralenti)\w*[^,.;]{0,30}?(\d{1,2}) ?%", t)
    if m: k = 1 + (1 if m[1] == "accelere" else -1) * int(m[2]) / 100; add(f"vitesse × {k:.2f}", do="vitesse", factor=max(.5, min(2, k)))
    elif (m := re.search(r"\b(accelere|ralenti)\w*|plus (rapide|vite|lent)", t)): k = 1.1 if (m[1] == "accelere" or m[2] in ("rapide", "vite")) else .9; add(f"vitesse × {k}", do="vitesse", factor=k)
    m = re.search(r"\b(?:monte|augmente|baisse|diminue)\w* (?:le (?:volume|son) )?(?:de )?(\d{1,2}) ?db|([+-]\d{1,2}) ?db", t)
    if m: v = int(m[1] or m[2]) * (-1 if m[1] and re.search(r"baisse|diminue", t) else 1); add(f"volume {v:+d} dB", do="volume", db=v)
    if re.search(r"fondu", t):
        o = re.search(r"fondu\w* (?:de |a la |en )?(?:fin|sortie|fermeture)|fade ?out", t); i = re.search(r"fondu\w* (?:de |d'|au |en )?(?:debut|entree|ouverture)|fade ?in", t)
        if i or not o: add("fondu d'entrée", do="fondu_entree", seconds=2)
        if o or not i: add("fondu de sortie", do="fondu_sortie", seconds=3)
    if re.search(r"(ajoute|mets|rajoute|avec)\w* [^,.;]{0,12}reverb", t): add("réverbération", do="reverbe", amount=.35)
    if re.search(r"(ajoute|mets|rajoute|avec)\w* [^,.;]{0,12}echo", t): add("écho", do="echo", amount=.4)
    if re.search(r"a l'envers|inverse le son", t): add("lecture inversée", do="inverser")
    if re.search(r"effet telephone|voix (?:de |au )telephone", t): add("effet téléphone", do="telephone")
    if re.search(r"plus de (basses|graves)", t): add("graves renforcés", do="egaliser", low=4)
    if re.search(r"moins de (basses frequences|graves)", t): add("graves réduits", do="egaliser", low=-4)
    if re.search(r"plus d'aigus|plus brillant", t): add("aigus renforcés", do="egaliser", high=3)
    if re.search(r"moins d'aigus|plus (doux a l'oreille|mat)", t): add("aigus réduits", do="egaliser", high=-3)
    return E, why


def rules(text, owner="local"):
    """Extrait les seuls éléments mentionnés : utilisable aussi pour des retouches successives."""
    t = norm(text); d, why = {}, []
    ed, ew = edits(t)
    if ed: d["edits"] = ed; why += ew
    if re.search(r"annule (la |les )?(derniere )?(retouche|coupe|modification)", t): d["undo"] = True; why.append("dernière retouche annulée")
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
        for v in store.voices_of(owner):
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
    if re.search(r"(voix|chant|timbre)[^,.;]{0,14}(plus |tres )?(douce?|calme|apaise)\b", t): d.update(expression=.7, vibrato=.75); why.append("voix adoucie")
    # place de la musique
    m = re.search(r"(baisse|diminue|redui|moins fort|monte|augmente|plus fort|renforce)[^,.;]{0,24}(la musique|l'accompagnement|l'instrumental|la musique de fond)|(la musique|l'accompagnement|l'instrumental) (moins|plus) (fort|presente?)", t)
    if m: up = bool(re.match(r"monte|augmente|plus fort|renforce", m[1] or m[4])); put("louder", 3 if up else -3, "musique plus présente" if up else "musique plus discrète")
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
        if "style" not in d and "louder" not in d and re.search(r"accompagn|instrumental|arrangement|orchestr|backing|musique", t) and not re.search(r"separe|isole|(garde|conserve|laisse)\w* (la |le |l'|cette )?(musique|instrumental|accompagnement)", t): put("style", "?", "accompagnement")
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
        if k in d and k not in ("console", "edits"): s[k] = d[k]
    s["edits"] = (list(s.get("edits") or [])[:-1] if d.get("undo") else list(s.get("edits") or [])) + d.get("edits", [])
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
    if d.get("louder"): s["presence"] = max(-12, min(12, s["presence"] + d["louder"]))
    if d.get("reroll"): s["seed"] = s["seed"] + 1
    if d.get("reroll") or d.get("bpm") or d.get("edits") or d.get("undo"): s["chords"] = None        # la grille ne correspond plus aux mesures
    if d.get("edits") or d.get("undo"): s["notes"] = None                                              # les instants ont bougé
    return s


def choose(s, c, before=()):
    """Choix explicites faits à l'écran (déjà validés par schemas.Choices) : ils priment sur la phrase."""
    s, c = dict(s), dict(c)
    if c.pop("keep_edits", True) is False: s["edits"] = list(before)
    if c.pop("reroll", False): s["seed"], s["chords"] = s["seed"] + 1, None
    if "style" in c and c["style"] != s["style"] and "instruments" not in c: s["instruments"] = None
    if "bpm" in c and c["bpm"] != s["bpm"] and "chords" not in c: s["chords"] = None
    if c.get("voice"): s["gender"] = None
    if "gender" in c: s["voice"] = None
    s.update({k: v for k, v in c.items() if v is not None or k in ("tune", "voice", "gender", "choir", "style", "instruments", "bpm", "semitones", "denoise", "dereverb", "chords", "notes")})
    return s


def pick_voice(gender, owner="local"):
    """Meilleure voix locale du genre demandé : la mieux notée au catalogue pour la fidélité phonétique."""
    V = [v for v in store.voices_of(owner) if v["meta"].get("gender") == gender]
    if not V: raise ValueError(f"Aucune voix « {gender} » dans la bibliothèque.")
    own = [v for v in V if v["kind"] == "personnalise"]
    return max(own or V, key=lambda v: v["meta"].get("score", 0))


def build(state, source, an=None, adv=None, owner="local", typ="chant"):
    """Intention -> plan. Les opérations inchangées sortent du cache."""
    S, cur, bed = [], source, []; adv = adv or {}; E = []; left = (an or {}).get("duration", 0)
    for e in state.get("edits", []):               # « les 3 dernières secondes » : résolu avec la durée connue
        e = dict(e); k = e.pop("last", None)
        if k: e["start"] = max(0, left - k)
        if e["do"] == "couper": left -= (e.get("end") or left) - e["start"]
        elif e["do"] == "garder": left = e["end"] - e["start"]
        elif e["do"] == "vitesse": left /= e["factor"]
        E.append(e)
    if E: S.append({"op": "edit", "as": "retouche", "params": {"asset": cur, "steps": E}}); cur = "$retouche"
    if state["semitones"] and (typ in ("musique", "chanson", "autre") or not (state["voice"] or state["gender"] or state["tune"])):      # chanson : la voix ET la musique montent ensemble
        S.append({"op": "edit", "as": "hauteur", "params": {"asset": cur, "steps": [{"do": "hauteur", "semitones": max(-12, min(12, state["semitones"]))}]}}); cur = "$hauteur"; state = {**state, "semitones": None}
    if typ in ("musique", "autre"):
        if not S: raise ValueError("Cet enregistrement ne contient pas de voix : demandez une retouche (couper, vitesse, hauteur, écho, fondu…).")
        return S
    voice_work = state["clean"] or state["tune"] or state["voice"] or state["gender"] or state["style"] or state["choir"] or state["separate"] or state["notes"]
    if not voice_work: return S
    if state["separate"] or typ == "chanson" or adv.get("separate"):
        S.append({"op": "separate", "as": "sep", "params": {"asset": cur}}); cur = "$sep.voix"
        if not state["style"]: bed = ["$sep.instrumental"]           # la musique d'origine accompagne la voix retravaillée
    if state["clean"]:
        S.append({"op": "clean", "as": "clean", "params": {"asset": cur, "denoise_amt": state["denoise"] if state["denoise"] is not None else adv.get("denoise", .5),
                  "dereverb_amt": state["dereverb"] if state["dereverb"] is not None else adv.get("dereverb", 0), "restore": adv.get("restore", 0)}}); cur = "$clean"
    if (state["tune"] and typ != "parole") or state["style"] or state["notes"]:            # même sans correction, un accompagnement exige une référence stable
        p = {"asset": cur, "level": state["tune"] or "naturel", "vibrato": state["vibrato"], "expression": state["expression"], "retune_to_440": bool(state["style"])}
        if not state["tune"]: p.update(correction=0, stability=0, dynamics=0, rhythm=0)
        if state["notes"]: p["pitch_at"] = state["notes"]
        S.append({"op": "tune", "as": "tune", "params": p}); cur = "$tune"
    v = state["voice"] or (pick_voice(state["gender"], owner)["id"] if state["gender"] else None); dry = cur
    if v: S.append({"op": "convert", "as": "voice", "params": {"asset": cur, "voice": v, "strength": state["strength"], "variants": state["variants"], "semitones": state["semitones"]}}); cur = "$voice"
    tracks = [cur]
    if state["style"]:
        S.append({"op": "accompany", "as": "music", "params": {"asset": cur, "style": state["style"], "instruments": state["instruments"], "bpm": state["bpm"], "seed": state["seed"], **({"chords": state["chords"]} if state["chords"] else {})}})
    if state["choir"]:
        p = {"asset": cur, "preset": state["choir"]}
        if state["style"]: p["arrangement"] = "$music.arrangement"
        S.append({"op": "choir", "as": "choir", "params": p})
    base = [cur] + (["$choir.tracks"] if state["choir"] else []); con = {}
    for k in {*state["console"], *((state["instruments"] or compose.STYLES[state["style"]]["tracks"]) if state["style"] and state["presence"] else ())}:
        if k in compose.GM: con[k] = {"gain": compose.GM[k][2] + state["console"].get(k, {}).get("delta", 0) + state["presence"]}
    S.append({"op": "mix", "as": "acappella", "params": {"tracks": base, "label": "Voix parlée finalisée" if typ == "parole" else "A cappella améliorée"}})
    if bed: S.append({"op": "mix", "as": "remix", "params": {"tracks": base + bed, "target": state["target"], "label": "Chanson remixée"}})
    if state["style"]:
        n = state["variants"] if v else 1
        S.append({"op": "mix", "as": "master", "params": {"tracks": base + ["$music.tracks"], "console": con, "target": state["target"], "label": "Morceau masterisé"}})
    return S


def interpret(pid, text, source, model=None, owner="local", choices=None):
    """Retourne {intent, state, steps, summary, engine}. N'exécute rien. `choices` : réglages faits à l'écran."""
    d, why = rules(text, owner); eng = "règles"
    if model and text.strip():
        try:
            l = llm(text, model); eng = f"règles + {model}"
            for k, v in l.items():                 # les règles, déterministes, priment en cas de conflit
                if k not in d and not (k in ("only", "remove") and ("only" in d or "add" in d or "remove" in d)): d[k] = v; why.append(f"{k} : {v} (LLM)")
        except Exception as e: why.append(f"LLM indisponible ({type(e).__name__}) : règles seules")
    if not d and not choices: return {"intent": {}, "steps": [], "summary": [], "engine": eng}
    P = store.project(pid); a = store.asset(source); an = a["meta"].get("analysis") or next((x["meta"].get("analysis") for x in store.all("SELECT * FROM assets WHERE project=? AND kind='source' ORDER BY created", pid)), None); an = an and {**an, "duration": a["meta"].get("duration", an["duration"])}; typ = ((an or {}).get("nature") or {}).get("type", "chant"); old = P["state"].get("intent") or {}
    if not old and set(d) <= {"edits", "semitones", "undo"}: old = {"clean": False, "tune": None}          # « coupe le début » ne demande pas de nettoyer
    if d.get("semitones") is not None and re.search(r"seulement|juste", norm(text)): old = {**old, "tune": None}
    if not old and a["op"] not in ("import", "retouch"): old = {"clean": False, "tune": None}               # prise déjà travaillée : ne pas la retraiter
    state = merge(old, d); mine = [k for k in ("tune", "style", "voice", "gender", "choir") if k in d]
    if choices: state = choose(state, choices, old.get("edits") or [])
    return {"intent": d, "state": state, "steps": build(state, source, an, (an or {}).get("suggested"), owner, typ), "summary": why, "engine": eng, "explicit": mine, "type": typ}
