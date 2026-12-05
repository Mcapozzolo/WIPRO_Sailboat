"""Einfluss der einzelnen Grössen (Nebenfrage): Strömung, Wind und Stokes-Drift einzeln und zusammen.

Rechnet pro Bootstyp vier Simulationen mit denselben Booten (gleicher Seed):
    alle         Strömung + Wind + Stokes-Drift
    nur Strömung Wind = 0, Stokes = 0
    nur Wind     Strömung = 0, Stokes = 0
    nur Stokes   Strömung = 0, Wind = 0
und prüft, ob sich die Wirkungen addieren: Für jedes Boot wird die Verschiebung aus „alle“ mit der
Summe der drei Einzelverschiebungen verglichen (nur Boote, die zu diesem Zeitpunkt in allen vier
Läufen noch treiben). Kleine Abweichung = additiv; grosse Abweichung = die Grössen beeinflussen sich
gegenseitig (z. B. weil ein Boot je nach Weg in andere Strömung gerät oder strandet).

Ausgaben in ~/drift-ui/auswertungen/<name>/:
    verlauf.png          Schwerpunkt über die Zeit je Lauf und die Summe der Einzelwirkungen (je Bootstyp)
    tabelle.tex          Anteile und Additivität (LaTeX)
    werte.csv            dieselben Zahlen für Excel
    zusammenfassung.txt  Zahlen als Text

Die Sammler-Daten und Zusatzdaten werden nur gelesen; geschrieben wird nur in ~/drift-ui.

Beispiel (auf der VM, im Ordner ~/drift-ui):
    .venv/bin/python werkzeuge/einfluss_groessen.py --gebiet ATL --tag 2026-11-04 --lat 45 --lon -20 \\
        --strom cmems_glo_atl --wind cmems_wind_atl --stokes cmems_glo_wav_atl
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

from driftui import konfig as K  # noqa: E402
from driftui.datenindex import INDEX  # noqa: E402
from driftui.simulation import bootstypen, pruefen, rechnen  # noqa: E402

KOMBIS = [("alle", None), ("nur Strömung", ("null_wind", "null_stokes")),
          ("nur Wind", ("null_strom", "null_stokes")), ("nur Stokes", ("null_strom", "null_wind"))]
FARBEN = {"alle": "#111111", "nur Strömung": "#1c5d99", "nur Wind": "#2f9e44", "nur Stokes": "#e8590c",
          "Summe": "#9c36b5"}
KURZ = {61: "Segelboot", 76: "Floss ohne Segel", 77: "Floss mit Segel", 56: "Küstenfrachter"}


def speichern(e):
    aid = dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    e["id"], e["erstellt"] = aid, dt.datetime.utcnow().isoformat()[:19]
    K.ERGEBNISSE.mkdir(parents=True, exist_ok=True)
    ziel = K.schreibbar(K.ERGEBNISSE / f"{aid}.json")
    tmp = K.schreibbar(ziel.with_suffix(".tmp"))
    tmp.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ziel)
    return aid


def lokal(e, modus, lon0, lat0):
    """Positionen in km relativ zum Start (x Ost, y Nord), NaN wenn das Boot nicht mehr treibt."""
    d = e[modus]
    lon = np.array([[np.nan if v is None else v for v in z] for z in d["lon"]])
    lat = np.array([[np.nan if v is None else v for v in z] for z in d["lat"]])
    x = (lon - lon0) * 111.32 * math.cos(math.radians(lat0))
    y = (lat - lat0) * 110.57
    # Gestrandete/deaktivierte Boote: ab dem Ende nicht mehr "treibend" (NaN bleibt NaN)
    return x, y


def zahl(v, nk=1):
    return "–" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{nk}f}".replace(".", ",")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gebiet", required=True, choices=list(K.GEBIETE))
    ap.add_argument("--tag", required=True)
    ap.add_argument("--stunde", type=int, default=0)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--dauer", type=int, default=60)
    ap.add_argument("--boote", type=int, default=50)
    ap.add_argument("--typen", default="61,76,77,56")
    ap.add_argument("--strom", required=True)
    ap.add_argument("--wind", required=True)
    ap.add_argument("--stokes", required=True)
    ap.add_argument("--seed", type=int, default=K.STANDARD_SEED)
    ap.add_argument("--modus", default="wirklichkeit", choices=["wirklichkeit", "vorhersage"])
    ap.add_argument("--name")
    args = ap.parse_args()

    INDEX.aufbauen()
    namen = {nr: kurz for nr, kurz, _ in bootstypen()}
    typen = [int(t) for t in args.typen.split(",")]
    name = args.name or f"einfluss_{args.gebiet}_{args.tag}"
    ordner = K.schreibbar(K.ARBEIT / "auswertungen" / name)
    ordner.mkdir(parents=True, exist_ok=True)
    schritt_h = K.AUSGABE_S / 3600

    zeilen, verlaeufe = [], {}
    for typ in typen:
        pos = {}
        for kombi, null in KOMBIS:
            q = {"strom": args.strom, "wind": args.wind, "stokes": args.stokes}
            if null:
                for n in null:
                    q[{"null_strom": "strom", "null_wind": "wind", "null_stokes": "stokes"}[n]] = n
            print(f"Bootstyp {typ} {namen[typ]}: {kombi} ...", flush=True)
            a = pruefen({"gebiet": args.gebiet, "tag": args.tag, "stunde": args.stunde, "dauer_h": args.dauer,
                         "boote": args.boote, "objekt": typ, "lon": args.lon, "lat": args.lat,
                         "seed": args.seed, "seed_fest": True, **q})
            e = rechnen(a, lambda t: None)
            speichern(e)
            pos[kombi] = lokal(e, args.modus, args.lon, args.lat)
        nt = min(p[0].shape[1] for p in pos.values())
        X = {k: v[0][:, :nt] for k, v in pos.items()}
        Y = {k: v[1][:, :nt] for k, v in pos.items()}
        sx = X["nur Strömung"] + X["nur Wind"] + X["nur Stokes"]
        sy = Y["nur Strömung"] + Y["nur Wind"] + Y["nur Stokes"]
        aktiv = np.isfinite(X["alle"]) & np.isfinite(sx)
        fehler = np.hypot(X["alle"] - sx, Y["alle"] - sy)
        weg = np.hypot(X["alle"], Y["alle"])
        # Schwerpunkte über die Zeit (nur Boote, die in allen Läufen noch treiben)
        def schwer(a_x, a_y):
            with np.errstate(all="ignore"):
                return (np.array([np.nanmean(np.where(aktiv[:, i], a_x[:, i], np.nan)) for i in range(nt)]),
                        np.array([np.nanmean(np.where(aktiv[:, i], a_y[:, i], np.nan)) for i in range(nt)]))
        verl = {k: schwer(X[k], Y[k]) for k in X}
        verl["Summe"] = schwer(sx, sy)
        verlaeufe[typ] = verl
        # Kennzahlen am Ende (letzter Zeitpunkt, an dem noch Boote in allen Läufen treiben)
        i_end = max([i for i in range(nt) if aktiv[:, i].any()] or [0])
        ax_, ay_ = verl["alle"][0][i_end], verl["alle"][1][i_end]
        gesamt = math.hypot(ax_, ay_)
        anteile = {}
        for k in ("nur Strömung", "nur Wind", "nur Stokes"):
            kx, ky = verl[k][0][i_end], verl[k][1][i_end]
            anteile[k] = (math.hypot(kx, ky), 100 * (kx * ax_ + ky * ay_) / gesamt ** 2 if gesamt > 0 else float("nan"))

        def fehler_bei(h):
            i = min(int(round(h / schritt_h)), nt - 1)
            m = aktiv[:, i]
            if not m.any():
                return float("nan"), float("nan"), 0
            return (float(np.median(fehler[m, i])), float(np.median(100 * fehler[m, i] / np.maximum(weg[m, i], 0.1))),
                    int(m.sum()))
        f24, f24p, n24 = fehler_bei(24)
        fe, fep, ne = fehler_bei(i_end * schritt_h)
        z = {"Nr": typ, "Typ": KURZ.get(typ, namen[typ]), "Gesamt_km": gesamt,
             "Stroemung_km": anteile["nur Strömung"][0], "Stroemung_anteil_pct": anteile["nur Strömung"][1],
             "Wind_km": anteile["nur Wind"][0], "Wind_anteil_pct": anteile["nur Wind"][1],
             "Stokes_km": anteile["nur Stokes"][0], "Stokes_anteil_pct": anteile["nur Stokes"][1],
             "Summe_anteile_pct": sum(v[1] for v in anteile.values()),
             "Abweichung_24h_km": f24, "Abweichung_24h_pct": f24p, "Boote_24h": n24,
             "Abweichung_ende_km": fe, "Abweichung_ende_pct": fep, "Boote_ende": ne, "Ende_h": i_end * schritt_h}
        zeilen.append(z)

    # ---------- Abbildung: Schwerpunkt-Verläufe ----------
    from matplotlib.figure import Figure
    n = len(typen)
    sp = 2 if n > 1 else 1
    zl = math.ceil(n / sp)
    fig = Figure(figsize=(11, 4.6 * zl))
    for j, typ in enumerate(typen):
        ax = fig.add_subplot(zl, sp, j + 1)
        verl = verlaeufe[typ]
        for k in ("nur Strömung", "nur Wind", "nur Stokes", "alle", "Summe"):
            x, y = verl[k]
            ls = "--" if k == "Summe" else "-"
            lw = 2.2 if k in ("alle", "Summe") else 1.6
            ax.plot(x, y, ls, color=FARBEN[k], lw=lw, label=("Summe der drei Einzelwirkungen" if k == "Summe" else k))
            ok = np.isfinite(x)
            if ok.any():
                ax.plot(x[ok][-1], y[ok][-1], "o", color=FARBEN[k], ms=5)
        ax.plot(0, 0, "k*", ms=12)
        ax.axhline(0, color="#ccc", lw=.6, zorder=0)
        ax.axvline(0, color="#ccc", lw=.6, zorder=0)
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_title(f"{typ} {KURZ.get(typ, namen[typ])}", fontsize=10, loc="left")
        ax.set_xlabel("Ost (km)", fontsize=8)
        ax.set_ylabel("Nord (km)", fontsize=8)
        ax.tick_params(labelsize=8)
        ax.grid(lw=.3, color="#ddd")
        if j == 0:
            ax.legend(fontsize=7.5, loc="best", frameon=True)
    t0 = dt.datetime.strptime(args.tag, "%Y-%m-%d") + dt.timedelta(hours=args.stunde)
    fig.suptitle(f"Einfluss der Grössen – {K.GEBIETE[args.gebiet]['name']}, Start {t0:%d.%m.%Y %H} UTC, "
                 f"{args.dauer} h: Schwerpunkt der treibenden Boote", fontsize=11, x=0.02, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(K.schreibbar(ordner / "verlauf.png"), dpi=170)

    # ---------- Tabellen und Text ----------
    with open(K.schreibbar(ordner / "werte.csv"), "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=list(zeilen[0]), delimiter=";")
        wr.writeheader()
        wr.writerows(zeilen)

    gname = K.GEBIETE[args.gebiet]["name"]
    tex = [r"\begin{table}[!htb]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
           r"\begin{tabular}{l r r r r r r}", r"\hline",
           r"Bootstyp & Gesamt & Strömung & Wind & Stokes & Summe & Abweichung \\",
           r" & (km) & km (\%) & km (\%) & km (\%) & Anteile & 24\,h / Ende \\", r"\hline"]
    for z in zeilen:
        tex.append(f"{z['Nr']} {z['Typ']} & {zahl(z['Gesamt_km'])} & "
                   f"{zahl(z['Stroemung_km'])} ({zahl(z['Stroemung_anteil_pct'], 0)}) & "
                   f"{zahl(z['Wind_km'])} ({zahl(z['Wind_anteil_pct'], 0)}) & "
                   f"{zahl(z['Stokes_km'])} ({zahl(z['Stokes_anteil_pct'], 0)}) & "
                   f"{zahl(z['Summe_anteile_pct'], 0)}\\,\\% & "
                   f"{zahl(z['Abweichung_24h_pct'], 0)}\\,\\% / {zahl(z['Abweichung_ende_pct'], 0)}\\,\\% \\\\")
    tex += [r"\hline", r"\end{tabular}",
            rf"\caption{{Einfluss der einzelnen Grössen, {gname}: Verschiebung des Schwerpunkts nach "
            rf"{args.dauer}~h mit allen Grössen (Gesamt) und mit jeweils nur einer Grösse. In Klammern der "
            rf"Anteil in Richtung der Gesamtverschiebung; die Summe der Anteile liegt bei 100\,\%, wenn sich die "
            rf"Wirkungen addieren. Abweichung: Median über die Boote des Abstands zwischen der Position mit allen "
            rf"Grössen und der Summe der Einzelwirkungen, bezogen auf den zurückgelegten Weg. Quellen: "
            rf"{K.QUELLEN[args.strom]['name']}; {K.QUELLEN[args.wind]['name']}; {K.QUELLEN[args.stokes]['name']}. "
            rf"Je {args.boote} Boote, Seed {args.seed}.}}",
            rf"\label{{tab:einfluss-{args.gebiet.lower()}}}", r"\end{table}"]
    (K.schreibbar(ordner / "tabelle.tex")).write_text("\n".join(tex) + "\n", encoding="utf-8")

    txt = [f"Einfluss der Grössen – {gname}, Start {t0:%d.%m.%Y %H} UTC, {args.dauer} h, {args.modus}, "
           f"{args.boote} Boote je Typ, Seed {args.seed}",
           f"Quellen: Strömung {args.strom}, Wind {args.wind}, Stokes {args.stokes}", ""]
    for z in zeilen:
        txt.append(
            f"{z['Nr']} {z['Typ']}: Gesamt {zahl(z['Gesamt_km'])} km | Strömung {zahl(z['Stroemung_km'])} km "
            f"({zahl(z['Stroemung_anteil_pct'], 0)} %) | Wind {zahl(z['Wind_km'])} km ({zahl(z['Wind_anteil_pct'], 0)} %)"
            f" | Stokes {zahl(z['Stokes_km'])} km ({zahl(z['Stokes_anteil_pct'], 0)} %) | Summe der Anteile "
            f"{zahl(z['Summe_anteile_pct'], 0)} % | Abweichung von der Summe: 24 h {zahl(z['Abweichung_24h_km'])} km "
            f"({zahl(z['Abweichung_24h_pct'], 0)} %, {z['Boote_24h']} Boote), Ende {zahl(z['Abweichung_ende_km'])} km "
            f"({zahl(z['Abweichung_ende_pct'], 0)} %, {z['Boote_ende']} Boote, {z['Ende_h']:.0f} h)")
    (K.schreibbar(ordner / "zusammenfassung.txt")).write_text("\n".join(txt) + "\n", encoding="utf-8")
    print("\n" + "\n".join(txt))
    print(f"\nDateien in {ordner}: verlauf.png, tabelle.tex, werte.csv, zusammenfassung.txt")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)
