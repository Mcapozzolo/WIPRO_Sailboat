"""Künstliche Sammler-Daten im gleichen Aufbau wie auf der VM (Ordner, Dateinamen, Variablen, Zeitachsen),
aber mit kleinen Gittern. Jeder Lauf hat eigene Werte, damit Vorhersage und Wirklichkeit verschieden sind.

Aufruf: python tests/testdaten.py <zielordner>
"""
import datetime as dt
import math
import sys
from pathlib import Path

import netCDF4
import numpy as np

TAGE = [dt.datetime(2026, 11, d) for d in range(2, 9)]
E = dt.datetime(1970, 1, 1)


def feld(lat, lon, zeiten, lauf, staerke, basis_grad):
    """u/v: Richtung dreht mit der Zeit; je später der Lauf, desto anders die Prognose (Vorlauf)."""
    nlat, nlon = len(lat), len(lon)
    u = np.zeros((len(zeiten), nlat, nlon), "f4")
    v = np.zeros_like(u)
    k = (lauf - TAGE[0]).total_seconds() / 86400
    for i, t in enumerate(zeiten):
        h = (t - TAGE[0]).total_seconds() / 3600
        vorlauf = (t - lauf).total_seconds() / 86400
        th = math.radians(basis_grad + 40 * math.sin(2 * math.pi * h / 60) + 25 * vorlauf * math.sin(k + 1))
        u[i] = staerke * math.cos(th)
        v[i] = staerke * math.sin(th)
    return u, v


def nc_zeit(ds, zeiten, einheit, name="time"):
    ds.createDimension(name, len(zeiten))
    z = ds.createVariable(name, "f8", (name,))
    z.units = einheit
    z.standard_name = "time"
    z[:] = netCDF4.date2num(zeiten, einheit)


def nc_achsen(ds, lat, lon, ln="lat", on="lon"):
    ds.createDimension(ln, len(lat))
    ds.createDimension(on, len(lon))
    a = ds.createVariable(ln, "f8", (ln,)); a[:] = lat; a.standard_name = "latitude"; a.units = "degrees_north"
    b = ds.createVariable(on, "f8", (on,)); b[:] = lon; b.standard_name = "longitude"; b.units = "degrees_east"


def var(ds, name, dims, werte, sn):
    x = ds.createVariable(name, "f4", dims, fill_value=np.float32(1e20) if "depth" in dims else None, zlib=True)
    x.standard_name = sn
    x.units = "m s-1"
    x[:] = werte


def land(u, lat, lon):
    """Eine Ecke als Land (NaN/Fill), wie bei echten Modellen."""
    u = np.ma.masked_invalid(u)
    return u


def std(start, n, schritt_h):
    return [start + dt.timedelta(hours=schritt_h * i) for i in range(n)]


def erzeugen(ziel):
    ziel = Path(ziel)
    MEDLAT, MEDLON = np.arange(41.0, 45.0, 1 / 12), np.arange(3.0, 10.0, 1 / 12)
    ATLLAT, ATLLON = np.arange(42.75, 47.26, 1 / 12), np.arange(-23.1667, -16.8, 1 / 12)
    NWLAT, NWLON = np.arange(50.0, 61.0, 0.1), np.arange(-5.0, 10.0, 0.15)

    for b in TAGE:   # ---------- Copernicus MED PHY: Bulletin = Tag, 5 Tagesdateien, Stundenmittel hh:30 ----------
        lauf = b.strftime("%Y%m%d00")
        o = ziel / "copernicus_med/phy" / lauf
        o.mkdir(parents=True, exist_ok=True)
        for d in range(5):
            tag = b + dt.timedelta(days=d)
            zeiten = std(tag + dt.timedelta(minutes=30), 24, 1)
            with netCDF4.Dataset(o / f"{tag:%Y%m%d}_2dh-CMCC--RFVL-MFSeas10-MEDATL-b{b:%Y%m%d}_fc-sv11.00.nc", "w") as ds:
                nc_zeit(ds, zeiten, "minutes since 1900-01-01 00:00:00")
                nc_achsen(ds, MEDLAT, MEDLON)
                u, v = feld(MEDLAT, MEDLON, zeiten, b, 0.25, 200)
                var(ds, "uo", ("time", "lat", "lon"), u, "eastward_sea_water_velocity")
                var(ds, "vo", ("time", "lat", "lon"), v, "northward_sea_water_velocity")
    for b in TAGE:   # ---------- MED WAV: 00/12, 12-h-Dateien ----------
        for hh in (0, 12):
            l = b + dt.timedelta(hours=hh)
            o = ziel / "copernicus_med/wav" / l.strftime("%Y%m%d%H")
            o.mkdir(parents=True, exist_ok=True)
            for d in range(8):
                t = l + dt.timedelta(hours=12 * d)
                zeiten = std(t, 12, 1)
                with netCDF4.Dataset(o / f"{t:%Y%m%d%H}_h-HCMR--WAVE-MEDWAM4-MEDATL-b{b:%Y%m%d}_fc{hh:02d}-sv09.00.nc", "w") as ds:
                    nc_zeit(ds, zeiten, "seconds since 1970-01-01 00:00:00")
                    nc_achsen(ds, MEDLAT, MEDLON, "latitude", "longitude")
                    u, v = feld(MEDLAT, MEDLON, zeiten, l, 0.08, 10)
                    var(ds, "VSDX", ("time", "latitude", "longitude"), u, "sea_surface_wave_stokes_drift_x_velocity")
                    var(ds, "VSDY", ("time", "latitude", "longitude"), v, "sea_surface_wave_stokes_drift_y_velocity")
    for geb, la, lo in (("MED", MEDLAT, MEDLON), ("ATL500", ATLLAT, ATLLON)):
        for b in TAGE:   # ---------- GLO PHY (SMOC), 4-D mit depth, Gezeiten getrennt ----------
            l = b.strftime("%Y%m%d00")
            o = ziel / "copernicus_glo/phy" / geb / l
            o.mkdir(parents=True, exist_ok=True)
            zeiten = std(b, 120, 1)
            with netCDF4.Dataset(o / f"GLO_PHY_{geb}_{l}.nc", "w") as ds:
                nc_zeit(ds, zeiten, "hours since 1950-01-01")
                ds.createDimension("depth", 1)
                d = ds.createVariable("depth", "f4", ("depth",)); d[:] = 0.494
                nc_achsen(ds, la, lo, "latitude", "longitude")
                u, v = feld(la, lo, zeiten, b, 0.2, 180)
                dims = ("time", "depth", "latitude", "longitude")
                var(ds, "uo", dims, u[:, None], "eastward_sea_water_velocity")
                var(ds, "vo", dims, v[:, None], "northward_sea_water_velocity")
                var(ds, "utide", dims, 0.05 * np.ones_like(u)[:, None], "surface_sea_water_x_velocity_due_to_tide")
                var(ds, "vtide", dims, 0.0 * u[:, None], "surface_sea_water_y_velocity_due_to_tide")
                var(ds, "vsdx", dims, 0.1 * u[:, None], "sea_surface_wave_stokes_drift_x_velocity")
                var(ds, "vsdy", dims, 0.1 * v[:, None], "sea_surface_wave_stokes_drift_y_velocity")
            for hh in (0, 12):   # ---------- GLO WAV 3-stündlich ----------
                lw = b + dt.timedelta(hours=hh)
                o = ziel / "copernicus_glo/wav" / geb / lw.strftime("%Y%m%d%H")
                o.mkdir(parents=True, exist_ok=True)
                zeiten = std(lw, 41, 3)
                with netCDF4.Dataset(o / f"GLO_WAV_{geb}_{lw:%Y%m%d%H}.nc", "w") as ds:
                    nc_zeit(ds, zeiten, "hours since 1950-01-01")
                    nc_achsen(ds, la, lo, "latitude", "longitude")
                    u, v = feld(la, lo, zeiten, lw, 0.1, 30)
                    var(ds, "VSDX", ("time", "latitude", "longitude"), u, "sea_surface_wave_stokes_drift_x_velocity")
                    var(ds, "VSDY", ("time", "latitude", "longitude"), v, "sea_surface_wave_stokes_drift_y_velocity")
    for b in TAGE[1:]:   # ---------- HYCOM: Läufe 12 UTC ab 03.11 ----------
        l = b + dt.timedelta(hours=12)
        o = ziel / "hycom/atl500" / l.strftime("%Y%m%d%H")
        o.mkdir(parents=True, exist_ok=True)
        zeiten = std(l, 121, 1)
        with netCDF4.Dataset(o / f"HYCOM_ATL500_{l:%Y%m%d%H}.nc", "w") as ds:
            nc_zeit(ds, zeiten, "hours since 1970-01-01 00:00:00")
            la, lo = np.arange(42.76, 47.25, 0.04), np.arange(-23.2, -16.79, 0.08)
            nc_achsen(ds, la, lo)
            u, v = feld(la, lo, zeiten, l, 0.3, 160)
            var(ds, "ssu", ("time", "lat", "lon"), u, "eastward_sea_water_velocity")
            var(ds, "ssv", ("time", "lat", "lon"), v, "northward_sea_water_velocity")
    for b in [TAGE[0] - dt.timedelta(days=1)] + TAGE:   # ---------- NWS: Bulletin, 7 Tagesdateien 01:00..00:00 ----------
        for art, praefix, namen, ln in (("phy", "metoffice_foam1_amm15_NWS_SSC", ("uo", "vo"), ("lat", "lon")),
                                        ("wav", "metoffice_wave_amm15_NWS_WAV", ("VSDX", "VSDY"), ("latitude", "longitude"))):
            o = ziel / "copernicus_nws" / art / b.strftime("%Y%m%d00")
            o.mkdir(parents=True, exist_ok=True)
            for d in range(5):
                tag = b + dt.timedelta(days=d)
                zeiten = std(tag + dt.timedelta(hours=1), 24, 1)
                with netCDF4.Dataset(o / f"{praefix}_b{b:%Y%m%d}_hi{tag:%Y%m%d}.nc", "w") as ds:
                    nc_zeit(ds, zeiten, "seconds since 1970-01-01T00:00:00Z")
                    nc_achsen(ds, NWLAT, NWLON, *ln)
                    u, v = feld(NWLAT, NWLON, zeiten, b, 0.3 if art == "phy" else 0.1, 90)
                    var(ds, namen[0], ("time",) + ln, u, "x")
                    var(ds, namen[1], ("time",) + ln, v, "y")
    for res, praefix, la, lo, nl in (("5km", "c_file_coarse", np.arange(65.875, 48.57, -1 / 12), np.arange(-4.0417, 30.4, 1 / 12), 36),
                                     ("900m", "c_file_fine", np.arange(56.4458, 53.229, -1 / 60), np.arange(6.1736, 14.91, 1 / 36), 25)):
        for b in TAGE:   # ---------- BSH: 00/12, 6-h-Dateien, 15-min-Werte, 3-D, Breite absteigend ----------
            for hh in (0, 12):
                l = b + dt.timedelta(hours=hh)
                o = ziel / "bsh" / res / l.strftime("%Y%m%d%H")
                o.mkdir(parents=True, exist_ok=True)
                for k in range(8):
                    t = l + dt.timedelta(hours=6 * k) + dt.timedelta(minutes=15)
                    zeiten = [t + dt.timedelta(minutes=15 * i) for i in range(24)]
                    with netCDF4.Dataset(o / f"{praefix}_{l:%Y%m%d%H}_{6 * k:03d}_{6 * k + 6:03d}.nc", "w") as ds:
                        nc_achsen(ds, la, lo)
                        ds.createDimension("layer_number", 3)
                        nc_zeit(ds, zeiten, "days since 1900-01-01 00:00:00 UTC")
                        u, v = feld(la, lo, zeiten, l, 0.35, 70)
                        dims = ("time", "layer_number", "lat", "lon")
                        var(ds, "uvel", dims, np.repeat(u[:, None], 3, 1), "eastward_sea_water_velocity")
                        var(ds, "vvel", dims, np.repeat(v[:, None], 3, 1), "northward_sea_water_velocity")
    grib_erzeugen(ziel)


def zusatz_erzeugen(ziel):
    """Copernicus-Wind L4 wie vom Download-Skript: ein 'Lauf', 01.–20.11. stündlich, pro Gebiet eine Datei."""
    ziel = Path(ziel)
    t0 = dt.datetime(2026, 11, 1)
    zeiten = std(t0, 20 * 24, 1)
    for g, (w, o, s, n) in {"MED": (-7.5, 38.0, 28.5, 47.5), "NSEE": (-5.5, 10.5, 49.5, 61.5),
                            "ATL": (-24.7, -15.3, 41.25, 48.75)}.items():
        o_ = ziel / "copernicus_wind" / g / "2026110100"
        o_.mkdir(parents=True, exist_ok=True)
        la, lo = np.arange(s, n + 0.01, 0.5), np.arange(w, o + 0.01, 0.5)
        with netCDF4.Dataset(o_ / f"CMEMS_WIND_L4_{g}_20261101-20261120.nc", "w") as ds:
            nc_zeit(ds, zeiten, "seconds since 1990-01-01")
            nc_achsen(ds, la, lo, "latitude", "longitude")
            u, v = feld(la, lo, zeiten, t0, 8.0, 40)
            u[:, :2, :2] = np.nan            # Lücke (wie Land), wird beim Laden gefüllt
            var(ds, "eastward_wind", ("time", "latitude", "longitude"), u, "eastward_wind")
            var(ds, "northward_wind", ("time", "latitude", "longitude"), v, "northward_wind")


def grib_ll(pfad, lat, lon, u, v):
    import eccodes
    with open(pfad, "wb") as f:
        for num, w in ((2, u), (3, v)):
            g = eccodes.codes_grib_new_from_samples("GRIB2")
            for k, x in (("discipline", 0), ("parameterCategory", 2), ("parameterNumber", num),
                         ("typeOfFirstFixedSurface", 103), ("scaledValueOfFirstFixedSurface", 10),
                         ("scaleFactorOfFirstFixedSurface", 0), ("Ni", len(lon)), ("Nj", len(lat)),
                         ("latitudeOfFirstGridPointInDegrees", float(lat[0])),
                         ("latitudeOfLastGridPointInDegrees", float(lat[-1])),
                         ("longitudeOfFirstGridPointInDegrees", float(lon[0])),
                         ("longitudeOfLastGridPointInDegrees", float(lon[-1])),
                         ("iDirectionIncrementInDegrees", abs(float(lon[1] - lon[0]))),
                         ("jDirectionIncrementInDegrees", abs(float(lat[1] - lat[0]))),
                         ("jScansPositively", 1 if lat[1] > lat[0] else 0)):
                eccodes.codes_set(g, k, x)
            eccodes.codes_set_values(g, w.astype("f8").ravel())
            eccodes.codes_write(g, f)
            eccodes.codes_release(g)


def lcc_rotation(lat2, lon2, lat1=55.5, lon0=-8.0):
    """Unabhängig per pyproj: Winkel zwischen Gitter-x und Ost (numerisch)."""
    import pyproj
    p = pyproj.Proj(proj="lcc", lat_1=lat1, lat_2=lat1, lat_0=lat1, lon_0=lon0, R=6371229)
    x, y = p(lon2, lat2)
    xe, ye = p(lon2 + 0.001, lat2)
    return np.arctan2(ye - y, xe - x)   # Richtung von Ost im Gitter


def grib_lambert(pfad, u_ost, v_nord):
    """DINI-ähnliches Lambert-Gitter mit gitterbezogenem Wind."""
    import eccodes
    import pyproj
    nx, ny, d = 120, 110, 12000.0
    p = pyproj.Proj(proj="lcc", lat_1=55.5, lat_2=55.5, lat_0=55.5, lon_0=-8.0, R=6371229)
    x0, y0 = p(-6.0, 49.0)
    xs, ys = x0 + d * np.arange(nx), y0 + d * np.arange(ny)
    X, Y = np.meshgrid(xs, ys)
    lon2, lat2 = p(X, Y, inverse=True)
    a = lcc_rotation(lat2, lon2)          # Ost liegt im Gitter um a gedreht
    ug = np.cos(a) * u_ost - np.sin(a) * v_nord      # Ost-Einheitsvektor im Gitter = (cos a, sin a)
    vg = np.sin(a) * u_ost + np.cos(a) * v_nord      # Nord-Einheitsvektor im Gitter = (−sin a, cos a)
    with open(pfad, "wb") as f:
        for num, w in ((2, ug), (3, vg)):
            g = eccodes.codes_grib_new_from_samples("GRIB2")
            eccodes.codes_set(g, "gridDefinitionTemplateNumber", 30)
            for k, xv in (("discipline", 0), ("parameterCategory", 2), ("parameterNumber", num),
                          ("typeOfFirstFixedSurface", 103), ("scaledValueOfFirstFixedSurface", 10),
                          ("shapeOfTheEarth", 6), ("Nx", nx), ("Ny", ny),
                          ("latitudeOfFirstGridPointInDegrees", 49.0), ("longitudeOfFirstGridPointInDegrees", 354.0),
                          ("LaDInDegrees", 55.5), ("LoVInDegrees", 352.0), ("Latin1InDegrees", 55.5),
                          ("Latin2InDegrees", 55.5), ("DxInMetres", d), ("DyInMetres", d),
                          ("iScansNegatively", 0), ("jScansPositively", 1), ("uvRelativeToGrid", 1)):
                eccodes.codes_set(g, k, xv)
            eccodes.codes_set_values(g, w.astype("f8").ravel())
            eccodes.codes_write(g, f)
            eccodes.codes_release(g)
    return lat2, lon2


def grib_erzeugen(ziel):
    ec_lat, ec_lon = np.arange(62.0, 27.9, -0.25), np.arange(-30.0, 40.01, 0.25)        # Nord -> Süd wie ECMWF
    gfs_lat, gfs_lon = np.arange(62.0, 27.9, -0.5), np.arange(0.0, 359.6, 0.5)          # 0..360 wie GFS
    for b in TAGE:
        for hh in (0, 6, 12, 18):
            l = b + dt.timedelta(hours=hh)
            ls = l.strftime("%Y%m%d%H")
            for q, praefix, la, lo, schritte in (("ecmwf_wind", "ECMWF_UV10", ec_lat, ec_lon, range(0, 97, 3)),
                                                 ("noaa_gfs_wind", "GFS_UV10", gfs_lat, gfs_lon, range(0, 97, 1))):
                o = ziel / q / ls
                o.mkdir(parents=True, exist_ok=True)
                for s in schritte:
                    t = l + dt.timedelta(hours=s)
                    u, v = feld(la, lo, [t], l, 9.0, 20)
                    grib_ll(o / f"{praefix}_{ls}_{s:03d}.grib2", la, lo, u[0], v[0])
            o = ziel / "dmi_dini" / ls
            o.mkdir(parents=True, exist_ok=True)
            for s in range(0, 61, 1):
                t = l + dt.timedelta(hours=s)
                u, v = feld([0], [0], [t], l, 9.0, 20)
                grib_lambert(o / f"DINI_UV10_{ls}_{s:03d}.grib2", float(u[0, 0, 0]), float(v[0, 0, 0]))


if __name__ == "__main__":
    erzeugen(sys.argv[1])
    if len(sys.argv) > 2:
        zusatz_erzeugen(sys.argv[2])
    print("Testdaten in", sys.argv[1])
