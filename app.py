"""Schichtwerk – startet das Programmfenster.

Läuft nur, solange das Fenster offen ist. Kein Server nach außen, kein
Hintergrunddienst. Ein zweiter Start holt das vorhandene Fenster nach vorn.
"""
import logging
import sys
from pathlib import Path

BASIS = Path(__file__).resolve().parent
sys.path.insert(0, str(BASIS))
(BASIS / "logs").mkdir(exist_ok=True)
logging.basicConfig(filename=str(BASIS / "logs" / "app.log"), level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(message)s")

TITEL = "Schichtwerk"
_MUTEX = None


def andere_instanz_aktiv() -> bool:
    """True, wenn die App schon läuft (Windows-Mutex). Holt dann deren Fenster nach vorn."""
    global _MUTEX
    if sys.platform != "win32":
        return False
    import ctypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    # Alter Name bleibt, damit auch eine noch offene Vorversion als laufende Instanz erkannt wird
    _MUTEX = k32.CreateMutexW(None, False, "Local\\Filamentverwaltung_Einzelinstanz")
    if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        hwnd = u32.FindWindowW(None, TITEL)
        if hwnd:
            u32.ShowWindow(hwnd, 9)  # SW_RESTORE
            u32.SetForegroundWindow(hwnd)
        return True
    return False


def main():
    if andere_instanz_aktiv():
        return
    import webview
    from fv.api import Api

    api = Api()
    fenster = webview.create_window(
        TITEL, url=str(BASIS / "web" / "index.html"), js_api=api,
        width=1280, height=860, min_size=(960, 640), text_select=True)
    api._fenster = fenster
    logging.info("App gestartet")
    webview.start(debug="--debug" in sys.argv)
    logging.info("App beendet")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("App-Fehler")
        raise
