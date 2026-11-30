"""Selbsttest der Filamentverwaltung.

Arbeitet mit einer temporären Datenbank, die echte Datenbank bleibt unberührt.
Aufruf:  python tests\\selbsttest.py
"""
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BASIS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASIS))
TMP = Path(tempfile.mkdtemp(prefix="fv_test_"))
os.environ["FV_DB"] = str(TMP / "test.db")

from fv import datenbank, logik  # noqa: E402
from fv.api import Api  # noqa: E402
from fv.gcode_parser import lese_3mf, lese_gcode_datei  # noqa: E402

TESTDATEI = BASIS / "testdaten" / "Skadis_Hotend.gcode.3mf"
ERGEBNISSE = []


def pruefe(name, bedingung, detail=""):
    ERGEBNISSE.append((name, bool(bedingung), detail))
    print(("OK    " if bedingung else "FEHLER") + f"  {name}" + (f"  – {detail}" if detail else ""))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def hook(pfad):
    return subprocess.run([sys.executable, str(BASIS / "hook.py"), str(pfad)], env=os.environ.copy(),
                          capture_output=True, text=True, timeout=60).returncode


def main():
    print(f"Testdatenbank: {os.environ['FV_DB']}\n")
    # 1. G-Code aus der 3MF entpacken und auslesen
    with zipfile.ZipFile(TESTDATEI) as z:
        gcode = TMP / "plate_1.gcode"
        gcode.write_bytes(z.read("Metadata/plate_1.gcode"))
    d = lese_gcode_datei(gcode)
    fil = d["filamente"]
    print("Ausgelesen:")
    for f in fil:
        print(f"  {f['index']+1}: {f['gramm']:6.2f} g  {f['profil']} | {f['filament_id']} | {f['farbe']} | {f['hersteller']}")
    print(f"  Summe {d['gramm_gesamt']} g, {d['layer_gesamt']} Layer\n")
    pruefe("4 Filamente", len(fil) == 4, str(len(fil)))
    pruefe("Gramm je Filament", [f["gramm"] for f in fil] == [35.23, 17.51, 23.15, 18.14], str([f["gramm"] for f in fil]))
    pruefe("Summe 94,03 g", abs(d["gramm_gesamt"] - 94.03) < 0.001, str(d["gramm_gesamt"]))
    pruefe("96 Layer", d["layer_gesamt"] == 96, str(d["layer_gesamt"]))
    pruefe("Profile", [f["profil"] for f in fil] == [
        "Bambu PLA Matte @BBL P1S 0.4 nozzle", "SUNLU PLA Marble @BBL X1C", "SUNLU PLA+ 2.0 @BBL X1C",
        "Bambu PLA Matte @BBL P1S 0.4 nozzle"])
    pruefe("IDs", [f["filament_id"] for f in fil] == ["GFA01", "GFSNL06", "GFSNL04", "GFA01"])
    pruefe("Farben", [f["farbe"] for f in fil] == ["#DE4343", "#F72323", "#000000", "#000000"])

    # 1b. Platte, die nur einen Teil der Projekt-Filamente nutzt (Kopf nennt nur die benutzten)
    text1 = gcode.read_text(encoding="utf-8")
    nur2 = TMP / "nur_filament_2.gcode"
    nur2.write_text(text1.replace("; total filament weight [g] : 35.23,17.51,23.15,18.14", "; total filament weight [g] : 17.51")
                    .replace("; total filament length [mm] : 11094.78,5825.09,7955.79,5713.14", "; total filament length [mm] : 5825.09")
                    .replace("; filament: 1,2,3,4", "; filament: 2"), encoding="utf-8")
    d2 = lese_gcode_datei(nur2)
    f2 = d2["filamente"]
    pruefe("Nur Filament 2 benutzt: als Filament 2 erkannt (SUNLU Marble #F72323)",
           len(f2) == 1 and f2[0]["index"] == 1 and f2[0]["farbe"] == "#F72323" and f2[0]["gramm"] == 17.51,
           str([(f["index"] + 1, f["profil"], f["farbe"], f["gramm"]) for f in f2]))
    pruefe("Nur Filament 2 benutzt: Aufteilung vorhanden", abs(sum(f2[0]["aufteilung"].values()) - 17.51) < 0.05,
           str(f2[0]["aufteilung"]))

    # 2. G-Code bleibt unverändert
    vorher = sha(gcode)
    rc = hook(gcode)
    pruefe("hook.py Exitcode 0", rc == 0, str(rc))
    pruefe("G-Code unverändert (SHA-256)", sha(gcode) == vorher)

    # 3. Zweimal dieselbe Datei -> genau 1 Kandidat
    hook(gcode)
    con = datenbank.verbinden()
    n = con.execute("SELECT COUNT(*) FROM druck").fetchone()[0]
    pruefe("Zweimal gleiche Datei: 1 Kandidat", n == 1, f"{n} Kandidat(en)")
    #    leicht veränderte Grammwerte, gleiche Filamentliste -> alter wird ersetzt
    text = gcode.read_text(encoding="utf-8")
    geaendert = TMP / "plate_1_geaendert.gcode"
    geaendert.write_text(text.replace("; total filament weight [g] : 35.23,17.51,23.15,18.14",
                                      "; total filament weight [g] : 36.00,17.51,23.15,18.14", 1), encoding="utf-8")
    hook(geaendert)
    offen = con.execute("SELECT COUNT(*) FROM druck WHERE status='offen'").fetchone()[0]
    ersetzt = con.execute("SELECT COUNT(*) FROM druck WHERE status='ersetzt'").fetchone()[0]
    pruefe("Geänderte Kopie: alter Kandidat ersetzt, 1 offen", offen == 1 and ersetzt == 1, f"offen {offen}, ersetzt {ersetzt}")

    # 4. Layeranteile und E-Summe
    for f in fil:
        a48, a96 = f["layeranteile"][48], f["layeranteile"][96]
        pruefe(f"Layeranteil Filament {f['index']+1}", 0.3 < a48 < 0.7 and a96 == 1.0, f"L48={a48:.3f}, L96={a96}")
        abw = abs(f["e_gramm"] - f["gramm"]) / f["gramm"]
        pruefe(f"E-Summe Filament {f['index']+1} ≤ 5 % vom Header", abw <= 0.05,
               f"{f['e_gramm']} g vs. {f['gramm']} g ({abw*100:.1f} %)")
    a = fil[0]["aufteilung"]
    pruefe("Aufteilung Filament 1 (Bauteil≈5,6 / Tower≈5,7 / Purge≈24,0)",
           abs(a["Bauteil"] + a["Sonstiges"] - 5.6) < 0.6 and abs(a["Prime Tower"] - 5.7) < 0.6 and abs(a["Purge"] - 24.0) < 0.6, str(a))

    # 5. AMS-Abgleich mit Testdaten
    api = Api()
    f_matte_rot = logik.filament_speichern(con, {"hersteller": "Bambu Lab", "material": "PLA", "farbname": "Matte Rot",
                                                 "farbcode": "#DE4343", "filament_id": "GFA01", "dichte": 1.32, "leergewicht": 250})
    f_marble = logik.filament_speichern(con, {"hersteller": "SUNLU", "material": "PLA", "farbname": "Marble",
                                              "farbcode": "#F72323", "filament_id": "GFSNL06", "dichte": 1.25, "leergewicht": 160})
    f_plus = logik.filament_speichern(con, {"hersteller": "SUNLU", "material": "PLA+", "farbname": "Schwarz",
                                            "farbcode": "#000000", "filament_id": "GFSNL04", "dichte": 1.21})
    s_rot = logik.spule_anlegen(con, f_matte_rot)[0]
    s_marble = logik.spule_anlegen(con, f_marble, lagerort="Regal B")[0]
    s_plus = logik.spule_anlegen(con, f_plus, startgewicht=12)[0]
    logik.slot_setzen(con, "A1", s_rot)
    logik.slot_setzen(con, "A3", s_plus)
    meld = logik.ams_abgleich(con, d)
    print("\nAMS-Abgleich:")
    for m in meld:
        print(f"  [{m['art']}] {m['text']}")
    arten = sorted(m["art"] for m in meld)
    pruefe("AMS-Abgleich: ok / fehlt / reicht nicht / unbekannt", arten == ["fehlt", "ok", "reicht_nicht", "unbekannt"], str(arten))
    from fv.meldung import text_aus_abgleich
    titel, zeilen = text_aus_abgleich(meld, d["gramm_gesamt"])
    print(f"  Benachrichtigung: {titel} | {' / '.join(zeilen)}")

    # 6. kaputte und leere Datei
    kaputt = TMP / "kaputt.gcode"
    kaputt.write_bytes(b"\x00\xffkein gcode")
    leer = TMP / "leer.gcode"
    leer.write_text("")
    pruefe("Kaputte Datei: Exitcode 0", hook(kaputt) == 0)
    pruefe("Leere Datei: Exitcode 0", hook(leer) == 0)
    pruefe("Fehlende Datei: Exitcode 0", hook(TMP / "gibtsnicht.gcode") == 0)
    log = (BASIS / "logs" / "hook.log").read_text(encoding="utf-8")
    pruefe("Fehler stehen im Log", "kaputt.gcode" in log and "leer.gcode" in log)

    # 7. Buchungen: Abbruch, Wiegen, manueller Verbrauch, Import
    kid = con.execute("SELECT id FROM druck WHERE status='offen'").fetchone()[0]
    r = api.druck_bestaetigen(kid, "abgebrochen", {}, 48)
    pruefe("Abbruch bei Layer 48 gebucht", r["ok"], str(r.get("fehler", "")))
    gebucht = con.execute("SELECT COUNT(*) FROM buchung WHERE typ='druck'").fetchone()[0]
    pruefe("Abbruch: 3 Druckbuchungen (Matte Schwarz hat keine Spule)", gebucht == 3, str(gebucht))
    w = api.wiegen(s_marble, 1100)
    pruefe("Wiegen gebucht", w["ok"] and abs(w["daten"]["netto"] - 940) < 0.01, str(w))
    m = api.verbrauch_manuell([{"spule_id": s_rot, "menge": "10", "einheit": "m"}], "Bambu Handy", "", "Test")
    pruefe("Manuell 10 m PLA (Dichte 1,32) ≈ 31,7 g", m["ok"] and abs(m["daten"]["gesamt"] - 31.75) < 0.05, str(m))
    f_124 = logik.filament_speichern(con, {"hersteller": "Test", "material": "PLA", "farbcode": "#123456", "dichte": 1.24})
    s_124 = logik.spule_anlegen(con, f_124)[0]
    m2 = api.verbrauch_manuell([{"spule_id": s_124, "menge": "10", "einheit": "m"}], "SD-Karte")
    pruefe("Manuell 10 m PLA (Dichte 1,24) ≈ 29,8 g", m2["ok"] and abs(m2["daten"]["gesamt"] - 29.82) < 0.05, str(m2))
    imp = api.datei_importieren(str(TESTDATEI))
    pruefe("Import der .gcode.3mf", imp["ok"], str(imp.get("fehler", "")))
    if imp["ok"]:
        di = logik.druck(con, imp["daten"]["kandidat"]["id"])["daten"]
        pruefe("Import liefert dieselben Werte wie hook.py",
               [f["gramm"] for f in di["filamente"]] == [f["gramm"] for f in fil] and di["layer_gesamt"] == 96)
    rest = logik.rest(con, s_rot)
    print(f"\nRest Spule Matte Rot: {rest} g (1000 − Abbruchanteil − 31,75)")
    print("\nBuchungen in der Testdatenbank:")
    for b in con.execute("SELECT b.id, s.nummer, b.typ, b.gramm, b.notiz FROM buchung b JOIN spule s ON s.id=b.spule_id ORDER BY b.id"):
        print(f"  #{b[0]:>2}  Spule {b[1]}  {b[2]:<9} {b[3]:>9.2f} g  {b[4]}")
    n_b = con.execute("SELECT COUNT(*) FROM buchung").fetchone()[0]
    pruefe("Anzahl Buchungen = 4 Start + 3 Druck + 1 Wiegen + 2 Manuell = 10", n_b == 10, str(n_b))

    # Refill / Leerspule
    typ = logik.leerspulentyp_speichern(con, "Bambu Mehrwegspule", 1, 250)
    refill = logik.spule_anlegen(con, f_marble, art="Refill")[0]
    logik.refill_aufsetzen(con, refill, typ)
    pruefe("Refill aufgesetzt: Leerspulen 0", con.execute("SELECT anzahl FROM leerspulentyp").fetchone()[0] == 0)
    logik.als_leer(con, refill)
    pruefe("Refill leer: Leerspule zurück (1)", con.execute("SELECT anzahl FROM leerspulentyp").fetchone()[0] == 1)
    pruefe("Leere Spule hat Rest 0", logik.rest(con, refill) == 0)
    # 8. Tolerante Farbzuordnung
    f_naeh = logik.filament_speichern(con, {"hersteller": "Bambu Lab", "material": "PLA", "farbname": "Matte Rot (Foto)",
                                            "farbcode": "#D94A40", "filament_id": "GFA77"})
    treffer = logik.passende_filamente(con, {"filament_id": "GFA77", "farbe": "#DE4343", "profil": ""})
    pruefe("Farbtoleranz: ähnlicher Farbcode wird zugeordnet", treffer == [f_naeh], str(treffer))
    treffer = logik.passende_filamente(con, {"filament_id": "GFA77", "farbe": "#2856A8", "profil": ""})
    pruefe("Farbtoleranz: ganz andere Farbe wird nicht zugeordnet", treffer == [], str(treffer))
    con.execute("UPDATE einstellung SET wert='0' WHERE schluessel='farbtoleranz'")
    treffer = logik.passende_filamente(con, {"filament_id": "GFA77", "farbe": "#DE4343", "profil": ""})
    pruefe("Farbtoleranz 0: nur exakter Code", treffer == [], str(treffer))
    con.execute("UPDATE einstellung SET wert='150' WHERE schluessel='farbtoleranz'")
    con.commit()

    # 9. Tabellen-Import
    from fv import bestand_import
    spulen_vorher = con.execute("SELECT COUNT(*) FROM spule").fetchone()[0]
    csv_ok = TMP / "bestand.csv"
    csv_ok.write_bytes((
        "Hersteller;Material;Farbname;Farbcode;Filament-ID;Dichte;Preis_kg;Nenngewicht;Leergewicht;Art;Anzahl;Restgewicht;Brutto;Lagerort;Kaufdatum;Leerspule\r\n"
        "Bambu Lab;;;;;;;;250;Leerspule;2;;;;;Bambu Mehrwegspule 2\r\n"
        "Polymaker;PLA;Grün;#3A9A6A;;1,24;21,50;1000;140;Spule;3;;;Regal Ä;05.11.2026;\r\n"
        "Polymaker;PLA;Grün;#3A9A6A;;1,24;21,50;1000;140;Spule;1;;532;Regal Ä;;\r\n"
        "Bambu Lab;PLA;Basic Weiß;#FFFFFF;GFA00;;;1000;;Refill;2;;;Schublade;;Bambu Mehrwegspule 2\r\n"
        "eSUN;PETG;Blau;2856a8;;;;1000;;Spule;1;415;;Regal C;;\r\n"
    ).encode("cp1252"))
    v = bestand_import.pruefen(con, csv_ok)
    z = v["zusammenfassung"]
    for r in v["zeilen"]:
        print(f"  Zeile {r['zeile']}: {r['art']:<9} x{r['anzahl']}  {r.get('startgewicht', '')}  {r['aktion']}  {r['fehler']}")
    pruefe("Import-Vorschau ohne Fehler (ANSI, Semikolon, Dezimalkomma)", z["fehler"] == 0, str(z))
    pruefe("Import-Vorschau: 3 neue Filamente, 7 Rollen, 2 Leerspulen",
           z["filamente_neu"] == 3 and z["spulen"] == 7 and z["leerspulen"] == 2, str(z))
    gewogen = [r for r in v["zeilen"] if r.get("gewogen")]
    pruefe("Brutto 532 − Leergewicht 140 = 392 g", any(abs(r["startgewicht"] - 392) < 0.01 for r in gewogen),
           str([r["startgewicht"] for r in gewogen]))
    erg = bestand_import.ausfuehren(con, csv_ok)
    spulen_nachher = con.execute("SELECT COUNT(*) FROM spule").fetchone()[0]
    pruefe("Import: 7 Spulen angelegt (gezählt)", spulen_nachher - spulen_vorher == 7, f"{spulen_vorher} → {spulen_nachher}")
    gruen = con.execute("SELECT COUNT(*) FROM filament WHERE hersteller='Polymaker' AND farbname='Grün'").fetchone()[0]
    pruefe("Gleiches Filament in zwei Zeilen nur einmal angelegt", gruen == 1, str(gruen))
    ls = con.execute("SELECT anzahl FROM leerspulentyp WHERE name='Bambu Mehrwegspule 2'").fetchone()[0]
    pruefe("Leerspulen: 2 importiert, 2 von Refills belegt → 0", ls == 0, str(ls))
    ort = con.execute("SELECT COUNT(*) FROM spule WHERE lagerort='Regal Ä'").fetchone()[0]
    pruefe("Umlaut im Lagerort korrekt (cp1252)", ort == 4, str(ort))
    kauf = con.execute("SELECT kaufdatum FROM spule WHERE lagerort='Regal Ä' AND kaufdatum!='' LIMIT 1").fetchone()[0]
    pruefe("Kaufdatum 05.11.2026 → 2026-11-05", kauf == "2026-11-05", kauf)
    #    fehlerhafte Datei: nichts darf geschrieben werden
    csv_kaputt = TMP / "kaputt.csv"
    csv_kaputt.write_text("Hersteller;Material;Farbcode;Anzahl;Brutto;Leergewicht\r\n"
                          "Test;PLA;#ZZZZZZ;1;;\r\nTest;;#112233;x;;\r\nTest;PLA;#112233;1;100;300\r\n", encoding="utf-8")
    v2 = bestand_import.pruefen(con, csv_kaputt)
    print("  Fehler in kaputt.csv:", [(r["zeile"], r["fehler"]) for r in v2["zeilen"]])
    pruefe("Fehlerhafte Tabelle: Fehler je Zeile erkannt", all(r["fehler"] for r in v2["zeilen"]), str(v2["zusammenfassung"]))
    vorher = con.execute("SELECT COUNT(*) FROM spule").fetchone()[0]
    try:
        bestand_import.ausfuehren(con, csv_kaputt)
        abgelehnt = False
    except logik.Fehler:
        abgelehnt = True
    pruefe("Fehlerhafte Tabelle wird abgelehnt, nichts geschrieben",
           abgelehnt and con.execute("SELECT COUNT(*) FROM spule").fetchone()[0] == vorher)
    # 10. Wiederverwendbare Spulen (Spulentyp bei Art Spule)
    sunlu_typ = logik.leerspulentyp_speichern(con, "SUNLU Spule", 0, 160)
    s_wv = logik.spule_anlegen(con, f_marble, art="Spule", leerspulentyp_id=sunlu_typ)[0]
    anz = lambda: con.execute("SELECT anzahl FROM leerspulentyp WHERE id=?", (sunlu_typ,)).fetchone()[0]
    pruefe("Spule mit Spulentyp: Leerspulen-Bestand bleibt 0", anz() == 0, str(anz()))
    pruefe("Spule mit Spulentyp: Leergewicht vom Typ (160 g)", logik.spule(con, s_wv)["tara"] == 160)
    w2 = logik.wiegen(con, s_wv, 760)
    pruefe("Wiegen 760 g brutto → 600 g netto", abs(w2["netto"] - 600) < 0.01, str(w2))
    logik.als_leer(con, s_wv)
    pruefe("Rolle leer: SUNLU-Spule kommt in den Bestand (1)", anz() == 1, str(anz()))
    s_wv2 = logik.spule_anlegen(con, f_marble)[0]
    logik.spule_aendern(con, s_wv2, {"leerspulentyp_id": sunlu_typ})
    pruefe("Spulentyp nachträglich setzen", logik.spule(con, s_wv2)["leerspulentyp_id"] == sunlu_typ and anz() == 1)
    try:
        logik.spule_aendern(con, s_wv2, {"art": "Refill"})
        art_block = False
    except logik.Fehler:
        art_block = True
    pruefe("Art-Wechsel mit Spulentyp wird abgelehnt", art_block)
    csv_typ = TMP / "spulentyp.csv"
    csv_typ.write_text("Hersteller;Material;Farbcode;Art;Anzahl;Brutto;Leerspule;Leergewicht\r\n"
                       "Test2;PLA;#445566;Spule;2;;Testspule;\r\nTest2;PLA;#445567;Spule;1;380;Testspule;\r\n"
                       ";;;Leerspule;0;;Testspule;180\r\n", encoding="utf-8")
    v4 = bestand_import.pruefen(con, csv_typ)
    pruefe("Import: Spulentyp mit Anzahl 0, später in der Datei definiert", v4["zusammenfassung"]["fehler"] == 0,
           str([(z["zeile"], z["fehler"]) for z in v4["zeilen"] if z["fehler"]]))
    bestand_import.ausfuehren(con, csv_typ)
    t_id, t_anz = con.execute("SELECT id, anzahl FROM leerspulentyp WHERE name='Testspule'").fetchone()
    n_typ = con.execute("SELECT COUNT(*) FROM spule WHERE leerspulentyp_id=?", (t_id,)).fetchone()[0]
    rest_b = con.execute("""SELECT SUM(b.gramm) FROM buchung b JOIN spule s ON s.id=b.spule_id JOIN filament f ON f.id=s.filament_id
                            WHERE f.farbcode='#445567'""").fetchone()[0]
    pruefe("Import: 3 Spulen mit Typ, Bestand 0, Brutto 380 − 180 = 200 g", n_typ == 3 and t_anz == 0 and rest_b == 200,
           f"{n_typ} Spulen, Bestand {t_anz}, Rest {rest_b}")

    # 10b. Leergewichte: alles optional, Vollgewicht je Rolle, Mittel, Papprolle, Wiegen live, Storno
    t_sunlu = logik.leerspulentyp_speichern(con, "SUNLU Testspule", 0, 0)
    f_su = logik.filament_speichern(con, {"hersteller": "SunTest", "material": "PLA", "farbcode": "#808080"})
    r1, r2, r3 = logik.spule_anlegen(con, f_su, anzahl=3, leerspulentyp_id=t_sunlu)
    pruefe("Ohne jede Angabe: Leergewicht 0, als unbekannt markiert",
           logik.spule(con, r3)["tara"] == 0 and logik.spule(con, r3)["tara_quelle"] == "unbekannt", logik.spule(con, r3)["tara_quelle"])
    w = logik.wiegen(con, r3, 1100)          # mit unbekanntem Leergewicht gewogen → netto 1100
    logik.spule_gewichte(con, r1, {"vollgewicht": "1188"})
    s1, s3 = logik.spule(con, r1), logik.spule(con, r3)
    pruefe("Vollgewicht 1188 g → diese Rolle 188 g (aus Vollgewicht)", s1["tara"] == 188 and "Vollgewicht" in s1["tara_quelle"], str(s1["tara"]))
    pruefe("Andere Rolle gleicher Art übernimmt Ø 188 g", s3["tara"] == 188 and s3["tara_quelle"].startswith("Ø 1"), s3["tara_quelle"])
    pruefe("Alte Wiegung wird mit dem neuen Leergewicht neu gerechnet (1100 − 188 = 912 g)", s3["rest"] == 912, str(s3["rest"]))
    logik.spule_gewichte(con, r1, {"vollgewicht": "1.188"})
    pruefe("Vollgewicht „1.188“ (Tausenderpunkt) wird als 1188 g gelesen", logik.spule(con, r1)["vollgewicht"] == 1188)
    logik.spule_gewichte(con, r2, {"vollgewicht": "1196"})
    pruefe("Zwei Vollgewichte → Ø 192 g für die dritte Rolle", logik.spule(con, r3)["tara"] == 192, str(logik.spule(con, r3)["tara"]))
    logik.spule_gewichte(con, r2, {"vollgewicht": ""})
    pruefe("Vollgewicht löschen → wieder 188 g", logik.spule(con, r3)["tara"] == 188)
    try:
        logik.spule_gewichte(con, r1, {"vollgewicht": "900"})
        pruefe("Vollgewicht unter Nenngewicht wird abgelehnt", False)
    except logik.Fehler:
        pruefe("Vollgewicht unter Nenngewicht wird abgelehnt", True)
    # Storno der Wiegung
    wb = [b for b in logik.spule(con, r3)["_buchungen"] if b["typ"] == "wiegen"][0]
    logik.buchung_stornieren(con, wb["id"])
    s3 = logik.spule(con, r3)
    pruefe("Wiegung storniert → Rest wieder 1000 g, Status neu", s3["rest"] == 1000 and s3["status"] == "neu", f"{s3['rest']} {s3['status']}")
    logik.buchung_stornieren(con, wb["id"], rueckgaengig=True)
    pruefe("Storno rückgängig → wieder 912 g", logik.spule(con, r3)["rest"] == 912, str(logik.spule(con, r3)["rest"]))
    # leer gewogen mit Papprolle → Spulentyp und Papprolle gelernt
    logik.als_leer(con, r1, leer_brutto="190", kern_g="40")
    typ = [t for t in logik.leerspulentypen(con) if t["id"] == t_sunlu][0]
    pruefe("Leer 190 g, Papprolle 40 g → Spulentyp 150 g (Ø 1 Messung)", typ["leergewicht"] == 150 and typ["messungen"] == 1, str(typ))
    pruefe("Leere Rolle: Rest 0", logik.spule(con, r1)["rest"] == 0)
    # Refill derselben Marke ohne Spule: Papprolle aus Messung
    rf = logik.spule_anlegen(con, f_su, art="Refill")[0]
    pruefe("Loses Refill: Leergewicht = Papprolle 40 g", logik.spule(con, rf)["tara"] == 40, logik.spule(con, rf)["tara_quelle"])
    logik.kern_messen(con, "suntest", 50)
    pruefe("Papprolle einzeln gewogen (50 g) → Ø 45 g", logik.spule(con, rf)["tara"] == 45, str(logik.spule(con, rf)["tara"]))
    logik.leerspulen_aendern(con, t_sunlu, 1)
    logik.refill_aufsetzen(con, rf, t_sunlu)
    pruefe("Refill auf Spule gesetzt → Spule 150 + Papprolle 45 = 195 g", logik.spule(con, rf)["tara"] == 195,
           f"{logik.spule(con, rf)['tara']} {logik.spule(con, rf)['tara_quelle']}")
    pap = logik.papprollen(con)
    pruefe("Papprollen-Übersicht enthält SunTest", any(h["hersteller"] == "SunTest" and h["wert"] == 45 for h in pap["hersteller"]), str(pap["hersteller"]))
    # Migration alter Messungen „volle Rolle“
    c2 = datenbank.verbinden(TMP / "alt_tara.db")
    c2.execute("DELETE FROM einstellung WHERE schluessel='tara_modell'")
    lt2 = logik.leerspulentyp_speichern(c2, "X", 0, 188)
    f2 = logik.filament_speichern(c2, {"hersteller": "X", "material": "PLA"})
    sp2 = logik.spule_anlegen(c2, f2, leerspulentyp_id=lt2)[0]
    c2.execute("INSERT INTO tara_messung(art, leerspulentyp_id, spule_id, brutto, tara) VALUES ('voll',?,?,1188,188)", (lt2, sp2))
    c2.commit(); c2.close()
    c2 = datenbank.verbinden(TMP / "alt_tara.db")
    s2 = logik.spule(c2, sp2)
    pruefe("Migration: alte Messung wird Vollgewicht der Rolle, Spulentyp-Wert zurückgesetzt",
           s2["vollgewicht"] == 1188 and s2["tara"] == 188 and logik.leerspulentypen(c2)[0]["schaetzung"] == 0, str(s2["tara_quelle"]))
    c2.close()

    # 11. RGB-Eingabe, Druckparameter, AMS-Profil über Basisnamen
    f_rgb = logik.filament_speichern(con, {"hersteller": "RGBTest", "material": "PLA", "farbcode": "rgb(217, 180, 74)",
                                           "duese_min": "200", "duese_max": "220"})
    fr = con.execute("SELECT farbcode, duese_min, duese_max, bett_min FROM filament WHERE id=?", (f_rgb,)).fetchone()
    pruefe("Farbe als RGB eingegeben → #D9B44A, Düse 200–220, Bett leer",
           tuple(fr) == ("#D9B44A", 200.0, 220.0, None), str(tuple(fr)))
    csv_dp = TMP / "druckparameter.csv"
    csv_dp.write_text("Hersteller;Material;AMS-Profil;Düse min;Düse max;Bett min;Bett max;Trocknung °C;Trocknung h;Hinweis\r\n"
                      "RGBTest;PLA;SUNLU Silk PLA+;205;235;50;60;;;Testhinweis\r\nGibtsNicht;PLA;;190;230;;;;;\r\n",
                      encoding="utf-8")
    vdp = bestand_import.druckparameter_pruefen(con, csv_dp)
    pruefe("Druckparameter-Vorschau: 1 Filament, 1 Zeile ohne Treffer",
           vdp["zusammenfassung"]["filamente"] == 1 and vdp["zusammenfassung"]["ohne_treffer"] == 1, str(vdp["zusammenfassung"]))
    bestand_import.druckparameter_ausfuehren(con, csv_dp)
    fr = con.execute("SELECT profilname, duese_min, bett_max, druck_hinweis FROM filament WHERE id=?", (f_rgb,)).fetchone()
    pruefe("Druckparameter übernommen", tuple(fr) == ("SUNLU Silk PLA+", 205.0, 60.0, "Testhinweis"), str(tuple(fr)))
    treffer = logik.passende_filamente(con, {"filament_id": "P0000001", "farbe": "#D9B44A",
                                             "profil": "SUNLU Silk PLA+ @BBL P1S 0.4 nozzle"})
    pruefe("Eigenes Profil (fremde ID) wird über den AMS-Profilnamen erkannt", f_rgb in treffer, str(treffer))
    alt = TMP / "alt.db"
    import sqlite3
    c_alt = sqlite3.connect(alt)
    c_alt.executescript(datenbank.SCHEMA.replace("\n    archiviert INTEGER NOT NULL DEFAULT 0\n);\nCREATE TABLE IF NOT EXISTS leerspulentyp",
                                                 "\n    archiviert INTEGER NOT NULL DEFAULT 0\n);\nCREATE TABLE IF NOT EXISTS leerspulentyp"))
    c_alt.execute("ALTER TABLE filament RENAME TO f_neu")
    c_alt.execute("CREATE TABLE filament (id INTEGER PRIMARY KEY, hersteller TEXT NOT NULL DEFAULT '', material TEXT NOT NULL DEFAULT '', farbname TEXT NOT NULL DEFAULT '', farbcode TEXT NOT NULL DEFAULT '#888888', filament_id TEXT NOT NULL DEFAULT '', profilname TEXT NOT NULL DEFAULT '', dichte REAL NOT NULL DEFAULT 1.24, durchmesser REAL NOT NULL DEFAULT 1.75, preis_kg REAL NOT NULL DEFAULT 0, nenngewicht REAL NOT NULL DEFAULT 1000, leergewicht REAL NOT NULL DEFAULT 0, archiviert INTEGER NOT NULL DEFAULT 0)")
    c_alt.execute("DROP TABLE f_neu")
    c_alt.commit()
    c_alt.close()
    c_mig = datenbank.verbinden(alt)
    spalten = {r["name"] for r in c_mig.execute("PRAGMA table_info(filament)")}
    pruefe("Alte Datenbank wird um die neuen Spalten ergänzt", {"duese_min", "druck_hinweis", "trocknen_h"} <= spalten)
    c_mig.close()

    vorlage = TMP / "vorlage.csv"
    vorlage.write_text(bestand_import.vorlage_text(), encoding="utf-8-sig")
    v3 = bestand_import.pruefen(con, vorlage)
    pruefe("Vorlage selbst ist fehlerfrei importierbar", v3["zusammenfassung"]["fehler"] == 0, str(v3["zusammenfassung"]))
    con.close()

    fehler = [e for e in ERGEBNISSE if not e[1]]
    print(f"\n{len(ERGEBNISSE) - len(fehler)} von {len(ERGEBNISSE)} Prüfungen bestanden.")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
