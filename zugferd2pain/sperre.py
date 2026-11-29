"""Sperre gegen gleichzeitigen Start auf demselben Tresor.

Der Tresor wird beim Anmelden ganz in den Speicher geladen und beim Speichern als Ganzes
zurückgeschrieben. Laufen zwei Programme (z. B. an zwei PCs mit einem gemeinsamen
Datenordner) gleichzeitig, gingen die Änderungen des einen verloren. Deshalb hält jedes
laufende Programm eine Sperre auf die Datei ``<tresor>.sperre`` neben dem Tresor.

Die Sperre ist eine Sperre des Betriebssystems (Windows: ``msvcrt.locking``, sonst
``fcntl.flock``), auch über Netzwerkfreigaben. Sie verschwindet von selbst, wenn das
Programm endet oder abstürzt; eine liegengebliebene Datei sperrt also nichts. In der Datei
steht nur, wer sie hält (Rechner, Benutzer, Startzeit), damit die Meldung das nennen kann.
"""
from __future__ import annotations

import datetime as dt
import getpass
import os
import socket
from pathlib import Path

ENDUNG = ".sperre"
_GESPERRTES_BYTE = 1 << 20  # Windows sperrt einen Bereich; hinter dem Text, damit der lesbar bleibt


class Gesperrt(RuntimeError):
    """Ein anderes Programm hält die Sperre."""


def pfad_zu(tresor: Path) -> Path:
    return tresor.with_name(tresor.name + ENDUNG)


def _sperren(datei) -> bool:
    if os.name == "nt":
        import msvcrt
        datei.seek(_GESPERRTES_BYTE)
        try:
            msvcrt.locking(datei.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl
    try:
        fcntl.flock(datei.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _entsperren(datei) -> None:
    if os.name == "nt":
        import msvcrt
        datei.seek(_GESPERRTES_BYTE)
        msvcrt.locking(datei.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(datei.fileno(), fcntl.LOCK_UN)


def _wer() -> str:
    try:
        benutzer = getpass.getuser()
    except Exception:  # z. B. ohne Benutzername in der Umgebung
        benutzer = "unbekannt"
    zeit = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    return f"Rechner {socket.gethostname()}, Windows-Benutzer {benutzer}, gestartet {zeit}"


class Sperre:
    """Exklusive Sperre auf einen Tresor; ``with Sperre(pfad): ...`` oder erwerben()/freigeben()."""

    def __init__(self, tresor: Path | str):
        self.pfad = pfad_zu(Path(tresor))
        self._datei = None

    def erwerben(self) -> None:
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        datei = open(self.pfad, "a+b")  # nicht kürzen, sonst ginge die Angabe des Halters verloren
        if not _sperren(datei):
            datei.seek(0)
            halter = datei.read(500).decode("utf-8", "replace").strip() or "unbekannt"
            datei.close()
            raise Gesperrt(
                f"Der Rechnungsbote läuft bereits mit diesem Datenordner ({halter}).\n"
                f"Bitte dort zuerst beenden (Konsolenfenster schließen) und dann hier neu starten.\n"
                f"Sperrdatei: {self.pfad}")
        datei.seek(0)
        datei.truncate()
        datei.write(_wer().encode("utf-8"))
        datei.flush()
        self._datei = datei

    def freigeben(self) -> None:
        if self._datei is None:
            return
        try:
            _entsperren(self._datei)
        except OSError:
            pass
        self._datei.close()
        self._datei = None
        try:
            self.pfad.unlink()
        except OSError:  # z. B. gerade von einem anderen Programm geöffnet; schadet nicht
            pass

    def __enter__(self) -> "Sperre":
        self.erwerben()
        return self

    def __exit__(self, *_) -> None:
        self.freigeben()
