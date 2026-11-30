"""Bestand aus einer Tabelle (CSV) einlesen.

Eine Zeile = ein Filament (Produkt) und die Anzahl Spulen davon. Gibt es das
Filament schon (gleicher Hersteller, Material, Farbname, Farbcode), wird es
wiederverwendet. Art "Leerspule" legt einen Leerspulentyp an bzw. erhöht
dessen Bestand. Der Import läuft ganz oder gar nicht (eine Transaktion).

Spalten (Kopfzeile, Groß-/Kleinschreibung egal, Reihenfolge egal):
  Hersteller*, Material*, Farbname, Farbcode, Filament-ID, Profilname, Dichte,
  Durchmesser, Preis_kg, Nenngewicht, Leergewicht, Art, Anzahl, Restgewicht,
  Brutto, Lagerort, Kaufdatum, Preis, Leerspule, Notiz

Spalte "Leerspule": bei Art Spule der Typ der mitgekauften, wiederverwendbaren Spule (Bestand
bleibt unverändert, die Spule kommt erst in den Bestand, wenn die Rolle leer ist); bei Art Refill
die Leerspule, auf die das Refill gesetzt ist (wird aus dem Bestand genommen).
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from .logik import Fehler, _farbe

SPALTEN = ["Hersteller", "Material", "Farbname", "Farbcode", "Filament-ID", "Profilname", "Dichte",
           "Durchmesser", "Preis_kg", "Nenngewicht", "Leergewicht", "Art", "Anzahl", "Restgewicht",
           "Brutto", "Lagerort", "Kaufdatum", "Preis", "Leerspule", "Notiz"]
_ALIAS = {
    "hersteller": "Hersteller", "marke": "Hersteller", "vendor": "Hersteller",
    "material": "Material", "typ": "Material",
    "farbname": "Farbname", "farbe": "Farbname",
    "farbcode": "Farbcode", "hex": "Farbcode",
    "filament-id": "Filament-ID", "filament_id": "Filament-ID", "filamentid": "Filament-ID", "id": "Filament-ID",
    "profilname": "Profilname", "profil": "Profilname", "ams-profil": "Profilname", "ams profil": "Profilname",
    "düse min": "Düse min", "duese min": "Düse min", "düse max": "Düse max", "duese max": "Düse max",
    "bett min": "Bett min", "bett max": "Bett max", "trocknung °c": "Trocknung °C", "trocknung c": "Trocknung °C",
    "trocknung h": "Trocknung h", "druckhinweis": "Hinweis", "hinweis": "Hinweis",
    "dichte": "Dichte", "durchmesser": "Durchmesser",
    "preis_kg": "Preis_kg", "preis/kg": "Preis_kg", "€/kg": "Preis_kg", "preis pro kg": "Preis_kg",
    "nenngewicht": "Nenngewicht", "leergewicht": "Leergewicht", "art": "Art", "anzahl": "Anzahl",
    "restgewicht": "Restgewicht", "rest": "Restgewicht", "netto": "Restgewicht",
    "brutto": "Brutto", "bruttogewicht": "Brutto",
    "lagerort": "Lagerort", "ort": "Lagerort", "kaufdatum": "Kaufdatum", "preis": "Preis",
    "leerspule": "Leerspule", "notiz": "Notiz",
}
STANDARD_DICHTE = {"PLA": 1.24, "PLA+": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21,
                   "PA": 1.14, "PC": 1.20, "PVA": 1.23, "PLA-CF": 1.29, "PETG-CF": 1.30}


def vorlage_text() -> str:
    beispiel = [
        ["Bambu Lab", "PLA", "Matte Scarlet Red", "#DE4343", "GFA01", "Bambu PLA Matte @BBL P1S 0.4 nozzle", "1,32",
         "1,75", "15,99", "1000", "", "Spule", "2", "", "", "Regal A", "", "", "Bambu Mehrwegspule",
         "zwei volle Rollen auf wiederverwendbarer Spule"],
        ["SUNLU", "PLA+", "Schwarz", "#000000", "GFSNL04", "", "1,21", "1,75", "18,99", "1000", "160", "Spule", "1",
         "", "612", "Regal B", "", "", "", "angebrochen, gewogen"],
        ["Bambu Lab", "PLA", "Basic Weiß", "#FFFFFF", "GFA00", "", "1,26", "1,75", "", "1000", "", "Refill", "1",
         "", "", "Schublade", "", "", "Bambu Mehrwegspule", "Refill direkt auf Leerspule"],
        ["Bambu Lab", "", "", "", "", "", "", "", "", "", "250", "Leerspule", "3", "", "", "", "", "", "Bambu Mehrwegspule", "leere Mehrwegspulen"],
    ]
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow(SPALTEN)
    w.writerows(beispiel)
    return puffer.getvalue()


def _lesen(pfad: Path) -> list[dict]:
    roh = pfad.read_bytes()
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            text = roh.decode(kodierung)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise Fehler("Datei-Kodierung nicht erkannt (bitte als CSV UTF-8 speichern)")
    erste = text.splitlines()[0] if text.strip() else ""
    trenner = ";" if erste.count(";") >= erste.count(",") else ","
    leser = csv.reader(io.StringIO(text), delimiter=trenner)
    zeilen = [z for z in leser]
    if not zeilen:
        raise Fehler("Die Datei ist leer")
    kopf = [_ALIAS.get(k.strip().lower().rstrip("*").strip(), k.strip()) for k in zeilen[0]]
    if "Hersteller" not in kopf or ("Material" not in kopf and "Art" not in kopf):
        raise Fehler("Kopfzeile nicht erkannt – es fehlen die Spalten Hersteller und Material")
    daten = []
    for nr, z in enumerate(zeilen[1:], start=2):
        if not any(c.strip() for c in z):
            continue
        d = {k: (z[i].strip() if i < len(z) else "") for i, k in enumerate(kopf)}
        d["_zeile"] = nr
        daten.append(d)
    return daten


def _zahl(wert: str, feld: str, fehler: list, standard=None, ganz=False):
    w = (wert or "").strip().replace("€", "").replace("g", "").strip()
    if not w:
        return standard
    w = w.replace(".", "").replace(",", ".") if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", w) else w.replace(",", ".")
    try:
        x = float(w)
    except ValueError:
        fehler.append(f"{feld}: „{wert}“ ist keine Zahl")
        return standard
    if x < 0:
        fehler.append(f"{feld} darf nicht negativ sein")
        return standard
    if ganz:
        if x != int(x):
            fehler.append(f"{feld} muss eine ganze Zahl sein")
        return int(x)
    return x


def _datum(wert: str, fehler: list) -> str:
    w = (wert or "").strip()
    if not w:
        return ""
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", w)
    if m:
        t, mo, j = m.groups()
        j = ("20" + j) if len(j) == 2 else j
        return f"{int(j):04d}-{int(mo):02d}-{int(t):02d}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", w):
        return w
    fehler.append(f"Kaufdatum „{wert}“ nicht erkannt (TT.MM.JJJJ)")
    return ""


DRUCK_SPALTEN = {"Düse min": "duese_min", "Düse max": "duese_max", "Bett min": "bett_min", "Bett max": "bett_max",
                 "Trocknung °C": "trocknen_temp", "Trocknung h": "trocknen_h"}


def _druckparameter(z: dict, fehler: list) -> dict:
    """Optionale Druckparameter einer Zeile; leere Felder werden weggelassen (bleiben unverändert)."""
    out = {}
    for spalte, feld in DRUCK_SPALTEN.items():
        if (z.get(spalte) or "").strip():
            w = (z.get(spalte) or "").replace("°C", "").replace("°", "").strip()
            out[feld] = _zahl(w, spalte, fehler, None)
    if (z.get("Hinweis") or "").strip():
        out["druck_hinweis"] = z["Hinweis"].strip()
    for a, b, name in (("duese_min", "duese_max", "Düse"), ("bett_min", "bett_max", "Bett")):
        if out.get(a) is not None and out.get(b) is not None and out[a] > out[b]:
            fehler.append(f"{name}: Minimum größer als Maximum")
    return out


def _schluessel(hersteller, material, farbname, farbcode) -> tuple:
    return (hersteller.strip().lower(), material.strip().lower(), farbname.strip().lower(), farbcode.upper())


def pruefen(con, pfad: str | Path) -> dict:
    """Liest die Tabelle und liefert eine Vorschau mit Fehlern je Zeile. Schreibt nichts."""
    pfad = Path(pfad)
    if not pfad.is_file():
        raise Fehler("Datei nicht gefunden")
    zeilen = _lesen(pfad)
    vorhanden = {}
    for r in con.execute("SELECT id, hersteller, material, farbname, farbcode FROM filament WHERE archiviert=0"):
        vorhanden[_schluessel(r["hersteller"], r["material"], r["farbname"], r["farbcode"])] = r["id"]
    typen = {r["name"].strip().lower(): dict(r) for r in con.execute("SELECT * FROM leerspulentyp")}
    neue_typen: dict[str, dict] = {}
    plan = []
    # Leerspulen-Zeilen zuerst, damit Spulen/Refills darunter auf sie verweisen können
    zeilen = sorted(zeilen, key=lambda z: (z.get("Art") or "").strip().lower() != "leerspule")
    for z in zeilen:
        fehler: list[str] = []
        art = (z.get("Art") or "Spule").strip().capitalize() or "Spule"
        if art not in ("Spule", "Refill", "Leerspule"):
            fehler.append(f"Art „{z.get('Art')}“ unbekannt (Spule, Refill oder Leerspule)")
            art = "Spule"
        anzahl = _zahl(z.get("Anzahl", ""), "Anzahl", fehler, 1, ganz=True)
        minimum = 0 if art == "Leerspule" else 1
        if anzahl is not None and (anzahl < minimum or anzahl > 200):
            fehler.append(f"Anzahl muss zwischen {minimum} und 200 liegen")
        leergewicht = _zahl(z.get("Leergewicht", ""), "Leergewicht", fehler, 0.0)
        eintrag = {"zeile": z["_zeile"], "art": art, "anzahl": anzahl, "fehler": fehler, "notiz": z.get("Notiz", "")}

        if art == "Leerspule":
            name = (z.get("Leerspule") or "").strip() or " ".join(x for x in (z.get("Hersteller", ""), "Leerspule") if x).strip()
            eintrag.update({"leerspule": name, "leergewicht": leergewicht,
                            "aktion": "Leerspulen erhöhen" if name.lower() in typen or name.lower() in neue_typen else "Leerspulentyp neu"})
            neue_typen.setdefault(name.lower(), {"name": name, "leergewicht": leergewicht, "anzahl": 0})
            neue_typen[name.lower()]["anzahl"] += anzahl or 0
            plan.append(eintrag)
            continue

        hersteller = (z.get("Hersteller") or "").strip()
        material = (z.get("Material") or "").strip()
        if not hersteller:
            fehler.append("Hersteller fehlt")
        if not material:
            fehler.append("Material fehlt")
        farbcode = _farbe(z.get("Farbcode", "")) or "#888888"
        if not re.fullmatch(r"#[0-9A-F]{6}", farbcode):
            fehler.append(f"Farbcode „{z.get('Farbcode')}“ ungültig (Format #RRGGBB)")
            farbcode = "#888888"
        dichte = _zahl(z.get("Dichte", ""), "Dichte", fehler, None)
        if dichte is None:
            dichte = STANDARD_DICHTE.get(material.upper(), 1.24)
        if dichte <= 0 or dichte > 3:
            fehler.append("Dichte unplausibel (g/cm³, z. B. 1,24)")
        durchmesser = _zahl(z.get("Durchmesser", ""), "Durchmesser", fehler, 1.75)
        nenn = _zahl(z.get("Nenngewicht", ""), "Nenngewicht", fehler, 1000.0)
        rest = _zahl(z.get("Restgewicht", ""), "Restgewicht", fehler, None)
        brutto = _zahl(z.get("Brutto", ""), "Brutto", fehler, None)
        leerspule = (z.get("Leerspule") or "").strip()
        tara = leergewicht if art == "Spule" else 0.0
        if leerspule:
            t = typen.get(leerspule.lower()) or neue_typen.get(leerspule.lower())
            tara = t["leergewicht"] if t else 0.0
        if rest is not None and brutto is not None:
            fehler.append("Bitte entweder Restgewicht oder Brutto angeben, nicht beides")
        if brutto is not None:
            if art == "Spule" and not tara:
                fehler.append("Brutto angegeben, aber kein Leergewicht – Restgewicht lässt sich nicht berechnen")
            rest = round(brutto - tara, 1)
            if rest < 0:
                fehler.append(f"Brutto ({brutto:g} g) kleiner als Leergewicht ({tara:g} g)")
        start = nenn if rest is None else rest
        if nenn and start > nenn * 1.2:
            fehler.append(f"Restgewicht {start:g} g größer als Nenngewicht {nenn:g} g")
        if leerspule and leerspule.lower() not in typen and leerspule.lower() not in neue_typen:
            fehler.append(f"Spulentyp „{leerspule}“ unbekannt – als eigene Zeile mit Art „Leerspule“ anlegen "
                          f"(Anzahl = leere Spulen im Bestand, auch 0)")
        fid_alt = vorhanden.get(_schluessel(hersteller, material, z.get("Farbname", ""), farbcode))
        eintrag.update({
            "filament": {
                "hersteller": hersteller, "material": material, "farbname": (z.get("Farbname") or "").strip(),
                "farbcode": farbcode, "filament_id": (z.get("Filament-ID") or "").strip(),
                "profilname": (z.get("Profilname") or "").strip(), "dichte": dichte, "durchmesser": durchmesser,
                "preis_kg": _zahl(z.get("Preis_kg", ""), "Preis_kg", fehler, 0.0), "nenngewicht": nenn,
                "leergewicht": leergewicht,
                **_druckparameter(z, fehler),
            },
            "filament_vorhanden": fid_alt,
            "startgewicht": start,
            "gewogen": brutto is not None or rest is not None,
            "lagerort": (z.get("Lagerort") or "").strip(),
            "kaufdatum": _datum(z.get("Kaufdatum", ""), fehler),
            "preis": _zahl(z.get("Preis", ""), "Preis", fehler, 0.0),
            "leerspule": leerspule,
            "aktion": "Filament vorhanden" if fid_alt else "Filament neu",
        })
        plan.append(eintrag)

    # Leerspulen-Bedarf der Refills prüfen
    bedarf: dict[str, int] = {}
    for e in plan:
        if e["art"] == "Refill" and e.get("leerspule") and not e["fehler"]:
            bedarf[e["leerspule"].lower()] = bedarf.get(e["leerspule"].lower(), 0) + (e["anzahl"] or 0)
    for name, n in bedarf.items():
        verfuegbar = typen.get(name, {}).get("anzahl", 0) + neue_typen.get(name, {}).get("anzahl", 0)
        if n > verfuegbar:
            for e in plan:
                if e["art"] == "Refill" and e.get("leerspule", "").lower() == name:
                    e["fehler"].append(f"Nicht genug Leerspulen „{e['leerspule']}“: {n} gebraucht, {verfuegbar} vorhanden")

    # neue Filamente zählen (gleiches neues Produkt in mehreren Zeilen nur einmal)
    neue = {_schluessel(e["filament"]["hersteller"], e["filament"]["material"], e["filament"]["farbname"],
                        e["filament"]["farbcode"]) for e in plan if e.get("filament") and not e["filament_vorhanden"]}
    spulen = sum(e["anzahl"] or 0 for e in plan if e["art"] in ("Spule", "Refill"))
    fehler_gesamt = sum(len(e["fehler"]) for e in plan)
    return {
        "zeilen": plan,
        "zusammenfassung": {
            "zeilen": len(plan), "filamente_neu": len(neue), "spulen": spulen,
            "gramm": round(sum((e.get("startgewicht") or 0) * (e["anzahl"] or 0) for e in plan if e.get("filament")), 1),
            "leerspulen": sum(e["anzahl"] or 0 for e in plan if e["art"] == "Leerspule"),
            "fehler": fehler_gesamt,
        },
    }


def ausfuehren(con, pfad: str | Path) -> dict:
    """Prüft erneut und importiert alles in einer Transaktion. Bei Fehlern wird nichts geschrieben."""
    vorschau = pruefen(con, pfad)
    if vorschau["zusammenfassung"]["fehler"]:
        raise Fehler(f"Die Tabelle hat noch {vorschau['zusammenfassung']['fehler']} Fehler – bitte erst korrigieren")
    neu_filamente: dict[tuple, int] = {}
    spulen_ids = []
    erste_nr = None
    try:
        # 1. Leerspulentypen
        for e in vorschau["zeilen"]:
            if e["art"] != "Leerspule":
                continue
            r = con.execute("SELECT id FROM leerspulentyp WHERE LOWER(name)=?", (e["leerspule"].lower(),)).fetchone()
            if r:
                con.execute("UPDATE leerspulentyp SET anzahl=anzahl+? WHERE id=?", (e["anzahl"], r["id"]))
                if e["leergewicht"]:
                    con.execute("UPDATE leerspulentyp SET leergewicht=? WHERE id=? AND leergewicht=0", (e["leergewicht"], r["id"]))
            else:
                con.execute("INSERT INTO leerspulentyp(name, anzahl, leergewicht) VALUES (?,?,?)",
                            (e["leerspule"], e["anzahl"], e["leergewicht"] or 0))
        # 2. Filamente und Spulen
        nummer = con.execute("SELECT COALESCE(MAX(nummer),0) AS n FROM spule").fetchone()["n"]
        for e in vorschau["zeilen"]:
            if e["art"] == "Leerspule":
                continue
            f = e["filament"]
            k = _schluessel(f["hersteller"], f["material"], f["farbname"], f["farbcode"])
            fid = e["filament_vorhanden"] or neu_filamente.get(k)
            if not fid:
                cur = con.execute(
                    f"INSERT INTO filament({', '.join(f)}) VALUES ({', '.join('?' * len(f))})", tuple(f.values()))
                fid = cur.lastrowid
                neu_filamente[k] = fid
            typ_id = None
            if e["leerspule"]:
                typ_id = con.execute("SELECT id FROM leerspulentyp WHERE LOWER(name)=?",
                                     (e["leerspule"].lower(),)).fetchone()["id"]
            for _ in range(e["anzahl"]):
                nummer += 1
                erste_nr = erste_nr or nummer
                status = "angebrochen" if e["gewogen"] and e["startgewicht"] < f["nenngewicht"] * 0.98 else "neu"
                cur = con.execute(
                    """INSERT INTO spule(nummer, filament_id, art, status, leerspulentyp_id, lagerort, kaufdatum, preis)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (nummer, fid, e["art"], status, typ_id, e["lagerort"], e["kaufdatum"], e["preis"] or 0))
                sid = cur.lastrowid
                notiz = "Startbestand (Import" + (", gewogen" if e["gewogen"] else "") + ")"
                con.execute("INSERT INTO buchung(spule_id, typ, gramm, notiz) VALUES (?,?,?,?)",
                            (sid, "start", e["startgewicht"], notiz))
                if typ_id and e["art"] == "Refill":
                    con.execute("UPDATE leerspulentyp SET anzahl=anzahl-1 WHERE id=?", (typ_id,))
                spulen_ids.append(sid)
        con.commit()
    except Exception:
        con.rollback()
        raise
    return {"filamente_neu": len(neu_filamente), "spulen": len(spulen_ids),
            "nummern": [erste_nr, nummer] if spulen_ids else []}


# --------------------------------------------------------------------------
# Druckparameter je Hersteller + Material (ändert Bestand und Farben nicht)
# --------------------------------------------------------------------------

def druckparameter_pruefen(con, pfad: str | Path) -> dict:
    pfad = Path(pfad)
    if not pfad.is_file():
        raise Fehler("Datei nicht gefunden")
    zeilen = _lesen(pfad)
    plan = []
    for z in zeilen:
        fehler: list[str] = []
        hersteller = (z.get("Hersteller") or "").strip()
        material = (z.get("Material") or "").strip()
        if not hersteller or not material:
            fehler.append("Hersteller und Material sind Pflichtfelder")
        werte = _druckparameter(z, fehler)
        if (z.get("Profilname") or "").strip():
            werte["profilname"] = z["Profilname"].strip()
        treffer = [dict(r) for r in con.execute(
            """SELECT id, farbname, farbcode FROM filament WHERE archiviert=0
               AND LOWER(TRIM(hersteller))=LOWER(?) AND LOWER(TRIM(material))=LOWER(?)""", (hersteller, material))]
        plan.append({"zeile": z["_zeile"], "hersteller": hersteller, "material": material, "werte": werte,
                     "treffer": len(treffer), "farben": [t["farbcode"] for t in treffer][:12], "fehler": fehler})
    return {"zeilen": plan, "zusammenfassung": {
        "zeilen": len(plan),
        "filamente": sum(p["treffer"] for p in plan if not p["fehler"]),
        "ohne_treffer": sum(1 for p in plan if p["treffer"] == 0 and not p["fehler"]),
        "fehler": sum(len(p["fehler"]) for p in plan)}}


def druckparameter_ausfuehren(con, pfad: str | Path) -> dict:
    v = druckparameter_pruefen(con, pfad)
    if v["zusammenfassung"]["fehler"]:
        raise Fehler(f"Die Tabelle hat noch {v['zusammenfassung']['fehler']} Fehler – bitte erst korrigieren")
    geaendert = 0
    try:
        for p in v["zeilen"]:
            if not p["treffer"] or not p["werte"]:
                continue
            sets = ", ".join(f"{k}=?" for k in p["werte"])
            cur = con.execute(
                f"""UPDATE filament SET {sets} WHERE archiviert=0
                    AND LOWER(TRIM(hersteller))=LOWER(?) AND LOWER(TRIM(material))=LOWER(?)""",
                (*p["werte"].values(), p["hersteller"], p["material"]))
            geaendert += cur.rowcount
        con.commit()
    except Exception:
        con.rollback()
        raise
    return {"filamente": geaendert}
