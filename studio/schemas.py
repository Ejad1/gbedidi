"""Paramètres acceptés par chaque opération. Tout champ inconnu ou hors bornes est refusé avant d'atteindre un moteur."""
from __future__ import annotations
from typing import Annotated, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from . import compose, harmony, tune

Id = Annotated[str, Field(pattern=r"^[0-9a-z]{1,16}$")]
def f(lo, hi): return Optional[Annotated[float, Field(ge=lo, le=hi, allow_inf_nan=False)]]
def n(lo, hi): return Optional[Annotated[int, Field(ge=lo, le=hi)]]
U = f(0, 1); one = lambda *v: Literal[tuple(v)]


class S(BaseModel): model_config = ConfigDict(extra="forbid")
class Key(S): tonic: Annotated[int, Field(ge=0, le=11)]; mode: Literal["maj", "min"]
class On(S): asset: Id
class Analyze(On): bpm: f(30, 300) = None; force: bool = False; type: Optional[Literal["chant", "parole", "chanson", "musique", "autre"]] = None
class Separate(On): pass
class Clean(On): denoise_amt: U = None; dereverb_amt: U = None; deess_amt: U = None; eq: Optional[bool] = None; comp: U = None; restore: U = None; declick_on: Optional[bool] = None; target: f(-40, -8) = None
class Tune(On):
    level: Optional[one(*tune.LEVELS)] = None; key_override: Optional[Key] = None; vibrato: f(0, 3) = None; expression: f(.3, 2) = None; transpose: f(-24, 24) = None; formant: f(.6, 1.6) = None; retune_to_440: Optional[bool] = None
    correction: U = None; stability: U = None; rhythm: U = None; dynamics: U = None; drift: U = None; edits: Optional[dict[Annotated[str, Field(pattern=r"^\d{1,5}$")], Annotated[float, Field(ge=0, le=127)]]] = Field(None, max_length=5000)
    pitch_at: Optional[list[tuple[Annotated[float, Field(ge=0, le=7200, allow_inf_nan=False)], Annotated[float, Field(ge=0, le=127, allow_inf_nan=False)]]]] = Field(None, max_length=5000)      # [seconde, hauteur] : note visée par son instant
class Convert(On):
    voice: Id; strength: U = None; semitones: f(-24, 24) = None; variants: n(1, 5) = None; formant: f(.6, 1.6) = None; vibrato: f(0, 3) = None; index_rate: U = None; protect: U = None; noise: U = None; steps: n(4, 30) = None; seed: n(0, 2**31 - 1) = None
class Choir(On): preset: Optional[one(*harmony.PRESETS)] = None; voices: Optional[list[Id]] = Field(None, max_length=4); arrangement: Optional[Id] = None; key_override: Optional[Key] = None; seed: n(0, 2**31 - 1) = None
class Accompany(On):
    style: Optional[one(*compose.STYLES)] = None; instruments: Optional[list[one(*compose.GM)]] = Field(None, max_length=len(compose.GM)); bpm: f(40, 220) = None; meter: n(2, 7) = None; intro_bars: n(0, 8) = None; downbeat_shift: n(0, 6) = None; chords_per_bar: n(1, 2) = None
    seed: n(0, 2**31 - 1) = None; key_override: Optional[Key] = None; chords: Optional[list[Optional[Annotated[str, Field(max_length=12)]]]] = Field(None, max_length=1500); structure: Optional[dict[Annotated[str, Field(pattern=r"^\d{1,4}$")], Annotated[float, Field(ge=0, le=1)]]] = Field(None, max_length=1500)
    @field_validator("chords")
    @classmethod
    def known(cls, v): [c and compose.parse_chord(c) for c in v or []]; return v
class Track(S): asset: Id; gain: f(-60, 24) = None; pan: f(-1, 1) = None; low: f(-24, 24) = None; mid: f(-24, 24) = None; high: f(-24, 24) = None; comp: U = None; reverb: U = None; delay: U = None; mute: Optional[bool] = None; solo: Optional[bool] = None
class Mix(S): tracks: list[Track] = Field(min_length=1, max_length=24); duck: f(0, 12) = None; target: f(-40, -8) = None; warmth: U = None; width: f(0, 2) = None; reverb_time: f(.2, 6) = None; label: Optional[Annotated[str, Field(max_length=80)]] = None
class Versions(On): voice: Id


LEVEL, PRESET, STYLE, GMS = one(*tune.LEVELS), one(*harmony.PRESETS), one(*compose.STYLES), one(*compose.GM)
CHORDS, NOTES = Optional[list[Optional[Annotated[str, Field(max_length=12)]]]], Optional[list[tuple[Annotated[float, Field(ge=0, le=7200, allow_inf_nan=False)], Annotated[float, Field(ge=0, le=127, allow_inf_nan=False)]]]]
class Choices(S):
    """Ce que la personne a coché ou réglé sur l'écran du plan, des accords ou des notes. Prime sur la phrase."""
    clean: bool = None; denoise: U = None; dereverb: U = None; separate: bool = None; keep_edits: bool = None; reroll: bool = None
    tune: Optional[LEVEL] = None; vibrato: Annotated[float, Field(ge=0, le=3)] = None; expression: Annotated[float, Field(ge=.3, le=2)] = None; semitones: f(-24, 24) = None
    voice: Optional[Id] = None; gender: Optional[Literal["femme", "homme"]] = None; strength: Annotated[float, Field(ge=0, le=1)] = None
    choir: Optional[PRESET] = None; style: Optional[STYLE] = None; instruments: Optional[list[GMS]] = Field(None, min_length=1, max_length=len(compose.GM)); bpm: f(40, 220) = None
    presence: Annotated[float, Field(ge=-12, le=12)] = None; chords: CHORDS = Field(None, max_length=1500); notes: NOTES = Field(None, max_length=5000)
    @field_validator("chords")
    @classmethod
    def known(cls, v): [c and compose.parse_chord(c) for c in v or []]; return v


T = Annotated[float, Field(ge=0, le=7200, allow_inf_nan=False)]
class E(S): start: Optional[T] = None; end: Optional[T] = None
def e(name, **fields): return type("E_" + name, (E,), {"__annotations__": {"do": Literal[name], **{k: v[0] for k, v in fields.items()}}, **{k: v[1] for k, v in fields.items() if len(v) > 1}})
req = lambda lo, hi: Annotated[float, Field(ge=lo, le=hi, allow_inf_nan=False)]
EDITS = [e("garder"), e("couper"), e("muet"), e("inverser"), e("volume", db=(req(-60, 24),)), e("fondu_entree", seconds=(req(.01, 60),)), e("fondu_sortie", seconds=(req(.01, 60),)), e("normaliser", lufs=(req(-40, -8),)),
         e("vitesse", factor=(req(.5, 2),)), e("hauteur", semitones=(req(-12, 12),)), e("silences", min=(req(.2, 10),), keep=(req(0, 2), .25)), e("egaliser", low=(req(-24, 24), 0.0), mid=(req(-24, 24), 0.0), high=(req(-24, 24), 0.0)),
         e("compresser", amount=(req(0, 1),)), e("reverbe", amount=(req(0, 1),), seconds=(req(.2, 6), 1.8)), e("echo", amount=(req(0, 1),), time=(req(.05, 2), .35)), e("debruiter", amount=(req(0, 1),)), e("telephone"), e("mono"),
         e("repeter", times=(Annotated[int, Field(ge=2, le=16)],)), e("inserer_silence", seconds=(req(.05, 60),)), e("ajouter", asset=(Id,), fade=(req(0, 10), 0.0)), e("superposer", asset=(Id,), db=(req(-60, 24), 0.0))]
from typing import Union
Step = Annotated[Union[tuple(EDITS)], Field(discriminator="do")]
class Edit(On): steps: list[Step] = Field(min_length=1, max_length=40)


class Train(S): dataset: Id; name: Annotated[str, Field(min_length=1, max_length=80)]; mode: Literal["rapide", "complet"] = "rapide"; resume: Optional[Id] = None; lr: f(1e-6, 1e-2) = None; steps: Annotated[int, Field(ge=10, le=20000)] = 300; batch: Annotated[int, Field(ge=1, le=16)] = 2; save_every: Annotated[int, Field(ge=10, le=20000)] = 100


OPS = {"analyze": Analyze, "separate": Separate, "clean": Clean, "tune": Tune, "convert": Convert, "choir": Choir, "accompany": Accompany, "mix": Mix, "versions": Versions, "edit": Edit}


def parse(model, v):
    try: return model.model_validate(v).model_dump(exclude_unset=True)
    except ValidationError as x:
        r = x.errors()[0]; m = str(r.get("ctx", {}).get("error", "")) if r["type"] == "value_error" else ""
        raise ValueError(m or f"Réglage refusé ({'.'.join(str(l) for l in r['loc'])[:80] or 'demande'}) : valeur inconnue ou hors limites.")


def check(op, params):
    """Retourne (paramètres sûrs, pistes citées, voix citées)."""
    if op not in OPS: raise ValueError("Opération inconnue.")
    q = parse(OPS[op], params)
    A = [q[k] for k in ("asset", "arrangement") if q.get(k)] + [t["asset"] for t in q.get("tracks", [])] + [s["asset"] for s in q.get("steps", []) if s.get("asset")]
    return q, A, [v for v in [q.get("voice"), *(q.get("voices") or [])] if v]
