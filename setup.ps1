# Einrichtung von Schichtwerk (einmalig ausführen über setup.bat)
$ErrorActionPreference = "Continue"
$basis = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $basis
Write-Host "Schichtwerk – Einrichtung in $basis" -ForegroundColor Cyan
if ($basis -match "OneDrive") {
    Write-Host "HINWEIS: Der Ordner liegt in OneDrive. Die Datenbank (daten\filament.db) kann durch die Synchronisierung beschädigt werden, wenn sie gleichzeitig auf zwei Geräten geöffnet wird. Besser einen Ordner außerhalb von OneDrive verwenden, z. B. $env:USERPROFILE\Schichtwerk." -ForegroundColor Yellow
}

# 1. Python finden
$python = $null
try {
    $exe = & py -3 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $exe) { $python = "$exe".Trim() }
} catch { }
if (-not $python) {
    try {
        $exe = & python -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { $python = "$exe".Trim() }
    } catch { }
}
if (-not $python) {
    Write-Host "Python wurde nicht gefunden. Bitte Python 3.12 oder 3.13 von python.org installieren (Haken bei 'Add python.exe to PATH') und setup.bat erneut starten." -ForegroundColor Red
    exit 1
}
$version = & $python -c "import sys; print('%d.%d' % sys.version_info[:2])"
Write-Host "Python gefunden: $python (Version $version)"
if ([version]$version -lt [version]"3.9") { Write-Host "Python ist zu alt (mindestens 3.9)." -ForegroundColor Red; exit 1 }
$pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { Write-Host "pythonw.exe nicht gefunden neben python.exe – verwende python.exe." -ForegroundColor Yellow; $pythonw = $python }

# 2. Abhängigkeiten
Write-Host "Installiere pywebview ..."
& $python -m pip install --user --upgrade --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "Installation von pywebview fehlgeschlagen." -ForegroundColor Red; exit 1 }
& $python -c "import webview, clr" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "pywebview ist installiert, aber die Windows-Anbindung (pythonnet) fehlt oder passt nicht zu Python $version. Mit Python 3.12 oder 3.13 funktioniert es sicher." -ForegroundColor Red
    exit 1
}
Write-Host "pywebview ok." -ForegroundColor Green

# 3. Datenbank anlegen
& $python -c "import sys; sys.path.insert(0, r'$basis'); from fv import datenbank; datenbank.verbinden().close(); print('Datenbank:', datenbank.DB_PFAD)"

# 4. Selbsttest (eigene Testdatenbank, echte Daten bleiben unberührt)
Write-Host "`nSelbsttest ..." -ForegroundColor Cyan
& $python (Join-Path $basis "tests\selbsttest.py")
$test = $LASTEXITCODE

# 5. Desktop-Verknüpfung und Startdatei
$desktop = [Environment]::GetFolderPath("Desktop")
$lnk = Join-Path $desktop "Schichtwerk.lnk"
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
$sc.TargetPath = $pythonw
$sc.Arguments = '"' + (Join-Path $basis "app.py") + '"'
$sc.WorkingDirectory = $basis
$sc.Description = "Schichtwerk"
$icon = Join-Path $basis "web\symbol.ico"
if (Test-Path $icon) { $sc.IconLocation = $icon }
$sc.Save()
Write-Host "Verknüpfung angelegt: $lnk" -ForegroundColor Green
Set-Content -Path (Join-Path $basis "Schichtwerk starten.bat") -Encoding ASCII -Value ('@start "" "' + $pythonw + '" "' + (Join-Path $basis "app.py") + '"')

# Verknüpfung und Startdatei mit dem früheren Namen entfernen, aber nur, wenn sie zu diesem Ordner gehören
$altLnk = Join-Path $desktop "Filamentverwaltung.lnk"
if ((Test-Path -LiteralPath $lnk) -and (Test-Path -LiteralPath $altLnk) -and ($ws.CreateShortcut($altLnk).Arguments -eq $sc.Arguments)) {
    Remove-Item -LiteralPath $altLnk
    Write-Host "Alte Verknüpfung entfernt: $altLnk"
}
$altBat = Join-Path $basis "Filamentverwaltung starten.bat"
if (Test-Path -LiteralPath $altBat) { Remove-Item -LiteralPath $altBat }

# 6. Zeile für Bambu Studio
$zeile = '"' + $pythonw + '" "' + (Join-Path $basis "hook.py") + '";'
$hinweis = @"
Bambu Studio -> Prozess -> Sonstiges (Others) -> Post-Processing-Skripte
(Ansicht ggf. auf 'Erweitert' stellen). Diese Zeile genau so eintragen:

$zeile

Danach das Prozess-Profil speichern. Das Skript gilt nur für Profile, in denen die Zeile steht.
Protokoll des Skripts: $basis\logs\hook.log
"@
Set-Content -Path (Join-Path $basis "install_hinweis.txt") -Encoding UTF8 -Value $hinweis
try { Set-Clipboard -Value $zeile } catch { }
Write-Host "`n=== Zeile für Bambu Studio (liegt auch in der Zwischenablage) ===" -ForegroundColor Cyan
Write-Host $zeile -ForegroundColor White
Write-Host "Steht auch in install_hinweis.txt."
if ($test -ne 0) { Write-Host "`nACHTUNG: Der Selbsttest hatte Fehler (siehe oben)." -ForegroundColor Red } else { Write-Host "`nEinrichtung abgeschlossen." -ForegroundColor Green }
