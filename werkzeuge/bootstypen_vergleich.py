"""Vergleich mehrerer Leeway-Bootstypen (Bericht Abschnitt 5.6): gleiche Daten, gleicher Start, gleicher Seed.

Rechnet für jeden Bootstyp eine Simulation (wie die Weboberfläche, die Ergebnisse erscheinen dort auch unter
„Frühere Simulationen“) und erzeugt im Ordner ~/drift-ui/auswertungen/<name>/:
    karte.png            alle Typen auf einer Karte (Farbe = Bootstyp)
    tabelle.tex          LaTeX-Tabelle mit den Kennzahlen
    werte.csv            dieselben Kennzahlen für Excel
    zusammenfassung.txt  Kennzahlen als Text (zum Weitergeben)

Ausgewertet wird standardmässig die „Wirklichkeit“ (frischeste Läufe), da es hier nicht um die Genauigkeit der
Vorhersage geht, sondern um den Unterschied zwischen den Bootstypen.

Die Sammler-Daten werden nur gelesen; geschrieben wird nur in ~/drift-ui.

Beispiel (auf der VM, im Ordner ~/drift-ui):
    .venv/bin/python werkzeuge/bootstypen_vergleich.py --gebiet MED --tag 2026-11-04 --lat 42.95 --lon 6.8 \\
        --strom cmems_med --wind gfs --name bootstypen_MED
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("HDF5_USE_FILE_LOCKING", "FALSE")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from driftui import karten  # noqa: E402
from driftui import konfig as K  # noqa: E402
from driftui.datenindex import INDEX  # noqa: E402
from driftui.simulation import bootstypen, km, pruefen, rechnen  # noqa: E402

TYPFARBEN = ["#1c5d99", "#2f9e44", "#e8590c", "#9c36b5", "#c92a2a", "#0b7285"]


def speichern(e):
    """Ergebnis wie die Weboberfläche ablegen (erscheint dort unter „Frühere Simulationen“)."""
    aid = dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    e["id"], e["erstellt"] = aid, dt.datetime.utcnow().isoformat()[:19]
    K.ERGEBNISSE.mkdir(parents=True, exist_ok=True)
    ziel = K.schreibbar(K.ERGEBNISSE / f"{aid}.json")
    tmp = K.schreibbar(ziel.with_suffix(".tmp"))
    tmp.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ziel)
    return aid


def kennzahlen(e, modus, t0):
    """Schwerpunkt, Streuung und Strandung der Boote eines Bootstyps."""
    d, a = e[modus], e["auftrag"]
    lon = np.array([[np.nan if x is None else x for x in z] for z in d["lon"]])
    lat = np.array([[np.nan if x is None else x for x in z] for z in d["lat"]])
    ende = np.array([b["ende_index"] for b in d["boote"]])
    n = lon.shape[0]
    elon, elat = lon[np.arange(n), ende], lat[np.arange(n), ende]
    slon, slat = float(np.mean(elon)), float(np.mean(elat))
    abst = km(elon, elat, slon, slat)
    weg = km(a["lon"], a["lat"], elon, elat)
    # Richtung Start -> Schwerpunkt (0° = Nord, 90° = Ost)
    dy = slat - a["lat"]
    dx = (slon - a["lon"]) * math.cos(math.radians((slat + a["lat"]) / 2))
    richtung = (math.degrees(math.atan2(dx, dy)) + 360) % 360
    gestrandet = [b for b in d["boote"] if b["status"] == "stranded"]
    stunden = sorted((dt.datetime.strptime(b["ende_zeit"], "%Y-%m-%dT%H:%M") - t0).total_seconds() / 3600
                     for b in gestrandet)
    return {
        "lon": lon, "lat": lat, "elon": elon, "elat": elat, "slon": slon, "slat": slat,
        "gestrandet_maske": np.array([b["status"] == "stranded" for b in d["boote"]]),
        "weg_schwerpunkt_km": float(km(a["lon"], a["lat"], slon, slat)),
        "richtung_grad": richtung,
        "weg_mittel_km": float(np.mean(weg)),
        "streuung_mittel_km": float(np.mean(abst)),
        "streuung_max_km": float(np.max(abst)),
        "gestrandet": len(gestrandet), "boote": n,
        "strandung_erste_h": stunden[0] if stunden else None,
        "strandung_median_h": float(np.median(stunden)) if stunden else None,
        "datengebiet_verlassen": sum(b["status"] in ("missing_data", "outside") for b in d["boote"]),
    }


def himmelsrichtung(grad):
    namen = ["N", "NNO", "NO", "ONO", "O", "OSO", "SO", "SSO", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return namen[int((grad + 11.25) // 22.5) % 16]


def zahl(x, nk=1):
    return "–" if x is None else f"{x:.{nk}f}".replace(".", ",")


def karte(ergebnisse, a, modus, pfad, titel):
    import cartopy.crs as ccrs
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    from shapely.geometry import box
    PC = ccrs.PlateCarree()
    lons = [a["lon"]] + [x for _, _, k in ergebnisse for x in k["lon"][np.isfinite(k["lon"])]]
    lats = [a["lat"]] + [x for _, _, k in ergebnisse for x in k["lat"][np.isfinite(k["lat"])]]
    w, o, s, n = min(lons), max(lons), min(lats), max(lats)
    cy = (s + n) / 2
    hb = max(n - s, 0.6) / 2 * 1.2
    hl = max(o - w, 0.6 / math.cos(math.radians(cy))) / 2 * 1.2
    k_ = math.cos(math.radians(cy))
    if hl * k_ < hb * 1.5:
        hl = hb * 1.5 / k_
    else:
        hb = hl * k_ / 1.5
    cx = (w + o) / 2
    w, o, s, n = cx - hl, cx + hl, cy - hb, cy + hb

    fig = Figure(figsize=(12, 7.2))
    ax = fig.add_axes([0.06, 0.08, 0.66, 0.84], projection=ccrs.Mercator(central_longitude=cx))
    ax.set_extent([w, o, s, n], PC)
    ax.set_facecolor(karten.SEE)
    rahmen = box(w - 1, s - 1, o + 1, n + 1)
    land = [g.intersection(rahmen) for g in karten._geometrien(karten.land_datei(a["gebiet"])) if g.intersects(rahmen)]
    if land:
        ax.add_geometries(land, PC, facecolor=karten.LAND, edgecolor=karten.RAND, lw=.5, zorder=2)
    for ort, lo, la in K.ORTE.get(a["gebiet"], []):
        if w < lo < o and s < la < n:
            ax.plot(lo, la, "s", ms=3, color="#555", transform=PC, zorder=4)
            ax.text(lo + (o - w) * .01, la + (n - s) * .015, ort, fontsize=7.5, color="#333", transform=PC, zorder=4)
    leg = []
    for i, (typ, _, k) in enumerate(ergebnisse):
        f = TYPFARBEN[i % len(TYPFARBEN)]
        for b in range(k["lon"].shape[0]):
            ok = np.isfinite(k["lon"][b])
            ax.plot(k["lon"][b][ok], k["lat"][b][ok], "-", color=f, lw=.6, alpha=.35, transform=PC, zorder=5)
        g = k["gestrandet_maske"]
        ax.scatter(k["elon"][~g], k["elat"][~g], s=9, color=f, alpha=.8, transform=PC, zorder=6, lw=0)
        if g.any():
            ax.scatter(k["elon"][g], k["elat"][g], s=40, marker="X", color=f, edgecolor="white", lw=.6,
                       transform=PC, zorder=7)
        ax.plot(k["slon"], k["slat"], "o", ms=11, color=f, mec="white", mew=1.8, transform=PC, zorder=8)
        leg.append(Line2D([], [], color=f, marker="o", ms=8, mec="white", ls="", label=typ))
    ax.plot(a["lon"], a["lat"], "k*", ms=16, transform=PC, zorder=9)
    gl = ax.gridlines(draw_labels=True, lw=.3, color="#7a9aa8")
    gl.top_labels = gl.right_labels = False
    ax.set_title(titel, fontsize=11, loc="left")
    leg += [Line2D([], [], color="#555", lw=.8, alpha=.6, label="Bahn eines Boots"),
            Line2D([], [], color="#555", marker=".", ls="", ms=6, label="Endposition eines Boots"),
            Line2D([], [], color="#555", marker="X", ls="", ms=8, mec="white", label="an der Küste gestrandet"),
            Line2D([], [], color="#555", marker="o", ls="", ms=10, mec="white", label="Schwerpunkt der Endpositionen"),
            Line2D([], [], color="k", marker="*", ls="", ms=13, label="Start")]
    fig.legend(handles=leg, loc="center left", bbox_to_anchor=(0.735, 0.5), fontsize=9, frameon=False,
               title=f"{a['boote']} Boote je Typ, Seed {a['seed']}\n„Wirklichkeit“" if modus == "wirklichkeit"
               else f"{a['boote']} Boote je Typ, Seed {a['seed']}\nVorhersage", title_fontsize=9)
    fig.text(.01, .012, karten._nachweis({"auftrag": a, "quellen": {art: K.QUELLEN[a[art]]["name"]
                                                                   for art in ("strom", "wind", "stokes")}}),
             fontsize=6.5, color="#555")
    fig.savefig(K.schreibbar(pfad), dpi=170)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gebiet", required=True, choices=list(K.GEBIETE))
    ap.add_argument("--tag", required=True, help="Starttag, z. B. 2026-11-04")
    ap.add_argument("--stunde", type=int, default=0)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--dauer", type=int, default=60, help="Stunden (Standard 60)")
    ap.add_argument("--boote", type=int, default=50, help="Boote je Typ (Standard 50)")
    ap.add_argument("--typen", default="61,76,77,56", help="Leeway-Nummern, Standard 61,76,77,56")
    ap.add_argument("--strom")
    ap.add_argument("--wind")
    ap.add_argument("--stokes", default="null_stokes")
    ap.add_argument("--seed", type=int, default=K.STANDARD_SEED)
    ap.add_argument("--modus", default="wirklichkeit", choices=["wirklichkeit", "vorhersage"])
    ap.add_argument("--name", help="Ordnername der Auswertung (Standard: bootstypen_<GEBIET>_<TAG>)")
    args = ap.parse_args()

    INDEX.aufbauen()
    namen = {nr: (kurz, text.lstrip(">")) for nr, kurz, text in bootstypen()}
    typen = [int(t) for t in args.typen.split(",")]
    name = args.name or f"bootstypen_{args.gebiet}_{args.tag}"
    ordner = K.schreibbar(K.ARBEIT / "auswertungen" / name)
    ordner.mkdir(parents=True, exist_ok=True)
    t0 = dt.datetime.strptime(args.tag, "%Y-%m-%d") + dt.timedelta(hours=args.stunde)

    ergebnisse, zeilen, a = [], [], None
    for typ in typen:
        print(f"Bootstyp {typ} {namen[typ][0]} ...", flush=True)
        a = pruefen({"gebiet": args.gebiet, "tag": args.tag, "stunde": args.stunde, "dauer_h": args.dauer,
                     "boote": args.boote, "objekt": typ, "lon": args.lon, "lat": args.lat, "strom": args.strom,
                     "wind": args.wind, "stokes": args.stokes, "seed": args.seed, "seed_fest": True})
        e = rechnen(a, lambda t: print("   ", t, flush=True))
        aid = speichern(e)
        k = kennzahlen(e, args.modus, t0)
        bez = f"{typ} {namen[typ][0]}"
        ergebnisse.append((bez, e, k))
        zeilen.append({"Nr": typ, "Typ": namen[typ][0], "Beschreibung": namen[typ][1], "Ergebnis-ID": aid,
                       **{x: k[x] for x in ("weg_schwerpunkt_km", "richtung_grad", "weg_mittel_km",
                                            "streuung_mittel_km", "streuung_max_km", "gestrandet", "boote",
                                            "strandung_erste_h", "strandung_median_h", "datengebiet_verlassen")}})
        for h in e["hinweise"]:
            if "reichen nur bis" in h:
                print("   Hinweis:", h)

    dauer = (len(ergebnisse[0][1][args.modus]["zeit"]) - 1) * K.AUSGABE_S / 3600
    titel = (f"Bootstypen im Vergleich – {K.GEBIETE[args.gebiet]['name']}, Start {t0:%d.%m.%Y %H} UTC, "
             f"{dauer:.0f} h")
    karte(ergebnisse, a, args.modus, ordner / "karte.png", titel)

    with open(K.schreibbar(ordner / "werte.csv"), "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=list(zeilen[0]), delimiter=";")
        wr.writeheader()
        wr.writerows(zeilen)

    # Paarvergleiche: Segel (76 vs 77) und Bezugsboot vs Frachter (61 vs 56)
    schwer = {z["Nr"]: (k["slon"], k["slat"]) for z, (_, _, k) in zip(zeilen, ergebnisse)}
    paare = [(x, y) for x, y in ((76, 77), (61, 56), (61, 76), (61, 77)) if x in schwer and y in schwer]
    paar_text = [f"Abstand der Schwerpunkte {x} – {y}: {zahl(float(km(*schwer[x], *schwer[y])))} km" for x, y in paare]

    tex = [r"\begin{table}[htbp]", r"\centering", r"\small",
           r"\begin{tabular}{l r r r r r}", r"\hline",
           r"Bootstyp & Schwerpunkt & Richtung & Streuung & Gestrandet & Strandung \\",
           r" & Weg (km) &  & Mittel/Max (km) & (Anzahl) & erste/Median (h) \\", r"\hline"]
    for z in zeilen:
        tex.append(f"{z['Nr']} {z['Typ']} & {zahl(z['weg_schwerpunkt_km'])} & "
                   f"{himmelsrichtung(z['richtung_grad'])} ({z['richtung_grad']:.0f}°) & "
                   f"{zahl(z['streuung_mittel_km'])} / {zahl(z['streuung_max_km'])} & "
                   f"{z['gestrandet']} von {z['boote']} & "
                   f"{zahl(z['strandung_erste_h'], 0)} / {zahl(z['strandung_median_h'], 0)} \\\\")
    tex += [r"\hline", r"\end{tabular}",
            rf"\caption{{Bootstypen im Vergleich, {K.GEBIETE[args.gebiet]['name']}: Start {t0:%d.%m.%Y %H}~UTC bei "
            rf"{zahl(args.lat, 2)}° N / {zahl(abs(args.lon), 2)}° {'O' if args.lon >= 0 else 'W'}, {dauer:.0f}~h, je {args.boote} Boote, "
            rf"Seed {args.seed}. Strömung: {K.QUELLEN[a['strom']]['name']}; Wind: {K.QUELLEN[a['wind']]['name']}; "
            rf"Stokes-Drift: {K.QUELLEN[a['stokes']]['name']}.}}",
            rf"\label{{tab:bootstypen-{args.gebiet.lower()}}}", r"\end{table}"]
    (K.schreibbar(ordner / "tabelle.tex")).write_text("\n".join(tex).replace("°", r"\textdegree{}") + "\n",
                                                      encoding="utf-8")

    txt = [titel, f"Ausgewertet: {args.modus}; Strömung {a['strom']}, Wind {a['wind']}, Stokes {a['stokes']}; "
           f"{args.boote} Boote je Typ; Seed {args.seed}", ""]
    for z in zeilen:
        txt.append(f"{z['Nr']} {z['Typ']} ({z['Beschreibung']}): Schwerpunkt {zahl(z['weg_schwerpunkt_km'])} km "
                   f"Richtung {himmelsrichtung(z['richtung_grad'])} ({z['richtung_grad']:.0f}°), Weg im Mittel "
                   f"{zahl(z['weg_mittel_km'])} km, Streuung {zahl(z['streuung_mittel_km'])} km (max "
                   f"{zahl(z['streuung_max_km'])}), gestrandet {z['gestrandet']}/{z['boote']}, erste Strandung "
                   f"{zahl(z['strandung_erste_h'], 0)} h, Median {zahl(z['strandung_median_h'], 0)} h, "
                   f"Datengebiet verlassen {z['datengebiet_verlassen']} [ID {z['Ergebnis-ID']}]")
    txt += [""] + paar_text
    hinw = sorted({h for _, e, _ in ergebnisse for h in e["hinweise"] if not h.startswith("Zufallszahlen")})
    txt += [""] + [f"Hinweis: {h}" for h in hinw]
    (K.schreibbar(ordner / "zusammenfassung.txt")).write_text("\n".join(txt) + "\n", encoding="utf-8")
    print("\n" + "\n".join(txt))
    print(f"\nDateien in {ordner}: karte.png, tabelle.tex, werte.csv, zusammenfassung.txt")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)
