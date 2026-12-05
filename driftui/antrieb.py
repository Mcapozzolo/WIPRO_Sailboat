"""Antriebsdaten (Strömung, Wind, Stokes-Drift) für eine Simulation zusammenstellen.

Zwei Arten, die Zeitreihe zu bilden:
  vorhersage   – nur der letzte Lauf, der zur Startzeit begonnen hatte (Stand der Vorhersage am Start).
  wirklichkeit – für jeden Zeitpunkt der neueste Lauf, der ihn enthält (aneinandergehängte frische Läufe;
                 die beste Schätzung, die wir für den tatsächlichen Verlauf haben).

Die Sammler-Dateien werden nur lesend geöffnet. Ergebnis ist eine kleine NetCDF-Datei im eigenen
Temp-Ordner mit CF-Standardnamen, die OpenDrift direkt lesen kann.
"""
import datetime as dt
import logging
import math
from collections import OrderedDict

import numpy as np

from . import konfig as K
from .datenindex import INDEX, aus_sek, sek

log = logging.getLogger("driftui")


class DatenFehlen(Exception):
    """Für die gewählte Kombination fehlen Daten (verständliche Meldung für die Oberfläche)."""


def zeit_text(t):
    if isinstance(t, (int, np.integer)):
        t = aus_sek(t)
    return t.strftime("%d.%m. %H:%M")


def lauf_text(t):
    return t.strftime("%d.%m. %H UTC")


# ---------------------------------------------------------------------------------------------------
# Welche Datei liefert welchen Zeitpunkt?
# ---------------------------------------------------------------------------------------------------
def plan(quelle, modus, t0, t1):
    """Liste [(zeit_s, pfad, index_in_datei)] für das Fenster t0..t1, dazu effektives Ende und Läufe."""
    eintraege = INDEX.eintraege(quelle)
    name = K.QUELLEN[quelle]["name"]
    if not eintraege:
        raise DatenFehlen(f"{name}: keine Dateien gefunden")
    t0s, t1s = sek(t0), sek(t1)
    if modus == "vorhersage":
        laeufe = sorted({e["lauf"] for e in eintraege if e["lauf"] <= t0})
        if not laeufe:
            erster = min(e["lauf"] for e in eintraege)
            raise DatenFehlen(f"{name}: kein Lauf, der vor dem Start ({lauf_text(t0)}) begonnen hat "
                              f"(erster Lauf {lauf_text(erster)})")
        kandidaten = [e for e in eintraege if e["lauf"] == laeufe[-1]]
    else:
        kandidaten = eintraege

    beste = {}
    for e in kandidaten:
        for i, z in enumerate(e["zeiten"]):
            if t0s - K.RAND_S <= z <= t1s + K.RAND_S:
                b = beste.get(z)
                if b is None or e["lauf"] > b[0] or (e["lauf"] == b[0] and e["pfad"] > b[1]):
                    beste[z] = (e["lauf"], e["pfad"], i)
    if not beste:
        raise DatenFehlen(f"{name}: keine Daten zwischen {zeit_text(t0)} und {zeit_text(t1)}")
    zeiten = sorted(beste)
    # Am Rand dürfen bis RAND_S fehlen (z. B. Stundenmittel mit Zeitstempel hh:30); dort gilt der Randwert.
    if zeiten[0] - t0s > K.RAND_S:
        raise DatenFehlen(f"{name}: Daten beginnen erst {zeit_text(zeiten[0])}, Start ist {zeit_text(t0)}")
    if zeiten[-1] < t0s:
        raise DatenFehlen(f"{name}: Daten enden vor dem Start ({zeit_text(zeiten[-1])})")
    # Lücken über 6 h (fehlende Dateien) beenden die nutzbare Reihe
    ende_daten = zeiten[-1]
    for a, b in zip(zeiten, zeiten[1:]):
        if b - a > 6 * 3600:
            ende_daten = a
            break
    zeiten = [z for z in zeiten if z <= ende_daten]
    if ende_daten <= t0s:
        raise DatenFehlen(f"{name}: Daten enden beim Start ({zeit_text(ende_daten)})")
    ende_eff = t1s if ende_daten >= t1s - K.RAND_S else ende_daten
    eintraege_plan = [(z, beste[z][1], beste[z][2]) for z in zeiten]
    genutzt = [z for z in zeiten if t0s <= z <= ende_eff]
    vorher = [z for z in zeiten if z < t0s]
    if vorher and (not genutzt or genutzt[0] > t0s):
        genutzt.insert(0, vorher[-1])      # der Wert vor dem Start wird für die Interpolation gebraucht
    laeufe_benutzt = sorted({beste[z][0] for z in genutzt})
    return eintraege_plan, aus_sek(ende_eff), laeufe_benutzt


# ---------------------------------------------------------------------------------------------------
# Lesen
# ---------------------------------------------------------------------------------------------------
def _koord(ds, kandidaten):
    for n in kandidaten:
        if n in ds.variables:
            return n
    raise KeyError(f"keine Koordinate {kandidaten}")


def _bereich(werte, lo, hi):
    """Index-Slice der Werte (aufsteigend oder absteigend) im Bereich lo..hi, mit einer Zelle Rand."""
    idx = np.where((werte >= lo) & (werte <= hi))[0]
    if idx.size == 0:
        return None
    return slice(max(idx.min() - 1, 0), min(idx.max() + 2, len(werte)))


def nc_laden(quelle, eintraege_plan, bbox):
    """Liest u/v (Summe der konfigurierten Variablen) für die geplanten Zeitpunkte im Ausschnitt."""
    import netCDF4
    cfg = K.QUELLEN[quelle]
    nach_datei = OrderedDict()
    for z, pfad, i in eintraege_plan:
        nach_datei.setdefault(pfad, []).append((z, i))
    zeiten, us, vs, gitter = [], [], [], None
    for pfad, liste in nach_datei.items():
        with netCDF4.Dataset(pfad, "r") as d:
            d.set_auto_mask(True)
            lat = np.asarray(d.variables[_koord(d, ("lat", "latitude"))][:], dtype=float)
            lon = np.asarray(d.variables[_koord(d, ("lon", "longitude"))][:], dtype=float)
            sj = _bereich(lat, bbox[2], bbox[3])
            si = _bereich(lon, bbox[0], bbox[1])
            if sj is None or si is None:
                raise DatenFehlen(f"{cfg['name']}: Startgebiet liegt ausserhalb des Modellgebiets")
            g = (lat[sj], lon[si])
            if gitter is None:
                gitter = g
            elif g[0].shape != gitter[0].shape or g[1].shape != gitter[1].shape:
                raise DatenFehlen(f"{cfg['name']}: Dateien haben unterschiedliche Gitter")
            idx = [i for _, i in liste]

            def lesen(namen):
                summe = None
                for n in namen:
                    var = d.variables[n]
                    if var.ndim == 4:
                        x = var[idx, cfg.get("schicht", 0), sj, si]
                    else:
                        x = var[idx, sj, si]
                    x = np.ma.filled(np.ma.asarray(x, dtype="f4"), np.nan)
                    summe = x if summe is None else summe + x
                return summe
            us.append(lesen(cfg["u"]))
            vs.append(lesen(cfg["v"]))
            zeiten += [z for z, _ in liste]
    lat, lon = gitter
    u, v = np.concatenate(us), np.concatenate(vs)
    if cfg.get("nan_fuellen"):
        u, v = _nan_fuellen(u), _nan_fuellen(v)
    return _sortieren(zeiten, lat, lon, u, v)


def _nan_fuellen(x):
    """Lücken (z. B. Land) mit dem nächsten gültigen Wert füllen, damit Boote an der Küste Wind haben."""
    from scipy import ndimage
    x = x.copy()
    for t in range(x.shape[0]):
        leer = ~np.isfinite(x[t])
        if leer.any() and not leer.all():
            _, (jj, ii) = ndimage.distance_transform_edt(leer, return_indices=True)
            x[t] = x[t][jj, ii]
    return x


def null_feld(bbox, t0, t1):
    """Überall 0 (für die Null-Quellen): grobes Gitter über den Ausschnitt, Zeit mit Rand."""
    lat = np.linspace(bbox[2] - 1, bbox[3] + 1, 5)
    lon = np.linspace(bbox[0] - 1, bbox[1] + 1, 5)
    zeiten = np.array([sek(t0) - K.RAND_S, sek(t1) + K.RAND_S])
    null = np.zeros((2, 5, 5), "f4")
    return zeiten, lat, lon, null, null.copy()


def _sortieren(zeiten, lat, lon, u, v):
    """Zeit, Breite und Länge aufsteigend sortieren."""
    zo = np.argsort(zeiten, kind="stable")
    jo, io = np.argsort(lat), np.argsort(lon)
    u = u[zo][:, jo][:, :, io]
    v = v[zo][:, jo][:, :, io]
    return np.asarray(zeiten)[zo], lat[jo], lon[io], u, v


# ---------- GRIB (eccodes, legt keine Index-Dateien an) ----------
_TRI_CACHE = {}
_GITTER_CACHE = {}


def grib_nachrichten(pfad):
    """u/v-10-m-Wind aus einer GRIB2-Datei: dict mit u, v, lat, lon (1-D bei regular_ll, 2-D sonst), meta."""
    import eccodes
    erg = {}
    with open(pfad, "rb") as f:
        while True:
            gid = eccodes.codes_grib_new_from_file(f)
            if gid is None:
                break
            try:
                kat = eccodes.codes_get(gid, "parameterCategory")
                num = eccodes.codes_get(gid, "parameterNumber")
                kurz = eccodes.codes_get(gid, "shortName")
                if (kat, num) == (2, 2) or kurz in ("10u", "u10"):
                    komp = "u"
                elif (kat, num) == (2, 3) or kurz in ("10v", "v10"):
                    komp = "v"
                else:
                    continue
                ni, nj = eccodes.codes_get(gid, "Ni"), eccodes.codes_get(gid, "Nj")
                werte = eccodes.codes_get_values(gid).astype("f4")
                if eccodes.codes_get(gid, "bitmapPresent"):
                    werte[werte == eccodes.codes_get(gid, "missingValue")] = np.nan
                gt = eccodes.codes_get(gid, "gridType")
                if eccodes.codes_get(gid, "iScansNegatively") != 0 or eccodes.codes_get(gid, "jPointsAreConsecutive") != 0:
                    raise DatenFehlen(f"GRIB-Abtastrichtung nicht unterstützt: {pfad}")
                werte = werte.reshape(nj, ni)
                erg[komp] = werte
                if "gitter" not in erg:
                    if gt == "regular_ll":
                        la1 = eccodes.codes_get(gid, "latitudeOfFirstGridPointInDegrees")
                        la2 = eccodes.codes_get(gid, "latitudeOfLastGridPointInDegrees")
                        lo1 = eccodes.codes_get(gid, "longitudeOfFirstGridPointInDegrees")
                        lo2 = eccodes.codes_get(gid, "longitudeOfLastGridPointInDegrees")
                        if lo2 < lo1:
                            lo2 += 360
                        erg["gitter"] = ("ll", np.linspace(la1, la2, nj), np.linspace(lo1, lo2, ni))
                    elif gt == "lambert":
                        meta = {k: eccodes.codes_get(gid, k) for k in
                                ("LoVInDegrees", "Latin1InDegrees", "Latin2InDegrees",
                                 "latitudeOfFirstGridPointInDegrees", "longitudeOfFirstGridPointInDegrees",
                                 "DxInMetres", "DyInMetres")}
                        meta["relativ"] = int(eccodes.codes_get(gid, "uvRelativeToGrid"))
                        schl = (ni, nj) + tuple(sorted(meta.items()))
                        if schl not in _GITTER_CACHE:      # Breite/Länge von 3 Mio. Punkten nur einmal berechnen
                            _GITTER_CACHE.clear()
                            _GITTER_CACHE[schl] = (eccodes.codes_get_array(gid, "latitudes").reshape(nj, ni),
                                                   eccodes.codes_get_array(gid, "longitudes").reshape(nj, ni))
                        lat, lon = _GITTER_CACHE[schl]
                        erg["gitter"] = ("lambert", lat, lon, meta)
                    else:
                        raise DatenFehlen(f"GRIB-Gitter {gt} nicht unterstützt: {pfad}")
            finally:
                eccodes.codes_release(gid)
    if "u" not in erg or "v" not in erg:
        raise DatenFehlen(f"u/v-Wind fehlt in {pfad}")
    return erg


def lambert_drehen(u, v, lon, meta):
    """Gitterbezogene u/v (Lambert) in Ost/Nord drehen: Winkel = n·(λ − λ0)."""
    l1, l2 = math.radians(meta["Latin1InDegrees"]), math.radians(meta["Latin2InDegrees"])
    if abs(l1 - l2) < 1e-9:
        n = math.sin(l1)
    else:
        n = (math.log(math.cos(l1) / math.cos(l2)) /
             math.log(math.tan(math.pi / 4 + l2 / 2) / math.tan(math.pi / 4 + l1 / 2)))
    dl = ((lon - meta["LoVInDegrees"] + 180) % 360) - 180
    a = np.radians(n * dl)
    c, s = np.cos(a), np.sin(a)
    return c * u + s * v, -s * u + c * v


def _regulaeres_gitter(bbox, aufloesung=0.025):
    lat = np.arange(math.floor(bbox[2] / aufloesung) * aufloesung, bbox[3] + aufloesung, aufloesung)
    dlon = aufloesung / max(math.cos(math.radians((bbox[2] + bbox[3]) / 2)), 0.3)
    lon = np.arange(math.floor(bbox[0] / dlon) * dlon, bbox[1] + dlon, dlon)
    return lat, lon


def grib_laden(quelle, eintraege_plan, bbox):
    from scipy.interpolate import LinearNDInterpolator
    from scipy.spatial import Delaunay
    cfg = K.QUELLEN[quelle]
    zeiten, us, vs = [], [], []
    lat_z = lon_z = None
    for z, pfad, _ in eintraege_plan:
        g = grib_nachrichten(pfad)
        art = g["gitter"][0]
        if art == "ll":
            _, lat, lon = g["gitter"]
            lon = ((lon + 180) % 360) - 180
            o = np.argsort(lon)
            lon, u, v = lon[o], g["u"][:, o], g["v"][:, o]
            sj, si = _bereich(lat, bbox[2], bbox[3]), _bereich(lon, bbox[0], bbox[1])
            if sj is None or si is None:
                raise DatenFehlen(f"{cfg['name']}: Gebiet nicht abgedeckt")
            lat_n, lon_n, u, v = lat[sj], lon[si], u[sj, si], v[sj, si]
        else:
            _, lat2, lon2, meta = g["gitter"]
            lon2 = ((lon2 + 180) % 360) - 180
            u, v = g["u"], g["v"]
            if meta["relativ"]:
                u, v = lambert_drehen(u, v, lon2, meta)
            lat_n, lon_n = _regulaeres_gitter(bbox)
            schl = (lat2.shape, float(lat2[0, 0]), float(lon2[0, 0]), float(lat2[-1, -1]), bbox)
            if schl not in _TRI_CACHE:
                rand = 0.3
                m = ((lat2 >= bbox[2] - rand) & (lat2 <= bbox[3] + rand) &
                     (lon2 >= bbox[0] - rand) & (lon2 <= bbox[1] + rand))
                if m.sum() < 10:
                    raise DatenFehlen(f"{cfg['name']}: Gebiet nicht abgedeckt")
                _TRI_CACHE.clear()
                _TRI_CACHE[schl] = (m, Delaunay(np.column_stack([lon2[m], lat2[m]])))
            m, tri = _TRI_CACHE[schl]
            gx, gy = np.meshgrid(lon_n, lat_n)
            u = LinearNDInterpolator(tri, u[m])(gx, gy).astype("f4")
            v = LinearNDInterpolator(tri, v[m])(gx, gy).astype("f4")
        if lat_z is None:
            lat_z, lon_z = lat_n, lon_n
        elif lat_n.shape != lat_z.shape or lon_n.shape != lon_z.shape:
            raise DatenFehlen(f"{cfg['name']}: Dateien haben unterschiedliche Gitter")
        zeiten.append(z)
        us.append(u[None])
        vs.append(v[None])
    return _sortieren(zeiten, lat_z, lon_z, np.concatenate(us), np.concatenate(vs))


def laden(quelle, eintraege_plan, bbox):
    if K.QUELLEN[quelle]["typ"] == "grib":
        return grib_laden(quelle, eintraege_plan, bbox)
    return nc_laden(quelle, eintraege_plan, bbox)


def stokes_aus_wind(zeiten, lat, lon, u, v):
    from opendrift.models import physics_methods as pm
    su, sv = pm.wave_stokes_drift_parameterised((u.astype("f8"), v.astype("f8")), K.STOKES_FETCH)
    return zeiten, lat, lon, np.asarray(su, "f4"), np.asarray(sv, "f4")


def randwerte(zeiten, u, v, t0, t1):
    """Fehlt am Anfang/Ende ein Zeitpunkt exakt auf t0/t1, den Randwert dort wiederholen."""
    t0s, t1s = sek(t0), sek(t1)
    if zeiten[0] > t0s:
        zeiten = np.concatenate([[t0s], zeiten]); u = np.concatenate([u[:1], u]); v = np.concatenate([v[:1], v])
    if zeiten[-1] < t1s:
        zeiten = np.concatenate([zeiten, [t1s]]); u = np.concatenate([u, u[-1:]]); v = np.concatenate([v, v[-1:]])
    if len(zeiten) == 1:
        zeiten = np.array([zeiten[0], zeiten[0] + 3600]); u = np.concatenate([u, u]); v = np.concatenate([v, v])
    return zeiten, u, v


def schreiben(pfad, art, zeiten, lat, lon, u, v):
    import xarray as xr
    K.schreibbar(pfad)
    xn, yn = K.STANDARDNAMEN[art]
    einheit = "m s-1"
    zeit = np.array([np.datetime64(aus_sek(z), "ns") for z in zeiten])
    ds = xr.Dataset(
        {"u": (("time", "lat", "lon"), u.astype("f4"), {"standard_name": xn, "units": einheit}),
         "v": (("time", "lat", "lon"), v.astype("f4"), {"standard_name": yn, "units": einheit})},
        coords={"time": ("time", zeit, {"standard_name": "time"}),
                "lat": ("lat", lat.astype("f8"), {"standard_name": "latitude", "units": "degrees_north"}),
                "lon": ("lon", lon.astype("f8"), {"standard_name": "longitude", "units": "degrees_east"})})
    ds.to_netcdf(pfad, encoding={"time": {"units": "seconds since 1970-01-01 00:00:00", "dtype": "f8"},
                                 "u": {"_FillValue": np.float32(np.nan)}, "v": {"_FillValue": np.float32(np.nan)}})


def wert_am_punkt(lat, lon, u, lon0, lat0):
    """Liegt der Punkt im Gitter, und hat die nächste Gitterzelle im ersten Zeitschritt einen Wert (kein Land/NaN)?"""
    dlat = abs(float(lat[1] - lat[0])) if len(lat) > 1 else 0.1
    dlon = abs(float(lon[1] - lon[0])) if len(lon) > 1 else 0.1
    if not (lat.min() - dlat <= lat0 <= lat.max() + dlat and lon.min() - dlon <= lon0 <= lon.max() + dlon):
        return False        # ausserhalb des Modellgebiets (die nächste Zelle läge nur am Rand)
    j, i = int(np.abs(lat - lat0).argmin()), int(np.abs(lon - lon0).argmin())
    fenster = u[0, max(j - 1, 0):j + 2, max(i - 1, 0):i + 2]
    return bool(np.isfinite(fenster).any())
