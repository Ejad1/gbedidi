// Lecteur multipiste synchrone (Web Audio). Aperçu fidèle des niveaux, panoramiques et égaliseurs ;
// compression, réverbération et mastering ne s'entendent que dans le mixage calculé.
const db = v => 10 ** (v / 20);
export class Player {
  constructor() { this.ctx = null; this.buf = new Map(); this.src = []; this.t0 = 0; this.pos = 0; this.playing = false; this.nodes = new Map(); this.dur = 0; this.list = []; this.vol = 1; }
  async load(id) {
    this.ctx ??= new AudioContext({ sampleRate: 48000 });
    if (!this.buf.has(id)) {
      const r = await fetch(`/api/assets/${id}/file?format=${this.format || "wav"}`); if (!r.ok) throw new Error("Piste illisible");
      this.buf.set(id, await this.ctx.decodeAudioData(await r.arrayBuffer()));
      while (this.buf.size > 24) { const k = [...this.buf.keys()].find(k => !this.list.some(t => t.id === k)); if (!k) break; this.buf.delete(k); }   // mémoire bornée
    }
    return this.buf.get(id);
  }
  // list : [{id, offset, gain(dB), pan, low, mid, high, on}]
  async set(list) {
    const was = this.playing, at = this.time(); this.list = list; if (was) this.stopNodes();
    await Promise.all(list.map(t => this.load(t.id)));
    if (this.list !== list) return;
    this.dur = Math.max(0, ...list.map(t => this.buf.get(t.id).duration + (t.offset || 0)));
    if (was) this.start(Math.min(at, this.dur));
  }
  start(at = this.pos) {
    this.stopNodes(); this.ctx.resume(); if (!this.out) { this.out = this.ctx.createGain(); this.out.gain.value = this.vol; this.out.connect(this.ctx.destination); } this.t0 = this.ctx.currentTime + .05 - at; this.nodes = new Map();
    for (const t of this.list) {
      const s = this.ctx.createBufferSource(); s.buffer = this.buf.get(t.id);
      const f = [["lowshelf", 180], ["peaking", 900], ["highshelf", 8000]].map(([k, q]) => { const b = this.ctx.createBiquadFilter(); b.type = k; b.frequency.value = q; return b; });
      const g = this.ctx.createGain(), p = this.ctx.createStereoPanner(); [s, ...f, g, p, this.out].reduce((a, b) => (a.connect(b), b));
      this.nodes.set(t.id, { f, g, p }); this.tweak(t);
      const o = t.offset || 0, d = at - o; if (d < s.buffer.duration) s.start(this.t0 + Math.max(o, at), Math.max(0, d)); this.src.push(s);
    }
    this.playing = true;
  }
  tweak(t) {
    const n = this.nodes.get(t.id); if (!n) return; const c = this.ctx.currentTime;
    n.g.gain.setTargetAtTime(t.on === false ? 0 : db(t.gain || 0), c, .015); n.p.pan.setTargetAtTime(t.pan || 0, c, .015);
    [t.low, t.mid, t.high].forEach((v, i) => n.f[i].gain.setTargetAtTime(v || 0, c, .015));
  }
  stopNodes() { this.src.forEach(s => { try { s.stop(); } catch {} }); this.src = []; }
  pause() { this.pos = this.time(); this.stopNodes(); this.playing = false; }
  time() { return this.playing ? Math.max(0, Math.min(this.ctx.currentTime - this.t0, this.dur || 1e9)) : this.pos; }
  volume(v) { this.vol = v; this.out?.gain.setTargetAtTime(v, this.ctx.currentTime, .015); }
  seek(t) { this.pos = Math.max(0, t); if (this.playing) this.start(this.pos); }
}
