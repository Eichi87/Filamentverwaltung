"""Schnittstelle zwischen Oberfläche (JavaScript) und Fachlogik.

Jede Methode öffnet eine eigene DB-Verbindung (Aufrufe kommen aus
verschiedenen Threads) und liefert {"ok": True, "daten": ...} oder
{"ok": False, "fehler": "..."}.
"""
from __future__ import annotations

import logging
import traceback
from pathlib import Path

from . import datenbank as dbm
from . import logik
from .gcode_parser import ParserFehler, lese_3mf, lese_gcode_datei, meter_zu_gramm, platten_in_3mf


def _aufruf(fn):
    def huelle(self, *args, **kwargs):
        con = dbm.verbinden(self._db)
        try:
            return {"ok": True, "daten": fn(self, con, *args, **kwargs)}
        except (logik.Fehler, ParserFehler) as e:
            con.rollback()
            return {"ok": False, "fehler": str(e)}
        except Exception as e:  # unerwartet: protokollieren, verständlich melden
            con.rollback()
            logging.error("API-Fehler in %s: %s\n%s", fn.__name__, e, traceback.format_exc())
            return {"ok": False, "fehler": f"Unerwarteter Fehler: {e}"}
        finally:
            con.close()
    huelle.__name__ = fn.__name__
    huelle.__doc__ = fn.__doc__
    return huelle


class Api:
    def __init__(self, db_pfad=None):
        self._db = db_pfad
        self._fenster = None  # wird von app.py gesetzt

    # ---- Übersicht / Drucke -------------------------------------------
    @_aufruf
    def uebersicht(self, con):
        return logik.uebersicht(con)

    @_aufruf
    def kandidaten(self, con):
        return logik.kandidaten(con)

    @_aufruf
    def druck_bestaetigen(self, con, druck_id, ergebnis, zuordnung=None, abbruch_layer=None):
        return logik.druck_bestaetigen(con, int(druck_id), ergebnis, zuordnung or {}, abbruch_layer)

    @_aufruf
    def alle_gedruckt(self, con, ids):
        ergebnisse = []
        for i in ids:
            ergebnisse.append(logik.druck_bestaetigen(con, int(i), "gedruckt"))
        return ergebnisse

    @_aufruf
    def historie(self, con):
        return logik.historie(con)

    @_aufruf
    def verbrauch_manuell(self, con, posten, quelle="Sonstiges", datum="", notiz=""):
        return logik.verbrauch_manuell(con, posten, quelle, datum, notiz)

    @_aufruf
    def meter_vorschau(self, con, spule_id, meter):
        s = logik.spule(con, int(spule_id))
        m = float(str(meter).replace(",", "."))
        return round(meter_zu_gramm(m, s["dichte"], s["durchmesser"]), 2)

    @_aufruf
    def datei_importieren(self, con, pfad, platte=None):
        p = Path(pfad)
        if not p.is_file():
            raise logik.Fehler("Datei nicht gefunden")
        if p.suffix.lower() == ".3mf":
            platten = platten_in_3mf(p)
            if len(platten) > 1 and not platte:
                return {"platten": platten, "pfad": str(p)}
            daten = lese_3mf(p, platte)
        elif p.suffix.lower() == ".gcode":
            daten = lese_gcode_datei(p)
        else:
            raise logik.Fehler("Bitte eine .gcode- oder .gcode.3mf-Datei wählen")
        daten["ams_abgleich"] = logik.ams_abgleich(con, daten)
        erg = logik.kandidat_anlegen(con, daten, quelle="import", datei=p.name)
        return {"kandidat": erg, "daten": {k: v for k, v in daten.items() if k != "filamente"}}

    def datei_waehlen(self, art="gcode"):
        """Öffnet den Dateidialog (nur im Programmfenster)."""
        if not self._fenster:
            return {"ok": False, "fehler": "Dateidialog nur im Programmfenster verfügbar"}
        import webview
        typ = getattr(webview, "FileDialog", None)
        modus = typ.OPEN if typ else webview.OPEN_DIALOG
        filter_ = ("Tabelle (*.csv)", "Alle Dateien (*.*)") if art == "csv" else ("G-Code (*.gcode;*.3mf)", "Alle Dateien (*.*)")
        auswahl = self._fenster.create_file_dialog(modus, allow_multiple=False, file_types=filter_)
        if not auswahl:
            return {"ok": True, "daten": None}
        return {"ok": True, "daten": auswahl[0] if isinstance(auswahl, (list, tuple)) else auswahl}

    # ---- Bestand aus Tabelle ------------------------------------------
    @_aufruf
    def bestand_import_pruefen(self, con, pfad):
        from . import bestand_import
        return bestand_import.pruefen(con, pfad)

    @_aufruf
    def bestand_import_ausfuehren(self, con, pfad):
        from . import bestand_import
        return bestand_import.ausfuehren(con, pfad)

    @_aufruf
    def druckparameter_pruefen(self, con, pfad):
        from . import bestand_import
        return bestand_import.druckparameter_pruefen(con, pfad)

    @_aufruf
    def druckparameter_ausfuehren(self, con, pfad):
        from . import bestand_import
        return bestand_import.druckparameter_ausfuehren(con, pfad)

    @_aufruf
    def bestand_vorlage(self, con, oeffnen=True):
        """Legt die Vorlage im Programmordner ab und öffnet sie (Windows: mit Excel o. ä.)."""
        from . import bestand_import
        ziel = dbm.BASIS / "vorlagen" / "Bestand_Vorlage.csv"
        ziel.parent.mkdir(exist_ok=True)
        if not ziel.exists():
            ziel.write_text(bestand_import.vorlage_text(), encoding="utf-8-sig")
        if oeffnen:
            import os
            import sys
            if sys.platform == "win32":
                os.startfile(str(ziel))
        return str(ziel)

    # ---- Spulen --------------------------------------------------------
    @_aufruf
    def spulen(self, con, inkl_leer=False, inkl_archiv=False):
        return logik.spulen(con, bool(inkl_leer), bool(inkl_archiv))

    @_aufruf
    def spule(self, con, spule_id):
        s = logik.spule(con, int(spule_id))
        s["buchungen"] = s.pop("_buchungen")
        return s

    @_aufruf
    def spule_anlegen(self, con, filament_id, anzahl=1, art="Spule", lagerort="", kaufdatum="", preis=0,
                      startgewicht=None, leerspulentyp_id=None):
        return logik.spule_anlegen(con, int(filament_id), anzahl, art, lagerort, kaufdatum,
                                   float(str(preis or 0).replace(",", ".")),
                                   None if startgewicht in (None, "") else logik.gramm_zahl(startgewicht),
                                   int(leerspulentyp_id) if leerspulentyp_id else None)

    @_aufruf
    def spule_aendern(self, con, spule_id, werte):
        return logik.spule_aendern(con, int(spule_id), werte)

    @_aufruf
    def spule_entfernen(self, con, spule_id):
        return logik.spule_entfernen(con, int(spule_id))

    @_aufruf
    def wiegen(self, con, spule_id, brutto):
        return logik.wiegen(con, int(spule_id), brutto)

    @_aufruf
    def korrektur(self, con, spule_id, gramm, notiz=""):
        return logik.korrektur(con, int(spule_id), logik.gramm_zahl(gramm), notiz)

    @_aufruf
    def als_leer(self, con, spule_id, leerspule_zurueck_typ_id=None, leer_brutto=None, kern_g=None, leer_mit_spule=None):
        return logik.als_leer(con, int(spule_id), leerspule_zurueck_typ_id, leer_brutto, kern_g, leer_mit_spule)

    @_aufruf
    def buchung_stornieren(self, con, buchung_id, rueckgaengig=False):
        return logik.buchung_stornieren(con, int(buchung_id), bool(rueckgaengig))

    @_aufruf
    def spule_gewichte(self, con, spule_id, werte):
        return logik.spule_gewichte(con, int(spule_id), werte or {})

    @_aufruf
    def papprollen(self, con):
        return logik.papprollen(con)

    @_aufruf
    def kern_messen(self, con, hersteller, gewicht, notiz=""):
        return logik.kern_messen(con, hersteller, gewicht, notiz)

    @_aufruf
    def kern_messung_loeschen(self, con, messung_id):
        return logik.kern_messung_loeschen(con, int(messung_id))

    @_aufruf
    def slot_setzen(self, con, schluessel, spule_id=None):
        return logik.slot_setzen(con, schluessel, spule_id)

    @_aufruf
    def refill_aufsetzen(self, con, spule_id, leerspulentyp_id):
        return logik.refill_aufsetzen(con, int(spule_id), int(leerspulentyp_id))

    @_aufruf
    def refill_abnehmen(self, con, spule_id):
        return logik.refill_abnehmen(con, int(spule_id))

    # ---- Filamente / Leerspulen ---------------------------------------
    @_aufruf
    def filamente(self, con, inkl_archiv=False):
        return logik.filamente(con, bool(inkl_archiv))

    @_aufruf
    def filament_speichern(self, con, werte, filament_id=None):
        return logik.filament_speichern(con, werte, filament_id)

    @_aufruf
    def filament_entfernen(self, con, filament_id):
        return logik.filament_entfernen(con, int(filament_id))

    @_aufruf
    def filament_aus_druck(self, con, druck_id, index):
        d = logik.druck(con, int(druck_id))
        f = next((x for x in d["daten"]["filamente"] if x["index"] == int(index)), None)
        if not f:
            raise logik.Fehler("Filament nicht im Druck gefunden")
        return logik.filament_aus_druck(con, f)

    @_aufruf
    def tara_messen(self, con, brutto, leerspulentyp_id, notiz=""):
        return logik.tara_messen(con, brutto, int(leerspulentyp_id), notiz)

    @_aufruf
    def tara_messungen(self, con, leerspulentyp_id):
        return logik.tara_messungen(con, int(leerspulentyp_id))

    @_aufruf
    def tara_messung_loeschen(self, con, messung_id):
        return logik.tara_messung_loeschen(con, int(messung_id))

    @_aufruf
    def leerspulentypen(self, con):
        return logik.leerspulentypen(con)

    @_aufruf
    def leerspulentyp_speichern(self, con, name, anzahl, leergewicht, typ_id=None):
        return logik.leerspulentyp_speichern(con, name, anzahl, leergewicht, typ_id)

    @_aufruf
    def leerspulen_aendern(self, con, typ_id, delta):
        return logik.leerspulen_aendern(con, int(typ_id), int(delta))

    @_aufruf
    def leerspulentyp_entfernen(self, con, typ_id):
        return logik.leerspulentyp_entfernen(con, int(typ_id))

    # ---- Auswertung / Einstellungen -----------------------------------
    @_aufruf
    def auswertung(self, con):
        return logik.auswertung(con)

    @_aufruf
    def einstellungen(self, con):
        return {r["schluessel"]: r["wert"] for r in con.execute("SELECT * FROM einstellung")}

    @_aufruf
    def einstellung_setzen(self, con, schluessel, wert):
        if schluessel not in dbm.STANDARD_EINSTELLUNGEN:
            raise logik.Fehler("Unbekannte Einstellung")
        try:
            if float(str(wert).replace(",", ".")) < 0:
                raise logik.Fehler("Keine negativen Werte")
        except ValueError:
            raise logik.Fehler("Bitte eine Zahl eingeben")
        con.execute("UPDATE einstellung SET wert=? WHERE schluessel=?", (str(wert).replace(",", "."), schluessel))
        con.commit()
        return True

    def beenden(self):
        if self._fenster:
            self._fenster.destroy()
        return {"ok": True, "daten": True}
