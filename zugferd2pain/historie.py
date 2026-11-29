"""Lieferantenstamm und Zahlungshistorie in einer lokalen SQLite-Datei.

Dient zum Erkennen von
- Doppelzahlungen (gleiche Rechnung vom gleichen Lieferanten schon einmal ausgegeben),
- IBAN-Wechseln (Rechnung nennt eine andere IBAN als bisher bekannt: typisches Betrugsmuster),
und liefert eine IBAN als Vorschlag, wenn eine Rechnung keine enthält (z. B. Profil MINIMUM).
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from .anzeige import betrag_de
from .invoice import Zahlung


SCHEMA = """
CREATE TABLE IF NOT EXISTS lieferant_iban (
    lieferant TEXT NOT NULL,      -- Schlüssel: USt-IdNr./Steuernummer, sonst Name
    name      TEXT NOT NULL,
    iban      TEXT NOT NULL,
    erstmals  TEXT NOT NULL,
    zuletzt   TEXT NOT NULL,
    PRIMARY KEY (lieferant, iban)
);
CREATE TABLE IF NOT EXISTS zahlung (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    erzeugt_am      TEXT NOT NULL,
    msg_id          TEXT NOT NULL,
    ausfuehrung     TEXT,
    lieferant       TEXT NOT NULL,
    name            TEXT NOT NULL,
    rechnungsnummer TEXT NOT NULL,
    iban            TEXT NOT NULL,
    betrag          TEXT NOT NULL,
    skonto          TEXT NOT NULL DEFAULT '0',
    quelle          TEXT
);
CREATE INDEX IF NOT EXISTS zahlung_rechnung ON zahlung (lieferant, rechnungsnummer);
CREATE TABLE IF NOT EXISTS loeschprotokoll (   -- nur Anzahlen, keine personenbezogenen Daten
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    zeitpunkt TEXT NOT NULL,
    benutzer  TEXT NOT NULL,
    anlass    TEXT NOT NULL,        -- "manuell" oder "automatisch"
    lieferanten INTEGER NOT NULL,   -- gelöschte Bankverbindungen im Lieferantenstamm
    zahlungen   INTEGER NOT NULL    -- gelöschte Überweisungen
);
"""


def lieferanten_schluessel(z: Zahlung) -> str:
    basis = z.verkaeufer_id or z.verkaeufer or z.empfaenger
    return " ".join(basis.upper().split())


def _jahre_zurueck(jetzt: dt.datetime, jahre: int) -> dt.datetime:
    try:
        return jetzt.replace(year=jetzt.year - jahre)
    except ValueError:  # 29. Februar
        return jetzt.replace(year=jetzt.year - jahre, day=28)


def _suchmuster(begriff: str) -> str:
    b = begriff.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{b}%"


class Historie:
    """Lieferantenstamm und Historie, entweder im verschlüsselten Tresor (Normalfall)
    oder in einer SQLite-Datei (Tests)."""

    def __init__(self, quelle):
        self.tresor = None if isinstance(quelle, (str, Path)) else quelle
        self.pfad = str(quelle) if self.tresor is None else None
        with self._verbindung() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _verbindung(self):
        if self.tresor is not None:
            with self.tresor.verbindung() as db:
                yield db
            return
        db = sqlite3.connect(self.pfad)
        db.row_factory = sqlite3.Row
        try:
            with db:  # Transaktion: commit bei Erfolg, rollback bei Fehler
                yield db
        finally:
            db.close()

    # ------------------------------------------------------------------
    def pruefen(self, zahlungen: list[Zahlung]) -> None:
        """Ergänzt Warnungen (bestaetigen) und IBAN-Vorschläge an den Zahlungen."""
        with self._verbindung() as db:
            for z in zahlungen:
                if not (z.ok or z.nur_iban_fehlt):
                    continue
                schluessel = lieferanten_schluessel(z)
                if not schluessel:
                    continue
                if z.rechnungsnummer:
                    frueher = db.execute(
                        "SELECT erzeugt_am, msg_id, betrag FROM zahlung WHERE lieferant=? AND rechnungsnummer=? "
                        "ORDER BY erzeugt_am DESC LIMIT 1",
                        (schluessel, z.rechnungsnummer),
                    ).fetchone()
                    if frueher:
                        am = dt.datetime.fromisoformat(frueher["erzeugt_am"])
                        z.bestaetigen.append(
                            f"Rechnung {z.rechnungsnummer} wurde schon am {am:%d.%m.%Y} über {betrag_de(frueher['betrag'])} EUR "
                            f"in eine Datei geschrieben ({frueher['msg_id']}). Mögliche Doppelzahlung."
                        )
                bekannte = db.execute(
                    "SELECT iban, zuletzt FROM lieferant_iban WHERE lieferant=? ORDER BY zuletzt DESC", (schluessel,)
                ).fetchall()
                ibans = [r["iban"] for r in bekannte]
                z.bekannte_ibans = ibans
                # Nennt die Rechnung mehrere Konten, das bekannte vorwählen (zuletzt genutztes zuerst).
                treffer = [i for i in ibans if any(k["iban"] == i for k in z.auswahl_konten)]
                if treffer and z.iban not in ibans:
                    z.waehle_konto(treffer[0])
                if treffer and len(z.auswahl_konten) > 1:
                    z.hinweise = [h for h in z.hinweise if "Bankverbindungen; vorausgewählt" not in h]
                    z.hinweise.append(
                        f"Rechnung nennt {len(z.auswahl_konten)} Bankverbindungen; vorausgewählt ist {z.iban}, "
                        "an die dieser Lieferant schon bezahlt wurde."
                    )
                if z.iban and ibans and not treffer:
                    z.bestaetigen.append(
                        f"Neue Bankverbindung: Bisher wurde an {', '.join(ibans)} gezahlt, die Rechnung nennt {z.iban}. "
                        "Das ist ein typisches Muster bei Rechnungsbetrug. Bitte beim Lieferanten telefonisch prüfen."
                    )
                if z.iban_fehlt and ibans:
                    z.iban_vorschlag = ibans[0]

    @staticmethod
    def _inzwischen(db, zahlungen: list[Zahlung], bekannt_bis: int) -> list[tuple[Zahlung, str]]:
        ergebnis = []
        for z in zahlungen:
            schluessel = lieferanten_schluessel(z)
            if not (schluessel and z.rechnungsnummer):
                continue
            r = db.execute(
                "SELECT erzeugt_am, msg_id, betrag FROM zahlung WHERE lieferant=? AND rechnungsnummer=? AND id > ? "
                "ORDER BY id DESC LIMIT 1", (schluessel, z.rechnungsnummer, bekannt_bis)).fetchone()
            if r:
                am = dt.datetime.fromisoformat(r["erzeugt_am"])
                ergebnis.append((z, f"Rechnung {z.rechnungsnummer} wurde inzwischen ({am:%d.%m.%Y %H:%M}) über "
                                    f"{betrag_de(r['betrag'])} EUR in eine Datei geschrieben ({r['msg_id']}). "
                                    "Mögliche Doppelzahlung."))
        return ergebnis

    @staticmethod
    def _nummer(db) -> int:
        return db.execute("SELECT COALESCE(MAX(seq), 0) FROM sqlite_sequence WHERE name='zahlung'").fetchone()[0]

    def letzte_nummer(self) -> int:
        """Höchste bisher vergebene Nummer einer protokollierten Zahlung (AUTOINCREMENT, nie wiederverwendet)."""
        with self._verbindung() as db:
            return self._nummer(db)

    def speichern(self, zahlungen: list[Zahlung], msg_id: str, jetzt: dt.datetime | None = None,
                  bekannt_bis: int | None = None, alle: list[Zahlung] | None = None) -> list[tuple[Zahlung, str]]:
        """Protokolliert die Zahlungen und gibt eine leere Liste zurück.

        Mit ``bekannt_bis`` (``letzte_nummer()`` zum Zeitpunkt der Prüfung auf Doppelzahlungen) wird
        im selben gesperrten Schritt vorher nachgesehen, ob eine der Rechnungen inzwischen, z. B. in
        einem anderen Browserfenster, in eine Datei geschrieben wurde. Dann wird nichts gespeichert;
        die Liste nennt alle betroffenen Rechnungen aus ``alle`` (Standard: ``zahlungen``) mit Warnung,
        und ``self.stand`` enthält die Nummer, bis zu der jetzt geprüft ist.
        """
        jetzt_s = (jetzt or dt.datetime.now()).replace(microsecond=0).isoformat()
        with self._verbindung() as db:
            if bekannt_bis is not None:
                gewaehlt = {id(z) for z in zahlungen}
                inzwischen = self._inzwischen(db, alle if alle is not None else zahlungen, bekannt_bis)
                if any(id(z) in gewaehlt for z, _ in inzwischen):
                    self.stand = self._nummer(db)
                    return inzwischen
            for z in zahlungen:
                schluessel = lieferanten_schluessel(z)
                tag = z.ausfuehrung
                db.execute(
                    "INSERT INTO zahlung (erzeugt_am, msg_id, ausfuehrung, lieferant, name, rechnungsnummer, iban, "
                    "betrag, skonto, quelle) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (jetzt_s, msg_id, tag.isoformat() if tag else None, schluessel, z.empfaenger,
                     z.rechnungsnummer or "", z.iban, f"{z.betrag:.2f}",
                     f"{z.skonto_abzug if z.skonto_anwenden else Decimal(0):.2f}", z.quelle),
                )
                db.execute(
                    "INSERT INTO lieferant_iban (lieferant, name, iban, erstmals, zuletzt) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(lieferant, iban) DO UPDATE SET zuletzt=excluded.zuletzt, name=excluded.name",
                    (schluessel, z.verkaeufer or z.empfaenger, z.iban, jetzt_s, jetzt_s),
                )
        return []

    # ------------------------------------------------------------------
    def lieferanten(self, suche: str = "") -> list[sqlite3.Row]:
        sql, werte = "SELECT lieferant, name, iban, erstmals, zuletzt FROM lieferant_iban", []
        if suche.strip():
            sql += " WHERE name LIKE ? ESCAPE '\\' OR lieferant LIKE ? ESCAPE '\\' OR iban LIKE ? ESCAPE '\\'"
            werte = [_suchmuster(suche)] * 2 + [_suchmuster(suche.replace(" ", "").upper())]
        with self._verbindung() as db:
            return db.execute(sql + " ORDER BY name, zuletzt DESC", werte).fetchall()

    def letzte_zahlungen(self, anzahl: int | None = 500, suche: str = "") -> list[sqlite3.Row]:
        sql, werte = "SELECT * FROM zahlung", []
        if suche.strip():
            m = _suchmuster(suche)
            sql += (" WHERE name LIKE ? ESCAPE '\\' OR lieferant LIKE ? ESCAPE '\\' OR iban LIKE ? ESCAPE '\\'"
                    " OR rechnungsnummer LIKE ? ESCAPE '\\' OR msg_id LIKE ? ESCAPE '\\' OR quelle LIKE ? ESCAPE '\\'")
            werte = [m, m, _suchmuster(suche.replace(" ", "").upper()), m, m, m]
        sql += " ORDER BY erzeugt_am DESC, id DESC"
        if anzahl:
            sql += f" LIMIT {int(anzahl)}"
        with self._verbindung() as db:
            return db.execute(sql, werte).fetchall()

    def anzahl(self) -> tuple[int, int]:
        with self._verbindung() as db:
            return (db.execute("SELECT count(*) FROM lieferant_iban").fetchone()[0],
                    db.execute("SELECT count(*) FROM zahlung").fetchone()[0])

    # ------------------------------------------------------------------ Löschen (DSGVO)
    def _protokollieren(self, db, benutzer: str, anlass: str, n_lief: int, n_zahl: int, jetzt=None) -> None:
        if n_lief or n_zahl:
            db.execute("INSERT INTO loeschprotokoll (zeitpunkt, benutzer, anlass, lieferanten, zahlungen) VALUES (?,?,?,?,?)",
                       ((jetzt or dt.datetime.now()).replace(microsecond=0).isoformat(), benutzer, anlass, n_lief, n_zahl))

    def lieferanten_loeschen(self, eintraege: list[tuple[str, str]], benutzer: str,
                             mit_zahlungen: bool = False) -> tuple[int, int]:
        """Löscht Bankverbindungen (Lieferant, IBAN); auf Wunsch auch alle Überweisungen an diese Lieferanten."""
        n_lief = n_zahl = 0
        with self._verbindung() as db:
            for lieferant, iban in eintraege:
                n_lief += db.execute("DELETE FROM lieferant_iban WHERE lieferant=? AND iban=?", (lieferant, iban)).rowcount
            if mit_zahlungen:
                for lieferant in {l for l, _ in eintraege}:
                    n_zahl += db.execute("DELETE FROM zahlung WHERE lieferant=?", (lieferant,)).rowcount
            self._protokollieren(db, benutzer, "manuell", n_lief, n_zahl)
        return n_lief, n_zahl

    def zahlungen_loeschen(self, ids: list[int], benutzer: str) -> int:
        n = 0
        with self._verbindung() as db:
            for i in ids:
                n += db.execute("DELETE FROM zahlung WHERE id=?", (int(i),)).rowcount
            self._protokollieren(db, benutzer, "manuell", 0, n)
        return n

    def aufraeumen(self, jahre_lieferanten: int, jahre_zahlungen: int,
                   jetzt: dt.datetime | None = None) -> tuple[int, int]:
        """Automatische Löschung: Lieferanten, an die seit x Jahren nichts mehr überwiesen wurde
        (mit allen Bankverbindungen), und Überweisungen, die älter als y Jahre sind. 0 = nie löschen."""
        jetzt = jetzt or dt.datetime.now()
        n_lief = n_zahl = 0
        with self._verbindung() as db:
            if jahre_lieferanten and jahre_lieferanten > 0:
                grenze = _jahre_zurueck(jetzt, int(jahre_lieferanten)).isoformat()
                n_lief = db.execute(
                    "DELETE FROM lieferant_iban WHERE lieferant IN "
                    "(SELECT lieferant FROM lieferant_iban GROUP BY lieferant HAVING max(zuletzt) < ?)", (grenze,)
                ).rowcount
            if jahre_zahlungen and jahre_zahlungen > 0:
                grenze = _jahre_zurueck(jetzt, int(jahre_zahlungen)).isoformat()
                n_zahl = db.execute("DELETE FROM zahlung WHERE erzeugt_am < ?", (grenze,)).rowcount
            self._protokollieren(db, "automatisch", "automatisch", n_lief, n_zahl, jetzt)
        return n_lief, n_zahl

    def loeschprotokoll(self, anzahl: int = 50) -> list[sqlite3.Row]:
        with self._verbindung() as db:
            return db.execute("SELECT * FROM loeschprotokoll ORDER BY id DESC LIMIT ?", (anzahl,)).fetchall()
