"""Cas de test réel de bout en bout via l'API : importe un chant et envoie une demande en français.
Usage : python scripts/demo_ewe.py fichier "demande" [id_projet]"""
import json, sys, time, httpx
c = httpx.Client(base_url="http://127.0.0.1:7870/api", timeout=120); f, text = sys.argv[1:3]
def wait(j):
    t = time.time()
    while True:
        j = c.get(f"/jobs/{j['id']}").json()
        if j["status"] not in ("attente", "en cours"): break
        print(f"  {time.time() - t:4.0f}s {j['progress']:.0%} {j['message']}", flush=True); time.sleep(15)
    if j["status"] != "terminée": raise SystemExit(f"{j['status']} : {j['error']}")
    print(f"  {j['op']} : {j['ended'] - j['started']:.0f} s, pic mémoire {j['result']['peak_mb']} Mo"); return j
if len(sys.argv) > 3: pid = sys.argv[3]; src = next(a["id"] for a in c.get(f"/projects/{pid}").json()["assets"] if a["kind"] == "source")
else:
    P = c.get("/projects").json(); e = [p for p in P if p["n"] == 0]; pid = (e[0] if e else c.post("/projects", json={"name": "Chant éwé"}).json())["id"]; c.patch(f"/projects/{pid}", json={"name": "Chant éwé"})
    r = c.post(f"/projects/{pid}/import", files={"file": open(f, "rb")}).json(); src = r["asset"]["id"]; wait(r["job"])
r = c.post(f"/projects/{pid}/agent", json={"text": text, "asset": src}).json(); print("Projet", pid, "| Compris :", ", ".join(r["summary"])); print("Plan :", [s["as"] for s in r["steps"]])
j = wait(r["job"]); A = {a["id"]: a for a in c.get(f"/projects/{pid}").json()["assets"]}
for s in j["result"]["steps"]:
    for i in s["assets"]:
        a = A[i]; m = a["meta"]; print(f"  {'cache ' if s['cached'] else ''}{a['kind']:12s} {a['label']:32s}", {k: m[k] for k in ("duration", "lufs", "peak_db", "phonetic", "chord_melody_fit", "sync_error_ms", "bpm") if k in m}, m.get("quality", ""))
print("Alertes :", j["result"]["checks"])
