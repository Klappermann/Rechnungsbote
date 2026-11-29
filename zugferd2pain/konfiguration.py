"""Auftraggeber- und Programmeinstellungen (konfiguration.json)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import datenordner



@dataclass
class Auftraggeber:
    name: str = ""
    iban: str = ""
    bic: str = ""            # optional; leer = "NOTPROVIDED"
    strasse: str = ""        # optional, strukturierte Adresse
    plz: str = ""
    ort: str = ""
    land: str = "DE"


@dataclass
class Optionen:
    # "faelligkeit": Ausführung zum Fälligkeitsdatum der Rechnung (frühestens heute)
    # "sofort": alle Zahlungen zum nächstmöglichen Termin (heute)
    ausfuehrung: str = "faelligkeit"
    sammelbuchung: bool = False       # BtchBookg (false = Einzelbuchungen auf dem Kontoauszug)
    zeichensatz: str = "dk"           # "dk" (Umlaute, ß und & erlaubt, deutsche Banken) oder "epc" (nur Basiszeichen)
    empfaengeradresse: bool = True    # Adresse des Empfängers mitsenden, wenn vollständig
    auftraggeberadresse: bool = True  # nur wenn Ort und Land eingetragen sind
    # Automatische Löschung (DSGVO, Datensparsamkeit); 0 = nie
    loeschen_lieferanten_jahre: int = 3      # Lieferanten ohne neue Rechnung seit x Jahren
    loeschen_ueberweisungen_jahre: int = 3   # erzeugte Überweisungen älter als x Jahre


@dataclass
class Konfiguration:
    auftraggeber: Auftraggeber = field(default_factory=Auftraggeber)
    optionen: Optionen = field(default_factory=Optionen)

    def fehlende_angaben(self) -> list[str]:
        from .iban import bic_gueltig, iban_gueltig
        fehler = []
        if not self.auftraggeber.name.strip():
            fehler.append("Name des Auftraggebers fehlt.")
        if not iban_gueltig(self.auftraggeber.iban):
            fehler.append("IBAN des Auftraggebers fehlt oder ist ungültig.")
        if self.auftraggeber.bic and not bic_gueltig(self.auftraggeber.bic):
            fehler.append("BIC des Auftraggebers ist ungültig.")
        return fehler


def stand(pfad: Path | None = None) -> str:
    """Prüfsumme der gespeicherten Einstellungen, um gleichzeitige Änderungen zu erkennen."""
    pfad = pfad or datenordner.konfig_pfad()
    return hashlib.sha256(pfad.read_bytes()).hexdigest()[:16] if pfad.exists() else "neu"


def laden(pfad: Path | None = None) -> Konfiguration:
    pfad = pfad or datenordner.konfig_pfad()
    if not pfad.exists():
        return Konfiguration()
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    return Konfiguration(
        auftraggeber=Auftraggeber(**{k: v for k, v in daten.get("auftraggeber", {}).items() if k in Auftraggeber.__dataclass_fields__}),
        optionen=Optionen(**{k: v for k, v in daten.get("optionen", {}).items() if k in Optionen.__dataclass_fields__}),
    )


def speichern(konfig: Konfiguration, pfad: Path | None = None) -> None:
    pfad = pfad or datenordner.konfig_pfad()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(asdict(konfig), indent=2, ensure_ascii=False), encoding="utf-8")
