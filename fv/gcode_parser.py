"""Liest Bambu-Studio-G-Code aus (nur lesen, nie schreiben).

Liefert pro Filament: Gramm und Meter aus dem Header, Profil, ID, Farbe,
Hersteller, Typ, Preis, Dichte; dazu die Layeranteile (kumuliert, 0..1) und
die Aufteilung Bauteil / Support / Prime Tower / Purge / Sonstiges.

Wichtig: Die absoluten Grammzahlen kommen immer aus dem Header. Die
E-Summen aus dem G-Code werden nur für Anteile benutzt. Blöcke zwischen
M628 und M629 (Vorschub nach dem Filamentschnitt) werden nicht gezählt,
weil der zugehörige Rückzug in M620.11 steht und sonst nur einseitig
erfasst wäre.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import zipfile
from pathlib import Path

KATEGORIEN = ("Bauteil", "Support", "Prime Tower", "Purge", "Sonstiges")

_RE_E = re.compile(r"E(-?\d*\.?\d+)")
_RE_M620 = re.compile(r"M620 S(\d+)A")


class ParserFehler(Exception):
    pass


def _split_liste(wert: str) -> list[str]:
    """Trennt Bambu-Listen ("a";"b" oder a,b) und entfernt Anführungszeichen."""
    wert = wert.strip()
    if not wert:
        return []
    teile: list[str] = []
    aktuell = []
    in_quote = False
    for ch in wert:
        if ch == '"':
            in_quote = not in_quote
            continue
        if ch in ";," and not in_quote:
            teile.append("".join(aktuell).strip())
            aktuell = []
            continue
        aktuell.append(ch)
    teile.append("".join(aktuell).strip())
    return teile


def _floats(wert: str) -> list[float]:
    out = []
    for t in _split_liste(wert):
        try:
            out.append(float(t))
        except ValueError:
            out.append(0.0)
    return out


def _kategorie(feature: str) -> str:
    f = feature.lower()
    if "support" in f:
        return "Support"
    if "prime tower" in f or "wipe tower" in f:
        return "Prime Tower"
    if f in ("custom", ""):
        return "Sonstiges"
    return "Bauteil"


def lese_gcode_zeilen(zeilen, quelle: str = "") -> dict:
    """Wertet G-Code-Zeilen aus. `zeilen` ist ein Iterator über Textzeilen."""
    header: dict[str, str] = {}
    config: dict[str, str] = {}
    abschnitt = None

    tool: int | None = None
    layer = 0
    feature = ""
    in_flush = False
    in_cut = False
    # pro Filament: Liste der E-Summe je Layer, und E je Kategorie
    e_layer: dict[int, dict[int, float]] = {}
    e_kat: dict[int, dict[str, float]] = {}
    anzahl_zeilen = 0

    for zeile in zeilen:
        anzahl_zeilen += 1
        if zeile.startswith(";"):
            if zeile.startswith("; HEADER_BLOCK_START"):
                abschnitt = "header"
                continue
            if zeile.startswith("; HEADER_BLOCK_END"):
                abschnitt = None
                continue
            if zeile.startswith("; CONFIG_BLOCK_START"):
                abschnitt = "config"
                continue
            if zeile.startswith("; CONFIG_BLOCK_END"):
                abschnitt = None
                continue
            if abschnitt == "header":
                inhalt = zeile[1:].strip()
                if ":" in inhalt:
                    k, v = inhalt.split(":", 1)
                    header[k.strip()] = v.strip()
                continue
            if abschnitt == "config":
                inhalt = zeile[1:].strip()
                if " = " in inhalt:
                    k, v = inhalt.split(" = ", 1)
                    config[k.strip()] = v.strip()
                elif inhalt.endswith(" ="):
                    config[inhalt[:-2].strip()] = ""
                continue
            if zeile.startswith("; CHANGE_LAYER"):
                layer += 1
                continue
            if zeile.startswith("; FEATURE:"):
                feature = zeile.split(":", 1)[1].strip()
                continue
            if zeile.startswith("; FLUSH_START"):
                in_flush = True
                continue
            if zeile.startswith("; FLUSH_END"):
                in_flush = False
                continue
            continue

        if zeile.startswith("M628"):
            in_cut = True
            continue
        if zeile.startswith("M629"):
            in_cut = False
            continue
        if in_cut:
            continue
        if zeile.startswith("M620 S"):
            m = _RE_M620.match(zeile)
            if m:
                tool = int(m.group(1))
            continue
        if zeile.startswith(("G1 ", "G2 ", "G3 ")) and "E" in zeile:
            befehl = zeile.split(";", 1)[0]
            m = _RE_E.search(befehl)
            if not m or tool is None:
                continue
            e = float(m.group(1))
            e_layer.setdefault(tool, {})
            e_layer[tool][layer] = e_layer[tool].get(layer, 0.0) + e
            kat = "Purge" if in_flush else _kategorie(feature)
            e_kat.setdefault(tool, {})
            e_kat[tool][kat] = e_kat[tool].get(kat, 0.0) + e

    if anzahl_zeilen == 0:
        raise ParserFehler("Datei ist leer")
    if "total filament weight [g]" not in header:
        raise ParserFehler("Kein Bambu-Studio-Header gefunden (total filament weight fehlt)")

    gramm = _floats(header.get("total filament weight [g]", ""))
    laenge_mm = _floats(header.get("total filament length [mm]", ""))
    try:
        layer_gesamt = int(header.get("total layer number", "0").strip() or 0)
    except ValueError:
        layer_gesamt = 0
    if layer_gesamt <= 0:
        layer_gesamt = layer

    profile = _split_liste(config.get("filament_settings_id", ""))
    ids = _split_liste(config.get("filament_ids", ""))
    farben = _split_liste(config.get("filament_colour", ""))
    typen = _split_liste(config.get("filament_type", ""))
    hersteller = _split_liste(config.get("filament_vendor", ""))
    kosten = _floats(config.get("filament_cost", ""))
    dichte = _floats(config.get("filament_density", "")) or _floats(header.get("filament_density", ""))
    durchmesser = _floats(config.get("filament_diameter", "")) or _floats(header.get("filament_diameter", ""))

    def wert(liste, i, default=None):
        return liste[i] if i < len(liste) else default

    # Welche Projekt-Filamente gehören zu den Header-Werten? Bambu Studio listet im Kopf nur die
    # verwendeten Filamente auf und nennt sie in "; filament: 2,4" (1-basiert, Projektreihenfolge).
    # Ohne diese Zuordnung landet z. B. der Verbrauch von Filament 2 fälschlich bei Filament 1.
    benutzt = []
    for t in _split_liste(header.get("filament", "")):
        try:
            benutzt.append(int(t) - 1)
        except ValueError:
            benutzt = []
            break
    if len(benutzt) != len(gramm):
        anzahl_projekt = max(len(profile), len(ids), len(farben))
        werkzeuge = sorted(t for t in e_layer if e_layer[t])
        if len(gramm) == anzahl_projekt or anzahl_projekt == 0:
            benutzt = list(range(len(gramm)))
        elif len(werkzeuge) == len(gramm):
            benutzt = werkzeuge  # aus den Filamentwechseln (M620 S<n>A) im G-Code
        else:
            raise ParserFehler("Verbrauch lässt sich den Projekt-Filamenten nicht eindeutig zuordnen")

    filamente = []
    for pos, g in enumerate(gramm):
        i = benutzt[pos]
        if g <= 0:
            continue  # Filament ist im Projekt, wird aber nicht verwendet
        # Layeranteile kumuliert
        pro_layer = e_layer.get(i, {})
        e_summe = sum(pro_layer.values())
        anteile = []
        kum = 0.0
        for L in range(0, layer_gesamt + 1):
            kum += pro_layer.get(L, 0.0)
            anteile.append(round(kum / e_summe, 5) if e_summe > 0 else round(L / layer_gesamt, 5))
        # nach dem letzten Layer evtl. noch End-G-Code: letzter Wert = 1
        anteile[-1] = 1.0
        # Aufteilung, auf Header-Gramm skaliert
        kat = e_kat.get(i, {})
        kat_summe = sum(kat.values())
        aufteilung = {k: (max(0.0, round(g * kat.get(k, 0.0) / kat_summe, 2)) if kat_summe > 0 else 0.0) for k in KATEGORIEN}
        d = wert(durchmesser, i, 1.75) or 1.75
        rho = wert(dichte, i, 1.24) or 1.24
        e_gramm = e_summe * math.pi * (d / 2) ** 2 / 1000 * rho
        filamente.append({
            "index": i,
            "gramm": round(g, 2),
            "meter": round(wert(laenge_mm, pos, 0.0) / 1000, 2),
            "profil": wert(profile, i, ""),
            "filament_id": wert(ids, i, ""),
            "farbe": (wert(farben, i, "") or "").upper(),
            "typ": wert(typen, i, ""),
            "hersteller": wert(hersteller, i, ""),
            "preis_kg": wert(kosten, i, 0.0),
            "dichte": rho,
            "durchmesser": d,
            "kosten": round(g / 1000 * (wert(kosten, i, 0.0) or 0.0), 2),
            "aufteilung": aufteilung,
            "e_gramm": round(e_gramm, 2),
            "layeranteile": anteile,
        })

    if not filamente:
        raise ParserFehler("Keine verwendeten Filamente im Header")

    ergebnis = {
        "quelle": quelle,
        "layer_gesamt": layer_gesamt,
        "gramm_gesamt": round(sum(f["gramm"] for f in filamente), 2),
        "kosten_gesamt": round(sum(f["kosten"] for f in filamente), 2),
        "drucker": config.get("printer_settings_id", "").strip('"'),
        "druckzeit": header.get("model printing time", "").split(";")[0].strip(),
        "filamente": filamente,
    }
    ergebnis["filament_schluessel"] = filament_schluessel(filamente)
    ergebnis["fingerabdruck"] = fingerabdruck(ergebnis)
    return ergebnis


def filament_schluessel(filamente: list[dict]) -> str:
    """Identität der Filamentliste: IDs + Farben in Reihenfolge."""
    return "|".join(f"{f['filament_id']}:{f['farbe'].upper()}" for f in filamente)


def fingerabdruck(daten: dict) -> str:
    basis = {
        "f": [[f["filament_id"], f["farbe"].upper(), round(f["gramm"], 2)] for f in daten["filamente"]],
        "l": daten["layer_gesamt"],
    }
    return hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()[:24]


def lese_gcode_datei(pfad: str | Path) -> dict:
    pfad = Path(pfad)
    with open(pfad, "r", encoding="utf-8", errors="replace") as f:
        return lese_gcode_zeilen(f, quelle=pfad.name)


def platten_in_3mf(pfad: str | Path) -> list[str]:
    with zipfile.ZipFile(pfad) as z:
        namen = [n for n in z.namelist() if re.fullmatch(r"Metadata/plate_\d+\.gcode", n)]
    return sorted(namen, key=lambda n: int(re.search(r"(\d+)", n).group(1)))


def lese_3mf(pfad: str | Path, platte: str | None = None) -> dict:
    pfad = Path(pfad)
    platten = platten_in_3mf(pfad)
    if not platten:
        raise ParserFehler("In der 3MF ist kein geslicter G-Code enthalten (bitte als .gcode.3mf exportieren)")
    if platte is None:
        if len(platten) > 1:
            raise ParserFehler("Mehrere Platten – bitte eine wählen")
        platte = platten[0]
    if platte not in platten:
        raise ParserFehler(f"Platte {platte} nicht gefunden")
    with zipfile.ZipFile(pfad) as z, z.open(platte) as roh:
        import io
        text = io.TextIOWrapper(roh, encoding="utf-8", errors="replace")
        return lese_gcode_zeilen(text, quelle=f"{pfad.name} ({platte.split('/')[-1]})")


def meter_zu_gramm(meter: float, dichte: float, durchmesser: float = 1.75) -> float:
    return meter * 1000 * math.pi * (durchmesser / 2) ** 2 * dichte / 1000
