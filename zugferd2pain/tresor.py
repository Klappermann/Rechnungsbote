"""Verschlüsselte Ablage für Lieferantenstamm und Historie (DSGVO).

Aufbau der Datei ``zugferd2pain.tresor`` (JSON):

- ``daten``: die komplette SQLite-Datenbank als SQL-Abzug, komprimiert und mit
  AES-256-GCM verschlüsselt. Entschlüsselt liegt sie nur im Arbeitsspeicher
  (``:memory:``), nie unverschlüsselt auf der Festplatte.
- ``benutzer``: je Benutzer der Datenschlüssel, verschlüsselt mit einem Schlüssel,
  der per scrypt aus dem Passwort abgeleitet wird. Wer sein Passwort kennt, kann den
  Datenschlüssel entpacken; ein falsches Passwort scheitert an der GCM-Prüfung.
  Benutzername und Administratorrecht sind als "associated data" mit eingebunden,
  lassen sich also nicht unbemerkt in der Datei ändern.
- ``wiederherstellung``: derselbe Datenschlüssel, verschlüsselt mit dem
  Wiederherstellungsschlüssel, der beim Einrichten einmal angezeigt wird.

Es wird nur ``cryptography`` gebraucht (gibt es für Windows als fertiges Paket).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import zlib
from contextlib import contextmanager
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import datenordner

FORMAT = "zugferd2pain-tresor"
VERSION = 1
KDF = {"n": 2**15, "r": 8, "p": 1}  # scrypt, ca. 32 MB und ~0,1 s je Versuch
MIN_PASSWORT = 10
NAME_ZEICHEN = re.compile(r"[\w.@-]+(?: [\w.@-]+)*")  # Buchstaben (auch Umlaute), Ziffern, . @ - und einzelne Leerzeichen
NAME_MAX = 40


class TresorFehler(Exception):
    """Fehler, die dem Benutzer angezeigt werden dürfen."""


class TresorGesperrt(TresorFehler):
    pass


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


def _ableiten(geheimnis: str, salz: bytes, kdf: dict) -> bytes:
    return hashlib.scrypt(geheimnis.encode("utf-8"), salt=salz, n=kdf["n"], r=kdf["r"], p=kdf["p"],
                          maxmem=256 * 1024 * 1024, dklen=32)


def _verschluesseln(schluessel: bytes, klartext: bytes, aad: bytes) -> str:
    nonce = secrets.token_bytes(12)
    return _b64(nonce + AESGCM(schluessel).encrypt(nonce, klartext, aad))


def _entschluesseln(schluessel: bytes, text: str, aad: bytes) -> bytes:
    roh = _unb64(text)
    return AESGCM(schluessel).decrypt(roh[:12], roh[12:], aad)


def _aad_benutzer(name: str, admin: bool) -> bytes:
    return f"benutzer\x00{name.casefold()}\x00{int(bool(admin))}".encode("utf-8")


def _normalisiere_wkey(text: str) -> str:
    return "".join(ch for ch in (text or "").upper() if ch.isalnum())


def name_pruefen(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise TresorFehler("Bitte einen Benutzernamen angeben.")
    if len(name) > NAME_MAX or not NAME_ZEICHEN.fullmatch(name):
        raise TresorFehler(f"Benutzernamen dürfen nur Buchstaben, Ziffern, Punkt, @, Bindestrich, Unterstrich und "
                           f"einzelne Leerzeichen enthalten (höchstens {NAME_MAX} Zeichen).")
    return name


def passwort_pruefen(passwort: str) -> None:
    if len(passwort or "") < MIN_PASSWORT:
        raise TresorFehler(f"Das Passwort muss mindestens {MIN_PASSWORT} Zeichen lang sein.")


class Tresor:
    def __init__(self, pfad: Path | str | None = None):
        self.pfad = Path(pfad) if pfad is not None else datenordner.tresor_pfad()
        self._lock = threading.RLock()
        self._kopf: dict | None = None
        self._dek: bytes | None = None
        self._db: sqlite3.Connection | None = None

    # ------------------------------------------------------------------ Zustand
    def existiert(self) -> bool:
        return self.pfad.exists()

    @property
    def offen(self) -> bool:
        return self._db is not None

    def _kopf_laden(self) -> dict:
        daten = json.loads(self.pfad.read_text(encoding="utf-8"))
        if daten.get("format") != FORMAT:
            raise TresorFehler(f"{self.pfad} ist keine Tresor-Datei des Rechnungsboten.")
        if daten.get("version", 0) > VERSION:
            raise TresorFehler("Die Tresor-Datei stammt von einer neueren Programmversion.")
        return daten

    def benutzer(self) -> list[dict]:
        kopf = self._kopf if self._kopf is not None else (self._kopf_laden() if self.existiert() else {"benutzer": []})
        return [{"name": b["name"], "admin": b["admin"]} for b in kopf["benutzer"]]

    def _finde(self, name: str) -> dict | None:
        for b in self._kopf["benutzer"]:
            if b["name"].casefold() == (name or "").strip().casefold():
                return b
        return None

    def _eintrag(self, name: str, passwort: str, admin: bool) -> dict:
        salz = secrets.token_bytes(16)
        kek = _ableiten(passwort, salz, KDF)
        return {"name": name, "admin": bool(admin), "salz": _b64(salz), "kdf": dict(KDF),
                "schluessel": _verschluesseln(kek, self._dek, _aad_benutzer(name, admin))}

    def _wkey_setzen(self) -> str:
        roh = base64.b32encode(secrets.token_bytes(20)).decode("ascii")  # 32 Zeichen, 160 Bit
        salz = secrets.token_bytes(16)
        kek = _ableiten(roh, salz, KDF)
        self._kopf["wiederherstellung"] = {"salz": _b64(salz), "kdf": dict(KDF),
                                           "schluessel": _verschluesseln(kek, self._dek, b"wiederherstellung")}
        return "-".join(roh[i:i + 4] for i in range(0, len(roh), 4))

    # ------------------------------------------------------------------ Einrichten / Anmelden
    def einrichten(self, name: str, passwort: str) -> str:
        """Legt den Tresor mit dem ersten Benutzer (Administrator) an. Gibt den Wiederherstellungsschlüssel zurück."""
        with self._lock:
            if self.existiert():
                raise TresorFehler("Der Tresor ist bereits eingerichtet.")
            name = name_pruefen(name)
            passwort_pruefen(passwort)
            self._dek = AESGCM.generate_key(bit_length=256)
            self._kopf = {"format": FORMAT, "version": VERSION, "benutzer": []}
            self._kopf["benutzer"].append(self._eintrag(name, passwort, True))
            wkey = self._wkey_setzen()
            self._db = sqlite3.connect(":memory:", check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._speichern()
            return wkey

    def _oeffnen(self, dek: bytes, kopf: dict) -> None:
        roh = _entschluesseln(dek, kopf["daten"], b"daten")
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.executescript(zlib.decompress(roh).decode("utf-8"))
        self._kopf, self._dek, self._db = kopf, dek, db

    def anmelden(self, name: str, passwort: str) -> dict:
        """Prüft das Passwort und öffnet den Tresor. Gibt {"name", "admin"} zurück."""
        with self._lock:
            if not self.existiert():
                raise TresorFehler("Der Tresor ist noch nicht eingerichtet.")
            kopf = self._kopf if self.offen else self._kopf_laden()
            eintrag = next((b for b in kopf["benutzer"] if b["name"].casefold() == (name or "").strip().casefold()), None)
            if eintrag is None:
                _ableiten(passwort or "", b"0" * 16, KDF)  # gleiche Rechenzeit wie bei bekanntem Namen
                raise TresorFehler("Benutzername oder Passwort ist falsch.")
            try:
                kek = _ableiten(passwort or "", _unb64(eintrag["salz"]), eintrag["kdf"])
                dek = _entschluesseln(kek, eintrag["schluessel"], _aad_benutzer(eintrag["name"], eintrag["admin"]))
            except InvalidTag:
                raise TresorFehler("Benutzername oder Passwort ist falsch.") from None
            if not self.offen:
                self._oeffnen(dek, kopf)
            return {"name": eintrag["name"], "admin": eintrag["admin"]}

    def wiederherstellen(self, name: str, wkey: str, neues_passwort: str) -> dict:
        """Setzt mit dem Wiederherstellungsschlüssel ein neues Passwort für einen Benutzer."""
        with self._lock:
            passwort_pruefen(neues_passwort)
            kopf = self._kopf if self.offen else self._kopf_laden()
            w = kopf.get("wiederherstellung")
            try:
                if not w:
                    raise InvalidTag
                kek = _ableiten(_normalisiere_wkey(wkey), _unb64(w["salz"]), w["kdf"])
                dek = _entschluesseln(kek, w["schluessel"], b"wiederherstellung")
            except InvalidTag:
                raise TresorFehler("Der Wiederherstellungsschlüssel ist falsch.") from None
            if not self.offen:
                self._oeffnen(dek, kopf)
            eintrag = self._finde(name)
            if eintrag is None:
                raise TresorFehler("Diesen Benutzer gibt es nicht.")
            eintrag.update(self._eintrag(eintrag["name"], neues_passwort, eintrag["admin"]))
            self._speichern()
            return {"name": eintrag["name"], "admin": eintrag["admin"]}

    def sperren(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
            self._db = self._dek = self._kopf = None

    # ------------------------------------------------------------------ Benutzerverwaltung (Tresor muss offen sein)
    def _offen_pruefen(self) -> None:
        if not self.offen:
            raise TresorGesperrt("Der Tresor ist gesperrt. Bitte anmelden.")

    def benutzer_anlegen(self, name: str, passwort: str, admin: bool = False) -> None:
        with self._lock:
            self._offen_pruefen()
            name = name_pruefen(name)
            if self._finde(name):
                raise TresorFehler(f"Den Benutzer {name} gibt es schon.")
            passwort_pruefen(passwort)
            self._kopf["benutzer"].append(self._eintrag(name, passwort, admin))
            self._speichern()

    def passwort_setzen(self, name: str, passwort: str) -> None:
        with self._lock:
            self._offen_pruefen()
            passwort_pruefen(passwort)
            eintrag = self._finde(name)
            if eintrag is None:
                raise TresorFehler("Diesen Benutzer gibt es nicht.")
            eintrag.update(self._eintrag(eintrag["name"], passwort, eintrag["admin"]))
            self._speichern()

    def benutzer_loeschen(self, name: str) -> None:
        with self._lock:
            self._offen_pruefen()
            eintrag = self._finde(name)
            if eintrag is None:
                raise TresorFehler("Diesen Benutzer gibt es nicht.")
            if eintrag["admin"] and sum(1 for b in self._kopf["benutzer"] if b["admin"]) == 1:
                raise TresorFehler("Der letzte Administrator kann nicht gelöscht werden.")
            self._kopf["benutzer"].remove(eintrag)
            self._speichern()

    def neuer_wiederherstellungsschluessel(self) -> str:
        with self._lock:
            self._offen_pruefen()
            wkey = self._wkey_setzen()
            self._speichern()
            return wkey

    # ------------------------------------------------------------------ Datenbank
    @contextmanager
    def verbindung(self):
        """Transaktion auf der entschlüsselten Datenbank; Änderungen werden danach verschlüsselt gespeichert."""
        with self._lock:
            self._offen_pruefen()
            vorher = self._db.total_changes
            with self._db:
                yield self._db
            if self._db.total_changes != vorher:
                self._speichern()

    def _speichern(self) -> None:
        abzug = "\n".join(self._db.iterdump()).encode("utf-8")
        self._kopf["daten"] = _verschluesseln(self._dek, zlib.compress(abzug, 6), b"daten")
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.pfad.with_name(self.pfad.name + ".neu")
        tmp.write_text(json.dumps(self._kopf, indent=1), encoding="utf-8")
        if self.pfad.exists():
            shutil.copy2(self.pfad, self.pfad.with_name(self.pfad.name + ".bak"))  # letzte Fassung als Reserve
        os.replace(tmp, self.pfad)

