# Filamentverwaltung

Lokale Filamentverwaltung für einen Bambu Lab P1S mit AMS – ohne Fork von Bambu Studio, ohne Dienst im Netzwerk.

- **Bestand:** Rollen, Refills, Leerspulen, Lagerorte, AMS-Slots
- **Verbrauch:** Post-Processing-Skript in Bambu Studio liest beim Slicen den Verbrauch aus dem G-Code (inkl. Purge, Prime Tower, Support); der Druck wird in der App bestätigt oder als abgebrochen erfasst
- **AMS-Abgleich:** Hinweis, welche Rolle in welchen Slot gehört und ob der Rest reicht
- **Leergewichte:** alles optional – Vollgewicht beim Auspacken, leere Spule, Papprolle; Mittelwerte je Spulenart, Wiegungen rechnen live
- **Farben & Druckparameter:** Hex und RGB, AMS-Profil, Düse/Bett/Trocknung, CSV-Import

Programmfenster mit pywebview, Daten in SQLite. Windows, Python 3.

Einrichtung und Bedienung: siehe [LIESMICH.md](LIESMICH.md). Selbsttest: `python tests/selbsttest.py`.

`daten/Druckparameter.csv` ist die Druckparameter-Tabelle für den eigenen Bestand (Import über Filamente → „Druckparameter importieren“).
