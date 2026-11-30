"""Nicht blockierende Windows-Benachrichtigung (Toast) über PowerShell.

Startet einen versteckten PowerShell-Prozess und wartet nicht auf ihn,
damit Bambu Studio sofort weitermachen kann. Auf anderen Systemen wird
nur ins Log geschrieben.
"""
from __future__ import annotations

import base64
import subprocess
import sys
from xml.sax.saxutils import escape

# AppID von Windows PowerShell; damit erscheinen Toasts ohne eigene Registrierung
_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def toast_xml(titel: str, zeilen: list[str]) -> str:
    texte = "".join(f"<text>{escape(z)}</text>" for z in [titel, *zeilen[:2]])
    return (f'<toast duration="long"><visual><binding template="ToastGeneric">{texte}'
            f"</binding></visual></toast>")


def zeige(titel: str, zeilen: list[str]) -> bool:
    if sys.platform != "win32":
        return False
    xml = toast_xml(titel, zeilen).replace("'", "''")
    skript = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml('{xml}');"
        "$t = [Windows.UI.Notifications.ToastNotification]::new($x);"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{_APP_ID}').Show($t);"
    )
    kodiert = base64.b64encode(skript.encode("utf-16-le")).decode()
    flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-EncodedCommand", kodiert],
        creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True)
    return True


def text_aus_abgleich(meldungen: list[dict], gramm_gesamt: float) -> tuple[str, list[str]]:
    probleme = [m for m in meldungen if m["art"] != "ok"]
    if not probleme:
        return ("AMS passt", [f"Alle {len(meldungen)} Filamente liegen im AMS und reichen ({gramm_gesamt:.0f} g)."])
    titel = "AMS: " + ("1 Filament fehlt" if len(probleme) == 1 else f"{len(probleme)} Filamente fehlen")
    zeilen = [m["text"] for m in probleme]
    if len(zeilen) > 2:
        zeilen = zeilen[:1] + [f"… und {len(zeilen) - 1} weitere – Details in der Filamentverwaltung"]
    return titel, zeilen
