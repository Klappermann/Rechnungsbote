"""Rechnungsbote – Aufruf (rbote.exe oder python -m zugferd2pain):
  rbote                                       Web-Oberfläche starten
  rbote umwandeln A.pdf B.pdf -o ueberweisungen.xml
  --datenordner ORDNER                        anderer Ort für Tresor und Einstellungen
"""
from __future__ import annotations

import argparse
import getpass
import glob
import os
import sys
from pathlib import Path

from . import datei_lesen, datenordner, duplikate_markieren
from .sperre import Gesperrt, Sperre
from . import konfiguration as kfg
from .historie import Historie
from .tresor import Tresor, TresorFehler
from .pain001 import erzeugen


def main(argv=None) -> int:
    gemeinsam = argparse.ArgumentParser(add_help=False)
    gemeinsam.add_argument("--datenordner", type=Path, default=argparse.SUPPRESS,
                           help=f"Ordner für Tresor und Einstellungen (Standard: {datenordner.ordner()})")
    p = argparse.ArgumentParser(prog="rbote", parents=[gemeinsam],
                                description=f"{datenordner.NAME}: E-Rechnungen (ZUGFeRD, Factur-X, XRechnung) in SEPA-Überweisungen (pain.001) umwandeln. Ohne Befehl startet die Web-Oberfläche.")
    from . import __version__
    p.add_argument("--version", action="version", version=f"{datenordner.NAME} {__version__}")
    unter = p.add_subparsers(dest="befehl")
    w = unter.add_parser("web", help="Web-Oberfläche starten (Standard)", parents=[gemeinsam])
    w.add_argument("--port", type=int, default=8765)
    w.add_argument("--kein-browser", action="store_true")
    u = unter.add_parser("umwandeln", help="Dateien direkt in eine pain.001-Datei umwandeln", parents=[gemeinsam])
    u.add_argument("dateien", nargs="+", type=Path)
    u.add_argument("-o", "--ausgabe", type=Path, required=True)
    u.add_argument("-k", "--konfig", type=Path, default=None, help="Einstellungsdatei (Standard: im Datenordner)")
    u.add_argument("--ohne-skonto", action="store_true", help="immer den vollen Betrag überweisen")
    u.add_argument("--warnungen-bestaetigen", action="store_true",
                   help="auch Rechnungen mit Warnung (Doppelzahlung, neue IBAN) übernehmen")
    u.add_argument("--ohne-historie", action="store_true", help="Lieferantenstamm/Historie nicht nutzen")
    u.add_argument("-b", "--benutzer", help="Benutzername für den verschlüsselten Tresor (Passwort wird abgefragt)")
    a = p.parse_args(argv)
    if getattr(a, "datenordner", None):
        os.environ["RECHNUNGSBOTE_DATEN"] = str(a.datenordner.resolve())

    # Nur ein Programm gleichzeitig je Tresor, sonst gingen Änderungen verloren (siehe sperre.py)
    sperre = None
    if a.befehl in (None, "web") or not a.ohne_historie:
        sperre = Sperre(datenordner.tresor_pfad())
        try:
            sperre.erwerben()
        except Gesperrt as e:
            print(e, file=sys.stderr)
            _warten_vor_dem_schliessen()
            return 3
        except OSError as e:
            print(f"Die Sperrdatei {sperre.pfad} lässt sich nicht anlegen: {e}", file=sys.stderr)
            _warten_vor_dem_schliessen()
            return 3
    try:
        return _ausfuehren(a)
    finally:
        if sperre:
            sperre.freigeben()


def _warten_vor_dem_schliessen() -> None:
    """Bei Doppelklick auf rbote.exe schlösse sich das Fenster sonst, bevor man die Meldung lesen kann."""
    if getattr(sys, "frozen", False) and sys.stdin and sys.stdin.isatty():
        try:
            input("\nZum Schließen Enter drücken …")
        except EOFError:
            pass


def _ausfuehren(a: argparse.Namespace) -> int:
    for meldung in datenordner.umziehen():
        print(meldung, file=sys.stderr)

    if a.befehl in (None, "web"):
        from .web import starten
        starten(port=getattr(a, "port", 8765), browser=not getattr(a, "kein_browser", False))
        return 0

    dateien = []
    for d in a.dateien:  # Windows-Eingabeaufforderung erweitert *.pdf nicht selbst
        treffer = sorted(glob.glob(str(d))) if glob.has_magic(str(d)) else []
        dateien += [Path(t) for t in treffer] or [d]
    zahlungen = [datei_lesen(d.name, d.read_bytes()) for d in dateien]
    duplikate_markieren(zahlungen)
    historie = None
    tresor = Tresor()
    if not a.ohne_historie:
        if not tresor.existiert():
            print("Hinweis: Noch kein Tresor eingerichtet (Web-Oberfläche starten); Historie wird nicht genutzt.",
                  file=sys.stderr)
        else:
            name = a.benutzer or input("Benutzername: ")
            try:
                tresor.anmelden(name, getpass.getpass("Passwort: "))
            except TresorFehler as e:
                print(e, file=sys.stderr)
                return 1
            historie = Historie(tresor)
    if historie:
        historie.pruefen(zahlungen)
    for z in zahlungen:
        if a.ohne_skonto:
            z.skonto_setzen(False)
    auswahl = [z for z in zahlungen if z.ok and (a.warnungen_bestaetigen or not z.bestaetigen)]
    for z in zahlungen:
        status = "OK  " if any(z is x for x in auswahl) else "SKIP"
        betrag = f"{z.betrag:.2f}" if z.betrag is not None else "-"
        print(f"{status} {z.quelle}: {z.empfaenger} {z.iban} {betrag} EUR")
        for f in z.fehler:
            print(f"     Fehler: {f}")
        for w in z.bestaetigen:
            print(f"     Warnung: {w}")
        for h in z.hinweise:
            print(f"     Hinweis: {h}")
    try:
        xml, msg_id = erzeugen(auswahl, kfg.laden(a.konfig))
    except ValueError as e:
        print(f"Keine Datei erzeugt: {e}", file=sys.stderr)
        return 1
    a.ausgabe.write_bytes(xml)
    if historie:
        historie.speichern(auswahl, msg_id)
    print(f"{len(auswahl)} Überweisungen in {a.ausgabe} geschrieben (MsgId {msg_id}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
