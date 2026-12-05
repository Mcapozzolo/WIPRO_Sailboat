"""Verzeichnis aller vorhandenen Dateien pro Quelle: Lauf (Ordnername) und Zeitachse.

NetCDF-Dateien werden nur zum Lesen geöffnet (Zeitachse); das Ergebnis wird im eigenen Ordner
zwischengespeichert (zustand/index.json), damit ein Neustart schnell geht.
GRIB-Dateien heissen <PRÄFIX>_<lauf>_<SSS>.grib2; die Zeit ergibt sich aus dem Namen.
"""
import datetime as dt
import json
import logging
import re
import threading

import numpy as np

from . import konfig as K

log = logging.getLogger("driftui")
LAUF_RE = re.compile(r"^(\d{8})(\d{2})?")
GRIB_RE = re.compile(r"_(\d{10})_(\d{3})\.grib2$")
EPOCH = dt.datetime(1970, 1, 1)


def lauf_aus_name(name):
    m = LAUF_RE.match(name)
    if not m:
        return None
    return dt.datetime.strptime(m.group(1) + (m.group(2) or "00"), "%Y%m%d%H")


def sek(t):
    return int(round((t - EPOCH).total_seconds()))


def aus_sek(s):
    return EPOCH + dt.timedelta(seconds=int(s))


def nc_zeiten(pfad):
    """Zeitachse einer NetCDF-Datei als Sekunden seit 1970 (auf die Minute gerundet)."""
    import netCDF4
    with netCDF4.Dataset(pfad, "r") as d:
        name = next(n for n in ("time", "Time", "t") if n in d.variables)
        tv = d.variables[name]
        zeiten = netCDF4.num2date(tv[:], tv.units, getattr(tv, "calendar", "standard"),
                                  only_use_cftime_datetimes=False, only_use_python_datetimes=True)
    out = []
    for z in np.atleast_1d(zeiten):
        s = (z.replace(tzinfo=None) - EPOCH).total_seconds()
        out.append(int(round(s / 60.0)) * 60)
    return out


class Index:
    def __init__(self):
        self.lock = threading.Lock()
        self.daten = {}          # quelle -> [ {lauf: datetime, pfad: str, zeiten: [sek]} ]
        self.bereit = False
        self.meldung = "noch nicht aufgebaut"
        self.cache_datei = K.ZUSTAND / "index.json"

    def _cache_laden(self):
        try:
            return json.loads(self.cache_datei.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _cache_speichern(self, cache):
        K.schreibbar(self.cache_datei).parent.mkdir(parents=True, exist_ok=True)
        tmp = K.schreibbar(self.cache_datei.with_suffix(".tmp"))
        tmp.write_text(json.dumps(cache), encoding="utf-8")
        tmp.replace(self.cache_datei)

    def aufbauen(self):
        """Durchsucht den Datenordner (nur lesend)."""
        self.meldung = "wird aufgebaut ..."
        cache = self._cache_laden()
        neu_cache, daten, fehler = {}, {}, 0
        for q, cfg in K.QUELLEN.items():
            if cfg["typ"] not in ("nc", "grib"):
                continue
            ordner = K.quellordner(cfg)
            liste = []
            if not ordner.is_dir():
                daten[q] = liste
                continue
            endung = "*.nc" if cfg["typ"] == "nc" else "*.grib2"
            for pfad in sorted(ordner.glob("*/" + endung)):
                if ".laden" in pfad.name or ".tmp" in pfad.name:     # halb geladene Dateien
                    continue
                lauf = lauf_aus_name(pfad.parent.name)
                if lauf is None:
                    continue
                if cfg["typ"] == "grib":
                    m = GRIB_RE.search(pfad.name)
                    if not m:
                        continue
                    lauf = dt.datetime.strptime(m.group(1), "%Y%m%d%H")
                    zeiten = [sek(lauf + dt.timedelta(hours=int(m.group(2))))]
                else:
                    try:
                        st = pfad.stat()
                    except OSError:
                        continue
                    schluessel = str(pfad)
                    alt = cache.get(schluessel)
                    if alt and alt["mtime"] == st.st_mtime and alt["groesse"] == st.st_size:
                        zeiten = alt["zeiten"]
                    else:
                        try:
                            zeiten = nc_zeiten(pfad)
                        except Exception as e:
                            fehler += 1
                            log.warning("Zeitachse nicht lesbar: %s (%s)", pfad, e)
                            continue
                    neu_cache[schluessel] = {"mtime": st.st_mtime, "groesse": st.st_size, "zeiten": zeiten}
                liste.append({"lauf": lauf, "pfad": str(pfad), "zeiten": zeiten})
            daten[q] = liste
        self._cache_speichern(neu_cache)
        with self.lock:
            self.daten = daten
            self.bereit = True
        n = sum(len(v) for v in daten.values())
        self.meldung = f"{n} Dateien" + (f", {fehler} nicht lesbar" if fehler else "")
        log.info("Index: %s", self.meldung)

    def eintraege(self, quelle):
        with self.lock:
            return list(self.daten.get(quelle, []))

    def uebersicht(self):
        """Pro Quelle: Läufe, erste und letzte Datenzeit (für die Anzeige)."""
        erg = {}
        with self.lock:
            for q, liste in self.daten.items():
                if not liste:
                    erg[q] = {"laeufe": 0}
                    continue
                laeufe = sorted({e["lauf"] for e in liste})
                alle = [z for e in liste for z in e["zeiten"]]
                erg[q] = {"laeufe": len(laeufe), "erster_lauf": laeufe[0].isoformat(),
                          "letzter_lauf": laeufe[-1].isoformat(),
                          "von": aus_sek(min(alle)).isoformat(), "bis": aus_sek(max(alle)).isoformat()}
        return erg


INDEX = Index()
