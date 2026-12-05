"""Aufruf:  python -m driftui [--port 8090]          Oberfläche starten
           python -m driftui index                   nur das Datenverzeichnis aufbauen und anzeigen
"""
import argparse
import logging
import os

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("HDF5_USE_FILE_LOCKING", "FALSE")


def main():
    ap = argparse.ArgumentParser(prog="driftui")
    ap.add_argument("befehl", nargs="?", default="web", choices=["web", "index"])
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.befehl == "index":
        from .datenindex import INDEX
        from . import konfig as K
        K.ZUSTAND.mkdir(parents=True, exist_ok=True)
        INDEX.aufbauen()
        print(f"\n{'Quelle':18s} {'Läufe':>5s}  {'erster – letzter Lauf':27s}  Daten bis")
        for q, u in INDEX.uebersicht().items():
            if not u["laeufe"]:
                print(f"{q:18s} {0:5d}  KEINE DATEIEN in {K.DATEN / K.QUELLEN[q]['ordner']}")
                continue
            f = lambda t: f"{t[8:10]}.{t[5:7]}. {t[11:13]}h"   # noqa: E731
            print(f"{q:18s} {u['laeufe']:5d}  {f(u['erster_lauf'])} – {f(u['letzter_lauf'])}       {f(u['bis'])}")
        return
    from .web import starten
    starten(args.host, args.port)


if __name__ == "__main__":
    main()
