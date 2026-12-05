"""Webserver der Drift-Oberfläche (nur 127.0.0.1, Zugriff per SSH-Tunnel)."""
import concurrent.futures as cf
import datetime as dt
import json
import logging
import threading
import traceback
import uuid
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from . import konfig as K
from .antrieb import DatenFehlen
from .datenindex import INDEX
from . import karten
from .simulation import bootstypen, pruefen, rechnen

log = logging.getLogger("driftui")
STATIC = Path(__file__).resolve().parent / "static"
app = Flask(__name__, static_folder=None)
ARBEITER = cf.ThreadPoolExecutor(max_workers=1)     # immer nur eine Simulation gleichzeitig
AUFTRAEGE = {}
LOCK = threading.Lock()


def index_im_hintergrund():
    def los():
        try:
            INDEX.aufbauen()
        except Exception as e:
            INDEX.meldung = f"Fehler: {e}"
            log.exception("Index")
        try:   # Landmaske (~600 MB) und Bootstypen schon jetzt laden, damit die erste Simulation schneller startet
            from opendrift.readers.reader_global_landmask import get_mask
            get_mask()
            bootstypen()
        except Exception:
            log.exception("Vorladen")
    threading.Thread(target=los, daemon=True).start()


@app.get("/")
def startseite():
    return send_from_directory(STATIC, "index.html")


@app.get("/static/<path:name>")
def statisch(name):
    return send_from_directory(STATIC, name)


@app.get("/api/meta")
def meta():
    return jsonify({
        "gebiete": K.GEBIETE,
        "quellen": {q: {"name": c["name"], "art": c["art"], "typ": c["typ"], "analyse": bool(c.get("analyse"))}
                    for q, c in K.QUELLEN.items()},
        "standard_seed": K.STANDARD_SEED,
        "tage": K.TAGE, "stunden": K.STARTSTUNDEN, "max_dauer_h": K.MAX_DAUER_H, "max_boote": K.MAX_BOOTE,
        "standard_objekt": K.STANDARD_OBJEKT, "orte": K.ORTE, "lagekarte": K.LAGEKARTE,
        "farben": karten.FARBEN,
        "bootstypen": [{"nr": n, "kurz": k, "text": t} for n, k, t in bootstypen()],
        "index": {"bereit": INDEX.bereit, "meldung": INDEX.meldung, "quellen": INDEX.uebersicht()},
    })


@app.post("/api/index")
def index_neu():
    index_im_hintergrund()
    return jsonify({"ok": True})


def _ausfuehren(aid, a):
    eintrag = AUFTRAEGE[aid]
    eintrag["status"] = "laeuft"

    def melde(t):
        eintrag["meldungen"].append(t)
    try:
        erg = rechnen(a, melde)
        erg["id"] = aid
        erg["erstellt"] = eintrag["erstellt"]
        K.ERGEBNISSE.mkdir(parents=True, exist_ok=True)
        ziel = K.schreibbar(K.ERGEBNISSE / f"{aid}.json")
        tmp = K.schreibbar(ziel.with_suffix(".tmp"))
        tmp.write_text(json.dumps(erg, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ziel)
        eintrag["status"] = "fertig"
    except DatenFehlen as e:
        eintrag.update(status="fehler", fehler=str(e))
    except Exception as e:
        log.exception("Simulation %s", aid)
        eintrag.update(status="fehler", fehler=f"{type(e).__name__}: {e}", details=traceback.format_exc()[-2000:])


@app.post("/api/simulation")
def simulation():
    if not INDEX.bereit:
        return jsonify({"fehler": "Das Datenverzeichnis wird noch aufgebaut, bitte kurz warten."}), 503
    try:
        a = pruefen(request.get_json(force=True))
    except (ValueError, KeyError, TypeError) as e:
        return jsonify({"fehler": str(e)}), 400
    aid = dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    with LOCK:
        AUFTRAEGE[aid] = {"status": "wartet", "meldungen": [], "erstellt": dt.datetime.utcnow().isoformat()[:19]}
    ARBEITER.submit(_ausfuehren, aid, a)
    return jsonify({"id": aid})


@app.get("/api/auftrag/<aid>")
def auftrag(aid):
    e = AUFTRAEGE.get(aid)
    if not e:
        return jsonify({"fehler": "unbekannt"}), 404
    return jsonify({k: v for k, v in e.items()})


def _ergebnis_pfad(aid):
    if not all(c.isalnum() or c == "-" for c in aid):
        return None
    p = K.ERGEBNISSE / f"{aid}.json"
    return p if p.is_file() else None


@app.get("/api/ergebnis/<aid>")
def ergebnis(aid):
    p = _ergebnis_pfad(aid)
    if not p:
        return jsonify({"fehler": "nicht gefunden"}), 404
    return app.response_class(p.read_text(encoding="utf-8"), mimetype="application/json")


@app.get("/api/land/<gebiet>")
def land(gebiet):
    if gebiet not in K.GEBIETE:
        return jsonify({"fehler": "unbekannt"}), 404
    r = app.response_class(karten.geojson_text(karten.land_datei(gebiet)), mimetype="application/geo+json")
    r.headers["Cache-Control"] = "max-age=86400"
    return r


@app.get("/api/laender")
def laender():
    r = app.response_class(karten.geojson_text("laender.geojson"), mimetype="application/geo+json")
    r.headers["Cache-Control"] = "max-age=86400"
    return r


@app.get("/api/bild/<aid>.png")
def bild(aid):
    p = _ergebnis_pfad(aid)
    if not p:
        return jsonify({"fehler": "nicht gefunden"}), 404
    png = p.with_suffix(".png")
    if not png.is_file():
        daten = karten.bild(json.loads(p.read_text(encoding="utf-8")))
        tmp = K.schreibbar(png.with_suffix(".png.tmp"))
        tmp.write_bytes(daten)
        tmp.replace(K.schreibbar(png))
    r = send_from_directory(K.ERGEBNISSE, png.name, mimetype="image/png")
    if request.args.get("download"):
        r.headers["Content-Disposition"] = f'attachment; filename="Drift_{aid}.png"'
    return r


@app.get("/api/ergebnisse")
def ergebnisse():
    liste = []
    if K.ERGEBNISSE.is_dir():
        for p in sorted(K.ERGEBNISSE.glob("*.json"), reverse=True)[:30]:
            try:
                e = json.loads(p.read_text(encoding="utf-8"))
                a = e["auftrag"]
                liste.append({"id": e["id"], "gebiet": K.GEBIETE[a["gebiet"]]["name"],
                              "start": f"{a['tag'][8:10]}.{a['tag'][5:7]}. {a['stunde']:02d} UTC",
                              "dauer_h": a["dauer_h"], "boote": a["boote"], "objekt": e.get("objekt", ""),
                              "stokes": a["stokes_an"], "seed": a.get("seed", 1),
                              "quellen": e.get("quellen", {})})
            except Exception:
                continue
    return jsonify(liste)


def starten(host="127.0.0.1", port=8090):
    for d in (K.ZUSTAND, K.ERGEBNISSE, K.TEMP):
        K.schreibbar(d).mkdir(parents=True, exist_ok=True)
    log.info("Daten (nur lesen): %s", K.DATEN)
    log.info("Eigener Ordner:    %s", K.ARBEIT)
    index_im_hintergrund()
    try:
        from waitress import serve
        log.info("Oberfläche: http://%s:%d", host, port)
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        app.run(host=host, port=port, threaded=True)
