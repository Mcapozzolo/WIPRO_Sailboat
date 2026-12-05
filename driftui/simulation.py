"""Eine Simulation: Antrieb für Vorhersage und Wirklichkeit bauen, OpenDrift Leeway zweimal rechnen."""
import datetime as dt
import logging
import math
import tempfile
from pathlib import Path

import numpy as np

from . import konfig as K
from .antrieb import (DatenFehlen, laden, lauf_text, null_feld, plan, randwerte, schreiben, stokes_aus_wind, wert_am_punkt,
                      zeit_text)
from .datenindex import INDEX, sek

log = logging.getLogger("driftui")
MODI = ("vorhersage", "wirklichkeit")

STATUS_DE = {"active": "treibt", "stranded": "gestrandet", "missing_data": "Datengebiet verlassen",
             "outside": "Datengebiet verlassen", "capsized": "gekentert"}

_BOOTSTYPEN = None


def bootstypen():
    """[(nummer, kürzel, beschreibung)] aller Leeway-Objekttypen."""
    global _BOOTSTYPEN
    if _BOOTSTYPEN is None:
        from opendrift.models.leeway import Leeway
        o = Leeway(loglevel=50)
        _BOOTSTYPEN = [(k, p["OBJKEY"], p["Description"]) for k, p in o.leewayprop.items()]
    return _BOOTSTYPEN


def pruefen(a):
    """Eingaben prüfen und normalisieren; wirft ValueError mit verständlicher Meldung."""
    g = K.GEBIETE.get(a.get("gebiet"))
    if not g:
        raise ValueError("Unbekanntes Gebiet")
    if a.get("tag") not in K.TAGE:
        raise ValueError("Starttag muss in der Vergleichswoche liegen")
    stunde = int(a.get("stunde", 0))
    if stunde not in K.STARTSTUNDEN:
        raise ValueError("Ungültige Startstunde")
    dauer = int(a.get("dauer_h", 48))
    if not 1 <= dauer <= K.MAX_DAUER_H:
        raise ValueError(f"Dauer 1 bis {K.MAX_DAUER_H} Stunden")
    n = int(a.get("boote", 5))
    if not 1 <= n <= K.MAX_BOOTE:
        raise ValueError(f"1 bis {K.MAX_BOOTE} Boote")
    obj = int(a.get("objekt", K.STANDARD_OBJEKT))
    if obj not in {b[0] for b in bootstypen()}:
        raise ValueError("Unbekannter Bootstyp")
    lon, lat = float(a["lon"]), float(a["lat"])
    w, o, s, nn = g["bbox"]
    if not (w <= lon <= o and s <= lat <= nn):
        raise ValueError(f"Startpunkt liegt nicht im Gebiet {g['name']}")
    q = {}
    for art in ("strom", "wind", "stokes"):
        wahl = a.get(art) or g[art][0]
        if art == "stokes" and a.get("stokes_an") is False:     # ältere Aufträge mit Stokes-Schalter
            wahl = "null_stokes"
        if wahl not in g[art]:
            raise ValueError(f"Quelle {wahl} gibt es für {g['name']} nicht")
        q[art] = wahl
    radius = float(a.get("radius_m", 0) or 0)
    if not 0 <= radius <= 50000:
        raise ValueError("Streuradius 0 bis 50 000 m")
    seed_fest = a.get("seed_fest", True) not in (False, "false", 0, "0")
    if seed_fest:
        seed = int(a.get("seed", K.STANDARD_SEED) if a.get("seed") not in (None, "") else K.STANDARD_SEED)
        if not 0 <= seed <= 999_999_999:
            raise ValueError("Seed 0 bis 999 999 999")
    else:
        import secrets
        seed = secrets.randbelow(1_000_000)
    return {"gebiet": a["gebiet"], "tag": a["tag"], "stunde": stunde, "dauer_h": dauer, "boote": n,
            "objekt": obj, "lon": lon, "lat": lat, "stokes_an": q["stokes"] != "null_stokes",
            "radius_m": radius, "seed": seed, "seed_fest": seed_fest, **q}


def ausschnitt(a):
    """Rechteck um den Startpunkt, gross genug für die Dauer (bis ~1,2 m/s Drift), im Gebiet ±1°."""
    r_lat = 0.4 + a["dauer_h"] * 0.04
    r_lon = r_lat / max(math.cos(math.radians(a["lat"])), 0.3)
    w, o, s, n = K.GEBIETE[a["gebiet"]]["bbox"]
    return (max(a["lon"] - r_lon, w - 1), min(a["lon"] + r_lon, o + 1),
            max(a["lat"] - r_lat, s - 1), min(a["lat"] + r_lat, n + 1))


def km(lon1, lat1, lon2, lat2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    d = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(d))


def leeway(dateien, a, ende, stokes):
    from opendrift.models.leeway import Leeway
    from opendrift.readers import reader_netCDF_CF_generic as rg
    o = Leeway(loglevel=50, seed=a["seed"])     # OpenDrift setzt den Zufallsgenerator selbst (Standard: 0)
    o.add_reader([rg.Reader(str(p)) for p in dateien])
    o.set_config("drift:stokes_drift", stokes)
    t0 = dt.datetime.strptime(a["tag"], "%Y-%m-%d") + dt.timedelta(hours=a["stunde"])
    o.seed_elements(lon=a["lon"], lat=a["lat"], radius=a["radius_m"], number=a["boote"], time=t0,
                    object_type=a["objekt"])
    if K.QUELLEN[a["wind"]]["typ"] == "null":
        # Wind = 0 soll die ganze Winddrift wegnehmen. Leeway hat aber einen Zufallsanteil und bei manchen
        # Typen einen festen Anteil, die auch ohne Wind wirken (in willkürlicher Richtung) -> auch auf 0.
        for name in ("downwind_eps", "crosswind_eps", "downwind_offset", "crosswind_offset"):
            werte = getattr(o.elements_scheduled, name, None)
            if werte is not None:
                werte[...] = 0
    o.run(end_time=ende, time_step=K.ZEITSCHRITT_S, time_step_output=K.AUSGABE_S)
    r = o.result
    lon, lat = np.array(r.lon.values), np.array(r.lat.values)   # (boot, zeit), NaN nach dem Deaktivieren
    status = np.array(r.status.values)
    namen = str(r.status.attrs.get("flag_meanings", "")).split()
    zeiten = [str(t)[:16] for t in r.time.values]
    _schliessen(o)
    del o, r
    boote = []
    for b in range(lon.shape[0]):
        ok = np.where(np.isfinite(lon[b]))[0]
        k = int(ok[-1]) if ok.size else 0
        code = int(status[b, k]) if np.isfinite(status[b, k]) else 0
        name = namen[code] if code < len(namen) else str(code)
        boote.append({"ende_index": k, "status": name, "status_de": STATUS_DE.get(name, name),
                      "ende_zeit": zeiten[k]})
    return {"zeit": zeiten, "lon": _json(lon), "lat": _json(lat), "boote": boote,
            "lon_np": lon, "lat_np": lat}


def _schliessen(o):
    """Antriebsdateien schliessen (Windows kann offene Dateien nicht löschen)."""
    import gc
    readers = getattr(getattr(o, "env", None), "readers", None) or getattr(o, "readers", {}) or {}
    for rd in list(readers.values()):
        for name in ("Dataset", "dataset", "ds"):
            ds = getattr(rd, name, None)
            if ds is not None and hasattr(ds, "close"):
                try:
                    ds.close()
                except Exception:
                    pass
    gc.collect()


def _json(x):
    return [[None if not np.isfinite(v) else round(float(v), 5) for v in zeile] for zeile in x]


def rechnen(a, melde=lambda t: None):
    t0 = dt.datetime.strptime(a["tag"], "%Y-%m-%d") + dt.timedelta(hours=a["stunde"])
    t1 = t0 + dt.timedelta(hours=a["dauer_h"])
    bbox = ausschnitt(a)
    hinweise, laeufe, ende, letzter = [], {m: {} for m in MODI}, t1, []

    from opendrift.readers.reader_global_landmask import get_mask   # dieselbe Landmaske wie OpenDrift (einmal geladen)
    if get_mask().contains(float(a["lon"]), float(a["lat"])):
        raise DatenFehlen("Der Startpunkt liegt an Land. Bitte einen Punkt auf dem Wasser anklicken.")

    arten = ["strom", "wind"] + (["stokes"] if a["stokes_an"] else [])
    typ = {art: K.QUELLEN[a[art]]["typ"] for art in ("strom", "wind", "stokes")}
    K.TEMP.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=K.schreibbar(K.TEMP), prefix="lauf_", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        felder = {m: {} for m in MODI}
        for m in MODI:
            for art in arten:
                q = a[art]
                if typ[art] == "aus_wind":
                    continue
                if typ[art] == "null":
                    felder[m][art] = null_feld(bbox, t0, t1)
                    laeufe[m][art] = ["keine (0)"]
                    continue
                melde(f"{m.capitalize()}: {K.QUELLEN[q]['name']} lesen ...")
                p, e, ls = plan(q, m, t0, t1)
                felder[m][art] = laden(q, p, bbox)
                laeufe[m][art] = [lauf_text(x) for x in ls]
                ende = min(ende, e)
                if m == "wirklichkeit" and not K.QUELLEN[q].get("analyse"):
                    letzter.append(max(e["lauf"] for e in INDEX.eintraege(q)))
            if a["stokes_an"] and K.QUELLEN[a["stokes"]]["typ"] == "aus_wind":
                felder[m]["stokes"] = stokes_aus_wind(*felder[m]["wind"])
                laeufe[m]["stokes"] = ["aus dem Wind"]
        if ende <= t0 + dt.timedelta(hours=1):
            raise DatenFehlen("Die Daten reichen nicht über den Start hinaus.")
        if ende < t1:
            hinweise.append(f"Die Daten reichen nur bis {zeit_text(ende)} UTC; die Simulation endet dort "
                            f"({(ende - t0).total_seconds() / 3600:.0f} statt {a['dauer_h']} h).")
        zs, la, lo, u, _ = felder["vorhersage"]["strom"]
        gueltig = np.isfinite(u[0])
        jj, ii = np.where(gueltig.any(axis=1))[0], np.where(gueltig.any(axis=0))[0]
        datengebiet = ([float(lo[ii.min()]), float(lo[ii.max()]), float(la[jj.min()]), float(la[jj.max()])]
                       if jj.size and typ["strom"] != "null" else None)
        if typ["strom"] != "null" and not wert_am_punkt(la, lo, u, a["lon"], a["lat"]):
            raise DatenFehlen(f"Am Startpunkt hat {K.QUELLEN[a['strom']]['name']} keine Strömung: Der Punkt liegt "
                              "ausserhalb des Modellgebiets oder im Modell an Land. Bitte einen anderen Startpunkt "
                              "oder eine andere Strömungsquelle wählen.")
        ergebnis = {}
        for m in MODI:
            dateien = []
            for art, (z, la, lo, u, v) in felder[m].items():
                z, u, v = randwerte(z, u, v, t0, ende)
                pfad = tmp / f"{m}_{art}.nc"
                schreiben(pfad, art, z, la, lo, u, v)
                dateien.append(pfad)
            melde(f"{m.capitalize()}: OpenDrift rechnet {a['boote']} Boote ...")
            try:
                ergebnis[m] = leeway(dateien, a, ende, a["stokes_an"])
            except ValueError as e:
                if "Missing variables" in str(e) or "first timestep" in str(e):
                    raise DatenFehlen("OpenDrift fand am Startpunkt keine Strömung oder keinen Wind (Punkt am Rand "
                                      "oder ausserhalb des Modellgebiets). Bitte den Startpunkt weiter ins Gebiet "
                                      "der gewählten Quelle legen.") from e
                raise
            ergebnis[m]["laeufe"] = laeufe[m]

    # Kennzahlen: Abstand der Endpunkte je Boot und der Schwerpunkte über die Zeit
    v, w = ergebnis["vorhersage"], ergebnis["wirklichkeit"]
    nz = min(v["lon_np"].shape[1], w["lon_np"].shape[1])
    abstand = []
    for b in range(a["boote"]):
        kv, kw = v["boote"][b]["ende_index"], w["boote"][b]["ende_index"]
        abstand.append(round(float(km(v["lon_np"][b, kv], v["lat_np"][b, kv], w["lon_np"][b, kw],
                                      w["lat_np"][b, kw])), 2))
    schwer = []
    for i in range(nz):
        with np.errstate(all="ignore"):
            pv = np.nanmean(v["lon_np"][:, i]), np.nanmean(v["lat_np"][:, i])
            pw = np.nanmean(w["lon_np"][:, i]), np.nanmean(w["lat_np"][:, i])
        d = km(pv[0], pv[1], pw[0], pw[1])
        schwer.append(None if not np.isfinite(d) else round(float(d), 2))
    weg = []
    for e in (v, w):
        k = [b["ende_index"] for b in e["boote"]]
        weg.append([round(float(km(a["lon"], a["lat"], e["lon_np"][b, k[b]], e["lat_np"][b, k[b]])), 2)
                    for b in range(a["boote"])])
    for e in (v, w):
        del e["lon_np"], e["lat_np"]
    if not a["stokes_an"]:
        hinweise.append("Stokes-Drift ist aus (Standard bei Leeway: die Koeffizienten enthalten den Welleneinfluss "
                        "bereits grösstenteils).")
    if typ["strom"] == "null":
        hinweise.append("Strömung = 0: die Boote treiben nur durch den Wind (und die Wellen, falls gewählt).")
    if typ["wind"] == "null":
        hinweise.append("Wind = 0: keine Drift durch den Wind. Auch der Zufalls- und Festanteil von Leeway "
                        "(der sonst ohne Wind in willkürliche Richtung wirken würde) ist ausgeschaltet; alle Boote "
                        "bewegen sich darum gleich, nur mit Strömung und Wellen.")
    if K.QUELLEN[a["wind"]].get("analyse"):
        hinweise.append("Der Copernicus-Wind ist eine Analyse aus Messungen und keine Vorhersage: Vorhersage und "
                        "Wirklichkeit verwenden hier denselben Wind.")
    hinweise.append(f"Zufallszahlen: Seed {a['seed']}" + (" (fest – gleiche Boote wie in anderen Läufen mit "
                    "gleichem Seed, Bootstyp und gleicher Anzahl)" if a.get("seed_fest", True) else " (zufällig gewählt)") + ".")
    if letzter and ende > min(letzter) + dt.timedelta(hours=12):
        hinweise.append(f"Ab dem letzten gesammelten Lauf ({lauf_text(min(letzter))}) ist auch die "
                        "„Wirklichkeit“ nur noch Vorhersage.")
    return {"auftrag": a, "ausschnitt": bbox, "datengebiet": datengebiet, "hinweise": hinweise,
            "vorhersage": v, "wirklichkeit": w,
            "abstand_ende_km": abstand, "abstand_schwerpunkt_km": schwer[:nz],
            "weg_vorhersage_km": weg[0], "weg_wirklichkeit_km": weg[1],
            "quellen": {art: K.QUELLEN[a[art]]["name"] for art in ("strom", "wind", "stokes")},
            "objekt": next(f"{b[0]} {b[1]} – {b[2]}" for b in bootstypen() if b[0] == a["objekt"])}
