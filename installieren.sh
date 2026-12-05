#!/usr/bin/env bash
# Installiert die Drift-Oberfläche im Ordner dieses Skripts (~/drift-ui).
#  - eigene Python-Umgebung (.venv) – die Umgebung des Sammlers wird nicht angefasst
#  - OpenDrift 1.14.11 aus GitHub (dieselbe Version wie im Test)
#  - erzeugt drift-ui.service für systemd (mit Schreibschutz für den Sammler-Ordner)
# Dieses Skript löscht nichts und schreibt nur in den eigenen Ordner.
set -euo pipefail
cd "$(dirname "$0")"
HIER="$PWD"
case "$HIER" in
  *meeresdaten-sammler*) echo "Abbruch: bitte NICHT im Sammler-Ordner installieren, sondern in ~/drift-ui"; exit 1 ;;
esac
SAMMLER="${DRIFTUI_SAMMLER:-$HOME/meeresdaten-sammler}"
echo "Installiere in:  $HIER"
echo "Sammler-Daten:   $SAMMLER/daten  (werden nur gelesen)"
python3 --version

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt
if [ ! -d opendrift-src ]; then
  git clone --depth 1 --branch v1.14.11 https://github.com/OpenDrift/opendrift.git opendrift-src
fi
# --no-deps: OpenDrift verlangt auch adios_db (nur für das Ölmodell), das sich nicht bauen lässt.
# Die Warnung "pip's dependency resolver ... adios_db / proj" ist darum normal.
.venv/bin/pip install --no-deps ./opendrift-src
.venv/bin/python -c "import opendrift, eccodes; from opendrift.models.leeway import Leeway; print('OK: OpenDrift', opendrift.__version__, '/ ecCodes', eccodes.codes_get_api_version())"

mkdir -p zustand ergebnisse tmp
sed -e "s#@BENUTZER@#$(id -un)#g" -e "s#@HIER@#$HIER#g" -e "s#@SAMMLER@#$SAMMLER#g" drift-ui.service.vorlage > drift-ui.service
echo
echo "Fertig. Nächste Schritte stehen in LIESMICH.md (Test, Dienst einrichten, Tunnel)."
