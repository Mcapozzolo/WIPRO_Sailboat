# Drift-Oberfläche (WIPRO HS26)

Webseite auf der VM: Gebiet, Starttag, Bootstyp, Startpunkt und Datenquellen wählen; OpenDrift Leeway rechnet
die Drift zweimal und zeichnet beide Bahnen pro Boot:

- **Vorhersage** (gestrichelt): Strömung, Wind und Wellen aus dem letzten Lauf, der zur Startzeit begonnen hatte.
- **„Wirklichkeit“** (durchgezogen): für jeden Zeitpunkt der neueste gesammelte Lauf, der ihn enthält. Das ist die beste
  Schätzung des tatsächlichen Verlaufs, aber keine Messung.

Beide Rechnungen verwenden dieselben Zufallszahlen (gleiche Boote); Unterschiede kommen nur von den Daten.

Karte wie die Testkarten: jedes Boot eine Farbe, Vorhersage gestrichelt, Wirklichkeit durchgezogen, Punkte alle 12 h,
Endmarken (X gestrandet, ▶ Datengebiet verlassen, ● treibt noch), Lagekarte und Legende. Hintergrund: Natural Earth
(mitgeliefert, braucht kein Internet); oben links umschaltbar auf OpenStreetMap. „Karte als Bild (PNG)“ erzeugt
dieselbe Darstellung als Bild für Bericht und Präsentation.

## Sicherheit der Sammler-Daten

- Die Oberfläche **liest** `~/meeresdaten-sammler/daten` nur. Sie schreibt ausschliesslich in `~/drift-ui`
  (`zustand/`, `ergebnisse/`, `tmp/`). Das prüft auch der Code vor jedem Schreiben.
- Der systemd-Dienst sperrt den ganzen Sammler-Ordner schreibgeschützt (`ReadOnlyPaths`).
- GRIB-Dateien werden mit ecCodes gelesen; dabei entstehen keine Index-Dateien neben den Daten.
- Eigene Python-Umgebung `~/drift-ui/.venv`; die des Sammlers bleibt unberührt.
- Der Offline-Test verwendet nur künstliche Daten in `/tmp` und prüft am Ende, dass im Datenordner keine Datei
  geändert, angelegt oder gelöscht wurde.

## Installation (einmalig)

    mkdir -p ~/drift-ui && tar -xzf ~/drift-ui.tgz -C ~/drift-ui
    bash ~/drift-ui/installieren.sh                    # ~5 Minuten
    cd ~/drift-ui && .venv/bin/python tests/offline_test.py   # ~3 Minuten, am Schluss "ERGEBNIS: alles ok"
    .venv/bin/python -m driftui index                  # liest die echten Daten (nur Zeitachsen) und zeigt pro Quelle die Läufe

Dienst einrichten:

    sudo cp ~/drift-ui/drift-ui.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now drift-ui
    systemctl status drift-ui --no-pager

## Benutzen

Auf dem Laptop den Tunnel mit beiden Ports öffnen (Statusseite 8080 und Drift-Oberfläche 8090):

    ssh -L 8080:localhost:8080 -L 8090:localhost:8090 <benutzer>@<adresse-der-vm>

Dann im Browser: **http://localhost:8090**

Nach dem Start liest die Seite einmal die Zeitachsen aller Dateien ein (das erste Mal bis ~1 Minute, danach
zwischengespeichert). Eine Simulation dauert je nach Quellen 20 Sekunden bis wenige Minuten. Es läuft immer
nur eine Simulation gleichzeitig; weitere warten.

## Gebiete und Quellen

| Gebiet | Strömung | Wind | Stokes-Drift (optional) |
|---|---|---|---|
| Mittelmeer | Copernicus MED PHY, Copernicus GLO SMOC (uo + Gezeiten) | ECMWF, GFS | MED WAV, GLO WAV, aus Wind geschätzt |
| Nordsee | Copernicus NWS, BSH 5 km, BSH 900 m (nur Deutsche Bucht) | ECMWF, GFS, DINI | NWS WAV, aus Wind geschätzt |
| Atlantik ATL500 | Copernicus GLO SMOC (uo + Gezeiten), HYCOM | ECMWF, GFS | GLO WAV, aus Wind geschätzt |

Hinweise:
- BSH: oberste Modellschicht. DINI: Wind auf dem Lambert-Gitter, wird in Ost/Nord gedreht und auf ein
  regelmässiges Gitter interpoliert.
- HYCOM hat Läufe erst ab 03.11. 12 UTC; davor gibt es keine HYCOM-Vorhersage.
- Nach dem letzten gesammelten Lauf (08.11.) ist auch die „Wirklichkeit“ nur noch Vorhersage.
- Kleine Lücken am Rand (z. B. Stundenmittel mit Zeitstempel hh:30) werden mit dem Randwert gefüllt (bis 3 h).

## Null-Quellen, Seed und Copernicus-Wind

- **„keine“** bei Strömung, Wind oder Wellen setzt diese Grösse überall auf 0. So lässt sich abschätzen, wie viel
  jede Grösse zur Drift beiträgt (z. B. „alles“ gegen „Wellen = keine“). Bei „Wind = 0“ ist auch der Zufalls- und
  Festanteil von Leeway aus, sonst würden die Boote ohne Wind in eine willkürliche Richtung treiben.
- **Seed:** Angehakt (Standard, Seed 1) bekommen alle Läufe dieselben Boote, sofern Bootstyp und Anzahl gleich sind.
  Nicht angehakt wird jedes Mal ein neuer Seed gezogen; er steht im Ergebnis.
- **Copernicus-Wind L4** (WIND_GLO_PHY_L4_NRT_012_004) ist eine Analyse aus Satellitenmessungen, keine Vorhersage.
  Einmalig laden (schreibt nur nach `~/zusatzdaten`, überschreibt nichts):

      ~/drift-ui/.venv/bin/python ~/drift-ui/werkzeuge/copernicus_wind_laden.py
      sudo systemctl restart drift-ui

## Bedienung im Terminal

    sudo systemctl restart drift-ui          # nach einer Code-Änderung
    journalctl -u drift-ui -n 50 --no-pager  # Meldungen
    sudo systemctl stop drift-ui             # anhalten (Sammler läuft unabhängig weiter)

## Dateien

    driftui/konfig.py      Gebiete, Quellen, Ordner, Zeitschritte
    driftui/datenindex.py  welche Datei liefert welche Zeiten (nur lesend)
    driftui/antrieb.py     Vorhersage-/Wirklichkeits-Reihe bilden, NetCDF/GRIB lesen, DINI drehen
    driftui/simulation.py  OpenDrift Leeway, Kennzahlen
    driftui/web.py         Webserver (nur 127.0.0.1:8090)
    driftui/static/        Webseite (Leaflet-Karte)
    tests/                 Offline-Test mit künstlichen Daten
