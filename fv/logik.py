"""Fachlogik: Bestand, Kandidaten, Buchungen, AMS-Abgleich, Auswertung."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta

from . import datenbank as dbm
from .gcode_parser import meter_zu_gramm


class Fehler(Exception):
    """Fachlicher Fehler mit einer Meldung für die Oberfläche."""


def _jetzt() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _dict(row) -> dict | None:
    return dict(row) if row is not None else None


def _farbe(f: str) -> str:
    """Normalisiert einen Farbwert auf #RRGGBB. Akzeptiert auch RGB: "217,180,74", "217 180 74", "rgb(217, 180, 74)"."""
    f = (f or "").strip()
    zahlen = re.fullmatch(r"(?:rgb\s*\(\s*)?(\d{1,3})\s*[,; ]\s*(\d{1,3})\s*[,; ]\s*(\d{1,3})\s*\)?", f, re.I)
    if zahlen:
        r, g, b = (int(x) for x in zahlen.groups())
        if max(r, g, b) <= 255:
            return f"#{r:02X}{g:02X}{b:02X}"
    f = f.upper()
    if f and not f.startswith("#"):
        f = "#" + f
    # #RRGGBBAA -> #RRGGBB
    if len(f) == 9:
        f = f[:7]
    return f


# --------------------------------------------------------------------------
# Spulen und Bestand
# --------------------------------------------------------------------------

def gramm_zahl(wert) -> float:
    """Gewichtsangabe lesen: „1188“, „1.188“ (Tausenderpunkt), „1188,5“, „1.188,5“, „1188.5“."""
    w = str(wert).strip().replace(" ", "").replace("\u00a0", "").lower().removesuffix("g").strip()
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", w):
        w = w.replace(".", "").replace(",", ".")
    else:
        w = w.replace(",", ".")
    return float(w)


def _mittel(werte: list[float]) -> tuple[float | None, float | None]:
    if not werte:
        return None, None
    m = sum(werte) / len(werte)
    sd = (sum((w - m) ** 2 for w in werte) / (len(werte) - 1)) ** 0.5 if len(werte) > 1 else None
    return round(m, 1), (round(sd, 1) if sd is not None else None)


class Leergewichte:
    """Berechnet das Leergewicht (Tara) jeder Rolle aus allem, was bekannt ist – nichts davon ist Pflicht.

    Tara = wiederverwendbare Spule (Spulentyp) + Wegwerfteil (Papprolle bzw. Einwegspule) + Überfüllung.
    Reihenfolge je Rolle:
      1. leer gewogen (exakt)
      2. Vollgewicht beim Auspacken − Nenngewicht
      3. Ø der Rollen gleicher Art (Hersteller + Spulentyp + Spule/Refill), die selbst gewogen wurden
      4. Spulentyp (Ø Messungen, sonst Schätzung) + Papprolle (Ø des Herstellers)
      Einwegspule ohne Typ: Ø gleicher Hersteller, sonst Leergewicht beim Filament.
    """

    def __init__(self, con):
        self.con = con
        self.rollen = {r["id"]: dict(r) for r in con.execute(
            """SELECT s.id, s.nummer, s.art, s.status, s.leerspulentyp_id, s.vollgewicht, s.voll_mit_spule,
                      s.leer_brutto, s.leer_mit_spule, s.kern_g, f.hersteller, f.nenngewicht, f.leergewicht AS f_leer
               FROM spule s JOIN filament f ON f.id=s.filament_id""")}
        self.typen = {r["id"]: dict(r) for r in con.execute("SELECT * FROM leerspulentyp")}
        self.typ_messungen = {}
        for r in con.execute("SELECT leerspulentyp_id, tara FROM tara_messung WHERE art='leer'"):
            self.typ_messungen.setdefault(r["leerspulentyp_id"], []).append(r["tara"])
        self.kern_messungen = {}
        for r in con.execute("SELECT hersteller, gewicht FROM kern_messung"):
            self.kern_messungen.setdefault(r["hersteller"].strip().lower(), []).append(r["gewicht"])
        self._spule_cache, self._kern_cache = {}, {}

    @staticmethod
    def _hat_kern(r) -> bool:
        return bool(r["leerspulentyp_id"]) or r["art"] == "Refill"

    def spulentyp(self, typ_id) -> dict:
        """Gewicht der leeren wiederverwendbaren Spule."""
        if not typ_id:
            return {"wert": 0.0, "quelle": "", "n": 0, "streuung": None, "bekannt": True}
        if typ_id in self._spule_cache:
            return self._spule_cache[typ_id]
        werte = list(self.typ_messungen.get(typ_id, []))
        for r in self.rollen.values():
            if r["leerspulentyp_id"] == typ_id and r["leer_brutto"] is not None and r["leer_mit_spule"] \
                    and r["kern_g"] is not None:
                werte.append(r["leer_brutto"] - r["kern_g"])
        m, sd = _mittel(werte)
        t = self.typen.get(typ_id) or {}
        if m is not None:
            erg = {"wert": m, "quelle": f"Ø {len(werte)} Messung{'en' if len(werte) != 1 else ''}", "n": len(werte),
                   "streuung": sd, "bekannt": True}
        elif t.get("leergewicht"):
            erg = {"wert": float(t["leergewicht"]), "quelle": "Schätzung", "n": 0, "streuung": None, "bekannt": True}
        else:
            erg = {"wert": 0.0, "quelle": "unbekannt", "n": 0, "streuung": None, "bekannt": False}
        self._spule_cache[typ_id] = erg
        return erg

    def kern(self, hersteller: str) -> dict:
        """Papprolle eines Herstellers: direkt gewogen, sonst aus Vollgewichten abgeleitet."""
        h = (hersteller or "").strip().lower()
        if h in self._kern_cache:
            return self._kern_cache[h]
        direkt = list(self.kern_messungen.get(h, []))
        abgeleitet = []
        for r in self.rollen.values():
            if r["hersteller"].strip().lower() != h or not self._hat_kern(r):
                continue
            if r["kern_g"] is not None:
                direkt.append(r["kern_g"])
            elif r["leer_brutto"] is not None and not (r["leer_mit_spule"] and r["leerspulentyp_id"]):
                direkt.append(r["leer_brutto"])          # Refill leer ohne Spule gewogen = Papprolle
            if r["vollgewicht"] is not None:
                spule = self.spulentyp(r["leerspulentyp_id"]) if (r["voll_mit_spule"] and r["leerspulentyp_id"]) else None
                if spule is None:
                    abgeleitet.append(r["vollgewicht"] - r["nenngewicht"])
                elif spule["bekannt"]:
                    abgeleitet.append(r["vollgewicht"] - r["nenngewicht"] - spule["wert"])
        if direkt:
            m, _ = _mittel(direkt)
            erg = {"wert": m, "quelle": f"Papprolle Ø {len(direkt)}× gewogen"}
        elif abgeleitet:
            m, _ = _mittel(abgeleitet)
            erg = {"wert": max(m, 0.0), "quelle": f"Papprolle aus {len(abgeleitet)} Vollgewicht{'en' if len(abgeleitet) != 1 else ''}"}
        else:
            erg = {"wert": 0.0, "quelle": ""}
        self._kern_cache[h] = erg
        return erg

    def _gesamt(self, r, gewogen: float, mit_spule: bool) -> float:
        """Gemessenes Leergewicht auf den aktuellen Zustand (Refill auf/ohne Spule) umrechnen."""
        if r["art"] != "Refill":
            return gewogen                      # Spule gehört fest zur Rolle
        if r["leerspulentyp_id"] and not mit_spule:
            return gewogen + self.spulentyp(r["leerspulentyp_id"])["wert"]
        return gewogen

    def eigene(self, r) -> tuple[float, str] | None:
        if r["leer_brutto"] is not None:
            return self._gesamt(r, r["leer_brutto"], r["leer_mit_spule"]), "leer gewogen"
        if r["vollgewicht"] is not None:
            return self._gesamt(r, r["vollgewicht"] - r["nenngewicht"], r["voll_mit_spule"]), "aus Vollgewicht dieser Rolle"
        return None

    def tara(self, spule_id: int) -> dict:
        r = self.rollen[spule_id]
        e = self.eigene(r)
        if e:
            return {"wert": round(max(e[0], 0.0), 1), "quelle": e[1], "geschaetzt": False}
        h = r["hersteller"].strip().lower()
        gleiche = []
        for o in self.rollen.values():
            if o["id"] == spule_id or o["hersteller"].strip().lower() != h or o["art"] != r["art"] \
                    or o["leerspulentyp_id"] != r["leerspulentyp_id"]:
                continue
            oe = self.eigene(o)
            if oe:
                gleiche.append(oe[0])
        if gleiche:
            m, sd = _mittel(gleiche)
            return {"wert": m, "geschaetzt": True,
                    "quelle": f"Ø {len(gleiche)} gewogene {r['hersteller']}-Rolle{'n' if len(gleiche) != 1 else ''}"
                              + (f" (± {sd:g} g)" if sd else "")}
        if not self._hat_kern(r):   # Einwegspule
            if r["f_leer"]:
                return {"wert": float(r["f_leer"]), "quelle": "Angabe beim Filament", "geschaetzt": True}
            return {"wert": 0.0, "quelle": "unbekannt", "geschaetzt": True}
        sp = self.spulentyp(r["leerspulentyp_id"])
        k = self.kern(r["hersteller"])
        teile = []
        if r["leerspulentyp_id"]:
            teile.append(f"Spule {sp['quelle']}")
        if k["quelle"]:
            teile.append(k["quelle"])
        wert = sp["wert"] + k["wert"]
        if not teile or (not sp["bekannt"] and not k["quelle"]):
            return {"wert": round(wert, 1), "quelle": "unbekannt" if r["leerspulentyp_id"] else "keine Spule",
                    "geschaetzt": bool(r["leerspulentyp_id"])}
        return {"wert": round(wert, 1), "quelle": " + ".join(teile), "geschaetzt": True}


def _verlaeufe(con, lg: "Leergewichte", spulen_ids=None) -> dict:
    """Spielt die Buchungen jeder Rolle ab. Wiegungen rechnen mit dem aktuellen Leergewicht,
    damit ein später genauer bekanntes Leergewicht auch alte Wiegungen korrigiert."""
    sql = "SELECT * FROM buchung"
    arg = ()
    if spulen_ids is not None:
        ids = list(spulen_ids)
        if not ids:
            return {}
        sql += f" WHERE spule_id IN ({','.join('?' * len(ids))})"
        arg = tuple(ids)
    sql += " ORDER BY spule_id, datum, id"
    out, tara_cache = {}, {}
    for b in con.execute(sql, arg):
        sid = b["spule_id"]
        v = out.setdefault(sid, {"rest": 0.0, "buchungen": []})
        d = dict(b)
        if d["typ"] == "wiegen" and d["brutto"] is not None and sid not in tara_cache:
            tara_cache[sid] = lg.tara(sid)["wert"]
        if d.get("storniert"):
            d["wirkung"] = 0.0
            if d["typ"] == "wiegen" and d["brutto"] is not None:
                d.update(netto=round(d["brutto"] - tara_cache[sid], 2), tara_jetzt=tara_cache[sid])
        elif d["typ"] == "wiegen" and d["brutto"] is not None:
            netto = round(d["brutto"] - tara_cache[sid], 2)
            d.update(netto=netto, berechnet=round(v["rest"], 2), abweichung=round(netto - v["rest"], 2),
                     tara_jetzt=tara_cache[sid])
            d["wirkung"] = d["abweichung"]
            v["rest"] = netto
        else:
            d["wirkung"] = d["gramm"]
            v["rest"] += d["gramm"]
        v["buchungen"].append(d)
    for sid, v in out.items():
        if lg.rollen.get(sid, {}).get("status") == "leer":
            v["rest"] = 0.0
        v["rest"] = round(v["rest"], 2)
    return out


def rest(con, spule_id: int) -> float:
    lg = Leergewichte(con)
    return _verlaeufe(con, lg, [spule_id]).get(spule_id, {"rest": 0.0})["rest"]


def tara(con, spule: dict) -> float:
    return Leergewichte(con).tara(spule["id"])["wert"]


_SPULEN_SQL = """
SELECT s.*, f.hersteller, f.material, f.farbname, f.farbcode, f.filament_id AS bbl_id,
       f.profilname, f.dichte, f.durchmesser, f.preis_kg, f.nenngewicht, f.leergewicht,
       f.duese_min, f.duese_max, f.bett_min, f.bett_max, f.trocknen_temp, f.trocknen_h, f.druck_hinweis,
       (SELECT sl.schluessel FROM slot sl WHERE sl.spule_id=s.id) AS slot,
       lt.name AS leerspulentyp_name
FROM spule s JOIN filament f ON f.id=s.filament_id
LEFT JOIN leerspulentyp lt ON lt.id=s.leerspulentyp_id
"""


def _anreichern(d: dict, lg: Leergewichte, verlauf: dict) -> dict:
    t = lg.tara(d["id"])
    d["tara"], d["tara_quelle"], d["tara_geschaetzt"] = t["wert"], t["quelle"], t["geschaetzt"]
    d["rest"] = verlauf.get(d["id"], {"rest": 0.0})["rest"]
    return d


def spule(con, spule_id: int) -> dict:
    r = con.execute(_SPULEN_SQL + " WHERE s.id=?", (spule_id,)).fetchone()
    if not r:
        raise Fehler(f"Spule {spule_id} nicht gefunden")
    lg = Leergewichte(con)
    v = _verlaeufe(con, lg, [spule_id])
    d = _anreichern(dict(r), lg, v)
    d["_buchungen"] = list(reversed(v.get(spule_id, {"buchungen": []})["buchungen"]))
    return d


def spulen(con, inkl_leer: bool = False, inkl_archiv: bool = False) -> list[dict]:
    bed = []
    if not inkl_leer:
        bed.append("s.status != 'leer'")
    if not inkl_archiv:
        bed.append("s.archiviert = 0")
    sql = _SPULEN_SQL + (" WHERE " + " AND ".join(bed) if bed else "") + " ORDER BY s.nummer"
    rows = [dict(r) for r in con.execute(sql)]
    lg = Leergewichte(con)
    v = _verlaeufe(con, lg, [r["id"] for r in rows])
    return [_anreichern(r, lg, v) for r in rows]


def naechste_nummer(con) -> int:
    r = con.execute("SELECT COALESCE(MAX(nummer),0)+1 AS n FROM spule").fetchone()
    return r["n"]


def spule_anlegen(con, filament_id: int, anzahl: int = 1, art: str = "Spule", lagerort: str = "",
                  kaufdatum: str = "", preis: float = 0.0, startgewicht: float | None = None,
                  leerspulentyp_id: int | None = None) -> list[int]:
    f = con.execute("SELECT * FROM filament WHERE id=?", (filament_id,)).fetchone()
    if not f:
        raise Fehler("Filament nicht gefunden")
    anzahl = int(anzahl)
    if anzahl < 1 or anzahl > 100:
        raise Fehler("Anzahl muss zwischen 1 und 100 liegen")
    if art not in ("Spule", "Refill"):
        raise Fehler("Art muss Spule oder Refill sein")
    start = float(f["nenngewicht"] if startgewicht in (None, "") else startgewicht)
    if start < 0:
        raise Fehler("Startgewicht darf nicht negativ sein")
    if preis not in (None, "") and float(preis) < 0:
        raise Fehler("Preis darf nicht negativ sein")
    if leerspulentyp_id:
        # Refill: Leerspule wird aus dem Bestand genommen. Spule: mitgekaufte, wiederverwendbare Spule
        # dieses Typs – der Leerspulen-Bestand ändert sich erst, wenn die Rolle leer ist.
        t = con.execute("SELECT anzahl FROM leerspulentyp WHERE id=?", (leerspulentyp_id,)).fetchone()
        if not t:
            raise Fehler("Spulentyp nicht gefunden")
        if art == "Refill" and t["anzahl"] < anzahl:
            raise Fehler("Nicht genug Leerspulen dieses Typs im Bestand")
    ids = []
    for _ in range(anzahl):
        nr = naechste_nummer(con)
        cur = con.execute(
            "INSERT INTO spule(nummer, filament_id, art, lagerort, kaufdatum, preis, leerspulentyp_id) VALUES (?,?,?,?,?,?,?)",
            (nr, filament_id, art, lagerort or "", kaufdatum or "", float(preis or 0), leerspulentyp_id or None))
        sid = cur.lastrowid
        con.execute("INSERT INTO buchung(spule_id, typ, gramm, notiz) VALUES (?,?,?,?)",
                    (sid, "start", start, "Startbestand"))
        if leerspulentyp_id and art == "Refill":
            con.execute("UPDATE leerspulentyp SET anzahl=anzahl-1 WHERE id=?", (leerspulentyp_id,))
        ids.append(sid)
    con.commit()
    return ids


def spule_aendern(con, spule_id: int, werte: dict) -> None:
    erlaubt = {"lagerort", "kaufdatum", "preis", "filament_id", "art", "leerspulentyp_id"}
    s = spule(con, spule_id)
    felder = {k: v for k, v in werte.items() if k in erlaubt}
    if "preis" in felder:
        felder["preis"] = float(felder["preis"] or 0)
        if felder["preis"] < 0:
            raise Fehler("Preis darf nicht negativ sein")
    if "art" in felder:
        if felder["art"] not in ("Spule", "Refill"):
            raise Fehler("Art muss Spule oder Refill sein")
        if felder["art"] != s["art"] and s["leerspulentyp_id"]:
            raise Fehler("Erst den Spulentyp entfernen (bzw. das Refill abnehmen), dann die Art ändern")
    if "filament_id" in felder:
        if not con.execute("SELECT 1 FROM filament WHERE id=?", (felder["filament_id"],)).fetchone():
            raise Fehler("Filament nicht gefunden")
    if "leerspulentyp_id" in felder:
        neu = int(felder["leerspulentyp_id"]) if felder["leerspulentyp_id"] else None
        if neu == s["leerspulentyp_id"]:
            del felder["leerspulentyp_id"]
        elif s["art"] == "Refill":
            raise Fehler("Bei Refills bitte „Auf Leerspule setzen“ bzw. „Abnehmen“ verwenden")
        else:
            if neu and not con.execute("SELECT 1 FROM leerspulentyp WHERE id=?", (neu,)).fetchone():
                raise Fehler("Spulentyp nicht gefunden")
            felder["leerspulentyp_id"] = neu
    if not felder:
        return
    sets = ", ".join(f"{k}=?" for k in felder)
    con.execute(f"UPDATE spule SET {sets} WHERE id=?", (*felder.values(), spule_id))
    con.commit()


def spule_entfernen(con, spule_id: int) -> str:
    """Löscht eine Spule nur, wenn sie außer dem Startbestand keine Buchungen hat; sonst archivieren."""
    s = spule(con, spule_id)
    n = con.execute("SELECT COUNT(*) AS n FROM buchung WHERE spule_id=? AND typ!='start'", (spule_id,)).fetchone()["n"]
    con.execute("UPDATE slot SET spule_id=NULL WHERE spule_id=?", (spule_id,))
    if n == 0:
        if s["leerspulentyp_id"] and s["art"] == "Refill":
            con.execute("UPDATE leerspulentyp SET anzahl=anzahl+1 WHERE id=?", (s["leerspulentyp_id"],))
        con.execute("DELETE FROM buchung WHERE spule_id=?", (spule_id,))
        con.execute("DELETE FROM spule WHERE id=?", (spule_id,))
        con.commit()
        return "geloescht"
    con.execute("UPDATE spule SET archiviert=1 WHERE id=?", (spule_id,))
    con.commit()
    return "archiviert"


def _status_nach_verbrauch(con, spule_id: int) -> None:
    con.execute("UPDATE spule SET status='angebrochen' WHERE id=? AND status='neu'", (spule_id,))


def als_leer(con, spule_id: int, leerspule_zurueck_typ_id: int | None = None,
             leer_brutto=None, kern_g=None, leer_mit_spule=None) -> dict:
    s = spule(con, spule_id)
    if leer_brutto not in (None, "") or kern_g not in (None, ""):
        spule_gewichte(con, spule_id, {"leer_brutto": leer_brutto, "kern_g": kern_g,
                                       "leer_mit_spule": leer_mit_spule}, commit=False)
    if s["status"] == "leer":
        raise Fehler("Spule ist bereits leer")
    r = s["rest"]
    if abs(r) > 0.005:
        con.execute("INSERT INTO buchung(spule_id, typ, gramm, notiz) VALUES (?,?,?,?)",
                    (spule_id, "korrektur", -r, "Als leer markiert"))
    con.execute("UPDATE spule SET status='leer' WHERE id=?", (spule_id,))
    con.execute("UPDATE slot SET spule_id=NULL WHERE spule_id=?", (spule_id,))
    zurueck = None
    if s["leerspulentyp_id"]:
        zurueck = s["leerspulentyp_id"]
    elif leerspule_zurueck_typ_id:
        zurueck = int(leerspule_zurueck_typ_id)
    if zurueck:
        con.execute("UPDATE leerspulentyp SET anzahl=anzahl+1 WHERE id=?", (zurueck,))
    con.commit()
    return {"ausgebucht": r, "leerspule_zurueck": zurueck}


def refill_aufsetzen(con, spule_id: int, leerspulentyp_id: int) -> None:
    s = spule(con, spule_id)
    if s["art"] != "Refill":
        raise Fehler("Nur Refills können auf eine Leerspule gesetzt werden")
    if s["leerspulentyp_id"]:
        raise Fehler("Refill steckt bereits auf einer Leerspule")
    if s["status"] == "leer":
        raise Fehler("Refill ist leer")
    t = con.execute("SELECT * FROM leerspulentyp WHERE id=?", (leerspulentyp_id,)).fetchone()
    if not t:
        raise Fehler("Leerspulentyp nicht gefunden")
    if t["anzahl"] < 1:
        raise Fehler(f"Keine Leerspule vom Typ „{t['name']}“ im Bestand")
    con.execute("UPDATE spule SET leerspulentyp_id=? WHERE id=?", (leerspulentyp_id, spule_id))
    con.execute("UPDATE leerspulentyp SET anzahl=anzahl-1 WHERE id=?", (leerspulentyp_id,))
    con.commit()


def refill_abnehmen(con, spule_id: int) -> None:
    s = spule(con, spule_id)
    if s["art"] != "Refill":
        raise Fehler("Nur Refills können von einer Leerspule abgenommen werden")
    if not s["leerspulentyp_id"]:
        raise Fehler("Refill steckt auf keiner Leerspule")
    con.execute("UPDATE leerspulentyp SET anzahl=anzahl+1 WHERE id=?", (s["leerspulentyp_id"],))
    con.execute("UPDATE spule SET leerspulentyp_id=NULL WHERE id=?", (spule_id,))
    con.execute("UPDATE slot SET spule_id=NULL WHERE spule_id=?", (spule_id,))
    con.commit()


def wiegen(con, spule_id: int, brutto: float) -> dict:
    s = spule(con, spule_id)
    try:
        brutto = gramm_zahl(brutto)
    except ValueError:
        raise Fehler("Bitte ein Gewicht in Gramm eingeben")
    if brutto < 0:
        raise Fehler("Gewicht darf nicht negativ sein")
    t = s["tara"]
    netto = round(brutto - t, 2)
    if netto < 0:
        raise Fehler(f"Brutto ({brutto:.0f} g) ist kleiner als das Leergewicht ({t:.0f} g, {s['tara_quelle']}) – "
                     "Leergewicht prüfen")
    berechnet = s["rest"]
    delta = round(netto - berechnet, 2)
    con.execute(
        "INSERT INTO buchung(spule_id, typ, gramm, notiz, brutto, netto, berechnet, abweichung) VALUES (?,?,?,?,?,?,?,?)",
        (spule_id, "wiegen", delta, "Gewogen", brutto, netto, berechnet, delta))
    if delta < 0:
        _status_nach_verbrauch(con, spule_id)
    con.commit()
    return {"brutto": brutto, "tara": t, "tara_quelle": s["tara_quelle"], "netto": netto,
            "berechnet": berechnet, "abweichung": delta}


def korrektur(con, spule_id: int, gramm: float, notiz: str = "") -> None:
    spule(con, spule_id)
    con.execute("INSERT INTO buchung(spule_id, typ, gramm, notiz) VALUES (?,?,?,?)",
                (spule_id, "korrektur", float(gramm), notiz or "Manuelle Korrektur"))
    if float(gramm) < 0:
        _status_nach_verbrauch(con, spule_id)
    con.commit()


def buchungen(con, spule_id: int) -> list[dict]:
    return spule(con, spule_id)["_buchungen"]


def buchung_stornieren(con, buchung_id: int, rueckgaengig: bool = False) -> None:
    """Wiegen und Korrekturen lassen sich stornieren (und wieder herstellen)."""
    b = con.execute("SELECT * FROM buchung WHERE id=?", (buchung_id,)).fetchone()
    if not b:
        raise Fehler("Buchung nicht gefunden")
    if b["typ"] not in ("wiegen", "korrektur"):
        raise Fehler("Nur Wiegen und Korrekturen lassen sich stornieren – Drucke über „Drucke“ ändern")
    if b["notiz"] == "Als leer markiert":
        raise Fehler("Diese Buchung gehört zu „Als leer markieren“")
    con.execute("UPDATE buchung SET storniert=? WHERE id=?", (0 if rueckgaengig else 1, buchung_id))
    rest_buchungen = con.execute(
        "SELECT COUNT(*) AS n FROM buchung WHERE spule_id=? AND typ!='start' AND storniert=0", (b["spule_id"],)).fetchone()["n"]
    if not rest_buchungen:
        con.execute("UPDATE spule SET status='neu' WHERE id=? AND status='angebrochen'", (b["spule_id"],))
    elif rueckgaengig:
        _status_nach_verbrauch(con, b["spule_id"])
    con.commit()


# --------------------------------------------------------------------------
# Leergewichte: alles optional, alles nachträglich änderbar
# --------------------------------------------------------------------------

def _gewicht_oder_none(wert, name: str):
    if wert is None or str(wert).strip() == "":
        return None
    try:
        g = gramm_zahl(wert)
    except ValueError:
        raise Fehler(f"{name}: bitte eine Zahl in Gramm")
    if g < 0 or g > 5000:
        raise Fehler(f"{name}: unplausibler Wert")
    return round(g, 1)


def spule_gewichte(con, spule_id: int, werte: dict, commit: bool = True) -> dict:
    """Setzt Vollgewicht / Leergewicht / Papprolle einer Rolle. Leere Felder löschen den Wert.
    Nur übergebene Schlüssel werden geändert."""
    s = con.execute("SELECT s.*, f.nenngewicht FROM spule s JOIN filament f ON f.id=s.filament_id WHERE s.id=?",
                    (spule_id,)).fetchone()
    if not s:
        raise Fehler("Spule nicht gefunden")
    neu = {}
    if "vollgewicht" in werte:
        v = _gewicht_oder_none(werte["vollgewicht"], "Vollgewicht")
        if v is not None:
            start = con.execute("SELECT COALESCE(SUM(gramm),0) AS g FROM buchung WHERE spule_id=? AND typ='start'",
                                (spule_id,)).fetchone()["g"]
            if abs(start - s["nenngewicht"]) > 1:
                raise Fehler(f"Die Rolle wurde mit {start:.0f} g angelegt, nicht voll ({s['nenngewicht']:.0f} g) – "
                             "ein Vollgewicht passt hier nicht. Wiege sie lieber, wenn sie leer ist.")
            if v < s["nenngewicht"]:
                raise Fehler(f"Vollgewicht ({v:g} g) kleiner als das Nenngewicht ({s['nenngewicht']:g} g)")
        neu["vollgewicht"] = v
    if "leer_brutto" in werte:
        neu["leer_brutto"] = _gewicht_oder_none(werte["leer_brutto"], "Leergewicht")
    if "kern_g" in werte:
        neu["kern_g"] = _gewicht_oder_none(werte["kern_g"], "Papprolle")
    for k, feld in (("voll_mit_spule", "vollgewicht"), ("leer_mit_spule", "leer_brutto")):
        if k in werte and werte[k] not in (None, ""):
            neu[k] = 1 if str(werte[k]).lower() in ("1", "true", "ja") else 0
        elif neu.get(feld) is not None:
            neu[k] = 1 if s["leerspulentyp_id"] else 0     # Standard: so, wie die Rolle gerade ist
    lb = neu.get("leer_brutto", s["leer_brutto"])
    kg = neu.get("kern_g", s["kern_g"])
    if lb is not None and kg is not None and kg > lb:
        raise Fehler("Papprolle ist schwerer als die ganze leere Rolle")
    if neu:
        con.execute(f"UPDATE spule SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), spule_id))
    if commit:
        con.commit()
    return Leergewichte(con).tara(spule_id)


def tara_messen(con, brutto, leerspulentyp_id: int, notiz: str = "") -> dict:
    """Eine leere wiederverwendbare Spule wiegen (ohne Papprolle)."""
    g = _gewicht_oder_none(brutto, "Gewicht")
    if not g:
        raise Fehler("Bitte ein Gewicht in Gramm eingeben")
    if not con.execute("SELECT 1 FROM leerspulentyp WHERE id=?", (leerspulentyp_id,)).fetchone():
        raise Fehler("Spulentyp nicht gefunden")
    con.execute("INSERT INTO tara_messung(art, leerspulentyp_id, brutto, tara, notiz) VALUES ('leer',?,?,?,?)",
                (leerspulentyp_id, g, g, notiz or ""))
    con.commit()
    return Leergewichte(con).spulentyp(leerspulentyp_id)


def tara_messungen(con, leerspulentyp_id: int) -> list[dict]:
    """Alle Werte, aus denen das Spulengewicht eines Typs gemittelt wird."""
    out = [dict(r, quelle="leere Spule gewogen", loeschbar=True) for r in con.execute(
        "SELECT id, datum, brutto, tara FROM tara_messung WHERE art='leer' AND leerspulentyp_id=?", (leerspulentyp_id,))]
    for r in con.execute(
            """SELECT s.id AS spule_id, s.nummer, s.leer_brutto, s.kern_g, f.hersteller, f.material, f.farbname
               FROM spule s JOIN filament f ON f.id=s.filament_id
               WHERE s.leerspulentyp_id=? AND s.leer_brutto IS NOT NULL AND s.leer_mit_spule=1 AND s.kern_g IS NOT NULL""",
            (leerspulentyp_id,)):
        out.append({"id": None, "datum": "", "brutto": r["leer_brutto"], "tara": round(r["leer_brutto"] - r["kern_g"], 1),
                    "spule_id": r["spule_id"], "loeschbar": False,
                    "quelle": f"Rolle #{r['nummer']} {r['hersteller']} {r['material']} {r['farbname']}: leer minus Papprolle"})
    for r in con.execute(
            """SELECT s.id AS spule_id, s.nummer, s.art, s.vollgewicht, s.voll_mit_spule, f.nenngewicht,
                      f.hersteller, f.material, f.farbname
               FROM spule s JOIN filament f ON f.id=s.filament_id
               WHERE s.leerspulentyp_id=? AND s.vollgewicht IS NOT NULL""", (leerspulentyp_id,)):
        out.append({"id": None, "datum": "", "brutto": r["vollgewicht"], "tara": round(r["vollgewicht"] - r["nenngewicht"], 1),
                    "spule_id": r["spule_id"], "loeschbar": False, "rolle_komplett": True,
                    "quelle": f"Rolle #{r['nummer']} {r['hersteller']} {r['material']} {r['farbname']}: "
                              f"Vollgewicht − {r['nenngewicht']:g} g"
                              + ("" if r["art"] == "Spule" or r["voll_mit_spule"] else " (ohne Spule gewogen)")})
    return out


def tara_messung_loeschen(con, messung_id: int) -> None:
    if not con.execute("DELETE FROM tara_messung WHERE id=?", (messung_id,)).rowcount:
        raise Fehler("Messung nicht gefunden")
    con.commit()


def kern_messen(con, hersteller: str, gewicht, notiz: str = "") -> dict:
    """Eine Papprolle allein wiegen – ohne Rolle, ohne Filament."""
    h = (hersteller or "").strip()
    if not h:
        raise Fehler("Bitte den Hersteller angeben")
    g = _gewicht_oder_none(gewicht, "Gewicht")
    if g is None:
        raise Fehler("Bitte ein Gewicht in Gramm eingeben")
    con.execute("INSERT INTO kern_messung(hersteller, gewicht, notiz) VALUES (?,?,?)", (h, g, notiz or ""))
    con.commit()
    return Leergewichte(con).kern(h)


def kern_messung_loeschen(con, messung_id: int) -> None:
    if not con.execute("DELETE FROM kern_messung WHERE id=?", (messung_id,)).rowcount:
        raise Fehler("Messung nicht gefunden")
    con.commit()


def papprollen(con) -> dict:
    """Papprollen je Hersteller: Mittelwert und alle Einzelwerte."""
    lg = Leergewichte(con)
    hersteller = {}
    for r in con.execute("SELECT DISTINCT TRIM(f.hersteller) AS h FROM spule s JOIN filament f ON f.id=s.filament_id "
                         "WHERE s.leerspulentyp_id IS NOT NULL OR s.art='Refill'"):
        hersteller.setdefault(r["h"].lower(), r["h"])
    for r in con.execute("SELECT DISTINCT TRIM(hersteller) AS h FROM kern_messung"):
        hersteller.setdefault(r["h"].lower(), r["h"])
    zeilen = []
    for k, name in sorted(hersteller.items()):
        kk = lg.kern(name)
        zeilen.append({"hersteller": name, "wert": kk["wert"] if kk["quelle"] else None, "quelle": kk["quelle"]})
    einzel = [dict(r) for r in con.execute("SELECT * FROM kern_messung ORDER BY datum DESC, id DESC")]
    alle = sorted({r["hersteller"] for r in con.execute("SELECT DISTINCT TRIM(hersteller) AS hersteller FROM filament")})
    return {"hersteller": zeilen, "messungen": einzel, "alle_hersteller": alle}


# --------------------------------------------------------------------------
# AMS-Slots
# --------------------------------------------------------------------------

def slots(con) -> list[dict]:
    out = []
    for r in con.execute("SELECT * FROM slot ORDER BY CASE schluessel WHEN 'EXT' THEN 9 ELSE 0 END, schluessel"):
        d = {"schluessel": r["schluessel"], "spule": None}
        if r["spule_id"]:
            d["spule"] = spule(con, r["spule_id"])
        out.append(d)
    return out


def slot_setzen(con, schluessel: str, spule_id: int | None) -> None:
    if schluessel not in dbm.SLOTS:
        raise Fehler("Unbekannter Slot")
    if spule_id:
        s = spule(con, int(spule_id))
        if s["status"] == "leer" or s["archiviert"]:
            raise Fehler("Leere oder archivierte Spulen können nicht eingelegt werden")
        con.execute("UPDATE slot SET spule_id=NULL WHERE spule_id=?", (int(spule_id),))
    con.execute("UPDATE slot SET spule_id=? WHERE schluessel=?", (int(spule_id) if spule_id else None, schluessel))
    con.commit()


# --------------------------------------------------------------------------
# Filamente (Produkte) und Leerspulentypen
# --------------------------------------------------------------------------

FILAMENT_FELDER = ("hersteller", "material", "farbname", "farbcode", "filament_id", "profilname",
                   "dichte", "durchmesser", "preis_kg", "nenngewicht", "leergewicht",
                   "duese_min", "duese_max", "bett_min", "bett_max", "trocknen_temp", "trocknen_h", "druck_hinweis")
_ZAHLEN = ("dichte", "durchmesser", "preis_kg", "nenngewicht", "leergewicht")
# Druckparameter: leer = unbekannt (NULL), nicht 0
_OPTIONALE_ZAHLEN = ("duese_min", "duese_max", "bett_min", "bett_max", "trocknen_temp", "trocknen_h")


def _filament_werte(werte: dict) -> dict:
    out = {}
    for k in FILAMENT_FELDER:
        if k not in werte:
            continue
        v = werte[k]
        if k in _ZAHLEN:
            try:
                v = float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
            except ValueError:
                raise Fehler(f"Ungültige Zahl bei {k}")
            if v < 0:
                raise Fehler(f"{k} darf nicht negativ sein")
        elif k in _OPTIONALE_ZAHLEN:
            try:
                v = float(str(v).replace(",", ".").replace("°C", "").replace("h", "").strip()) if v not in (None, "") else None
            except ValueError:
                raise Fehler(f"Ungültige Zahl bei {k}")
            if v is not None and v < 0:
                raise Fehler(f"{k} darf nicht negativ sein")
        elif k == "farbcode":
            v = _farbe(v) or "#888888"
            if not re.fullmatch(r"#[0-9A-F]{6}", v):
                raise Fehler("Farbcode bitte als #RRGGBB oder als RGB-Werte (z. B. 217, 180, 74)")
        else:
            v = (v or "").strip()
        out[k] = v
    if "dichte" in out and out["dichte"] <= 0:
        raise Fehler("Dichte muss größer als 0 sein")
    if "durchmesser" in out and out["durchmesser"] <= 0:
        raise Fehler("Durchmesser muss größer als 0 sein")
    for a, b, name in (("duese_min", "duese_max", "Düsentemperatur"), ("bett_min", "bett_max", "Betttemperatur")):
        if out.get(a) is not None and out.get(b) is not None and out[a] > out[b]:
            raise Fehler(f"{name}: Minimum größer als Maximum")
    return out


def filamente(con, inkl_archiv: bool = False) -> list[dict]:
    sql = """SELECT f.*,
             (SELECT COUNT(*) FROM spule s WHERE s.filament_id=f.id AND s.status!='leer' AND s.archiviert=0) AS spulen_aktiv,
             0 AS bestand_g
             FROM filament f"""
    if not inkl_archiv:
        sql += " WHERE f.archiviert=0"
    sql += " ORDER BY f.hersteller, f.material, f.farbname"
    bestand = {}
    for sp in spulen(con):
        bestand[sp["filament_id"]] = bestand.get(sp["filament_id"], 0) + sp["rest"]
    out = [dict(r) for r in con.execute(sql)]
    for f in out:
        f["bestand_g"] = round(bestand.get(f["id"], 0.0), 2)
    return out


def filament_speichern(con, werte: dict, filament_id: int | None = None) -> int:
    w = _filament_werte(werte)
    if filament_id:
        if not w:
            return int(filament_id)
        sets = ", ".join(f"{k}=?" for k in w)
        con.execute(f"UPDATE filament SET {sets} WHERE id=?", (*w.values(), int(filament_id)))
        con.commit()
        return int(filament_id)
    if not w.get("material"):
        raise Fehler("Material ist ein Pflichtfeld")
    if not w.get("hersteller"):
        raise Fehler("Hersteller ist ein Pflichtfeld")
    spalten = ", ".join(w)
    cur = con.execute(f"INSERT INTO filament({spalten}) VALUES ({', '.join('?' * len(w))})", tuple(w.values()))
    con.commit()
    return cur.lastrowid


def filament_entfernen(con, filament_id: int) -> str:
    n = con.execute("SELECT COUNT(*) AS n FROM spule WHERE filament_id=?", (filament_id,)).fetchone()["n"]
    if n == 0:
        con.execute("DELETE FROM filament WHERE id=?", (filament_id,))
        con.commit()
        return "geloescht"
    con.execute("UPDATE filament SET archiviert=1 WHERE id=?", (filament_id,))
    con.commit()
    return "archiviert"


def leerspulentypen(con) -> list[dict]:
    lg = Leergewichte(con)
    out = []
    for r in con.execute(
            """SELECT lt.*, (SELECT COUNT(*) FROM spule s WHERE s.leerspulentyp_id=lt.id AND s.status!='leer'
                              AND s.archiviert=0) AS in_benutzung
               FROM leerspulentyp lt ORDER BY lt.name"""):
        d = dict(r)
        sp = lg.spulentyp(d["id"])
        d["schaetzung"] = d["leergewicht"]
        d["leergewicht"] = sp["wert"] if sp["bekannt"] else 0.0
        d["quelle"], d["messungen"], d["streuung"] = sp["quelle"], sp["n"], sp["streuung"]
        rollen = [lg.eigene(r)[0] for r in lg.rollen.values() if r["leerspulentyp_id"] == d["id"] and lg.eigene(r)]
        d["rollen_mittel"], d["rollen_streuung"] = _mittel(rollen)
        d["rollen_n"] = len(rollen)
        out.append(d)
    return out


def leerspulentyp_speichern(con, name: str, anzahl: int, leergewicht: float, typ_id: int | None = None) -> int:
    name = (name or "").strip()
    if not name:
        raise Fehler("Name ist ein Pflichtfeld")
    anzahl = int(anzahl)
    leergewicht = gramm_zahl(leergewicht) if str(leergewicht).strip() else 0.0
    if anzahl < 0 or leergewicht < 0:
        raise Fehler("Keine negativen Werte")
    if typ_id:
        con.execute("UPDATE leerspulentyp SET name=?, anzahl=?, leergewicht=? WHERE id=?",
                    (name, anzahl, leergewicht, int(typ_id)))
        con.commit()
        return int(typ_id)
    cur = con.execute("INSERT INTO leerspulentyp(name, anzahl, leergewicht) VALUES (?,?,?)",
                      (name, anzahl, leergewicht))
    con.commit()
    return cur.lastrowid


def leerspulen_aendern(con, typ_id: int, delta: int) -> None:
    t = con.execute("SELECT anzahl FROM leerspulentyp WHERE id=?", (typ_id,)).fetchone()
    if not t:
        raise Fehler("Leerspulentyp nicht gefunden")
    if t["anzahl"] + int(delta) < 0:
        raise Fehler("Bestand kann nicht negativ werden")
    con.execute("UPDATE leerspulentyp SET anzahl=anzahl+? WHERE id=?", (int(delta), typ_id))
    con.commit()


def leerspulentyp_entfernen(con, typ_id: int) -> None:
    n = con.execute("SELECT COUNT(*) AS n FROM spule WHERE leerspulentyp_id=?", (typ_id,)).fetchone()["n"]
    if n:
        raise Fehler("Typ wird noch von Refills verwendet")
    con.execute("DELETE FROM tara_messung WHERE leerspulentyp_id=?", (typ_id,))
    con.execute("DELETE FROM leerspulentyp WHERE id=?", (typ_id,))
    con.commit()


# --------------------------------------------------------------------------
# Zuordnung Druckfilament -> Produkt / Spule
# --------------------------------------------------------------------------

def _rgb(farbe: str) -> tuple[int, int, int] | None:
    f = _farbe(farbe)
    if len(f) != 7:
        return None
    try:
        return int(f[1:3], 16), int(f[3:5], 16), int(f[5:7], 16)
    except ValueError:
        return None


def farbabstand(a: str, b: str) -> float:
    """Wahrnehmungsnaher RGB-Abstand ("redmean"), 0 = gleich, ca. 765 = Schwarz/Weiß."""
    x, y = _rgb(a), _rgb(b)
    if x is None or y is None:
        return 9999.0
    rm = (x[0] + y[0]) / 2
    dr, dg, db = x[0] - y[0], x[1] - y[1], x[2] - y[2]
    return ((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db) ** 0.5


def _profil_basis(profil: str) -> str:
    """'SUNLU PLA Marble @BBL X1C' -> 'sunlu pla marble' (Profil ohne Drucker-/Düsenzusatz)."""
    return (profil or "").split(" @")[0].strip().lower()


def passende_filamente(con, f: dict) -> list[int]:
    """Produkte zu einem Filament aus dem G-Code.

    Reihenfolge: Filament-ID + exakte Farbe, Profil + exakte Farbe, dann Filament-ID bzw.
    Profil + ähnlichste Farbe innerhalb der Farbtoleranz (Einstellung, Standard 150).
    """
    farbe = _farbe(f.get("farbe", ""))
    fid = (f.get("filament_id") or "").strip()
    profil = (f.get("profil") or "").strip()
    if fid:
        ids = [r["id"] for r in con.execute(
            "SELECT id FROM filament WHERE archiviert=0 AND filament_id=? AND UPPER(farbcode)=?", (fid, farbe))]
        if ids:
            return ids
    basis = _profil_basis(profil)
    mit_profil = [r for r in con.execute(
        "SELECT id, farbcode, profilname FROM filament WHERE archiviert=0 AND profilname!=''")
        if basis and _profil_basis(r["profilname"]) == basis]
    if basis:
        ids = [r["id"] for r in mit_profil if (r["farbcode"] or "").upper() == farbe]
        if ids:
            return ids
    toleranz = float(dbm.einstellung(con, "farbtoleranz") or 150)
    gruppen = []
    if fid:
        gruppen.append(list(con.execute("SELECT id, farbcode FROM filament WHERE archiviert=0 AND filament_id=?", (fid,))))
    if basis:
        gruppen.append(mit_profil)
    for gruppe in gruppen:
        kandidaten = [(farbabstand(farbe, r["farbcode"]), r["id"]) for r in gruppe]
        kandidaten = [k for k in kandidaten if k[0] <= toleranz]
        if kandidaten:
            bester = min(k[0] for k in kandidaten)
            return [i for d, i in kandidaten if d - bester < 0.5]
    return []


def _beste_spule(kandidaten: list[dict], bedarf: float) -> dict | None:
    """Kleinster Rest, der reicht (angebrochene zuerst aufbrauchen); sonst None."""
    reicht = [s for s in kandidaten if s["rest"] >= bedarf]
    if reicht:
        return sorted(reicht, key=lambda s: (s["rest"], s["nummer"]))[0]
    return None


def _fmt(g: float) -> str:
    if g >= 1000:
        return f"{g/1000:.1f} kg".replace(".", ",")
    return f"{g:.0f} g" if g >= 10 else f"{g:.1f} g".replace(".", ",")


def _name(f: dict) -> str:
    profil = (f.get("profil") or "").split(" @")[0]
    return f"{profil or f.get('typ','?')} {f.get('farbe','')}".strip()


def ams_abgleich(con, daten: dict) -> list[dict]:
    """Prüft, ob die benötigten Filamente im AMS liegen und reichen."""
    belegung = {}
    for r in con.execute("SELECT schluessel, spule_id FROM slot WHERE spule_id IS NOT NULL"):
        belegung[r["spule_id"]] = r["schluessel"]
    alle = spulen(con)
    meldungen = []
    # Bedarf je Produktgruppe bündeln (gleiches Produkt mehrfach im Druck)
    gruppen: dict[tuple, dict] = {}
    for f in daten["filamente"]:
        prod = tuple(sorted(passende_filamente(con, f)))
        key = prod if prod else ("?", f.get("filament_id"), f.get("farbe"), f.get("profil"))
        g = gruppen.setdefault(key, {"produkte": prod, "bedarf": 0.0, "f": f})
        g["bedarf"] += f["gramm"]

    for g in gruppen.values():
        f, bedarf, prod = g["f"], round(g["bedarf"], 2), g["produkte"]
        name = _name(f)
        if not prod:
            meldungen.append({"art": "unbekannt", "text": f"Nicht im Bestand: {name} ({_fmt(bedarf)} nötig)"})
            continue
        passende = [s for s in alle if s["filament_id"] in prod]
        im_ams = [s for s in passende if s["id"] in belegung]
        if im_ams:
            s = max(im_ams, key=lambda s: s["rest"])
            slot = belegung[s["id"]]
            if s["rest"] >= bedarf:
                meldungen.append({"art": "ok", "text": f"{name}: liegt in {slot} (#{s['nummer']}, {_fmt(s['rest'])})"})
                continue
            ersatz = _beste_spule([x for x in passende if x["id"] not in belegung], bedarf)
            text = f"Reicht nicht: {name} in {slot}: {_fmt(s['rest'])} Rest, Druck braucht {_fmt(bedarf)}"
            if ersatz:
                text += f" → Spule #{ersatz['nummer']}{', ' + ersatz['lagerort'] if ersatz['lagerort'] else ''}, {_fmt(ersatz['rest'])}"
            meldungen.append({"art": "reicht_nicht", "text": text})
            continue
        beste = _beste_spule(passende, bedarf)
        if beste:
            ort = f", {beste['lagerort']}" if beste["lagerort"] else ""
            meldungen.append({"art": "fehlt", "text": (
                f"Fehlt im AMS: {name} → Spule #{beste['nummer']}{ort}, {_fmt(beste['rest'])} Rest "
                f"(Druck braucht {_fmt(bedarf)})")})
        elif passende:
            groesste = max(passende, key=lambda s: s["rest"])
            meldungen.append({"art": "kein_bestand", "text": (
                f"Zu wenig Bestand: {name}: größte Spule #{groesste['nummer']} hat {_fmt(groesste['rest'])}, "
                f"Druck braucht {_fmt(bedarf)}")})
        else:
            meldungen.append({"art": "kein_bestand", "text": f"Keine volle Spule mehr: {name} ({_fmt(bedarf)} nötig)"})
    return meldungen


def zuordnung_vorschlag(con, daten: dict) -> list[dict]:
    """Für jedes Druckfilament: vorgeschlagene Spule und Auswahlliste."""
    belegung = {r["spule_id"]: r["schluessel"] for r in
                con.execute("SELECT schluessel, spule_id FROM slot WHERE spule_id IS NOT NULL")}
    alle = spulen(con)
    out = []
    for f in daten["filamente"]:
        prod = passende_filamente(con, f)
        passende = [s for s in alle if s["filament_id"] in prod]
        vorschlag = None
        im_ams = [s for s in passende if s["id"] in belegung]
        if im_ams:
            vorschlag = max(im_ams, key=lambda s: s["rest"])["id"]
        elif passende:
            b = _beste_spule(passende, f["gramm"]) or max(passende, key=lambda s: s["rest"])
            vorschlag = b["id"]
        out.append({
            "index": f["index"],
            "vorschlag": vorschlag,
            "bekannt": bool(prod),
            "passende_ids": [s["id"] for s in passende],
        })
    return out


# --------------------------------------------------------------------------
# Druckkandidaten
# --------------------------------------------------------------------------

def _druck_dict(row) -> dict:
    d = dict(row)
    d["daten"] = json.loads(d["daten"]) if d.get("daten") else None
    return d


def druck(con, druck_id: int) -> dict:
    r = con.execute("SELECT * FROM druck WHERE id=?", (druck_id,)).fetchone()
    if not r:
        raise Fehler("Druck nicht gefunden")
    return _druck_dict(r)


def kandidat_anlegen(con, daten: dict, quelle: str = "slicer", datei: str = "") -> dict:
    """Legt einen Druckkandidaten an. Gleicher Fingerabdruck & offen -> nur aktualisieren.
    Neuer Kandidat mit gleicher Filamentliste ersetzt offene ältere aus den letzten N Stunden."""
    jetzt = _jetzt()
    roh = json.dumps(daten, ensure_ascii=False)
    vorhanden = con.execute(
        "SELECT id FROM druck WHERE status='offen' AND fingerabdruck=? ORDER BY id DESC LIMIT 1",
        (daten["fingerabdruck"],)).fetchone()
    if vorhanden:
        con.execute("UPDATE druck SET aktualisiert=?, daten=?, datei=? WHERE id=?",
                    (jetzt, roh, datei, vorhanden["id"]))
        con.commit()
        return {"id": vorhanden["id"], "neu": False, "ersetzt": []}
    cur = con.execute(
        """INSERT INTO druck(erstellt, aktualisiert, quelle, status, fingerabdruck, filament_schluessel,
           layer_gesamt, gramm_gesamt, kosten_gesamt, datei, daten) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (jetzt, jetzt, quelle, "offen", daten["fingerabdruck"], daten["filament_schluessel"],
         daten["layer_gesamt"], daten["gramm_gesamt"], daten["kosten_gesamt"], datei, roh))
    neu_id = cur.lastrowid
    stunden = float(dbm.einstellung(con, "ersetzen_stunden") or 2)
    grenze = (datetime.now() - timedelta(hours=stunden)).strftime("%Y-%m-%d %H:%M:%S")
    alte = [r["id"] for r in con.execute(
        "SELECT id FROM druck WHERE status='offen' AND filament_schluessel=? AND id<? AND aktualisiert>=?",
        (daten["filament_schluessel"], neu_id, grenze))]
    for a in alte:
        con.execute("UPDATE druck SET status='ersetzt', ersetzt_durch=? WHERE id=?", (neu_id, a))
    con.commit()
    return {"id": neu_id, "neu": True, "ersetzt": alte}


def kandidaten(con) -> dict:
    tage = float(dbm.einstellung(con, "alt_tage") or 14)
    grenze = (datetime.now() - timedelta(days=tage)).strftime("%Y-%m-%d %H:%M:%S")
    aktuell, alt = [], []
    for r in con.execute("SELECT * FROM druck WHERE status='offen' ORDER BY aktualisiert DESC"):
        d = _druck_dict(r)
        d["zuordnung"] = zuordnung_vorschlag(con, d["daten"])
        (alt if d["aktualisiert"] < grenze else aktuell).append(d)
    return {"aktuell": aktuell, "alt": alt}


def druck_bestaetigen(con, druck_id: int, ergebnis: str, zuordnung: dict | None = None,
                      abbruch_layer: int | None = None) -> dict:
    d = druck(con, druck_id)
    if d["status"] not in ("offen", "ersetzt"):
        raise Fehler("Dieser Druck ist bereits erledigt")
    if ergebnis not in ("gedruckt", "abgebrochen", "nicht_gedruckt"):
        raise Fehler("Unbekanntes Ergebnis")
    jetzt = _jetzt()
    if ergebnis == "nicht_gedruckt":
        con.execute("UPDATE druck SET status='nicht_gedruckt', bestaetigt=? WHERE id=?", (jetzt, druck_id))
        con.commit()
        return {"gebucht": []}
    daten = d["daten"]
    if ergebnis == "abgebrochen":
        if abbruch_layer in (None, ""):
            raise Fehler("Bitte den Layer angeben, bei dem abgebrochen wurde")
        abbruch_layer = int(abbruch_layer)
        if abbruch_layer < 0 or abbruch_layer > daten["layer_gesamt"]:
            raise Fehler(f"Layer muss zwischen 0 und {daten['layer_gesamt']} liegen")
    vorschlag = {z["index"]: z["vorschlag"] for z in zuordnung_vorschlag(con, daten)}
    zuordnung = {int(k): v for k, v in (zuordnung or {}).items()}
    gebucht = []
    for f in daten["filamente"]:
        sid = zuordnung.get(f["index"], vorschlag.get(f["index"]))
        if ergebnis == "abgebrochen":
            anteil = f["layeranteile"][min(abbruch_layer, len(f["layeranteile"]) - 1)]
        else:
            anteil = 1.0
        g = round(f["gramm"] * anteil, 2)
        if not sid:
            gebucht.append({"index": f["index"], "spule_id": None, "gramm": g, "hinweis": "nicht gebucht (keine Spule)"})
            continue
        spule(con, int(sid))
        con.execute(
            "INSERT INTO buchung(datum, spule_id, typ, gramm, druck_id, quelle, notiz) VALUES (?,?,?,?,?,?,?)",
            (jetzt, int(sid), "druck", -g, druck_id, d["quelle"],
             f"{'Abgebrochen bei Layer ' + str(abbruch_layer) if ergebnis == 'abgebrochen' else 'Druck'}"))
        _status_nach_verbrauch(con, int(sid))
        gebucht.append({"index": f["index"], "spule_id": int(sid), "gramm": g})
    con.execute("UPDATE druck SET status=?, abbruch_layer=?, bestaetigt=? WHERE id=?",
                (ergebnis, abbruch_layer if ergebnis == "abgebrochen" else None, jetzt, druck_id))
    con.commit()
    return {"gebucht": gebucht}


def verbrauch_manuell(con, posten: list[dict], quelle: str = "Sonstiges", datum: str = "", notiz: str = "") -> dict:
    if not posten:
        raise Fehler("Mindestens eine Spule angeben")
    datum = (datum or "").strip()
    if datum and len(datum) == 10:
        datum += " 12:00:00"
    datum = datum or _jetzt()
    berechnet = []
    for p in posten:
        s = spule(con, int(p["spule_id"]))
        try:
            menge = gramm_zahl(p.get("menge", "")) if p.get("einheit", "g") == "g" else float(str(p.get("menge", "")).replace(",", "."))
        except ValueError:
            raise Fehler("Ungültige Menge")
        if menge <= 0:
            raise Fehler("Menge muss größer als 0 sein")
        einheit = p.get("einheit", "g")
        if einheit == "m":
            g = meter_zu_gramm(menge, s["dichte"], s["durchmesser"])
        elif einheit == "g":
            g = menge
        else:
            raise Fehler("Einheit muss g oder m sein")
        berechnet.append((s, round(g, 2), menge, einheit))
    gesamt = round(sum(b[1] for b in berechnet), 2)
    daten = {"filamente": [{
        "index": i, "gramm": g, "profil": s["profilname"], "filament_id": s["bbl_id"], "farbe": s["farbcode"],
        "typ": s["material"], "hersteller": s["hersteller"], "eingabe": f"{m:g} {e}"}
        for i, (s, g, m, e) in enumerate(berechnet)], "layer_gesamt": 0, "gramm_gesamt": gesamt}
    kosten = round(sum(g / 1000 * (s["preis_kg"] or 0) for s, g, _, _ in berechnet), 2)
    cur = con.execute(
        """INSERT INTO druck(erstellt, aktualisiert, quelle, status, gramm_gesamt, kosten_gesamt, daten, bestaetigt, notiz)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (datum, datum, quelle, "manuell", gesamt, kosten, json.dumps(daten, ensure_ascii=False), _jetzt(), notiz or ""))
    did = cur.lastrowid
    for s, g, m, e in berechnet:
        con.execute(
            "INSERT INTO buchung(datum, spule_id, typ, gramm, druck_id, quelle, notiz) VALUES (?,?,?,?,?,?,?)",
            (datum, s["id"], "manuell", -g, did, quelle, (notiz + " " if notiz else "") + f"({m:g} {e})"))
        _status_nach_verbrauch(con, s["id"])
    con.commit()
    return {"druck_id": did, "gramm": [b[1] for b in berechnet], "gesamt": gesamt}


def filament_aus_druck(con, f: dict) -> int:
    """Legt ein Produkt mit den Werten aus dem G-Code an."""
    profil = f.get("profil", "")
    return filament_speichern(con, {
        "hersteller": f.get("hersteller") or "Unbekannt",
        "material": f.get("typ") or "PLA",
        "farbname": "",
        "farbcode": f.get("farbe", "#888888"),
        "filament_id": f.get("filament_id", ""),
        "profilname": profil,
        "dichte": f.get("dichte") or 1.24,
        "durchmesser": f.get("durchmesser") or 1.75,
        "preis_kg": f.get("preis_kg") or 0,
        "nenngewicht": 1000,
        "leergewicht": 0,
    })


def historie(con, limit: int = 300) -> list[dict]:
    out = []
    for r in con.execute(
            "SELECT * FROM druck WHERE status NOT IN ('offen') ORDER BY COALESCE(bestaetigt, aktualisiert) DESC LIMIT ?",
            (limit,)):
        d = _druck_dict(r)
        d["buchungen"] = [dict(b) for b in con.execute(
            """SELECT b.*, s.nummer, f.farbcode, f.material, f.hersteller FROM buchung b
               JOIN spule s ON s.id=b.spule_id JOIN filament f ON f.id=s.filament_id WHERE b.druck_id=?""", (d["id"],))]
        if d["daten"]:
            for f in d["daten"].get("filamente", []):
                f.pop("layeranteile", None)
        out.append(d)
    return out


# --------------------------------------------------------------------------
# Übersicht und Auswertung
# --------------------------------------------------------------------------

def warnungen(con) -> list[dict]:
    schwelle = float(dbm.einstellung(con, "warnschwelle_g") or 150)
    out = []
    for s in spulen(con):
        if s["rest"] < schwelle:
            out.append({"spule_id": s["id"], "text": f"Spule #{s['nummer']} {s['hersteller']} {s['material']} "
                        f"{s['farbname'] or s['farbcode']}: nur noch {_fmt(max(s['rest'], 0))}"})
    return out


def auswertung(con) -> dict:
    verbrauch = [dict(r) for r in con.execute(
        """SELECT substr(b.datum,1,7) AS monat, f.material, ROUND(-SUM(b.gramm),2) AS gramm,
                  ROUND(-SUM(b.gramm)/1000.0*MAX(f.preis_kg,0),2) AS kosten
           FROM buchung b JOIN spule s ON s.id=b.spule_id JOIN filament f ON f.id=s.filament_id
           WHERE b.typ IN ('druck','manuell') AND b.storniert=0 GROUP BY monat, f.material ORDER BY monat""")]
    abfall = []
    for r in con.execute("SELECT * FROM druck WHERE status IN ('gedruckt','abgebrochen') ORDER BY bestaetigt"):
        d = json.loads(r["daten"]) if r["daten"] else {}
        summen = {}
        for f in d.get("filamente", []):
            for k, v in (f.get("aufteilung") or {}).items():
                summen[k] = summen.get(k, 0) + v
        tot = sum(summen.values())
        if tot > 0:
            abfall.append({"id": r["id"], "datum": r["bestaetigt"], "gramm": r["gramm_gesamt"],
                           "abfall_anteil": round((summen.get("Purge", 0) + summen.get("Prime Tower", 0)) / tot, 3),
                           "aufteilung": {k: round(v, 2) for k, v in summen.items()}})
    schnitt = round(sum(a["abfall_anteil"] for a in abfall) / len(abfall), 3) if abfall else None
    lg = Leergewichte(con)
    info = {r["id"]: dict(r) for r in con.execute(
        "SELECT s.id, s.nummer, f.hersteller, f.material, f.farbcode FROM spule s JOIN filament f ON f.id=s.filament_id")}
    wiegungen, rel = [], []
    for sid, v in _verlaeufe(con, lg).items():
        seit = 0.0
        for b in v["buchungen"]:
            if b.get("storniert"):
                continue
            if b["typ"] == "wiegen" and b["brutto"] is not None:
                wiegungen.append({**{k: info[sid][k] for k in ("nummer", "hersteller", "material", "farbcode")},
                                  "datum": b["datum"], "brutto": b["brutto"], "netto": b["netto"],
                                  "berechnet": b["berechnet"], "abweichung": b["abweichung"]})
                if seit > 20:
                    rel.append(-b["abweichung"] / seit)
                seit = 0.0
            elif b["typ"] == "start":
                seit = 0.0
            elif b["typ"] in ("druck", "manuell"):
                seit += -b["gramm"]
    wiegungen.sort(key=lambda w: w["datum"], reverse=True)
    return {"verbrauch": verbrauch, "abfall": abfall, "abfall_schnitt": schnitt, "wiegungen": wiegungen,
            "schaetzfehler": round(sum(rel) / len(rel), 3) if rel else None, "schaetzfehler_n": len(rel)}


def uebersicht(con) -> dict:
    k = kandidaten(con)
    return {
        "slots": slots(con),
        "kandidaten": k["aktuell"],
        "kandidaten_alt": len(k["alt"]),
        "warnungen": warnungen(con),
        "spulen_anzahl": len(spulen(con)),
        "bestand_g": round(sum(max(s["rest"], 0) for s in spulen(con)), 1),
        "leerspulen": leerspulentypen(con),
    }
