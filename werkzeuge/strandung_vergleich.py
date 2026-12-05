"""Hauptfrage: Wo und wann würde ich stranden – und wie gut hätte es eine Vorhersage gewusst?

Vergleicht fertige Simulationen (aus der Weboberfläche oder den anderen Skripten) Boot für Boot:
    Referenz   = eine Simulation mit historischen Daten; ausgewertet wird ihre „Wirklichkeit“
    Vorhersage = eine oder mehrere Simulationen mit Vorhersagedaten; ausgewertet wird ihre „Vorhersage“
Alle Simulationen müssen dasselbe Gebiet, denselben Start, denselben Bootstyp, dieselbe Anzahl Boote und
denselben Seed haben – dann ist Boot 7 in allen Simulationen dasselbe Boot.

Die Kennung (ID) einer Simulation steht im Dateinamen in ~/drift-ui/ergebnisse/ und in der Adresse
„Daten (JSON)“ auf der Webseite. Mit --liste werden die letzten Simulationen mit ID angezeigt.

Ausgaben in ~/drift-ui/auswertungen/<name>/:
    karte.png            Strandungsorte (Referenz und jede Vorhersage), Bahnen
    tabelle.tex          LaTeX-Tabelle
    werte.csv            Kennzahlen für Excel
    boote.csv            Vergleich pro Boot
    zusammenfassung.txt  Kennzahlen als Text

Gelesen wird nur ~/drift-ui/ergebnisse (und nichts aus dem Sammler); geschrieben wird nur in ~/drift-ui.

Beispiele (auf der VM, im Ordner ~/drift-ui):
    .venv/bin/python werkzeuge/strandung_vergleich.py --liste
    .venv/bin/python werkzeuge/strandung_vergleich.py --referenz 20261203-150101-ab12 \\
        --vorhersage 20261203-150230-cd34 20261203-150400-ef56 --name strandung_MED_04-11
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from driftui import karten  # noqa: E402
from driftui import konfig as K  # noqa: E402
from driftui.simulation import km  # noqa: E402

FARBEN = ["#1c5d99", "#e8590c", "#2f9e44", "#9c36b5", "#c92a2a", "#0b7285"]
ART_DE = {"strom": "Strömung", "wind": "Wind", "stokes": "Wellen"}


def laden(aid):
    p = K.ERGEBNISSE / f"{aid}.json"
    if not p.is_file():
        sys.exit(f"Simulation {aid} nicht gefunden in {K.ERGEBNISSE}")
    return json.loads(p.read_text(encoding="utf-8"))


def liste():
    for p in sorted(K.ERGEBNISSE.glob("*.json"), reverse=True)[:40]:
        try:
            e = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        a = e["auftrag"]
        print(f"{e['id']}  {a['gebiet']:4s} {a['tag']} {a['stunde']:02d}h {a['dauer_h']:3d}h  {a['boote']:3d}× "
              f"Typ {a['objekt']:2d} Seed {a.get('seed', '?'):>3}  {a['lat']:.2f}/{a['lon']:.2f}  "
              f"Strom {a['strom']}, Wind {a['wind']}, Wellen {a['stokes']}")


def boote(e, modus, t0):
    """Je Boot: Endposition, gestrandet ja/nein, Zeit der Strandung (h), Bahn."""
    d = e[modus]
    lon = np.array([[np.nan if v is None else v for v in z] for z in d["lon"]])
    lat = np.array([[np.nan if v is None else v for v in z] for z in d["lat"]])
    erg = []
    for b, info in enumerate(d["boote"]):
        k = info["ende_index"]
        h = (dt.datetime.strptime(info["ende_zeit"], "%Y-%m-%dT%H:%M") - t0).total_seconds() / 3600
        erg.append({"lon": float(lon[b, k]), "lat": float(lat[b, k]), "gestrandet": info["status"] == "stranded",
                    "h": h, "bahn": (lon[b], lat[b])})
    return erg


def naechster_ort(gebiet, lon, lat):
    orte = K.ORTE.get(gebiet, [])
    if not orte:
        return None
    best = min(orte, key=lambda o: float(km(lon, lat, o[1], o[2])))
    return best[0], float(km(lon, lat, best[1], best[2]))


def kennzahlen(gebiet, bs):
    g = [b for b in bs if b["gestrandet"]]
    erg = {"n": len(bs), "gestrandet": len(g), "erste_h": None, "median_h": None, "ort": None, "ort_n": 0,
           "ort_km": None}
    if g:
        zeiten = sorted(b["h"] for b in g)
        erg["erste_h"], erg["median_h"] = zeiten[0], float(np.median(zeiten))
        orte = Counter()
        for b in g:
            o = naechster_ort(gebiet, b["lon"], b["lat"])
            if o:
                orte[o[0]] += 1
        if orte:
            erg["ort"], erg["ort_n"] = orte.most_common(1)[0]
        # Schwerpunkt der Strandungsorte
        erg["s_lon"] = float(np.mean([b["lon"] for b in g]))
        erg["s_lat"] = float(np.mean([b["lat"] for b in g]))
    return erg


def vergleich(ref, vor):
    """Boot für Boot: Übereinstimmung beim Stranden, Abstand der Orte, Zeitdifferenz, Abstand am Ende."""
    beide, nur_ref, nur_vor, keins, d_ort, d_zeit, d_ende = 0, 0, 0, 0, [], [], []
    for r, v in zip(ref, vor):
        d_ende.append(float(km(r["lon"], r["lat"], v["lon"], v["lat"])))
        if r["gestrandet"] and v["gestrandet"]:
            beide += 1
            d_ort.append(d_ende[-1])
            d_zeit.append(v["h"] - r["h"])
        elif r["gestrandet"]:
            nur_ref += 1
        elif v["gestrandet"]:
            nur_vor += 1
        else:
            keins += 1
    med = lambda x: float(np.median(x)) if x else None  # noqa: E731
    return {"beide": beide, "nur_ref": nur_ref, "nur_vor": nur_vor, "keins": keins,
            "treffer_pct": 100 * (beide + keins) / max(len(ref), 1),
            "ort_km_median": med(d_ort), "zeit_h_median": med(d_zeit),
            "zeit_h_abs_median": med([abs(x) for x in d_zeit]), "ende_km_median": med(d_ende)}


def zahl(x, nk=1, vorzeichen=False):
    if x is None:
        return "–"
    s = f"{x:+.{nk}f}" if vorzeichen else f"{x:.{nk}f}"
    return s.replace(".", ",")


def bezeichnung(e, ref_a):
    """Was unterscheidet diese Simulation von der Referenz? (z. B. 'Wind: ECMWF IFS')"""
    a = e["auftrag"]
    teile = [f"{ART_DE[art]}: {K.QUELLEN[a[art]]['name'].split(' (')[0]}"
             for art in ("strom", "wind", "stokes") if a[art] != ref_a[art]]
    return "; ".join(teile) or "gleiche Quellen wie Referenz"


def karte(gebiet, ref_e, ref_bs, vors, pfad, titel, a):
    import cartopy.crs as ccrs
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    from shapely.geometry import box
    PC = ccrs.PlateCarree()
    lons = [a["lon"]] + [b["lon"] for b in ref_bs] + [b["lon"] for _, _, bs in vors for b in bs]
    lats = [a["lat"]] + [b["lat"] for b in ref_bs] + [b["lat"] for _, _, bs in vors for b in bs]
    for _, _, bs in [(None, None, ref_bs)] + vors:
        for b in bs:
            ok = np.isfinite(b["bahn"][0])
            lons += list(b["bahn"][0][ok])
            lats += list(b["bahn"][1][ok])
    w, o, s, n = min(lons), max(lons), min(lats), max(lats)
    cy = (s + n) / 2
    k_ = math.cos(math.radians(cy))
    hb = max(n - s, 0.5) / 2 * 1.15
    hl = max(o - w, 0.5 / k_) / 2 * 1.15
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
    land = [g.intersection(rahmen) for g in karten._geometrien(karten.land_datei(gebiet)) if g.intersects(rahmen)]
    if land:
        ax.add_geometries(land, PC, facecolor=karten.LAND, edgecolor=karten.RAND, lw=.5, zorder=2)
    for ort, lo, la in K.ORTE.get(gebiet, []):
        if w < lo < o and s < la < n:
            ax.plot(lo, la, "s", ms=3, color="#555", transform=PC, zorder=4)
            ax.text(lo + (o - w) * .01, la + (n - s) * .015, ort, fontsize=7.5, color="#333", transform=PC, zorder=4)
    leg = [Line2D([], [], color="#222", lw=1.4, label="Referenz (historische Daten)")]
    for b in ref_bs:
        ok = np.isfinite(b["bahn"][0])
        ax.plot(b["bahn"][0][ok], b["bahn"][1][ok], "-", color="#222", lw=.5, alpha=.25, transform=PC, zorder=5)
    for i, (name, _, bs) in enumerate(vors):
        f = FARBEN[i % len(FARBEN)]
        for b in bs:
            ok = np.isfinite(b["bahn"][0])
            ax.plot(b["bahn"][0][ok], b["bahn"][1][ok], "--", color=f, lw=.5, alpha=.3, transform=PC, zorder=5)
        g = [b for b in bs if b["gestrandet"]]
        if g:
            ax.scatter([b["lon"] for b in g], [b["lat"] for b in g], s=40, marker="X", color=f, edgecolor="white",
                       lw=.5, transform=PC, zorder=7 + i)
        leg.append(Line2D([], [], color=f, lw=1.4, ls="--", marker="X", ms=8, mec="white",
                          label=f"Vorhersage – {name}"))
    g = [b for b in ref_bs if b["gestrandet"]]
    if g:
        ax.scatter([b["lon"] for b in g], [b["lat"] for b in g], s=110, marker="X", color="#222", edgecolor="white",
                   lw=.6, transform=PC, zorder=6)
    ax.plot(a["lon"], a["lat"], "k*", ms=16, transform=PC, zorder=9)
    gl = ax.gridlines(draw_labels=True, lw=.3, color="#7a9aa8")
    gl.top_labels = gl.right_labels = False
    ax.set_title(titel, fontsize=11, loc="left")
    leg += [Line2D([], [], color="#555", marker="X", ls="", ms=9, mec="white", label="Strandungsort eines Boots (gross/schwarz: Referenz)"),
            Line2D([], [], color="k", marker="*", ls="", ms=13, label="Start")]
    fig.legend(handles=leg, loc="center left", bbox_to_anchor=(0.735, 0.5), fontsize=8.5, frameon=False,
               title=f"{a['boote']} Boote, Typ {a['objekt']}, Seed {a.get('seed', 1)}", title_fontsize=9)
    fig.savefig(K.schreibbar(pfad), dpi=170, bbox_inches="tight")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--liste", action="store_true", help="die letzten Simulationen mit ID anzeigen")
    ap.add_argument("--referenz", help="ID der Simulation mit historischen Daten")
    ap.add_argument("--vorhersage", nargs="+", help="ID(s) der Simulationen mit Vorhersagedaten")
    ap.add_argument("--ref-modus", default="wirklichkeit", choices=["wirklichkeit", "vorhersage"])
    ap.add_argument("--vor-modus", default="vorhersage", choices=["wirklichkeit", "vorhersage"])
    ap.add_argument("--name")
    args = ap.parse_args()
    if args.liste or not args.referenz or not args.vorhersage:
        liste()
        if not args.liste:
            print("\nBitte --referenz und --vorhersage angeben (siehe oben).")
        return

    ref_e = laden(args.referenz)
    a = ref_e["auftrag"]
    t0 = dt.datetime.strptime(a["tag"], "%Y-%m-%d") + dt.timedelta(hours=a["stunde"])
    for vid in args.vorhersage:
        b = laden(vid)["auftrag"]
        for f in ("gebiet", "tag", "stunde", "lon", "lat", "boote", "objekt", "seed", "radius_m"):
            if b.get(f) != a.get(f):
                sys.exit(f"Simulation {vid} passt nicht zur Referenz: {f} = {b.get(f)} statt {a.get(f)}. "
                         "Für den Vergleich Boot für Boot müssen Start, Boote und Seed gleich sein.")
    ref_bs = boote(ref_e, args.ref_modus, t0)
    ref_k = kennzahlen(a["gebiet"], ref_bs)
    vors = []
    for vid in args.vorhersage:
        e = laden(vid)
        bs = boote(e, args.vor_modus, t0)
        vors.append((bezeichnung(e, a), e, bs))

    name = args.name or f"strandung_{a['gebiet']}_{a['tag']}"
    ordner = K.schreibbar(K.ARBEIT / "auswertungen" / name)
    ordner.mkdir(parents=True, exist_ok=True)
    dauer = (len(ref_e[args.ref_modus]["zeit"]) - 1) * K.AUSGABE_S / 3600
    gname = K.GEBIETE[a["gebiet"]]["name"]
    titel = f"Strandung: Referenz und Vorhersagen – {gname}, Start {t0:%d.%m.%Y %H} UTC, {dauer:.0f} h"
    karte(a["gebiet"], ref_e, ref_bs, vors, ordner / "karte.png", titel, a)

    zeilen = [{"Lauf": "Referenz", "ID": args.referenz, **ref_k}]
    boot_zeilen = []
    for name_v, e, bs in vors:
        kz = kennzahlen(a["gebiet"], bs)
        vg = vergleich(ref_bs, bs)
        zeilen.append({"Lauf": name_v, "ID": e["id"], **kz, **vg})
        for i, (r, v) in enumerate(zip(ref_bs, bs)):
            boot_zeilen.append({"Vorhersage": name_v, "Boot": i + 1,
                                "Ref_gestrandet": r["gestrandet"], "Ref_h": round(r["h"], 1),
                                "Ref_lat": round(r["lat"], 4), "Ref_lon": round(r["lon"], 4),
                                "Vor_gestrandet": v["gestrandet"], "Vor_h": round(v["h"], 1),
                                "Vor_lat": round(v["lat"], 4), "Vor_lon": round(v["lon"], 4),
                                "Abstand_km": round(float(km(r["lon"], r["lat"], v["lon"], v["lat"])), 2)})
    felder = list(dict.fromkeys(k for z in zeilen for k in z))
    with open(K.schreibbar(ordner / "werte.csv"), "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=felder, delimiter=";")
        wr.writeheader()
        wr.writerows(zeilen)
    with open(K.schreibbar(ordner / "boote.csv"), "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=list(boot_zeilen[0]), delimiter=";")
        wr.writeheader()
        wr.writerows(boot_zeilen)

    def ort_text(z):
        return f"{z['ort']} ({z['ort_n']})" if z.get("ort") else "–"

    tex = [r"\begin{table}[!htb]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
           r"\begin{tabular}{l c l r r r}", r"\hline",
           r"Lauf & Gestran- & Häufigster Ort & Strandung (h) & Abw. Ort & Abw. Zeit \\",
           r" & det & (Anzahl) & erste / Median & (km) & (h) \\", r"\hline"]
    for z in zeilen:
        lauf = "Referenz" if z["Lauf"] == "Referenz" else z["Lauf"]
        tex.append(f"{lauf} & {z['gestrandet']}/{z['n']} & {ort_text(z)} & "
                   f"{zahl(z['erste_h'], 0)} / {zahl(z['median_h'], 0)} & "
                   f"{zahl(z.get('ort_km_median')) if z['Lauf'] != 'Referenz' else ''} & "
                   f"{zahl(z.get('zeit_h_median'), 0, True) if z['Lauf'] != 'Referenz' else ''} \\\\")
    tex += [r"\hline", r"\end{tabular}",
            rf"\caption{{Strandung im Vergleich, {gname}: Start {t0:%d.%m.%Y %H}~UTC, {dauer:.0f}~h, "
            rf"{a['boote']} Boote vom Typ {a['objekt']}, Seed {a.get('seed', 1)}. Referenz: historische Daten "
            rf"({'; '.join(K.QUELLEN[a[x]]['name'].split(' (')[0] for x in ('strom', 'wind', 'stokes'))}). "
            rf"Häufigster Ort: nächstgelegener Ort der meisten Strandungen. Abweichungen: Median über die Boote, "
            rf"die in beiden Rechnungen stranden (Zeit positiv = Vorhersage später).}}",
            rf"\label{{tab:strandung-{a['gebiet'].lower()}}}", r"\end{table}"]
    (K.schreibbar(ordner / "tabelle.tex")).write_text("\n".join(tex) + "\n", encoding="utf-8")

    txt = [titel, f"{a['boote']} Boote, Typ {a['objekt']}, Seed {a.get('seed', 1)}, Start {a['lat']:.2f}/{a['lon']:.2f}",
           "", f"REFERENZ ({args.referenz}, {args.ref_modus}): Strömung {a['strom']}, Wind {a['wind']}, "
               f"Wellen {a['stokes']}",
           f"  gestrandet {ref_k['gestrandet']}/{ref_k['n']}, erste {zahl(ref_k['erste_h'], 0)} h, Median "
           f"{zahl(ref_k['median_h'], 0)} h, häufigster Ort {ort_text(ref_k)}"]
    for z in zeilen[1:]:
        txt += ["", f"VORHERSAGE – {z['Lauf']} ({z['ID']}, {args.vor_modus})",
                f"  gestrandet {z['gestrandet']}/{z['n']}, erste {zahl(z['erste_h'], 0)} h, Median "
                f"{zahl(z['median_h'], 0)} h, häufigster Ort {ort_text(z)}",
                f"  Boot für Boot: in beiden gestrandet {z['beide']}, nur Referenz {z['nur_ref']}, nur Vorhersage "
                f"{z['nur_vor']}, in keiner {z['keins']} -> Übereinstimmung {zahl(z['treffer_pct'], 0)} %",
                f"  Abstand der Strandungsorte (Median) {zahl(z['ort_km_median'])} km, Zeitdifferenz (Median) "
                f"{zahl(z['zeit_h_median'], 1, True)} h (Betrag {zahl(z['zeit_h_abs_median'], 1)} h), Abstand der "
                f"Endpositionen (Median, alle Boote) {zahl(z['ende_km_median'])} km"]
    (K.schreibbar(ordner / "zusammenfassung.txt")).write_text("\n".join(txt) + "\n", encoding="utf-8")
    print("\n".join(txt))
    print(f"\nDateien in {ordner}: karte.png, tabelle.tex, werte.csv, boote.csv, zusammenfassung.txt")


if __name__ == "__main__":
    main()
