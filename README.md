# WIPRO Sailboat – Drift-Simulation passiver Segelboote

Projekt im Modul WIPRO HS26 (HSLU): Simulation treibender Segelboote im Mittelmeer, in der Nordsee und im
Atlantik mit [OpenDrift](https://github.com/OpenDrift/opendrift) (Leeway-Modell) und den Daten der
Vergleichswoche 02.–08.11.2026.

## Inhalt

| Ordner / Datei | Zweck |
|---|---|
| `driftui/` | Weboberfläche und Simulation: Datenverzeichnis, Antrieb (Vorhersage / „Wirklichkeit“), OpenDrift Leeway, Karten, Bild-Export |
| `driftui/static/` | Webseite (Leaflet-Karte, mitgeliefert) |
| `driftui/karten/` | Kartengrundlagen (Natural Earth, zugeschnitten) |
| `werkzeuge/bootstypen_vergleich.py` | Vergleich der Bootstypen (Bericht Abschnitt 5.6) |
| `werkzeuge/einfluss_groessen.py` | Einfluss von Strömung, Wind und Stokes-Drift, Additivitätstest |
| `werkzeuge/strandung_vergleich.py` | Hauptfrage: Strandung (ob, wo, wann) – Referenz gegen Vorhersagen, Boot für Boot |
| `werkzeuge/copernicus_wind_laden.py` | Einmaliger Download des Copernicus-Winds (L4) |
| `tests/` | Offline-Test mit künstlichen Daten |
| `installieren.sh`, `installieren-windows.ps1` | Installation (Linux-VM bzw. Windows-Laptop) |
| `LIESMICH.md` | Ausführliche Anleitung (Installation, Dienst, Bedienung, Sicherheit der Daten) |

Die Messdaten selbst sind nicht im Repository; sie stammen vom Meeresdaten-Sammler auf der Projekt-VM
und werden nur gelesen.

## Kurzanleitung

    bash installieren.sh                         # eigene Python-Umgebung + OpenDrift 1.14.11
    .venv/bin/python tests/offline_test.py       # Test mit künstlichen Daten
    .venv/bin/python -m driftui                  # Oberfläche auf http://127.0.0.1:8090

Details in [LIESMICH.md](LIESMICH.md).
