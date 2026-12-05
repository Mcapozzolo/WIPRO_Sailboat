"""Offline-Test der Drift-Oberfläche mit künstlichen Daten (ohne Internet, ohne die echten Sammler-Daten).

  1. legt Testdaten im Aufbau des Sammlers an (tests/testdaten.py) – in einem Temp-Ordner
  2. rechnet jede Quellen-Kombination jedes Gebiets (Vorhersage + Wirklichkeit)
  3. prüft Fehlermeldungen (Start an Land, HYCOM vor dem ersten Lauf)
  4. prüft die Webschnittstelle (Flask-Testclient)
  5. prüft, dass im Datenordner keine Datei verändert, angelegt oder gelöscht wurde

Aufruf (im Ordner drift-ui):  .venv/bin/python tests/offline_test.py
"""
import hashlib
import itertools
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="driftui_test_"))
VORHANDEN = os.environ.get("DRIFTUI_TESTDATEN")       # zum Entwickeln: schon erzeugte Testdaten verwenden
DATEN = Path(VORHANDEN) if VORHANDEN else TMP / "daten"
os.environ["DRIFTUI_DATEN"] = str(DATEN)
ZUSATZ = TMP / "zusatz"
os.environ["DRIFTUI_ZUSATZ"] = str(ZUSATZ)
os.environ["DRIFTUI_ARBEIT"] = str(TMP / "arbeit")
os.environ.setdefault("MPLBACKEND", "Agg")
PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))
sys.path.insert(0, str(PROJEKT / "tests"))

import testdaten  # noqa: E402

fehler = []


def pruefe(ok, text):
    print(("  OK    " if ok else "  FEHLT ") + text, flush=True)
    if not ok:
        fehler.append(text)


def fingerabdruck(ordner):
    h = hashlib.sha256()
    for p in sorted(ordner.rglob("*")):
        st = p.stat()
        h.update(f"{p.relative_to(ordner)}|{st.st_size}|{st.st_mtime_ns}".encode())
        if p.is_file():
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def main():
    print("Testdaten anlegen ...", flush=True)
    if not VORHANDEN:
        testdaten.erzeugen(DATEN)
    testdaten.zusatz_erzeugen(ZUSATZ)
    vorher = fingerabdruck(DATEN), fingerabdruck(ZUSATZ)

    from driftui import konfig as K
    from driftui.antrieb import DatenFehlen
    from driftui.datenindex import INDEX
    from driftui.simulation import pruefen, rechnen
    (TMP / "arbeit").mkdir()
    t = time.time()
    INDEX.aufbauen()
    print(f"Index: {INDEX.meldung} ({time.time() - t:.1f} s)")
    pruefe(all(INDEX.uebersicht()[q]["laeufe"] > 0 for q in INDEX.uebersicht()), "jede Quelle hat Läufe")

    starts = {"MED": (6.5, 42.6), "NSEE": (7.5, 54.5), "ATL": (-20.0, 45.0)}
    for g, cfg in K.GEBIETE.items():
        echte = lambda liste: [q for q in liste if K.QUELLEN[q]["typ"] != "null" and not K.QUELLEN[q].get("analyse")]  # noqa
        kombis = list(itertools.product(echte(cfg["strom"]), echte(cfg["wind"]), cfg["stokes"]))
        zusatz = [q for q in cfg["wind"] if K.QUELLEN[q].get("analyse")][0]
        kombis += [("null_strom", cfg["wind"][0], "null_stokes"), (cfg["strom"][0], "null_wind", "null_stokes"),
                   ("null_strom", "null_wind", "wind"), (cfg["strom"][0], zusatz, "null_stokes"),
                   (cfg["strom"][0], zusatz, "wind")]
        for strom, wind, stokes in kombis:
            tag = "2026-11-04" if strom == "hycom" else "2026-11-03"
            a = pruefen({"gebiet": g, "tag": tag, "stunde": 6, "dauer_h": 36, "boote": 3, "objekt": 57,
                         "lon": starts[g][0], "lat": starts[g][1], "strom": strom, "wind": wind,
                         "stokes": stokes})
            t = time.time()
            try:
                e = rechnen(a)
            except Exception as ex:
                pruefe(False, f"{g} {strom}/{wind}/{stokes}: {type(ex).__name__}: {ex}")
                continue
            v, w = e["vorhersage"], e["wirklichkeit"]
            weg = max(e["weg_wirklichkeit_km"])
            # Abstand V/W darf 0 sein, wenn keine Quelle Vorhersageläufe hat (alles Null oder Analyse)
            ohne_laeufe = (strom == "null_strom" and (wind == "null_wind" or K.QUELLEN[wind].get("analyse"))
                           and stokes in ("null_stokes", "wind"))
            stillstand = strom == "null_strom" and wind == "null_wind"
            ok = (len(v["lon"]) == 3 and len(v["zeit"]) > 10 and (weg < 0.5 if stillstand else weg > 1)
                  and (ohne_laeufe or stillstand or max(e["abstand_ende_km"]) > 0.01))
            pruefe(ok, f"{g:4s} {strom:13s} {wind:15s} {str(stokes):17s} {time.time() - t:4.1f} s  "
                       f"Weg {weg:5.1f} km, Abstand V/W {max(e['abstand_ende_km']):5.1f} km, "
                       f"Läufe W-Strom {len(w['laeufe']['strom'])}, Status {v['boote'][0]['status_de']}")

    # Vorhersage verwendet genau einen Lauf, Wirklichkeit mehrere
    a = pruefen({"gebiet": "MED", "tag": "2026-11-03", "stunde": 0, "dauer_h": 72, "boote": 2, "lon": 6.0,
                 "lat": 43.0})
    e = rechnen(a)
    pruefe(len(e["vorhersage"]["laeufe"]["strom"]) == 1 and len(e["wirklichkeit"]["laeufe"]["strom"]) >= 3,
           f"Vorhersage 1 Lauf, Wirklichkeit {len(e['wirklichkeit']['laeufe']['strom'])} Läufe "
           f"({', '.join(e['wirklichkeit']['laeufe']['wind'][:3])} ...)")
    # Start an Land
    try:
        rechnen(pruefen({"gebiet": "MED", "tag": "2026-11-03", "stunde": 0, "dauer_h": 12, "boote": 1,
                         "lon": 8.2, "lat": 44.2}))
        pruefe(False, "Start an Land wird abgelehnt")
    except DatenFehlen as ex:
        pruefe("Land" in str(ex), f"Start an Land: {ex}")
    # Startpunkt ausserhalb eines kleinen Modellgebiets (BSH 900 m reicht nur bis 6,2° O)
    try:
        rechnen(pruefen({"gebiet": "NSEE", "tag": "2026-11-03", "stunde": 0, "dauer_h": 72, "boote": 2,
                         "lon": 4.0, "lat": 55.5, "strom": "bsh_900m"}))
        pruefe(False, "Start ausserhalb BSH 900 m wird abgelehnt")
    except DatenFehlen as ex:
        pruefe("ausserhalb des Modellgebiets" in str(ex), f"Start ausserhalb BSH 900 m: {ex}")
    # HYCOM vor dem ersten Lauf
    try:
        rechnen(pruefen({"gebiet": "ATL", "tag": "2026-11-02", "stunde": 0, "dauer_h": 12, "boote": 1,
                         "lon": -20, "lat": 45, "strom": "hycom"}))
        pruefe(False, "HYCOM 02.11. wird abgelehnt")
    except DatenFehlen as ex:
        pruefe("HYCOM" in str(ex), f"HYCOM 02.11.: {ex}")
    # Seed: fest -> gleiche Boote, frei -> andere Boote
    basis = {"gebiet": "ATL", "tag": "2026-11-03", "stunde": 0, "dauer_h": 24, "boote": 4, "lon": -20, "lat": 45}
    e1 = rechnen(pruefen(dict(basis)))
    e2 = rechnen(pruefen(dict(basis, wind="gfs")))
    e3 = rechnen(pruefen(dict(basis, seed_fest=False)))
    e4 = rechnen(pruefen(dict(basis, seed=7)))
    pruefe(e1["auftrag"]["seed"] == 1 and e2["auftrag"]["seed"] == 1, "Standard: fester Seed 1")
    pruefe(e3["auftrag"]["seed_fest"] is False and e3["vorhersage"]["lon"] != e1["vorhersage"]["lon"],
           f"Seed nicht fest: anderer Seed ({e3['auftrag']['seed']}), andere Bahnen")
    pruefe(e4["vorhersage"]["lon"] != e1["vorhersage"]["lon"], "Seed 7 gibt andere Boote als Seed 1")
    e1b = rechnen(pruefen(dict(basis)))
    pruefe(e1b["vorhersage"]["lon"] == e1["vorhersage"]["lon"], "gleicher Seed, gleiche Daten -> identische Bahnen")
    # Null-Quellen: ohne Strömung und ohne Wind fast keine Bewegung (nur Leeway-Offset)
    e0 = rechnen(pruefen(dict(basis, strom="null_strom", wind="null_wind")))
    pruefe(max(e0["weg_vorhersage_km"]) < 0.5,
           f"Strömung=0 und Wind=0: Weg {max(e0['weg_vorhersage_km']):.1f} km statt {max(e1['weg_vorhersage_km']):.1f} km")
    pruefe(e0["datengebiet"] is None and any("Wind = 0" in h for h in e0["hinweise"]), "Hinweise bei Null-Quellen")
    ew = rechnen(pruefen(dict(basis, wind="null_wind")))
    vw = ew["vorhersage"]["lon"]
    pruefe(all(abs(vw[b][-1] - vw[0][-1]) < 1e-4 for b in range(len(vw))),
           "Wind = 0: alle Boote gleich (nur Strömung)")
    ea = rechnen(pruefen(dict(basis, wind="cmems_wind_atl")))
    pruefe(any("Analyse" in h for h in ea["hinweise"]) and ea["wirklichkeit"]["laeufe"]["wind"] == ["01.11. 00 UTC"],
           "Copernicus-Wind: Analyse, ein Lauf, Hinweis")
    # Ältere Aufträge mit Stokes-Schalter
    pruefe(pruefen(dict(basis, stokes="cmems_glo_wav_atl", stokes_an=False))["stokes"] == "null_stokes",
           "alter Auftrag mit stokes_an=False -> keine Stokes-Drift")
    # Daten reichen nicht: 08.11. + 168 h
    e = rechnen(pruefen({"gebiet": "ATL", "tag": "2026-11-08", "stunde": 18, "dauer_h": 168, "boote": 1,
                         "lon": -20, "lat": 45}))
    pruefe(any("reichen nur bis" in h for h in e["hinweise"]), "Hinweis, wenn die Daten nicht reichen: "
           + " / ".join(e["hinweise"]))
    # Ungültige Eingabe
    for falsch, text in (({"gebiet": "MED", "tag": "2026-11-12", "lon": 6, "lat": 43}, "Tag ausserhalb"),
                         ({"gebiet": "MED", "tag": "2026-11-03", "lon": -20, "lat": 45}, "Punkt ausserhalb"),
                         ({"gebiet": "ATL", "tag": "2026-11-03", "lon": -20, "lat": 45, "strom": "bsh_5km"},
                          "Quelle passt nicht")):
        try:
            pruefen(falsch)
            pruefe(False, text)
        except ValueError as ex:
            pruefe(True, f"{text}: {ex}")

    # Webschnittstelle
    from driftui import web
    c = web.app.test_client()
    m = c.get("/api/meta").get_json()
    pruefe(len(m["bootstypen"]) == 85 and m["index"]["bereit"], f"/api/meta: {len(m['bootstypen'])} Bootstypen")
    pruefe(c.get("/").status_code == 200, "Startseite")
    r = c.post("/api/simulation", json={"gebiet": "NSEE", "tag": "2026-11-05", "stunde": 12, "dauer_h": 24,
                                        "boote": 4, "objekt": 1, "lon": 7.5, "lat": 54.5, "wind": "dini",
                                        "strom": "bsh_900m", "stokes": "cmems_nws_wav"})
    aid = r.get_json()["id"]
    for _ in range(300):
        s = c.get(f"/api/auftrag/{aid}").get_json()
        if s["status"] in ("fertig", "fehler"):
            break
        time.sleep(0.2)
    pruefe(s["status"] == "fertig", f"Web-Auftrag: {s['status']} {s.get('fehler', '')} {s['meldungen'][-1:]}")
    pruefe(c.get(f"/api/ergebnis/{aid}").status_code == 200, "Ergebnis abrufbar")
    pruefe(len(c.get("/api/ergebnisse").get_json()) >= 1, "Liste der Ergebnisse")
    png = c.get(f"/api/bild/{aid}.png")
    pruefe(png.status_code == 200 and png.data[:4] == b"\x89PNG", f"Karte als Bild ({len(png.data) // 1000} kB)")
    pruefe(all(c.get(f"/api/land/{g}").status_code == 200 for g in K.GEBIETE) and
           c.get("/api/laender").status_code == 200 and c.get("/static/leaflet/leaflet.js").status_code == 200,
           "Kartengrundlagen und Leaflet werden mitgeliefert")
    pruefe(c.post("/api/simulation", json={"gebiet": "X"}).status_code == 400, "ungültiger Auftrag -> 400")
    pruefe(c.get("/api/ergebnis/..%2F..%2Fetc").status_code == 404, "kein Zugriff ausserhalb")

    nachher = fingerabdruck(DATEN), fingerabdruck(ZUSATZ)
    pruefe(vorher == nachher, "Datenordner unverändert (keine Datei geändert, angelegt oder gelöscht)")
    reste = list((TMP / "arbeit" / "tmp").iterdir())
    pruefe(not reste, "keine Antriebsdateien liegengeblieben")
    try:
        K.schreibbar(DATEN / "x.nc")
        pruefe(False, "Schreibsperre für den Datenordner")
    except PermissionError:
        pruefe(True, "Schreibsperre für den Datenordner greift")
    try:
        K.schreibbar(ZUSATZ / "x.nc")
        pruefe(False, "Schreibsperre für die Zusatzdaten")
    except PermissionError:
        pruefe(True, "Schreibsperre für die Zusatzdaten greift")

    print("\nTestordner:", TMP)
    print("ERGEBNIS:", "alles ok" if not fehler else f"{len(fehler)} Fehler")
    return 1 if fehler else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
