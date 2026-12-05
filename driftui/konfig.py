"""Einstellungen der Drift-Oberfläche: Ordner, Gebiete und Datenquellen.

Sicherheit: Der Datenordner des Sammlers wird nur GELESEN. Geschrieben wird ausschliesslich in den eigenen
Ordner (ARBEIT, standardmässig der Programmordner ~/drift-ui). Der systemd-Dienst sperrt den Sammler-Ordner
zusätzlich schreibgeschützt (ReadOnlyPaths), sodass selbst ein Programmfehler dort nichts ändern könnte.
"""
import os
from pathlib import Path

PROGRAMM = Path(__file__).resolve().parent.parent
DATEN = Path(os.environ.get("DRIFTUI_DATEN", Path.home() / "meeresdaten-sammler" / "daten")).resolve()
ARBEIT = Path(os.environ.get("DRIFTUI_ARBEIT", PROGRAMM)).resolve()
# Zusätzliche Daten, die nicht vom Sammler stammen (z. B. Copernicus-Wind), ebenfalls nur gelesen
ZUSATZ = Path(os.environ.get("DRIFTUI_ZUSATZ", Path.home() / "zusatzdaten")).resolve()
ZUSTAND = ARBEIT / "zustand"          # Index der vorhandenen Dateien (nur Zeitachsen, keine Daten)
ERGEBNISSE = ARBEIT / "ergebnisse"    # ein JSON pro Simulation
TEMP = ARBEIT / "tmp"                 # Antriebsdateien während einer Simulation, werden danach verworfen

# Vergleichswoche (Sammelzeitraum) und wählbare Startzeiten in UTC
TAGE = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08"]
STARTSTUNDEN = [0, 6, 12, 18]
MAX_DAUER_H = 168
MAX_BOOTE = 100
STANDARD_OBJEKT = 57
STANDARD_SEED = 1                     # fester Seed: gleiche Zufallszahlen (Boote) in jedem Lauf                  # SAILBOAT-1, Sailboat Mono-hull (Average)

# Zeitschritt der Rechnung und der Ausgabe (s)
ZEITSCHRITT_S = 600
AUSGABE_S = 1800
# So weit darf ein Datensatz vor/nach dem Simulationsfenster enden und wird mit dem Randwert verlängert (s)
RAND_S = 3 * 3600
# Fetch der OpenDrift-Tabelle, wenn Stokes-Drift aus dem Wind geschätzt wird (5000, 25000 oder 50000 m)
STOKES_FETCH = "50000"

# Gebiete: bbox = (west, ost, süd, nord)
GEBIETE = {
    "MED": {
        "name": "Mittelmeer",
        "bbox": (-6.0, 36.5, 30.0, 46.0),
        "start": (6.8, 42.95),
        "strom": ["cmems_med", "cmems_glo_med", "null_strom"],
        "wind": ["ecmwf", "gfs", "cmems_wind_med", "null_wind"],
        "stokes": ["null_stokes", "cmems_med_wav", "cmems_glo_wav_med", "wind"],
    },
    "NSEE": {
        "name": "Nordsee",
        "bbox": (-4.0, 9.0, 51.0, 60.0),
        "start": (4.0, 55.5),
        "strom": ["cmems_nws", "bsh_5km", "bsh_900m", "null_strom"],
        "wind": ["ecmwf", "gfs", "dini", "cmems_wind_nsee", "null_wind"],
        "stokes": ["null_stokes", "cmems_nws_wav", "wind"],
    },
    "ATL": {
        "name": "Atlantik ATL500",
        "bbox": (-23.2, -16.8, 42.75, 47.25),
        "start": (-20.0, 45.0),
        "strom": ["cmems_glo_atl", "hycom", "null_strom"],
        "wind": ["ecmwf", "gfs", "cmems_wind_atl", "null_wind"],
        "stokes": ["null_stokes", "cmems_glo_wav_atl", "wind"],
    },
}

# Datenquellen. typ: nc = NetCDF (Zeitachse in der Datei), grib = eine Datei pro Vorhersagestunde
# (<PRÄFIX>_<lauf>_<SSS>.grib2), aus_wind = berechnet. u/v: Variablen, die addiert werden.
# schicht: Index der vertikalen Schicht bei 4-D-Variablen (0 = oberste).
QUELLEN = {
    # ---------- Strömung ----------
    "cmems_med": {"art": "strom", "typ": "nc", "ordner": "copernicus_med/phy", "u": ["uo"], "v": ["vo"],
                  "name": "Copernicus MED PHY (4,2 km, stündlich, mit Gezeiten)"},
    "cmems_glo_med": {"art": "strom", "typ": "nc", "ordner": "copernicus_glo/phy/MED",
                      "u": ["uo", "utide"], "v": ["vo", "vtide"], "schicht": 0,
                      "name": "Copernicus GLO SMOC (1/12°, stündlich, uo + Gezeiten)"},
    "cmems_glo_atl": {"art": "strom", "typ": "nc", "ordner": "copernicus_glo/phy/ATL500",
                      "u": ["uo", "utide"], "v": ["vo", "vtide"], "schicht": 0,
                      "name": "Copernicus GLO SMOC (1/12°, stündlich, uo + Gezeiten)"},
    "hycom": {"art": "strom", "typ": "nc", "ordner": "hycom/atl500", "u": ["ssu"], "v": ["ssv"],
              "name": "HYCOM ESPC-D-V02 (1/25°, stündlich, mit Gezeiten)"},
    "cmems_nws": {"art": "strom", "typ": "nc", "ordner": "copernicus_nws/phy", "u": ["uo"], "v": ["vo"],
                  "name": "Copernicus NWS (1,5 km, stündlich, mit Gezeiten)"},
    "bsh_5km": {"art": "strom", "typ": "nc", "ordner": "bsh/5km", "u": ["uvel"], "v": ["vvel"], "schicht": 0,
                "name": "BSH 5 km (15 min, oberste Schicht)"},
    "bsh_900m": {"art": "strom", "typ": "nc", "ordner": "bsh/900m", "u": ["uvel"], "v": ["vvel"], "schicht": 0,
                 "name": "BSH 900 m (nur Deutsche Bucht: 6,2–14,9° O, 53,2–56,4° N; 15 min, oberste Schicht)"},
    # ---------- Wind ----------
    "ecmwf": {"art": "wind", "typ": "grib", "ordner": "ecmwf_wind", "name": "ECMWF IFS (0,25°, 3-stündlich)"},
    "gfs": {"art": "wind", "typ": "grib", "ordner": "noaa_gfs_wind", "name": "NOAA GFS (0,25°, stündlich)"},
    "dini": {"art": "wind", "typ": "grib", "ordner": "dmi_dini",
             "name": "DMI DINI (2 km, stündlich, Lambert-Gitter gedreht)"},
    "cmems_wind_med": {"art": "wind", "typ": "nc", "basis": "zusatz", "ordner": "copernicus_wind/MED",
                       "u": ["eastward_wind"], "v": ["northward_wind"], "analyse": True, "nan_fuellen": True,
                       "name": "Copernicus Wind L4 (0,125°, stündlich, Analyse aus Satellitenmessungen)"},
    "cmems_wind_nsee": {"art": "wind", "typ": "nc", "basis": "zusatz", "ordner": "copernicus_wind/NSEE",
                        "u": ["eastward_wind"], "v": ["northward_wind"], "analyse": True, "nan_fuellen": True,
                        "name": "Copernicus Wind L4 (0,125°, stündlich, Analyse aus Satellitenmessungen)"},
    "cmems_wind_atl": {"art": "wind", "typ": "nc", "basis": "zusatz", "ordner": "copernicus_wind/ATL",
                       "u": ["eastward_wind"], "v": ["northward_wind"], "analyse": True, "nan_fuellen": True,
                       "name": "Copernicus Wind L4 (0,125°, stündlich, Analyse aus Satellitenmessungen)"},
    # ---------- Null-Quellen: Grösse überall 0, um ihren Einfluss wegzunehmen ----------
    "null_strom": {"art": "strom", "typ": "null", "name": "keine (Strömung = 0)"},
    "null_wind": {"art": "wind", "typ": "null", "name": "keiner (Wind = 0)"},
    "null_stokes": {"art": "stokes", "typ": "null", "name": "keine (Stokes-Drift aus)"},
    # ---------- Stokes-Drift ----------
    "cmems_med_wav": {"art": "stokes", "typ": "nc", "ordner": "copernicus_med/wav", "u": ["VSDX"], "v": ["VSDY"],
                      "name": "Copernicus MED WAV (4,2 km, stündlich)"},
    "cmems_glo_wav_med": {"art": "stokes", "typ": "nc", "ordner": "copernicus_glo/wav/MED",
                          "u": ["VSDX"], "v": ["VSDY"], "name": "Copernicus GLO WAV (1/12°, 3-stündlich)"},
    "cmems_glo_wav_atl": {"art": "stokes", "typ": "nc", "ordner": "copernicus_glo/wav/ATL500",
                          "u": ["VSDX"], "v": ["VSDY"], "name": "Copernicus GLO WAV (1/12°, 3-stündlich)"},
    "cmems_nws_wav": {"art": "stokes", "typ": "nc", "ordner": "copernicus_nws/wav", "u": ["VSDX"], "v": ["VSDY"],
                      "name": "Copernicus NWS WAV (1,5 km, stündlich)"},
    "wind": {"art": "stokes", "typ": "aus_wind",
             "name": "Aus dem gewählten Wind geschätzt (OpenDrift-Tabelle, Fetch 50 km)"},
}

STANDARDNAMEN = {
    "strom": ("x_sea_water_velocity", "y_sea_water_velocity"),
    "wind": ("x_wind", "y_wind"),
    "stokes": ("sea_surface_wave_stokes_drift_x_velocity", "sea_surface_wave_stokes_drift_y_velocity"),
}


def quellordner(cfg):
    """Ordner einer Quelle: Sammler-Daten oder Zusatzdaten."""
    return (ZUSATZ if cfg.get("basis") == "zusatz" else DATEN) / cfg["ordner"]


def schreibbar(pfad):
    """Wirft einen Fehler, wenn ein Pfad ausserhalb des eigenen Arbeitsordners liegt oder im Datenordner."""
    p = Path(pfad).resolve()
    for gesperrt in (DATEN, ZUSATZ):
        if gesperrt == p or gesperrt in p.parents:
            raise PermissionError(f"Schreiben im Datenordner ist verboten: {p}")
    if not (p == ARBEIT or ARBEIT in p.parents):
        raise PermissionError(f"Schreiben nur im eigenen Ordner {ARBEIT} erlaubt: {p}")
    return p


# Orte für die Karte (Name, Länge, Breite) und Ausschnitt der Lagekarte (west, ost, süd, nord)
ORTE = {
    "MED": [("Marseille", 5.37, 43.30), ("Toulon", 5.93, 43.12), ("Nizza", 7.27, 43.70), ("Genua", 8.93, 44.41),
            ("Barcelona", 2.17, 41.39), ("Valencia", -0.38, 39.47), ("Palma", 2.65, 39.57), ("Ajaccio", 8.74, 41.92),
            ("Cagliari", 9.11, 39.22), ("Neapel", 14.27, 40.85), ("Palermo", 13.36, 38.12), ("Tunis", 10.18, 36.80),
            ("Algier", 3.06, 36.75), ("Valletta", 14.51, 35.90), ("Athen", 23.73, 37.98), ("Heraklion", 25.13, 35.34),
            ("Split", 16.44, 43.51), ("Venedig", 12.33, 45.44), ("Tripolis", 13.18, 32.89),
            ("Alexandria", 29.92, 31.20), ("Haifa", 34.99, 32.79), ("Izmir", 27.14, 38.42), ("Gibraltar", -5.35, 36.14),
            ("Saint-Tropez", 6.64, 43.27), ("Montpellier", 3.88, 43.61)],
    "NSEE": [("Hamburg", 9.99, 53.55), ("Bremerhaven", 8.58, 53.54), ("Helgoland", 7.89, 54.18),
             ("Amsterdam", 4.90, 52.37), ("Rotterdam", 4.48, 51.92), ("Den Helder", 4.76, 52.96),
             ("Esbjerg", 8.45, 55.47), ("Aberdeen", -2.09, 57.15), ("Edinburgh", -3.19, 55.95),
             ("Newcastle", -1.61, 54.98), ("Bergen", 5.32, 60.39), ("Stavanger", 5.73, 58.97),
             ("London", -0.13, 51.51), ("Calais", 1.86, 50.95), ("Hanstholm", 8.62, 57.12)],
    "ATL": [],
}
LAGEKARTE = {"MED": (-10, 38, 28, 48), "NSEE": (-14, 22, 46, 64), "ATL": (-34, 6, 32, 58)}

# Herkunftsangaben für den Bild-Export
NACHWEIS = {"cmems": "E.U. Copernicus Marine Service Information", "hycom": "HYCOM Consortium (ESPC-D-V02)",
            "bsh": "BSH", "cmems_wind": "E.U. Copernicus Marine Service Information (KNMI)", "ecmwf": "ECMWF Open Data, CC BY 4.0", "gfs": "NOAA GFS",
            "dini": "DMI Open Data (DINI), CC BY 4.0", "wind": "aus dem Wind geschätzt"}
