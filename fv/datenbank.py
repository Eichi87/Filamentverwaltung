"""SQLite-Datenbank der Filamentverwaltung.

Das Restgewicht einer Spule wird nie gespeichert, sondern immer als Summe
ihrer Buchungen berechnet (Startbestand +, Verbrauch −, Korrekturen ±).
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

BASIS = Path(__file__).resolve().parent.parent
DB_PFAD = Path(os.environ.get("FV_DB", BASIS / "daten" / "filament.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS filament (
    id INTEGER PRIMARY KEY,
    hersteller TEXT NOT NULL DEFAULT '',
    material TEXT NOT NULL DEFAULT '',
    farbname TEXT NOT NULL DEFAULT '',
    farbcode TEXT NOT NULL DEFAULT '#888888',
    filament_id TEXT NOT NULL DEFAULT '',
    profilname TEXT NOT NULL DEFAULT '',
    dichte REAL NOT NULL DEFAULT 1.24,
    durchmesser REAL NOT NULL DEFAULT 1.75,
    preis_kg REAL NOT NULL DEFAULT 0,
    nenngewicht REAL NOT NULL DEFAULT 1000,
    leergewicht REAL NOT NULL DEFAULT 0,
    archiviert INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS leerspulentyp (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    anzahl INTEGER NOT NULL DEFAULT 0 CHECK (anzahl >= 0),
    leergewicht REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS spule (
    id INTEGER PRIMARY KEY,
    nummer INTEGER NOT NULL UNIQUE,
    filament_id INTEGER NOT NULL REFERENCES filament(id),
    art TEXT NOT NULL DEFAULT 'Spule' CHECK (art IN ('Spule','Refill')),
    status TEXT NOT NULL DEFAULT 'neu' CHECK (status IN ('neu','angebrochen','leer')),
    leerspulentyp_id INTEGER REFERENCES leerspulentyp(id),
    lagerort TEXT NOT NULL DEFAULT '',
    kaufdatum TEXT NOT NULL DEFAULT '',
    preis REAL NOT NULL DEFAULT 0,
    archiviert INTEGER NOT NULL DEFAULT 0,
    erstellt TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS slot (
    schluessel TEXT PRIMARY KEY,
    spule_id INTEGER REFERENCES spule(id)
);
CREATE TABLE IF NOT EXISTS druck (
    id INTEGER PRIMARY KEY,
    erstellt TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    aktualisiert TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    quelle TEXT NOT NULL DEFAULT 'slicer',
    status TEXT NOT NULL DEFAULT 'offen'
        CHECK (status IN ('offen','gedruckt','abgebrochen','nicht_gedruckt','ersetzt','manuell')),
    fingerabdruck TEXT,
    filament_schluessel TEXT,
    layer_gesamt INTEGER,
    abbruch_layer INTEGER,
    gramm_gesamt REAL,
    kosten_gesamt REAL,
    datei TEXT,
    daten TEXT,
    ersetzt_durch INTEGER REFERENCES druck(id),
    bestaetigt TEXT,
    notiz TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_druck_status ON druck(status);
CREATE TABLE IF NOT EXISTS buchung (
    id INTEGER PRIMARY KEY,
    datum TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    spule_id INTEGER NOT NULL REFERENCES spule(id),
    typ TEXT NOT NULL CHECK (typ IN ('start','druck','manuell','wiegen','korrektur')),
    gramm REAL NOT NULL,
    druck_id INTEGER REFERENCES druck(id),
    quelle TEXT NOT NULL DEFAULT '',
    notiz TEXT NOT NULL DEFAULT '',
    brutto REAL,
    netto REAL,
    berechnet REAL,
    abweichung REAL
);
CREATE INDEX IF NOT EXISTS idx_buchung_spule ON buchung(spule_id);
CREATE TABLE IF NOT EXISTS tara_messung (
    id INTEGER PRIMARY KEY,
    datum TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    art TEXT NOT NULL CHECK (art IN ('voll','leer')),
    leerspulentyp_id INTEGER REFERENCES leerspulentyp(id),
    filament_id INTEGER REFERENCES filament(id),
    spule_id INTEGER REFERENCES spule(id),
    brutto REAL NOT NULL,
    tara REAL NOT NULL,
    notiz TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS kern_messung (
    id INTEGER PRIMARY KEY,
    datum TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    hersteller TEXT NOT NULL,
    gewicht REAL NOT NULL,
    notiz TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS einstellung (
    schluessel TEXT PRIMARY KEY,
    wert TEXT NOT NULL
);
"""

SLOTS = ("A1", "A2", "A3", "A4", "EXT")
STANDARD_EINSTELLUNGEN = {
    "warnschwelle_g": "150",
    "ersetzen_stunden": "2",
    "alt_tage": "14",
    "farbtoleranz": "150",
}


# Spalten, die nach der ersten Version dazugekommen sind (werden bei bestehenden Datenbanken ergänzt)
MIGRATIONEN = {
    "filament": [
        ("duese_min", "REAL"), ("duese_max", "REAL"), ("bett_min", "REAL"), ("bett_max", "REAL"),
        ("trocknen_temp", "REAL"), ("trocknen_h", "REAL"), ("druck_hinweis", "TEXT NOT NULL DEFAULT ''"),
    ],
    # Gewichte je Rolle (alle optional): Komplettgewicht beim Auspacken, Gewicht leer, Papprolle allein
    "spule": [
        ("vollgewicht", "REAL"), ("voll_mit_spule", "INTEGER NOT NULL DEFAULT 1"),
        ("leer_brutto", "REAL"), ("leer_mit_spule", "INTEGER NOT NULL DEFAULT 1"), ("kern_g", "REAL"),
    ],
    "buchung": [("storniert", "INTEGER NOT NULL DEFAULT 0")],
}


def _migrieren(con: sqlite3.Connection) -> None:
    for tabelle, spalten in MIGRATIONEN.items():
        vorhanden = {r["name"] for r in con.execute(f"PRAGMA table_info({tabelle})")}
        for name, typ in spalten:
            if name not in vorhanden:
                con.execute(f"ALTER TABLE {tabelle} ADD COLUMN {name} {typ}")
    # Leergewicht-Modell 2: Messungen „volle Rolle“ werden zum Vollgewicht der Rolle.
    # Das alte Modell hatte das Leergewicht des Spulentyps mit diesen Werten überschrieben → zurücksetzen.
    if not con.execute("SELECT 1 FROM einstellung WHERE schluessel='tara_modell'").fetchone():
        typen = set()
        for m in con.execute("SELECT * FROM tara_messung WHERE art='voll' AND spule_id IS NOT NULL ORDER BY id").fetchall():
            con.execute("UPDATE spule SET vollgewicht=?, voll_mit_spule=? WHERE id=?",
                        (m["brutto"], 1 if m["leerspulentyp_id"] else 0, m["spule_id"]))
            if m["leerspulentyp_id"]:
                typen.add(m["leerspulentyp_id"])
            if m["filament_id"]:
                con.execute("UPDATE filament SET leergewicht=0 WHERE id=?", (m["filament_id"],))
        for t in typen:
            con.execute("UPDATE leerspulentyp SET leergewicht=0 WHERE id=?", (t,))
        if con.execute("SELECT 1 FROM tara_messung WHERE art='voll'").fetchone():
            con.execute("DELETE FROM tara_messung WHERE art='voll'")
        con.execute("INSERT INTO einstellung(schluessel, wert) VALUES ('tara_modell','2')")
        con.commit()


def verbinden(pfad: Path | str | None = None) -> sqlite3.Connection:
    pfad = Path(pfad or DB_PFAD)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(pfad, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    _migrieren(con)
    for s in SLOTS:
        con.execute("INSERT OR IGNORE INTO slot(schluessel) VALUES (?)", (s,))
    for k, v in STANDARD_EINSTELLUNGEN.items():
        con.execute("INSERT OR IGNORE INTO einstellung(schluessel, wert) VALUES (?,?)", (k, v))
    con.commit()
    return con


def einstellung(con: sqlite3.Connection, schluessel: str) -> str:
    r = con.execute("SELECT wert FROM einstellung WHERE schluessel=?", (schluessel,)).fetchone()
    return r["wert"] if r else STANDARD_EINSTELLUNGEN.get(schluessel, "")
