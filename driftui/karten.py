"""Kartengrundlagen (Natural Earth, mitgeliefert) und Bild-Export einer Simulation im Stil der Testkarten."""
import io
import json
import math
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import konfig as K

ORDNER = Path(__file__).resolve().parent / "karten"
FARBEN = ["#1c5d99", "#e8590c", "#2f9e44", "#9c36b5", "#c92a2a", "#0b7285", "#e67700", "#5c940d",
          "#862e9c", "#495057"]
SEE, LAND, RAND = "#d8eaf2", "#efe8d8", "#8a8070"
_LOCK = threading.Lock()          # matplotlib ist nicht threadsicher


@lru_cache(maxsize=8)
def geojson_text(name):
    return (ORDNER / name).read_text(encoding="utf-8")


def land_datei(gebiet):
    return f"land_{gebiet}.geojson"


@lru_cache(maxsize=8)
def _geometrien(name):
    from shapely.geometry import shape
    return [shape(f["geometry"]) for f in json.loads(geojson_text(name))["features"]]


def farbe(i):
    return FARBEN[i % len(FARBEN)]


def _ausdehnung(e):
    """Kartenausschnitt um alle Bahnen und den Start, mindestens ~1°, etwas Rand."""
    a = e["auftrag"]
    lons, lats = [a["lon"]], [a["lat"]]
    for m in ("vorhersage", "wirklichkeit"):
        for zl, zb in zip(e[m]["lon"], e[m]["lat"]):
            lons += [x for x in zl if x is not None]
            lats += [y for y in zb if y is not None]
    w, o, s, n = min(lons), max(lons), min(lats), max(lats)
    cx, cy = (w + o) / 2, (s + n) / 2
    hb = max(n - s, 0.8) / 2 * 1.25
    hl = max(o - w, 0.8 / math.cos(math.radians(cy))) / 2 * 1.25
    # Seitenverhältnis ~1,8 : 1 in Mercator
    k = math.cos(math.radians(cy))
    if hl * k < hb * 1.8:
        hl = hb * 1.8 / k
    else:
        hb = hl * k / 1.8
    return cx - hl, cx + hl, cy - hb, cy + hb


def _nachweis(e):
    teile = []
    for art, wort in (("strom", "Strömung"), ("wind", "Wind"), ("stokes", "Stokes-Drift")):
        if art not in e["quellen"] or e["auftrag"].get(art, "").startswith("null"):
            continue
        q = e["auftrag"][art]
        schl = max((k for k in K.NACHWEIS if q.startswith(k)), key=len, default=None)
        teile.append(f"{wort}: {e['quellen'][art].split(' (')[0]}" + (f" ({K.NACHWEIS[schl]})" if schl else ""))
    return ". ".join(teile) + ". Kartendaten: Natural Earth. Eigene Simulation mit OpenDrift Leeway."


def bild(e, dpi=170):
    """PNG (bytes) einer Simulation: Bahnen pro Boot (Farbe), Vorhersage gestrichelt, Wirklichkeit durchgezogen."""
    import matplotlib
    matplotlib.use("Agg")
    import cartopy.crs as ccrs
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    from shapely.geometry import box

    a = e["auftrag"]
    g = a["gebiet"]
    w, o, s, n = _ausdehnung(e)
    PC = ccrs.PlateCarree()
    with _LOCK:
        fig = Figure(figsize=(13, 6.6))
        ax = fig.add_axes([0.07, 0.08, 0.63, 0.82], projection=ccrs.Mercator(central_longitude=(w + o) / 2))
        ax.set_extent([w, o, s, n], PC)
        ax.set_facecolor(SEE)
        rahmen = box(w - 1, s - 1, o + 1, n + 1)
        land = [x.intersection(rahmen) for x in _geometrien(land_datei(g)) if x.intersects(rahmen)]
        if land:
            ax.add_geometries(land, PC, facecolor=LAND, edgecolor=RAND, lw=.5, zorder=2)
        if e.get("datengebiet"):
            dw, do, ds, dn = e["datengebiet"]
            ax.add_patch(Rectangle((dw, ds), do - dw, dn - ds, fill=False, ec="#0E2A3B", lw=1.2, ls="--",
                                   transform=PC, zorder=3))
        for ort, lo, la in K.ORTE.get(g, []):
            if w < lo < o and s < la < n:
                ax.plot(lo, la, "s", ms=3, color="#555", transform=PC, zorder=4)
                ax.text(lo + (o - w) * .012, la + (n - s) * .02, ort, fontsize=7.5, color="#333", transform=PC, zorder=4)
        zeiten = e["vorhersage"]["zeit"]
        schritt12 = int(round(12 * 3600 / K.AUSGABE_S))
        for m, stil, lw in (("wirklichkeit", "-", 2.0), ("vorhersage", "--", 1.6)):
            d = e[m]
            for i, (zl, zb) in enumerate(zip(d["lon"], d["lat"])):
                lon = np.array([np.nan if x is None else x for x in zl])
                lat = np.array([np.nan if x is None else x for x in zb])
                ok = np.isfinite(lon)
                if not ok.any():
                    continue
                j = np.where(ok)[0][-1]
                ax.plot(lon[ok], lat[ok], stil, color=farbe(i), lw=lw, transform=PC, zorder=5)
                for h in range(schritt12, j + 1, schritt12):
                    ax.plot(lon[h], lat[h], "o", ms=2.5, color=farbe(i), transform=PC, zorder=6)
                st = d["boote"][i]["status"]
                mk = {"stranded": "X", "missing_data": ">", "outside": ">"}.get(st, "o")
                ax.plot(lon[j], lat[j], mk, ms=9 if mk != "o" else 7, color=farbe(i), mec="white", mew=1,
                        transform=PC, zorder=7)
        ax.plot(a["lon"], a["lat"], "k*", ms=15, transform=PC, zorder=8)
        gl = ax.gridlines(draw_labels=True, lw=.3, color="#7a9aa8")
        gl.top_labels = gl.right_labels = False
        dauer = (len(zeiten) - 1) * K.AUSGABE_S / 3600
        tag = f"{a['tag'][8:10]}.{a['tag'][5:7]}.{a['tag'][:4]}"
        objekt = e["objekt"].split(" – ")[0].split(" ", 1)[-1]
        ax.set_title(f"{a['boote']} × {objekt} – {K.GEBIETE[g]['name']}, OpenDrift Leeway, "
                     f"Start {tag} {a['stunde']:02d} UTC, {dauer:.0f} h", fontsize=11, loc="left")
        lb = f"{abs(a['lat']):.2f}° {'N' if a['lat'] >= 0 else 'S'} / {abs(a['lon']):.2f}° {'O' if a['lon'] >= 0 else 'W'}"
        leg = [Line2D([], [], color="#333", lw=1.6, ls="--", label="Vorhersage (Lauf am Start)"),
               Line2D([], [], color="#333", lw=2, ls="-", label="„Wirklichkeit“ (frischeste Läufe)"),
               Line2D([], [], color="#333", marker="o", ms=3, ls="", label="Position alle 12 h"),
               Line2D([], [], color="k", marker="*", ms=12, ls="", label=f"Start {lb.replace('.', ',')}"),
               Line2D([], [], color="#333", marker="X", ms=9, ls="", label="an der Küste gestrandet"),
               Line2D([], [], color="#333", marker=">", ms=8, ls="", label="verlässt das Datengebiet"),
               Line2D([], [], color="#333", marker="o", ms=7, ls="", label=f"treibt nach {dauer:.0f} h noch"),
               Line2D([], [], color="#0E2A3B", lw=1.2, ls="--", label="Rand der Strömungsdaten")]
        beschr = e["objekt"].split(" – ", 1)[-1]
        fig.legend(handles=leg, loc="lower left", bbox_to_anchor=(0.715, 0.08), fontsize=8.5, frameon=False,
                   title=f"{a['boote']} Boote = {a['boote']} Farben, gleicher Bootstyp:\n{beschr[:52]}"
                         + ("\nmit Stokes-Drift" if a["stokes_an"] else "\nohne Stokes-Drift"),
                   title_fontsize=8.5)
        lw_, lo_, ls_, ln_ = K.LAGEKARTE[g]
        ins = fig.add_axes([0.72, 0.52, 0.27, 0.36], projection=PC)
        ins.set_extent([lw_, lo_, ls_, ln_], PC)
        ins.set_facecolor(SEE)
        ins.add_geometries(_geometrien("laender.geojson"), PC, facecolor=LAND, edgecolor=RAND, lw=.3)
        gw, go, gs, gn = K.GEBIETE[g]["bbox"]
        ins.add_patch(Rectangle((gw, gs), go - gw, gn - gs, fill=False, ec="#0E2A3B", lw=.8, ls="--", transform=PC,
                               zorder=5))
        ins.add_patch(Rectangle((w, s), o - w, n - s, fc="#e8590c", alpha=.35, ec="#e8590c", lw=1.2, transform=PC,
                               zorder=6))
        ins.set_title("Lage (gestrichelt: Referenzgebiet)", fontsize=8)
        fig.text(.01, .012, _nachweis(e), fontsize=6.5, color="#555")
        puffer = io.BytesIO()
        fig.savefig(puffer, format="png", dpi=dpi)
    return puffer.getvalue()
