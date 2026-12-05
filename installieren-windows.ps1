# Installiert die Drift-Oberflaeche unter Windows (zum Testen) im Ordner dieses Skripts.
# Aufruf in PowerShell:  powershell -ExecutionPolicy Bypass -File .\installieren-windows.ps1
# Das Skript loescht nichts und schreibt nur in diesen Ordner.
Set-Location $PSScriptRoot
Write-Host "Ordner: $PSScriptRoot"
if ($PSScriptRoot -match '[^\x00-\x7F]') { Write-Warning "Der Pfad enthaelt Umlaute oder Sonderzeichen. NetCDF hat damit unter Windows Probleme." }
if ($PSScriptRoot -match 'OneDrive') { Write-Warning "Der Ordner liegt in OneDrive. Besser ausserhalb (z. B. Dokumente oder C:\drift-ui)." }

function Pruefen($text) { if ($LASTEXITCODE -ne 0) { Write-Host "`nFEHLER: $text" -ForegroundColor Red; exit 1 } }

python --version; Pruefen "Python nicht gefunden"
if (-not (Test-Path .venv)) { python -m venv .venv; Pruefen "Python-Umgebung (.venv) konnte nicht angelegt werden" }
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements-windows.txt; Pruefen "Pakete konnten nicht installiert werden (siehe Meldungen oben)"

if (-not (Test-Path opendrift-src)) {
  git clone --depth 1 --branch v1.14.11 https://github.com/OpenDrift/opendrift.git opendrift-src
  Pruefen "OpenDrift konnte nicht von GitHub geladen werden (ist git installiert?)"
}
# --no-deps: die Warnung "dependency resolver ... adios_db / proj" ist normal
& $py -m pip install --no-deps .\opendrift-src; Pruefen "OpenDrift konnte nicht installiert werden"

# GRIB-Bibliothek (ECMWF, GFS, DINI): unter Windows ueber ecmwflibs
& $py -c "import eccodes; eccodes.codes_get_api_version()" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "GRIB-Bibliothek fehlt, installiere ecmwflibs ..."
  & $py -m pip install ecmwflibs
}
& $py -c "import opendrift, eccodes, flask; from opendrift.models.leeway import Leeway; print('OK: OpenDrift', opendrift.__version__, '/ ecCodes', eccodes.codes_get_api_version())"
Pruefen "Test-Import fehlgeschlagen (siehe Meldung oben)"
New-Item -ItemType Directory -Force zustand, ergebnisse, tmp | Out-Null
Write-Host "`nFertig. Weiter mit:  .venv\Scripts\python tests\offline_test.py" -ForegroundColor Green
