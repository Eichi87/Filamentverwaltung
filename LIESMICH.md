# Schichtwerk

Bestand, Verbrauch und AMS-Belegung für den Bambu Lab P1S – lokal auf dem PC, ohne Dienst im Hintergrund.

## Einrichten (einmalig)

1. Ordner an einen festen Platz legen, am besten **außerhalb von OneDrive** (z. B. `C:\Users\<Name>\Schichtwerk`). Die Datenbank verträgt keine Synchronisierung, während sie geöffnet ist.
2. `setup.bat` doppelklicken. Das Setup
   - sucht Python (empfohlen 3.12 oder 3.13 von python.org),
   - installiert `pywebview`,
   - legt die Datenbank `daten\filament.db` an,
   - führt den Selbsttest aus (mit eigener Testdatenbank),
   - legt die Desktop-Verknüpfung **Schichtwerk** an,
   - schreibt die Zeile für Bambu Studio in `install_hinweis.txt` und in die Zwischenablage.
3. In Bambu Studio: **Prozess → Sonstiges → Post-Processing-Skripte** (ggf. Ansicht „Erweitert“), die Zeile einfügen, Prozess-Profil speichern. Das gilt pro Prozess-Profil – bei mehreren Profilen in jedes eintragen.

## Von „Filamentverwaltung“ auf „Schichtwerk“ aktualisieren

Die App hieß früher Filamentverwaltung. Beim Aktualisieren gilt:

1. App schließen und `daten\filament.db` zur Sicherheit kopieren.
2. Die neuen Dateien in den **bisherigen Ordner** kopieren und vorhandene ersetzen. Den Ordner **nicht umbenennen oder verschieben**: Verknüpfung und die Zeile in Bambu Studio zeigen auf diesen Pfad. Die Datenbank ist im Download nicht enthalten und bleibt erhalten.
3. Optional `setup.bat` starten. Es legt die Verknüpfung **Schichtwerk** an und entfernt die alte, wenn sie auf denselben Ordner zeigt. Ohne diesen Schritt startet die alte Verknüpfung die neue Version.

In Bambu Studio muss nichts geändert werden.

## Was wann läuft

- **Beim Slicen** ruft Bambu Studio `hook.py` auf. Es liest den G-Code (verändert ihn nie), legt einen Druckkandidaten an und zeigt eine Windows-Benachrichtigung, welche Spulen ins AMS müssen. Laufzeit unter einer Sekunde, danach ist es beendet.
- **Die App** startest du selbst über die Verknüpfung. Fenster zu = Programm beendet.
- Beim Öffnen fragt die App nach offenen Drucken: **Gedruckt**, **Abgebrochen bei Layer …** oder **Nicht gedruckt**. Mehrfaches Slicen desselben Projekts innerhalb von 2 Stunden wird zu einem Kandidaten zusammengefasst.

## Erste Schritte in der App

1. Unter **Filamente** deine Produkte anlegen (Hersteller, Material, Farbe, Leergewicht der Spule). Schneller: einmal slicen, dann im Druckdialog bei unbekannten Filamenten **Filament + Spule anlegen** – Filament-ID, Profil, Farbe, Dichte und Preis kommen dann aus Bambu Studio.
2. **Spulen anlegen** (Anzahl, Lagerort, Startgewicht). Angebrochene Spulen am besten gleich **wiegen**.
3. In der **Übersicht** die Spulen in die AMS-Slots legen. Die Zuordnung zu Bambu Studio läuft über Filament-ID + Farbcode, ersatzweise Profilname + Farbcode.
4. Leere Bambu-Mehrwegspulen unter **Leerspulen & Refills** als Typ anlegen (mit Leergewicht).

## Bestand aus einer Tabelle importieren

**Bestand → Tabelle importieren** (oder unter Filamente). „Vorlage öffnen“ legt `vorlagen\Bestand_Vorlage.csv` an und öffnet sie in Excel.

- Eine Zeile = ein Filament mit der Anzahl Rollen. Gleiche Filamente (Hersteller, Material, Farbname, Farbcode) werden nicht doppelt angelegt.
- Angebrochene Rollen: **Restgewicht** (netto) oder **Brutto** (gewogen mit Spule, dann wird das Leergewicht abgezogen). Ohne Angabe gilt das Nenngewicht.
- **Art**: Spule, Refill oder Leerspule. Eine Zeile mit Art Leerspule legt einen Spulentyp an (Anzahl = leere Spulen, auch 0).
- **Spalte Leerspule**: bei einer Spule der Typ der wiederverwendbaren Spule (Leergewicht fürs Wiegen, kommt bei „leer“ in den Bestand); bei einem Refill die Leerspule, auf der es steckt (wird aus dem Bestand genommen).
- Dichte leer = Standardwert des Materials (PLA 1,24, PETG 1,27 …).
- Erst **Prüfen**: Die Vorschau zeigt Fehler je Zeile. Importiert wird nur eine fehlerfreie Tabelle, dann alles auf einmal.

## Farbe, AMS-Profil und Druckparameter

- Jedes Filament zeigt die Farbe als Hex-Code **und als RGB-Werte**. In Bambu Studio im Farbdialog des AMS-Slots die RGB-Werte eintragen (Benutzerdefiniert). Im Filament-Dialog kannst du RGB auch eingeben, Hex und Farbwähler laufen mit.
- **AMS-Profil** = das Filament-Profil, das du im AMS-Slot wählst. Profil + RGB wie in der App → exakte Erkennung beim Slicen.
- Düse, Bett, Trocknung und Hinweise stehen pro Filament (Spalten unter „Filamente“, Karte „Druckparameter“ bei jeder Rolle).
- Für alle Filamente auf einmal: Filamente → „Druckparameter importieren“ mit einer CSV (Spalten: Hersteller; Material; AMS-Profil; Düse min; Düse max; Bett min; Bett max; Trocknung °C; Trocknung h; Hinweis). Es trifft alle Filamente mit gleichem Hersteller + Material. Bestand und Farben bleiben unverändert, leere Zellen ändern nichts.

## Leergewichte – alles optional

Du musst nirgends Gewichte eingeben. Je mehr du einträgst, desto genauer wird es.

- **Beim Auspacken:** Bestand → Rolle → „Gewichte“ → Vollgewicht (Rolle komplett, ohne Verpackung). Für diese Rolle gilt dann Leergewicht = Vollgewicht − Nenngewicht. Andere Rollen gleicher Art (Hersteller + Spulentyp + Spule/Refill) übernehmen den Mittelwert.
- **Refills** kannst du lose (nur mit Papprolle) oder auf der Spule wiegen – Häkchen „auf der Spule gewogen“.
- **Wenn eine Rolle leer ist:** beim „Als leer markieren“ optional die leere Rolle wiegen und die Papprolle allein. Daraus lernt die App Spule und Papprolle getrennt.
- **Einzelteile:** Leerspulen & Refills → „Wiegen“ (leere Spule ohne Papprolle) bzw. „Papprolle wiegen“ (nur Hersteller + Gewicht).
- **Schätzung:** Beim Spulentyp kannst du eine Schätzung eintragen; sie gilt nur, bis gemessen wurde. Ohne jede Angabe ist das Leergewicht „unbekannt“ (0 g).
- **Wiegen rechnet live:** Gespeichert wird das Bruttogewicht. Wird das Leergewicht später genauer, stimmen alte Wiegungen automatisch. Wiegungen und Korrekturen lassen sich bei der Rolle stornieren und wiederherstellen.
- Das ≈ vor einem Leergewicht heißt: geschätzt. Darunter steht, woher der Wert kommt.

## Gut zu wissen

- Zuordnung zu Bambu Studio: erst Filament-ID + exakter Farbcode, sonst die ähnlichste Farbe mit gleicher ID bzw. gleichem Profil (Farbtoleranz unter Auswertung → Einstellungen, 0 = nur exakt).

- Verbrauch = Wert aus Bambu Studio, inklusive Purge, Prime Tower und Support. Bei Abbrüchen wird der Anteil bis zum angegebenen Layer aus dem G-Code berechnet.
- Restgewicht wird immer aus Buchungen berechnet. Wiegen erzeugt eine Korrekturbuchung; unter **Auswertung** siehst du, ob Bambus Schätzung systematisch daneben liegt.
- Drucke vom Handy oder von SD-Karte: **Drucke → Verbrauch eintragen** (Gramm oder Meter) oder **Datei importieren** (.gcode / .gcode.3mf).
- Protokolle: `logs\hook.log` (Skript) und `logs\app.log` (App).
- Sicherung: Einfach `daten\filament.db` kopieren, während die App geschlossen ist.
- Selbsttest jederzeit: `python tests\selbsttest.py`

## Dateien

| Datei | Zweck |
|---|---|
| `app.py` | Programmfenster |
| `hook.py` | Post-Processing-Skript für Bambu Studio |
| `fv\` | Parser, Datenbank, Fachlogik, Schnittstelle |
| `web\` | Oberfläche (HTML/CSS/JS, ohne Internet) |
| `tests\selbsttest.py` | Selbstprüfung mit der Testdatei |
| `testdaten\` | Testdatei Skadis_Hotend.gcode.3mf |
