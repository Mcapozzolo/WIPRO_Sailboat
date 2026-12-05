"""Lädt den Copernicus-Wind (WIND_GLO_PHY_L4_NRT_012_004, stündlich, 0,125°) für die drei Gebiete
in den Ordner ~/zusatzdaten/copernicus_wind/<GEBIET>/2026110100/ – einmalig.

Sicherheit:
  - schreibt NUR in ~/zusatzdaten (bricht ab, falls der Zielordner im Sammler-Ordner läge)
  - überschreibt keine vorhandene Datei (schon geladene Gebiete werden übersprungen)
  - löscht nichts; jede Datei wird zuerst unter einem Temp-Namen geladen und erst am Schluss umbenannt
  - verwendet den Copernicus-Zugang, der auf der VM schon eingerichtet ist (Login des Sammlers)

Aufruf auf der VM:   ~/drift-ui/.venv/bin/python ~/drift-ui/werkzeuge/copernicus_wind_laden.py
"""
import sys
from pathlib import Path

PRODUKT = "WIND_GLO_PHY_L4_NRT_012_004"
DATENSATZ = "cmems_obs-wind_glo_phy_nrt_l4_0.125deg_PT1H"
VARIABLEN = ["eastward_wind", "northward_wind"]
START, ENDE = "2026-11-01T00:00:00", "2026-11-20T23:00:00"
LAUF = "2026110100"            # Analyse: ein einziger "Lauf" für den ganzen Zeitraum
GEBIETE = {                    # Referenzgebiet + 1,5° Rand (west, ost, süd, nord)
    "MED": (-7.5, 38.0, 28.5, 47.5),
    "NSEE": (-5.5, 10.5, 49.5, 61.5),
    "ATL": (-24.7, -15.3, 41.25, 48.75),
}
ZIEL = Path.home() / "zusatzdaten" / "copernicus_wind"
SAMMLER = Path.home() / "meeresdaten-sammler"


def datensatz_finden(cm):
    """Falls sich der Name des Datensatzes geändert hat: im Katalog des Produkts suchen."""
    try:
        kat = cm.describe(product_id=PRODUKT)
        ids = [d.dataset_id for p in kat.products for d in p.datasets]
    except Exception as e:
        print("Katalog nicht lesbar:", e)
        return None
    print("Datensätze im Produkt:", ", ".join(ids))
    for i in ids:
        if "PT1H" in i and "0.125" in i and "l4" in i.lower():
            return i
    return None


def main():
    import copernicusmarine as cm
    import netCDF4
    if SAMMLER.resolve() in ZIEL.resolve().parents:
        sys.exit("Abbruch: Zielordner liegt im Sammler-Ordner")
    datensatz = DATENSATZ
    for g, (w, o, s, n) in GEBIETE.items():
        ordner = ZIEL / g / LAUF
        datei = ordner / f"CMEMS_WIND_L4_{g}_20261101-20261120.nc"
        if datei.exists():
            print(f"{g}: schon vorhanden, übersprungen ({datei})")
            continue
        ordner.mkdir(parents=True, exist_ok=True)
        tmp_name = datei.name + ".laden.nc"
        if (ordner / tmp_name).exists():
            tmp_name = datei.name + f".laden{len(list(ordner.glob('*.laden*')))}.nc"
        print(f"{g}: lade {w}..{o} °O, {s}..{n} °N, {START[:10]} bis {ENDE[:10]} ...", flush=True)
        for versuch in range(2):
            try:
                cm.subset(dataset_id=datensatz, variables=VARIABLEN,
                          minimum_longitude=w, maximum_longitude=o, minimum_latitude=s, maximum_latitude=n,
                          start_datetime=START, end_datetime=ENDE,
                          output_directory=str(ordner), output_filename=tmp_name)
                break
            except Exception as e:
                if versuch == 0:
                    print(f"  Datensatz {datensatz} ging nicht ({type(e).__name__}: {str(e)[:200]})")
                    neu = datensatz_finden(cm)
                    if neu and neu != datensatz:
                        print("  versuche", neu)
                        datensatz = neu
                        continue
                raise
        geladen = ordner / tmp_name
        with netCDF4.Dataset(geladen) as d:
            t = d.variables["time"]
            z = netCDF4.num2date(t[[0, -1]], t.units)
            print(f"  ok: {len(t)} Stunden {z[0]} bis {z[1]}, Gitter {d.dimensions['latitude'].size}×"
                  f"{d.dimensions['longitude'].size}, {geladen.stat().st_size / 1e6:.0f} MB")
            for v in VARIABLEN:
                if v not in d.variables:
                    sys.exit(f"  Variable {v} fehlt – Datei bleibt als {geladen.name} liegen")
        geladen.rename(datei)
    print("\nFertig. Danach:  sudo systemctl restart drift-ui")


if __name__ == "__main__":
    main()
