"""Fester Datenordner für Tresor und Einstellungen.

Tresor und Einstellungen liegen in einem festen Ordner je Benutzer:

- Windows: ``%LOCALAPPDATA%\\Rechnungsbote``
- macOS:   ``~/Library/Application Support/Rechnungsbote``
- Linux:   ``$XDG_DATA_HOME/Rechnungsbote`` bzw. ``~/.local/share/Rechnungsbote``

Überschreiben lässt sich das mit ``--datenordner`` bzw. der Umgebungsvariablen
``RECHNUNGSBOTE_DATEN``; einzelne Dateien mit ``RECHNUNGSBOTE_TRESOR`` und
``RECHNUNGSBOTE_KONFIG``. Die alten Namen ``ZUGFERD2PAIN_*`` gelten weiter.

``umziehen()`` holt bestehende Dateien früherer Versionen in den Datenordner:
aus dem alten Datenordner ``zugferd2pain`` (Version 0.6) sowie aus Arbeits- und
Programmordner (bis Version 0.5), auch unter dem alten Dateinamen
``zugferd2pain.tresor``. Es wird erst kopiert und Byte für Byte verglichen; erst danach
wird die alte Datei in ``<name>.umgezogen`` umbenannt (nicht gelöscht).
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

NAME = "Rechnungsbote"
APP_ORDNER = "Rechnungsbote"
TRESOR_DATEI = "rechnungsbote.tresor"
KONFIG_DATEI = "konfiguration.json"
ENDUNG_UMGEZOGEN = ".umgezogen"

ALTER_APP_ORDNER = "zugferd2pain"           # Version 0.6
ALTE_TRESOR_DATEI = "zugferd2pain.tresor"   # bis Version 0.6


def _env(schluessel: str) -> str | None:
    return os.environ.get(f"RECHNUNGSBOTE_{schluessel}") or os.environ.get(f"ZUGFERD2PAIN_{schluessel}") or None


def _basis() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def ordner() -> Path:
    eigen = _env("DATEN")
    return Path(eigen).expanduser() if eigen else _basis() / APP_ORDNER


def tresor_pfad() -> Path:
    eigen = _env("TRESOR")
    return Path(eigen).expanduser() if eigen else ordner() / TRESOR_DATEI


def konfig_pfad() -> Path:
    eigen = _env("KONFIG")
    return Path(eigen).expanduser() if eigen else ordner() / KONFIG_DATEI


def alte_orte() -> list[Path]:
    """Ordner, in denen frühere Versionen ihre Dateien abgelegt haben (wichtigster zuerst)."""
    orte = [_basis() / ALTER_APP_ORDNER, ordner(),  # ordner(): alter Dateiname im neuen Ordner
            Path.cwd(), Path(__file__).resolve().parent.parent]  # Arbeitsordner und Programmordner (start.bat)
    if getattr(sys, "frozen", False):
        orte.append(Path(sys.executable).resolve().parent)
    ergebnis: list[Path] = []
    for o in orte:
        try:
            o = o.resolve()
        except OSError:
            continue
        if o not in ergebnis:
            ergebnis.append(o)
    return ergebnis


def _gleich(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


def _datei_umziehen(alt: Path, neu: Path) -> str:
    neu.parent.mkdir(parents=True, exist_ok=True)
    tmp = neu.with_name(neu.name + ".kopie")
    shutil.copy2(alt, tmp)
    if not _gleich(alt, tmp):
        tmp.unlink(missing_ok=True)
        raise OSError(f"Kopie von {alt} ist nicht identisch, Umzug abgebrochen.")
    os.replace(tmp, neu)
    alt.rename(alt.with_name(alt.name + ENDUNG_UMGEZOGEN))
    return f"{alt} nach {neu} verschoben (alte Datei umbenannt in {alt.name}{ENDUNG_UMGEZOGEN})."


def umziehen(orte: list[Path] | None = None) -> list[str]:
    """Bestehende Tresor- und Einstellungsdateien in den Datenordner holen. Gibt Meldungen zurück."""
    meldungen: list[str] = []
    gruppen: list[list[tuple[str, Path]]] = []  # je Gruppe: (alter Name, neues Ziel); .bak nur zusammen mit dem Tresor
    if not _env("TRESOR"):
        t = tresor_pfad()
        bak = t.with_name(t.name + ".bak")
        for alter_name in (TRESOR_DATEI, ALTE_TRESOR_DATEI):
            gruppen.append([(alter_name, t), (alter_name + ".bak", bak)])
    if not _env("KONFIG"):
        gruppen.append([(KONFIG_DATEI, konfig_pfad())])
    for ort in orte if orte is not None else alte_orte():
        for gruppe in gruppen:
            hauptdatei_bleibt = False
            for i, (name, neu) in enumerate(gruppe):
                alt = ort / name
                if not alt.is_file() or (i > 0 and hauptdatei_bleibt):
                    continue
                try:
                    if alt.resolve() == neu.resolve():
                        continue
                except OSError:
                    pass
                if neu.exists():
                    if not _gleich(alt, neu):
                        meldungen.append(f"Hinweis: {alt} wurde nicht übernommen, weil {neu} schon existiert. "
                                         "Bitte prüfen, welche Datei die richtige ist.")
                    hauptdatei_bleibt = hauptdatei_bleibt or i == 0
                    continue
                try:
                    meldungen.append(_datei_umziehen(alt, neu))
                except OSError as e:
                    meldungen.append(f"Fehler beim Umzug von {alt}: {e} Die alte Datei bleibt unverändert.")
                    hauptdatei_bleibt = hauptdatei_bleibt or i == 0
    return meldungen
