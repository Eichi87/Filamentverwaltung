"""Post-Processing-Skript für Bambu Studio.

Bambu Studio ruft es nach jedem Slicen mit dem Pfad zur G-Code-Datei auf.
Das Skript liest die Datei nur, legt einen Druckkandidaten an, prüft die
AMS-Belegung und zeigt eine Benachrichtigung. Es verändert den G-Code nie
und beendet sich immer mit Exitcode 0, damit das Slicen nie scheitert.
"""
import logging
import sys
import time
from pathlib import Path

BASIS = Path(__file__).resolve().parent
sys.path.insert(0, str(BASIS))
(BASIS / "logs").mkdir(exist_ok=True)
logging.basicConfig(
    filename=str(BASIS / "logs" / "hook.log"), level=logging.INFO, encoding="utf-8",
    format="%(asctime)s %(levelname)s %(message)s")


def main(argv) -> int:
    start = time.perf_counter()
    try:
        if len(argv) < 2:
            logging.error("Kein Dateipfad übergeben")
            return 0
        pfad = Path(argv[-1])
        from fv import datenbank, logik, meldung
        from fv.gcode_parser import lese_gcode_datei

        daten = lese_gcode_datei(pfad)
        con = datenbank.verbinden()
        try:
            abgleich = logik.ams_abgleich(con, daten)
            daten["ams_abgleich"] = abgleich
            ergebnis = logik.kandidat_anlegen(con, daten, quelle="slicer", datei=pfad.name)
        finally:
            con.close()
        titel, zeilen = meldung.text_aus_abgleich(abgleich, daten["gramm_gesamt"])
        gezeigt = meldung.zeige(titel, zeilen)
        logging.info("Kandidat %s (%s, ersetzt %s), %.2f g, %d Layer, Toast=%s, %.2fs | %s | %s",
                     ergebnis["id"], "neu" if ergebnis["neu"] else "aktualisiert", ergebnis["ersetzt"],
                     daten["gramm_gesamt"], daten["layer_gesamt"], gezeigt, time.perf_counter() - start,
                     titel, " / ".join(zeilen))
        for f in daten["filamente"]:
            logging.info("   Filament %d: %s | ID %s | %s | %.2f g", f["index"] + 1, f["profil"], f["filament_id"],
                         f["farbe"], f["gramm"])
        for m in abgleich:
            logging.info("   %s: %s", m["art"], m["text"])
    except Exception as e:  # niemals das Slicen stören
        logging.exception("Fehler bei %s: %s", argv[1:] if len(argv) > 1 else "-", e)
    return 0


if __name__ == "__main__":
    code = main(sys.argv)
    logging.shutdown()
    sys.exit(code)
