"""Startprogramm für rbote.exe (PyInstaller). Ohne Parameter: Web-Oberfläche, sonst Kommandozeile."""
import sys

from zugferd2pain.__main__ import main

if __name__ == "__main__":
    doppelklick = getattr(sys, "frozen", False) and len(sys.argv) == 1
    try:
        code = main()
    except Exception as e:  # beim Doppelklick soll das Fenster nicht sofort verschwinden
        if not doppelklick:
            raise
        import traceback
        traceback.print_exc()
        print(f"\nRechnungsbote wurde wegen eines Fehlers beendet: {e}")
        code = 1
    if doppelklick:
        input("\nZum Schließen Enter drücken ...")
    sys.exit(code)
