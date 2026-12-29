"""Composition d'un accompagnement original à partir de la mélodie chantée.

Analyse -> grille d'accords (Viterbi) -> arrangement par style -> événements datés sur la pulsation
réelle du chanteur (l'accompagnement suit la voix, pas l'inverse)."""
from __future__ import annotations
import numpy as np
from . import theory

QUAL = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10],
        "dim": [0, 3, 6], "sus4": [0, 5, 7], "add9": [0, 4, 7, 14], "m9": [0, 3, 7, 10, 14], "9": [0, 4, 7, 10, 14],
        "maj9": [0, 4, 7, 11, 14], "6": [0, 4, 7, 9], "m7b5": [0, 3, 6, 10], "sus2": [0, 2, 7]}
EN = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# degrés (demi-tons, qualité, fonction, a priori)
DEG_MAJ = [(0, "", "T", .30), (2, "m", "S", .02), (4, "m", "T", -.12), (5, "", "S", .22), (7, "", "D", .20), (9, "m", "T", .08)]
DEG_MIN = [(0, "m", "T", .30), (3, "", "T", .10), (5, "m", "S", .15), (7, "m", "D", -.05), (7, "", "D", .08), (8, "", "S", .12), (10, "", "D", .10)]
FLOW = {"TT": .0, "TS": .12, "TD": .08, "SS": -.02, "SD": .15, "ST": .06, "DT": .18, "DS": -.12, "DD": -.05}

S = lambda s: [i for i, c in enumerate(s) if c != "."]
ACC = lambda s: {i: {"x": .8, "X": 1.0, "o": .45}[c] for i, c in enumerate(s) if c != "."}
# div : subdivisions par temps ; swing : retard des subdivisions paires ; ext : enrichissement des accords
STYLES = {
    "gospel_africain": dict(label="Gospel africain", div=4, ext="7", tracks=["piano", "orgue", "basse", "batterie", "percussions", "guitare_electrique", "choeur_synthe"],
        kick="X.....x.X.....x.", snare="....X.......X...", hat="x.xxx.xxx.xxx.xx", perc="gospel", piano="gospel", bass="gospel", swing=.06),
    "gospel_moderne": dict(label="Gospel moderne", div=4, ext="9", tracks=["piano", "orgue", "basse", "batterie", "cordes"],
        kick="X..x..x...x.....", snare="....X..o.o..X...", hat="xoxoxoxoxoxoxoxo", perc=None, piano="gospel", bass="sync", swing=.10),
    "worship": dict(label="Worship", div=4, ext="add9", tracks=["piano", "nappe", "guitare_electrique", "basse", "batterie", "cordes"],
        kick="X.......X.x.....", snare="....X.......X...", hat="x.x.x.x.x.x.x.x.", perc=None, piano="arp", bass="long", swing=0),
    "acoustique": dict(label="Acoustique", div=4, ext="", tracks=["guitare_acoustique", "basse", "percussions", "cordes"],
        kick="", snare="", hat="", perc="leger", piano="arp", bass="simple", swing=.03),
    "jazz": dict(label="Jazz", div=3, ext="9", tracks=["piano", "contrebasse", "batterie", "guitare_jazz"],
        kick="o.....o.....", snare="....o......o", hat="X..X.xX..X.x", ride=True, perc=None, piano="comp", bass="walk", swing=0),
    "afrobeat": dict(label="Afrobeat", div=4, ext="7", tracks=["clavier", "guitare_electrique", "basse", "batterie", "percussions", "cuivres"],
        kick="X..x..X...x.x...", snare="....x..x..x.X..x", hat="x.xxx.xxx.xxx.xx", perc="afrobeat", piano="comp", bass="ostinato", swing=.08),
    "afropop": dict(label="Afropop", div=4, ext="", tracks=["clavier", "guitare_electrique", "basse", "batterie", "percussions", "marimba"],
        kick="X...X...X...X...", snare="...x..x....x..x.", hat="..x...x...x...x.", perc="afropop", piano="offbeat", bass="sync", swing=.05),
    "soul": dict(label="Soul", div=4, ext="9", tracks=["clavier", "orgue", "basse", "batterie", "guitare_electrique", "cordes"],
        kick="X.....x.x.x.....", snare="....X.......X..o", hat="x.x.x.x.x.x.x.x.", perc=None, piano="comp", bass="sync", swing=.12),
    "ballade": dict(label="Ballade", div=4, ext="add9", tracks=["piano", "cordes", "basse", "batterie"],
        kick="X.......x.......", snare="....x.......x...", hat="x.x.x.x.x.x.x.x.", perc=None, piano="arp", bass="long", swing=0),
    "orchestral": dict(label="Orchestral", div=4, ext="", tracks=["cordes", "contrebasses", "flute", "harpe", "cor", "timbales"],
        kick="", snare="", hat="", perc=None, piano="arp", bass="long", swing=0),
    "piano_solo": dict(label="Piano solo", div=4, ext="add9", tracks=["piano"], kick="", snare="", hat="", perc=None, piano="solo", bass=None, swing=.02),
    "traditionnel": dict(label="Traditionnel africain (cloche 12/8)", div=3, ext="", tracks=["percussions", "kalimba", "basse", "flute"],
        kick="", snare="", hat="", perc="agbadza", piano="arp", bass="simple", swing=0),
}
# instrument : (programme General MIDI, panoramique, gain dB, envoi réverbe)
GM = {"piano": (0, -.12, -4, .16), "clavier": (4, .15, -6, .15), "orgue": (16, .25, -13, .2), "guitare_acoustique": (25, -.3, -5, .15),
      "guitare_electrique": (27, .45, -9, .2), "guitare_jazz": (26, .35, -9, .15), "basse": (33, 0, -4, .02), "contrebasse": (32, 0, -3, .05),
      "batterie": (0, 0, -5, .10), "percussions": (None, -.1, -7, .14), "cordes": (48, .1, -11, .35), "contrebasses": (43, .1, -8, .25),
      "nappe": (89, 0, -14, .35), "choeur_synthe": (52, 0, -17, .4), "flute": (73, .3, -9, .35), "harpe": (46, -.4, -7, .35), "cor": (60, .3, -12, .4),
      "timbales": (47, 0, -8, .35), "cuivres": (61, .35, -10, .2), "marimba": (12, -.4, -9, .2), "kalimba": (108, -.25, -5, .2)}


def chord(root, q):
    return {"root": root % 12, "quality": q, "symbol": EN[root % 12] + q, "pcs": sorted({(root + i) % 12 for i in QUAL[q]})}


def parse_chord(s):
    """'Am7', 'F#', 'Sibmaj7' -> accord. Lève ValueError si inconnu."""
    s = s.strip(); names = {**{n: i for i, n in enumerate(EN)}, "C#": 1, "D#": 3, "Gb": 6, "G#": 8, "A#": 10,
                            **{n: i for i, n in enumerate(theory.NAMES)}, "Réb": 1, "Ré#": 3, "Solb": 6, "Sol#": 8, "La#": 10}
    for n in sorted(names, key=len, reverse=True):
        if s.startswith(n):
            q = s[len(n):]
            if q in QUAL: return chord(names[n], q)
    raise ValueError(f"Accord non reconnu : « {s} »")


def downbeat(notes, beats, meter):
    """Temps fort : phase où tombent les notes longues et les débuts de phrase."""
    b = np.asarray(beats); s = np.zeros(meter); prev = -9
    for n in notes:
        i = int(np.abs(b - n["start"]).argmin()); near = max(0, 1 - abs(b[i] - n["start"]) / .15)
        s[i % meter] += near * (min(n["end"] - n["start"], 1.2) + (.3 if n["start"] - prev > .35 else 0)); prev = n["end"]
    return int(s.argmax())


def harmonize(notes, key, offset, bars, ext=""):
    """Un accord par segment [début, fin] : Viterbi entre adéquation à la mélodie et enchaînement tonal."""
    deg = DEG_MAJ if key["mode"] == "maj" else DEG_MIN; t = key["tonic"]
    C = [chord(t + d, q) for d, q, *_ in deg]; n, K = len(bars), len(C); E = np.zeros((n, K))
    for i, (a, b) in enumerate(bars):
        h = np.zeros(12)
        for nt in notes:
            o = min(b, nt["end"]) - max(a, nt["start"])
            if o > 0: h[int(round(theory.q(nt))) % 12] += o * (1.4 if nt["start"] - a < .2 * (b - a) else 1)
        if h.sum() > 0: h /= h.sum()
        for k, c in enumerate(C):
            E[i, k] = 1.3 * h[c["pcs"]].sum() + .25 * h[c["root"]] - .7 * (h.sum() - h[c["pcs"]].sum()) + deg[k][3]
    E[0, 0] += .3; E[-1, 0] += .6
    T = np.array([[FLOW[deg[a][2] + deg[b][2]] - (.22 if a == b else 0) for b in range(K)] for a in range(K)])
    V, B = E[0].copy(), np.zeros((n, K), int)
    for i in range(1, n):
        M = V[:, None] + T; B[i] = M.argmax(0); V = M.max(0) + E[i]
    p = [int(V.argmax())]
    for i in range(n - 1, 0, -1): p.append(int(B[i, p[-1]]))
    return [enrich(C[k], key, ext) for k in p[::-1]]


def enrich(c, key, ext):
    q, dom = c["quality"], (c["root"] - key["tonic"]) % 12 == 7
    sc = theory.scale(key)
    if ext in ("7", "9"):
        nq = ("9" if ext == "9" else "7") if dom and q == "" else ("m7" if q == "m" else "maj7")
        if ext == "9" and not dom and (c["root"] + 2) % 12 in sc: nq = {"m7": "m9", "maj7": "maj9"}[nq]
    elif ext == "add9" and q == "" and not dom: nq = "add9"
    else: nq = q
    return chord(c["root"], nq)


def voice(c, prev, lo=55, hi=74, size=4):
    """Renversement le plus proche du précédent (conduite des voix)."""
    pcs = c["pcs"]
    if len(pcs) > size: pcs = [p for p in pcs if p != c["root"]][:size]
    best = None
    for r in range(len(pcs)):
        o = pcs[r:] + pcs[:r]
        for base in range(lo, hi - 6):
            if base % 12 != o[0]: continue
            v = [base]
            for p in o[1:]: v.append(v[-1] + (p - v[-1]) % 12)
            if v[-1] > hi + 5: continue
            cost = sum(min(abs(a - b) for b in prev) for a in v) if prev else abs(np.mean(v) - (lo + hi) / 2)
            cost += abs(np.mean(v) - (lo + hi) / 2) * .25
            if best is None or cost < best[0]: best = (cost, v)
    return best[1]


def compose(an, style="gospel_africain", bpm=None, meter=4, instruments=None, chords=None, structure=None, intro_bars=None,
            density=.6, seed=1, downbeat_shift=0, chords_per_bar=None):
    """Construit l'arrangement. `chords` : symboles imposés (un par segment) ; `structure` : {n° mesure: intensité 0..1}."""
    st = STYLES[style]; rng = np.random.default_rng(seed); notes, key, off = an["notes"], an["key"], an["tuning_cents"]
    if not notes: raise ValueError("Aucune mélodie détectée : impossible de composer un accompagnement.")
    b = np.array(an["tempo"]["beats"]); per = float(np.median(np.diff(b)))
    if 60 / per < 58: b = np.interp(np.arange(0, len(b) - .5, .5), np.arange(len(b)), b); per /= 2     # pulsation trop lente pour un groove
    ph = (downbeat(notes, b, meter) + downbeat_shift) % meter
    first, last = notes[0]["start"], notes[-1]["end"]
    intro = intro_bars if intro_bars is not None else 2
    # début du chant : première mesure qui contient la première note (levée comprise)
    i0 = int(np.searchsorted(b, first + .12)) - 1; i0 -= (i0 - ph) % meter
    start = i0 - intro * meter
    nb = int(np.ceil((np.searchsorted(b, last - .1) - start) / meter)) + 1      # +1 mesure de fin
    idx = np.arange(start, start + nb * meter + 1)
    k = np.arange(len(b)); lin = np.polyfit(k[-8:], b[-8:], 1), np.polyfit(k[:8], b[:8], 1)
    tb = np.where(idx < 0, b[0] + idx * lin[1][0], np.where(idx >= len(b), b[-1] + (idx - len(b) + 1) * lin[0][0], b[np.clip(idx, 0, len(b) - 1)]))
    shift = max(0.0, .15 - tb[0]); tb = tb + shift                             # retard appliqué au chant
    N = [{**n, "start": n["start"] + shift, "end": n["end"] + shift} for n in notes]
    T = lambda x: float(np.interp(x, np.arange(len(tb)), tb))
    cpb = chords_per_bar or (2 if per * meter > 3.0 else 1); seg = meter / cpb
    bounds = [(i * seg, (i + 1) * seg) for i in range(int(nb * cpb))]
    ci = intro * cpb
    auto = harmonize(N, key, off, [(T(a), T(e)) for a, e in bounds[ci:-cpb]], st["ext"])
    tonic = enrich(chord(key["tonic"], "" if key["mode"] == "maj" else "m"), key, st["ext"])
    lead = (auto * (ci // max(1, len(auto)) + 1))[:ci]
    if ci: dom = enrich(chord(key["tonic"] + 7, ""), key, "7"); lead = lead[:-1] + [dom] if ci > 1 else [tonic]
    if ci > 1: lead[0] = tonic
    ch = lead + auto + [tonic] * cpb
    for i, s in enumerate(chords or []):
        if i < len(ch) and s: ch[i] = parse_chord(s)
    CH = [{**c, "bar": int(i // cpb), "beat": a, "start": round(T(a), 3), "end": round(T(e), 3)} for i, (c, (a, e)) in enumerate(zip(ch, bounds))]

    # intensité par mesure : montée progressive + énergie du chant + structure imposée
    dens = [sum(max(0, min(T((i + 1) * meter), n["end"]) - max(T(i * meter), n["start"])) for n in N) / (T((i + 1) * meter) - T(i * meter)) for i in range(nb)]
    body = max(1, nb - intro - 1); I = []
    for i in range(nb):
        p = (i - intro) / body
        v = .35 if i < intro else .30 if i == nb - 1 else .45 + .45 * np.clip(p * 1.3, 0, 1) + .1 * (dens[i] - .6)
        I.append(float(np.clip((structure or {}).get(str(i), v), 0, 1)))
    gaps = [i for i in range(nb) if intro <= i < nb - 1 and dens[i] < .55]
    sel = instruments or st["tracks"]; tr = {}

    div, sw = st["div"], st["swing"]
    def at(beat): # position avec swing
        w = beat % 1
        if div == 4 and sw: s = round(w * 4); beat += sw / 4 * (s % 2 == 1)
        return beat
    def add(t, beat, dur, p, vel, hum=1.0):
        s = T(at(beat)) + rng.normal(0, .006) * hum; e = T(min(beat + dur, nb * meter + .5))
        tr.setdefault(t, []).append([round(max(0, s), 4), round(max(.04, e - s), 4), int(p), int(np.clip(vel + rng.normal(0, 4) * hum, 8, 124))])
    steps = lambda pat: [(i / div, a) for i, a in ACC(pat[:meter * div].ljust(meter * div, ".")).items()] if pat else []

    # --- instruments harmoniques
    for name in sel:
        if name not in GM: raise ValueError(f"Instrument inconnu : {name}")
        prev = None
        for i, c in enumerate(CH):
            bar, bt, L = c["bar"], c["beat"], seg; g = I[bar]; end = bar == nb - 1; nxt = CH[i + 1] if i + 1 < len(CH) else c
            V = lambda base: base * (.72 + .4 * g)
            if name in ("piano", "clavier", "harpe", "guitare_acoustique", "kalimba", "marimba", "guitare_electrique", "guitare_jazz"):
                hi = {"harpe": (57, 79), "kalimba": (60, 81), "marimba": (58, 79), "guitare_electrique": (57, 74), "guitare_acoustique": (50, 69)}.get(name, (55, 74))
                v = voice(c, prev, *hi); prev = v
                mode = {"harpe": "arp", "guitare_acoustique": "strum", "kalimba": "ostinato", "marimba": "ostinato", "guitare_electrique": "lick", "guitare_jazz": "comp"}.get(name, st["piano"])
                if end:
                    if bt % meter == 0:
                        for j, p in enumerate(v): add(name, bt + j * .06, meter, p, V(62))
                    continue
                if mode in ("arp", "solo"):
                    if name == "piano":
                        r = 36 + (c["root"] - 36) % 12; add(name, bt, L, r, V(66))
                        if L >= 2 and (mode == "solo" or g > .55): add(name, bt + L / 2, L / 2, r + 7 if (r + 7) % 12 in c["pcs"] else r + 12, V(52))
                    seq = v + [v[0] + 12] + v[:0:-1]; q = .5 if g < .8 or name == "harpe" else .25 if mode == "solo" and rng.random() < .35 else .5
                    for j in range(int(L / q)):
                        if j and rng.random() > .72 + .3 * g: continue
                        add(name, bt + j * q, q * 2.2, seq[(j + (1 if mode == "solo" and j else 0)) % len(seq)], V(64 if j == 0 else 50 + 6 * (j % 2 == 0)))
                elif mode == "gospel":
                    r = 36 + (c["root"] - 36) % 12; add(name, bt, L * .9, r, V(74)); add(name, bt + .02, L * .9, r + 12, V(60))
                    hits = [(0, 1.0), (1, .8), (1.5, .55), (2.5, .85), (3, .7), (3.5, .6)] if L == meter == 4 else [(j, .8) for j in np.arange(0, L, 1)] + [(L - .5, .6)]
                    for h, a in hits:
                        if h and rng.random() > .45 + .6 * g: continue
                        for j, p in enumerate(v): add(name, bt + h + j * .012, .8 if h % 1 else 1.1, p, V(76 * a + 8))
                    if g > .6 and nxt["root"] != c["root"]:      # approche chromatique de la main gauche
                        n = 36 + (nxt["root"] - 36) % 12; add(name, bt + L - .5, .45, n - 1 if rng.random() < .5 else n + 2, V(60))
                elif mode == "comp":
                    for h in ([.667, 2.0, 3.667] if div == 3 else [0, 1.5, 2.75, 3.5] if L >= 4 else [0, 1.5]):
                        if h < L and rng.random() < .5 + .5 * g:
                            for j, p in enumerate(v): add(name, bt + h + j * .01, .4 if h % 1 else .9, p, V(60))
                elif mode == "offbeat":
                    for h in np.arange(.5, L, 1):
                        for p in v: add(name, bt + h, .35, p, V(64))
                elif mode == "strum":
                    for h, a, up in [(0, 1, 0), (1, .75, 0), (1.5, .6, 1), (2.5, .7, 1), (3, .85, 0), (3.5, .6, 1)]:
                        if h >= L or (h and rng.random() > .4 + .7 * g): continue
                        full = [40 + (c["root"] - 40) % 12] + v if not up else v[::-1][:3]
                        for j, p in enumerate(full): add(name, bt + h + j * (.022 if not up else .014), 1.0, p, V(70 * a + 6 - j))
                elif mode == "ostinato":
                    pat = {3: [0, 2, 3, 5, 7, 9, 10], 4: [0, 3, 6, 8, 11, 14]}[div]; s2 = v + [v[1] + 12]
                    for j, s in enumerate(p for p in pat if p / div < L): add(name, bt + s / div, .6, s2[(j * 2 + bar) % len(s2)], V(68 if j == 0 else 56))
                else:                                            # lick : cocottes de guitare sur les temps faibles
                    pat = [1, 3, 6, 7, 10, 13, 15] if style in ("afrobeat", "afropop", "gospel_africain") else [2, 6, 10, 14]
                    if g < .5: continue
                    for j, s in enumerate(p for p in pat if p / 4 < L):
                        if rng.random() < .85: add(name, bt + s / 4, .22, v[(j * 2 + bar % 2) % len(v)] + (12 if j % 3 == 2 else 0), V(62))
                        if rng.random() < .4: add(name, bt + s / 4 + .01, .2, v[(j * 2 + 1) % len(v)], V(52))
            elif name in ("orgue", "cordes", "nappe", "choeur_synthe", "cor"):
                if (name == "cordes" and g < .5 and style != "orchestral") or (name == "cor" and g < .65): continue
                lo = {"orgue": (55, 72), "cor": (48, 65)}.get(name, (55, 76)); v = voice(c, prev, *lo); same = prev == v; prev = v
                for p in v: add(name, bt, L * (1.05 if name != "orgue" else .98), p, V(58), .5)
                if name == "cordes" and g > .7:                   # contre-chant : ligne supérieure en marche
                    top = max(v) + 12; n = min(voice(nxt, v, *lo), key=lambda p: abs(p + 12 - top)) + 12
                    add(name, bt, L * .55, top, V(60)); m = [p for p in range(min(top, n), max(top, n) + 1) if p % 12 in theory.scale(key)]
                    add(name, bt + L * .5, L * .5, m[len(m) // 2] if m else top, V(56))
            elif name in ("basse", "contrebasse", "contrebasses"):
                lo = 28 if name != "contrebasses" else 31; r = lo + (c["root"] - lo) % 12; n = lo + (nxt["root"] - lo) % 12
                fi = r + 7 if (c["root"] + 7) % 12 in c["pcs"] else r + 12
                m = {"contrebasses": "long", "contrebasse": "walk" if st["bass"] == "walk" else "simple"}.get(name, st["bass"] or "simple")
                if end:
                    if bt % meter == 0: add(name, bt, meter, r, V(74))
                    continue
                if bar < intro and bar == 0 and intro > 1: continue
                if m == "long" or g < .42: add(name, bt, L * .95, r, V(74)); continue
                if m == "walk":
                    third = r + QUAL[c["quality"]][1]; ln = [r, third, fi, n + (1 if rng.random() < .5 else -1)]
                    for j in range(int(L)): add(name, bt + j, .92, ln[j % 4] if j < L - 1 else ln[3], V(74 if j % 2 == 0 else 68))
                    continue
                pat = {"simple": [(0, 1.6, r, 1), (2, 1.2, fi, .85), (3.5, .45, r, .7)], "gospel": [(0, 1.3, r, 1), (1.5, .45, r, .75), (2, .9, fi, .85), (3, .45, r + 12, .7), (3.5, .45, None, .8)],
                       "sync": [(0, .7, r, 1), (.75, .6, r, .8), (1.75, .7, fi, .8), (2.5, .9, r, .9), (3.5, .45, None, .75)],
                       "ostinato": [(0, .45, r, 1), (.75, .4, r, .75), (1.5, .45, fi, .85), (2, .4, r + 12, .8), (2.75, .6, r + 10 if (c["root"] + 10) % 12 in theory.scale(key) else fi, .8), (3.5, .45, r, .75)]}[m]
                for h, d, p, a in pat:
                    if h >= L: continue
                    if p is None: p = n + (-1 if rng.random() < .4 else 2 if (n + 2) % 12 in theory.scale(key) else -2) if n != r else fi
                    add(name, bt + h, d, p, V(80 * a), .6)
            elif name in ("flute", "cuivres"):
                # répond au chant : ne joue que dans ses respirations
                sc = [p for p in range(67 if name == "flute" else 60, 90 if name == "flute" else 77) if p % 12 in theory.scale(key)]
                for h in np.arange(0, L, .5):
                    a, e = T(bt + h), T(bt + h + .5); busy = any(x["start"] < e - .05 and x["end"] > a + .05 for x in N)
                    if busy or end or rng.random() > .35 + .5 * g: continue
                    pool = [p for p in sc if p % 12 in c["pcs"]] if h % 1 == 0 else sc
                    q = min(pool, key=lambda p: abs(p - (prev or sc[len(sc) // 2]) - rng.integers(-3, 4))); prev = q
                    add(name, bt + h, .55 if name == "flute" else .35, q, V(66))
                    if name == "cuivres": add(name, bt + h, .35, q - (4 if (q - 4) % 12 in theory.scale(key) else 3), V(58))
            elif name == "timbales":
                if g > .6 or end: add(name, bt, 1, 36 + (c["root"] - 36) % 12, V(70))

    # --- batterie et percussions
    if "batterie" in sel and (st["kick"] or st["hat"]):
        for bar in range(nb):
            g, o = I[bar], bar * meter
            if bar < intro - 1: continue
            if bar == nb - 1: add("batterie", o, 1, 49, 88); add("batterie", o, 1, 36, 90); continue
            fill = (bar + 1) in ([intro] + gaps) or (bar - intro) % 4 == 3
            cut = meter - 1 if fill and g > .4 else meter
            for s, a in steps(st["kick"]):
                if s < cut and (a > .7 or g > .55): add("batterie", o + s, .2, 36, 92 * a * (.75 + .3 * g), .5)
            for s, a in steps(st["snare"]):
                if s < cut and (a > .5 or g > .6): add("batterie", o + s, .2, 38 if g > .5 else 37, (88 if a > .5 else 60) * a * (.75 + .3 * g), .5)
            for s, a in steps(st["hat"]):
                if s < cut and (s * 2 % 1 == 0 or g > .45): add("batterie", o + s, .15, 51 if st.get("ride") else 42, 66 * a * (1 if s % 1 == 0 else .72), .7)
            if fill and g > .4:
                for j, p in enumerate([38, 38, 48, 45] if div == 4 else [38, 48, 45]): add("batterie", o + cut + j / div, .2, p, 66 + 8 * j)
                add("batterie", o + meter, 1, 49, 78 * (.6 + .4 * g))
    if "percussions" in sel:
        P = {"gospel": {"shaker": "xoxoxoxoxoxoxoxo", "djembe_basse": "X.......X.x.....", "djembe_claque": "...x..x....x..x.", "djembe_ton": "....xx......xx..", "cloche_haute": "x..x..x...x.x..."},
             "leger": {"shaker": "xoxoxoxoxoxoxoxo", "djembe_basse": "X.......x.......", "djembe_ton": "....x.......x.x."},
             "afrobeat": {"shaker": "XoxoXoxoXoxoXoxo", "cloche_haute": "x..x..x...x.x...", "conga_grave": "X.....x.X.....x.", "conga_aigu": "..xx..x...xx..x."},
             "afropop": {"shaker": "xoxoxoxoxoxoxoxo", "djembe_claque": "...x..x....x..x.", "tambour_parlant": "x.........x..x..", "cloche_haute": "..x...x...x...x."},
             # cloche « standard » 2-2-1-2-2-2-1, hochet axatse, kagan, et tambour principal
             "agbadza": {"cloche_grave": "X...........", "cloche_haute": "..x.xx.x.x.x", "shaker": "x.xoxxoxoxox", "kagan": ".xx.xx.xx.xx", "djembe_basse": "X.....x..x..", "djembe_ton": "...x.x....xx", "tambour_parlant": "......x..x.."}}
        pat = P[st["perc"] or ("leger" if div == 4 else "agbadza")]
        if div == 3 and st["perc"] is None: pat = {k: v for k, v in pat.items() if k in ("shaker", "djembe_basse")}
        ids = {n: i for i, n in enumerate(PERC)}
        for bar in range(nb - 1):
            g = I[bar]
            if bar < intro - 2: continue
            for k, (nm, ps) in enumerate(pat.items()):
                if k >= 2 and g < .4 + .06 * k and style != "traditionnel": continue
                for s, a in steps(ps):
                    if a < .5 and rng.random() < .15: continue
                    add("percussions", bar * meter + s, .3, ids[nm], 96 * a * (.7 + .3 * g))
        add("percussions", (nb - 1) * meter, .5, ids["djembe_basse"], 100)
    tr = {n: sorted(e) for n, e in tr.items() if e}
    return {"style": style, "key": {k: key[k] for k in ("tonic", "mode", "name")}, "tuning_cents": off, "bpm": round(60 / per, 1), "meter": meter, "div": div,
            "bars": nb, "intro_bars": intro, "chords_per_bar": cpb, "beats": np.round(tb, 4).tolist(), "vocal_offset": round(shift, 4),
            "chords": CH, "intensity": [round(i, 2) for i in I], "duration": round(T(nb * meter) + 2.5, 2), "seed": seed,
            "tracks": {n: {"program": GM[n][0], "pan": GM[n][1], "gain": GM[n][2], "reverb": GM[n][3], "notes": tr[n]} for n in sel if n in tr}}


PERC = ["djembe_basse", "djembe_ton", "djembe_claque", "conga_grave", "conga_aigu", "tambour_parlant", "kagan", "cloche_grave", "cloche_haute", "shaker"]
GM_PERC = dict(zip(PERC, [64, 63, 62, 64, 63, 66, 60, 68, 67, 70]))


def check(arr, notes):
    """Contrôle objectif : accords contre mélodie, attaques contre pulsation."""
    ok = tot = 0.0
    for n in notes:
        a, b = n["start"] + arr["vocal_offset"], n["end"] + arr["vocal_offset"]
        for c in arr["chords"]:
            o = min(b, c["end"]) - max(a, c["start"])
            if o > 0: tot += o; ok += o * (int(round(theory.q(n))) % 12 in c["pcs"])
    g = np.interp(np.arange(0, len(arr["beats"]) - 1, 1 / (arr["div"] * 2 if arr["div"] == 4 else 3)), np.arange(len(arr["beats"])), arr["beats"])
    d = [np.abs(g - e[0]).min() for t in arr["tracks"].values() for e in t["notes"]]
    return {"chord_melody_fit": round(ok / max(tot, 1e-9), 2), "sync_error_ms": round(float(np.median(d)) * 1000, 1)}


def to_midi(arr, path, only=None):
    """MIDI avec carte de tempo réelle : reste synchronisé dans un autre logiciel."""
    import mido
    tpb = 480; mf = mido.MidiFile(ticks_per_beat=tpb); b = np.array(arr["beats"])
    tk = lambda t: int(round(np.interp(t, b, np.arange(len(b))) * tpb)) + (int((t - b[-1]) / (b[-1] - b[-2]) * tpb) if t > b[-1] else 0) + tpb
    # un temps de préroulement (t=0 -> premier temps) : la première pulsation est au tick tpb
    m = mido.MidiTrack(); mf.tracks.append(m); m.append(mido.MetaMessage("time_signature", numerator=arr["meter"], denominator=4))
    m.append(mido.MetaMessage("set_tempo", tempo=int(max(b[0], .01) * 1e6)))
    for i, d in enumerate(np.diff(b)): m.append(mido.MetaMessage("set_tempo", tempo=int(d * 1e6), time=tpb))
    chs = [c for c in range(16) if c != 9]; j = 0
    for name, t in arr["tracks"].items():
        if only and name != only: continue
        dr = name in ("batterie", "percussions"); c = 9 if dr else chs[j % 15]; j += not dr
        k = mido.MidiTrack(); mf.tracks.append(k); k.append(mido.MetaMessage("track_name", name=name))
        if not dr:
            k.append(mido.Message("program_change", channel=c, program=t["program"]))
            v = 8192 + int(arr["tuning_cents"] / 100 * 8192)                     # accord fin sur le chanteur
            for cc, val in ((101, 0), (100, 1), (6, v >> 7), (38, v & 127)): k.append(mido.Message("control_change", channel=c, control=cc, value=min(127, val)))
        ev = []
        for s, d, p, vel in t["notes"]:
            if name == "percussions": p = GM_PERC[PERC[p]]
            a = tk(s); ev += [(a, 1, p, vel), (max(a + 10, tk(s + d)), 0, p, 0)]
        last = 0
        for tt, on, p, vel in sorted(ev):
            k.append(mido.Message("note_on" if on else "note_off", channel=c, note=p, velocity=vel, time=tt - last)); last = tt
    mf.save(path); return path
