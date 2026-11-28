"""Zahlungsrelevante Daten aus Rechnungs-XML lesen (CII und UBL)."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from lxml import etree

from .extract import _sicherer_parser
from .iban import bic_gueltig, iban_gueltig, iban_im_sepa_raum, iban_normalisieren
from . import details as rechnungsdetails
from . import skonto as sk

# UNTDID 4461 Zahlungsarten, bei denen der Käufer selbst überweist.
UEBERWEISUNG = {"30", "31", "42", "58"}
UNKLAR = {"1", "ZZZ", ""}
NICHT_UEBERWEISEN = {
    "10": "Barzahlung",
    "20": "Scheck",
    "48": "Kartenzahlung",
    "49": "Lastschrift",
    "54": "Kreditkarte",
    "55": "Debitkarte",
    "57": "Dauerauftrag",
    "59": "SEPA-Lastschrift",
    "97": "Verrechnung",
}
GUTSCHRIFTVERFAHREN = {"389", "527"}  # Self-billed invoice / self-billed debit note
GUTSCHRIFT_ARTEN = {"381", "261", "262", "296", "308", "396", "420", "458", "532"}


@dataclass
class Zahlung:
    quelle: str
    format: str = ""
    profil: str = ""
    rechnungsnummer: str = ""
    rechnungsdatum: dt.date | None = None
    belegart: str = ""
    verkaeufer: str = ""
    empfaenger: str = ""
    iban: str = ""
    bic: str = ""
    betrag: Decimal | None = None
    waehrung: str = ""
    faellig: dt.date | None = None
    verwendungszweck: str = ""
    zahlungsreferenz: str = ""
    zahlungsart: str = ""
    zahlungsbedingungen: str = ""
    adresse: dict = field(default_factory=dict)
    verkaeufer_id: str = ""            # USt-IdNr., Steuernummer oder Name: Schlüssel für den Lieferantenstamm
    rf_referenz: str = ""              # strukturierte Gläubigerreferenz (ISO 11649), falls vorhanden
    betrag_voll: Decimal | None = None  # fälliger Betrag laut Rechnung (ohne Skontoabzug)
    skonto: "sk.Skonto | None" = None   # gültiges Skonto, das abgezogen werden kann
    skonto_anwenden: bool = False
    iban_fehlt: bool = False
    iban_vorschlag: str = ""           # aus dem Lieferantenstamm, wenn die Rechnung keine IBAN hat
    konten: list[dict] = field(default_factory=list)  # alle Bankverbindungen der Rechnung (iban, bic, name, art)
    empfaenger_basis: str = ""         # Zahlungsempfänger/Verkäufer, wenn ein Konto keinen Kontoinhaber nennt
    bekannte_ibans: list[str] = field(default_factory=list)  # aus dem Lieferantenstamm
    ausfuehrung: dt.date | None = None  # wird beim Erzeugen der pain-Datei gesetzt
    hinweise: list[str] = field(default_factory=list)
    bestaetigen: list[str] = field(default_factory=list)  # Warnungen: nur mit Haken des Nutzers überweisen
    fehler: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict, repr=False)  # nur zur Anzeige (details.lesen)

    @property
    def ok(self) -> bool:
        return not self.fehler

    @property
    def nur_iban_fehlt(self) -> bool:
        return self.iban_fehlt and len(self.fehler) == 1

    @property
    def skonto_abzug(self) -> Decimal:
        if self.skonto and self.betrag_voll is not None:
            return self.skonto.abzug(self.betrag_voll)
        return Decimal("0")

    def skonto_setzen(self, anwenden: bool) -> None:
        """Betrag mit oder ohne Skontoabzug setzen."""
        self.skonto_anwenden = bool(anwenden and self.skonto)
        if self.betrag_voll is not None:
            self.betrag = self.betrag_voll - (self.skonto_abzug if self.skonto_anwenden else Decimal("0"))

    @property
    def auswahl_konten(self) -> list[dict]:
        """Gültige SEPA-Bankverbindungen, zwischen denen gewählt werden kann."""
        return [k for k in self.konten if k["gueltig"]]

    def waehle_konto(self, iban: str) -> bool:
        """Eine der Bankverbindungen aus der Rechnung verwenden (IBAN, BIC und Kontoinhaber)."""
        iban = iban_normalisieren(iban)
        for k in self.auswahl_konten:
            if k["iban"] == iban:
                self.iban, self.bic = k["iban"], k["bic"]
                self.empfaenger = k["name"] or self.empfaenger_basis
                if k["art"]:
                    self.zahlungsart = k["art"]
                return True
        return False

    def iban_von_hand(self, iban: str, quelle: str = "von Hand eingetragen") -> bool:
        iban = iban_normalisieren(iban)
        if not (iban_gueltig(iban) and iban_im_sepa_raum(iban)):
            return False
        self.iban = iban
        self.iban_fehlt = False
        self.fehler = []
        self.hinweise.append(f"IBAN {quelle}.")
        return True


# --------------------------------------------------------------------------
# XPath-Helfer, die nur lokale Namen verwenden. So funktionieren ZUGFeRD 1.0
# (andere Namensräume) und 2.x mit denselben Pfaden.
def _xp(pfad: str) -> str:
    teile = []
    for teil in pfad.split("/"):
        if teil in ("", ".", ".."):
            teile.append(teil)
        elif teil.startswith("@"):
            teile.append(teil)
        else:
            teile.append(f"*[local-name()='{teil}']")
    return "/".join(teile)


def _alle(knoten, pfad: str):
    return knoten.xpath(_xp(pfad)) if knoten is not None else []


def _eins(knoten, pfad: str):
    treffer = _alle(knoten, pfad)
    return treffer[0] if treffer else None


def _text(knoten, pfad: str) -> str:
    k = _eins(knoten, pfad)
    if k is None:
        return ""
    if isinstance(k, str):
        return k.strip()
    return (k.text or "").strip()


def _betrag(s: str) -> Decimal | None:
    if not s:
        return None
    try:
        return Decimal(s.strip())
    except InvalidOperation:
        return None


def _cii_datum(knoten) -> dt.date | None:
    """udt:DateTimeString mit format 102 (JJJJMMTT); andere Formate tolerant."""
    if knoten is None:
        return None
    s = (knoten.text or "").strip()
    try:
        if re.fullmatch(r"\d{8}", s):
            return dt.datetime.strptime(s, "%Y%m%d").date()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", s):
            return dt.date.fromisoformat(s[:10])
    except ValueError:
        return None
    return None


def _iso_datum(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s.strip()[:10]) if s else None
    except ValueError:
        return None


def _konto_merken(z: Zahlung, iban: str, bic: str, name: str, art: str) -> None:
    if not iban:
        return
    iban = iban_normalisieren(iban)
    if any(k["iban"] == iban for k in z.konten):
        return
    bic = (bic or "").replace(" ", "").upper()
    z.konten.append({
        "iban": iban,
        "bic": bic if bic_gueltig(bic) else "",
        "bic_roh": bic,
        "name": name,
        "art": art,
        "gueltig": iban_gueltig(iban) and iban_im_sepa_raum(iban),
    })


def _cii_steuer_id(partei) -> str:
    for reg in _alle(partei, "SpecifiedTaxRegistration"):
        kennung = _eins(reg, "ID")
        if kennung is not None and (kennung.text or "").strip():
            return kennung.text.strip()
    return _text(partei, "GlobalID") or _text(partei, "ID")


def rf_gueltig(ref: str) -> bool:
    """Strukturierte Gläubigerreferenz nach ISO 11649 (RFxx...)."""
    ref = re.sub(r"\s+", "", ref or "").upper()
    if not re.fullmatch(r"RF\d{2}[A-Z0-9]{1,21}", ref):
        return False
    umgestellt = ref[4:] + ref[:4]
    return int("".join(str(int(c, 36)) for c in umgestellt)) % 97 == 1


# --------------------------------------------------------------------------
def rechnung_lesen(quelle: str, xml: bytes, heute: dt.date | None = None) -> Zahlung:
    heute = heute or dt.date.today()
    z = Zahlung(quelle=quelle)
    kandidaten: list[sk.Skonto] = []
    try:
        wurzel = etree.fromstring(xml, parser=_sicherer_parser())
    except etree.XMLSyntaxError as e:
        z.fehler.append(f"XML nicht lesbar: {e}")
        return z

    name = etree.QName(wurzel).localname
    if name == "CrossIndustryInvoice":
        z.format = "CII (ZUGFeRD 2.x / Factur-X / XRechnung)"
        _cii_lesen(wurzel, z, version=2, skonti=kandidaten)
    elif name == "CrossIndustryDocument":
        z.format = "CII (ZUGFeRD 1.0)"
        _cii_lesen(wurzel, z, version=1, skonti=kandidaten)
    elif name in ("Invoice", "CreditNote"):
        z.format = "UBL (XRechnung / Peppol)"
        _ubl_lesen(wurzel, z, gutschrift=(name == "CreditNote"))
    else:
        z.fehler.append(f"Unbekanntes Rechnungsformat (Wurzelelement {name}).")
        return z

    z.details = rechnungsdetails.lesen(wurzel)
    _pruefen(z, kandidaten, heute)
    return z


def _cii_lesen(w, z: Zahlung, version: int, skonti: list) -> None:
    if version == 2:
        kontext = "ExchangedDocumentContext"
        dok = _eins(w, "ExchangedDocument")
        trans = _eins(w, "SupplyChainTradeTransaction")
        vereinbarung = _eins(trans, "ApplicableHeaderTradeAgreement")
        abrechnung = _eins(trans, "ApplicableHeaderTradeSettlement")
        summen = _eins(abrechnung, "SpecifiedTradeSettlementHeaderMonetarySummation")
    else:
        kontext = "SpecifiedExchangedDocumentContext"
        dok = _eins(w, "HeaderExchangedDocument")
        trans = _eins(w, "SpecifiedSupplyChainTradeTransaction")
        vereinbarung = _eins(trans, "ApplicableSupplyChainTradeAgreement")
        abrechnung = _eins(trans, "ApplicableSupplyChainTradeSettlement")
        summen = _eins(abrechnung, "SpecifiedTradeSettlementMonetarySummation")

    z.profil = _text(w, f"{kontext}/GuidelineSpecifiedDocumentContextParameter/ID")
    z.rechnungsnummer = _text(dok, "ID")
    z.belegart = _text(dok, "TypeCode")
    z.rechnungsdatum = _cii_datum(_eins(dok, "IssueDateTime/DateTimeString"))

    verkaeufer = _eins(vereinbarung, "SellerTradeParty")
    z.verkaeufer = _text(verkaeufer, "Name")
    z.verkaeufer_id = _cii_steuer_id(verkaeufer)
    zahlungsempfaenger = _eins(abrechnung, "PayeeTradeParty")
    empf_name = _text(zahlungsempfaenger, "Name")
    if empf_name and empf_name != z.verkaeufer:
        z.hinweise.append(f"Abweichender Zahlungsempfänger: {empf_name}")
    z.empfaenger = empf_name or z.verkaeufer

    adr_partei = zahlungsempfaenger if _eins(zahlungsempfaenger, "PostalTradeAddress") is not None else verkaeufer
    adr = _eins(adr_partei, "PostalTradeAddress")
    if adr is not None:
        z.adresse = {
            "strasse": _text(adr, "LineOne"),
            "plz": _text(adr, "PostcodeCode"),
            "ort": _text(adr, "CityName"),
            "land": _text(adr, "CountryID"),
        }

    z.waehrung = _text(abrechnung, "InvoiceCurrencyCode")
    z.zahlungsreferenz = _text(abrechnung, "PaymentReference")

    # Alle Bankverbindungen sammeln; welche verwendet wird, entscheidet _pruefen bzw. der Nutzer.
    mittel = _alle(abrechnung, "SpecifiedTradeSettlementPaymentMeans")
    for m in mittel:
        _konto_merken(
            z,
            iban=_text(m, "PayeePartyCreditorFinancialAccount/IBANID"),
            bic=_text(m, "PayeeSpecifiedCreditorFinancialInstitution/BICID"),
            name=_text(m, "PayeePartyCreditorFinancialAccount/AccountName"),
            art=_text(m, "TypeCode"),
        )
    if mittel and not z.konten:
        z.zahlungsart = _text(mittel[0], "TypeCode")

    bedingungen = _alle(abrechnung, "SpecifiedTradePaymentTerms")
    texte = []
    netto_termine, skonto_termine = [], []
    for b in bedingungen:
        beschr = _text(b, "Description")
        if beschr:
            texte.append(beschr)
        termin = _cii_datum(_eins(b, "DueDateDateTime/DateTimeString"))
        rabatte = [r for r in _alle(b, "ApplicableTradePaymentDiscountTerms")
                   if (_betrag(_text(r, "CalculationPercent")) or 0) > 0]
        if termin:
            # Ein Fälligkeitsdatum im selben Block wie ein Skonto ist der Skontotermin, nicht die Nettofälligkeit.
            (skonto_termine if rabatte else netto_termine).append(termin)
        for r in rabatte:
            prozent = _betrag(_text(r, "CalculationPercent"))
            if not prozent:
                continue
            tage_s = _text(r, "BasisPeriodMeasure")
            tage = int(Decimal(tage_s)) if tage_s and _betrag(tage_s) is not None else None
            bezug = _cii_datum(_eins(r, "BasisDateTime/DateTimeString")) or z.rechnungsdatum
            skonti.append(sk.Skonto(
                prozent=prozent,
                tage=tage,
                # Frist: Bezugsdatum + Tage, sonst das Fälligkeitsdatum desselben Blocks (EXTENDED ohne Tage)
                frist=(bezug + dt.timedelta(days=tage)) if bezug and tage is not None else termin,
                basis=_betrag(_text(r, "BasisAmount")),
                quelle=sk.QUELLE_STRUKTUR,
                betrag_fest=_betrag(_text(r, "ActualDiscountAmount")),
            ))
    z.zahlungsbedingungen = " | ".join(texte)
    # Fälligkeit = späteste Nettofälligkeit; nur wenn es keine gibt, ein Termin aus einem Skonto-Block.
    if netto_termine:
        z.faellig = max(netto_termine)
    elif skonto_termine:
        z.faellig = max(skonto_termine)

    z.betrag = _betrag(_text(summen, "DuePayableAmount"))
    if z.betrag is None:
        gesamt = _betrag(_text(summen, "GrandTotalAmount"))
        bezahlt = _betrag(_text(summen, "TotalPrepaidAmount")) or Decimal("0")
        if gesamt is not None:
            z.betrag = gesamt - bezahlt
            z.hinweise.append("Zahlbetrag fehlte, berechnet aus Bruttosumme minus Anzahlungen.")


def _ubl_lesen(w, z: Zahlung, gutschrift: bool) -> None:  # noqa: C901
    z.profil = _text(w, "CustomizationID")
    z.rechnungsnummer = _text(w, "ID")
    z.belegart = _text(w, "CreditNoteTypeCode" if gutschrift else "InvoiceTypeCode") or ("381" if gutschrift else "380")
    z.rechnungsdatum = _iso_datum(_text(w, "IssueDate"))
    z.waehrung = _text(w, "DocumentCurrencyCode")

    verkaeufer = _eins(w, "AccountingSupplierParty/Party")
    z.verkaeufer = _text(verkaeufer, "PartyLegalEntity/RegistrationName") or _text(verkaeufer, "PartyName/Name")
    z.verkaeufer_id = _text(verkaeufer, "PartyTaxScheme/CompanyID") or _text(verkaeufer, "PartyLegalEntity/CompanyID")
    empf = _eins(w, "PayeeParty")
    empf_name = _text(empf, "PartyName/Name") or _text(empf, "PartyLegalEntity/RegistrationName")
    if empf_name and empf_name != z.verkaeufer:
        z.hinweise.append(f"Abweichender Zahlungsempfänger: {empf_name}")
    z.empfaenger = empf_name or z.verkaeufer

    adr = _eins(verkaeufer, "PostalAddress")
    if adr is not None:
        strasse = " ".join(s for s in [_text(adr, "StreetName"), _text(adr, "BuildingNumber")] if s)
        z.adresse = {
            "strasse": strasse,
            "plz": _text(adr, "PostalZone"),
            "ort": _text(adr, "CityName"),
            "land": _text(adr, "Country/IdentificationCode"),
        }

    mittel = _alle(w, "PaymentMeans")
    for m in mittel:
        _konto_merken(
            z,
            iban=_text(m, "PayeeFinancialAccount/ID"),
            bic=_text(m, "PayeeFinancialAccount/FinancialInstitutionBranch/ID"),
            name=_text(m, "PayeeFinancialAccount/Name"),
            art=_text(m, "PaymentMeansCode"),
        )
    gewaehlt = next((m for m in mittel if _text(m, "PayeeFinancialAccount/ID")), mittel[0] if mittel else None)
    if gewaehlt is not None:
        if not z.konten:
            z.zahlungsart = _text(gewaehlt, "PaymentMeansCode")
        z.zahlungsreferenz = _text(gewaehlt, "PaymentID")
        if z.faellig is None:
            z.faellig = _iso_datum(_text(gewaehlt, "PaymentDueDate"))
    if z.faellig is None:
        z.faellig = _iso_datum(_text(w, "DueDate"))
    z.zahlungsbedingungen = " | ".join(t.text.strip() for t in _alle(w, "PaymentTerms/Note") if t.text)
    z.betrag = _betrag(_text(w, "LegalMonetaryTotal/PayableAmount"))


# --------------------------------------------------------------------------
def _pruefen(z: Zahlung, kandidaten: list, heute: dt.date) -> None:
    z.empfaenger_basis = z.empfaenger
    if z.konten:
        # Erste gültige SEPA-Bankverbindung vorwählen, sonst die erste (deren Fehler dann gemeldet wird).
        erstes = (z.auswahl_konten or z.konten)[0]
        z.iban, z.bic = erstes["iban"], erstes["bic_roh"]
        z.empfaenger = erstes["name"] or z.empfaenger_basis
        z.zahlungsart = erstes["art"] or z.zahlungsart
        if len(z.auswahl_konten) > 1:
            z.hinweise.append(
                f"Rechnung nennt {len(z.auswahl_konten)} Bankverbindungen; vorausgewählt ist die erste. "
                "Bitte prüfen und ggf. eine andere wählen."
            )
    if z.belegart in GUTSCHRIFT_ARTEN:
        z.fehler.append(f"Beleg ist eine Gutschrift/Korrektur (Art {z.belegart}), keine Überweisung nötig.")
    elif z.belegart in GUTSCHRIFTVERFAHREN:
        z.bestaetigen.append(
            f"Gutschrift im Gutschriftverfahren (Art {z.belegart}): Der Leistungsempfänger hat das Dokument selbst "
            "ausgestellt. Nur überweisen, wenn du der Leistungsempfänger bist und der Betrag stimmt."
        )

    code = z.zahlungsart
    if code in NICHT_UEBERWEISEN:
        z.fehler.append(f"Zahlungsart laut Rechnung: {NICHT_UEBERWEISEN[code]} (Code {code}). Keine Überweisung nötig.")
    elif code not in UEBERWEISUNG and z.iban:
        z.hinweise.append(f"Zahlungsart nicht eindeutig (Code '{code or 'fehlt'}'), als Überweisung behandelt.")

    if z.waehrung and z.waehrung != "EUR":
        z.fehler.append(f"Währung {z.waehrung}: SEPA-Überweisungen sind nur in EUR möglich.")

    if z.betrag is None:
        z.fehler.append("Kein Zahlbetrag gefunden.")
    elif z.betrag <= 0:
        z.fehler.append(f"Zahlbetrag ist {z.betrag} EUR, nichts zu überweisen.")
    elif z.betrag > Decimal("999999999.99"):
        z.fehler.append("Zahlbetrag ist zu hoch für SEPA.")
    elif z.betrag != z.betrag.quantize(Decimal("0.01")):
        z.hinweise.append(f"Betrag {z.betrag} hat mehr als zwei Nachkommastellen und wird gerundet.")

    if not z.iban:
        z.iban_fehlt = not z.fehler
        if not z.fehler:
            im_text = re.search(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?)\b", z.zahlungsbedingungen or "")
            if im_text:
                z.fehler.append(
                    f"Keine IBAN im strukturierten Teil der Rechnung. Im Freitext steht {im_text.group(1)}; "
                    "bitte manuell prüfen und überweisen."
                )
            else:
                z.fehler.append("Keine IBAN des Zahlungsempfängers in der Rechnung (z. B. Profil MINIMUM).")
    else:
        z.iban = iban_normalisieren(z.iban)
        if not iban_gueltig(z.iban):
            z.fehler.append(f"IBAN {z.iban} ist ungültig (Prüfziffer oder Länge).")
        elif not iban_im_sepa_raum(z.iban):
            z.fehler.append(f"IBAN {z.iban} liegt außerhalb des SEPA-Raums.")
    if z.bic:
        z.bic = z.bic.replace(" ", "").upper()
        if not bic_gueltig(z.bic):
            z.hinweise.append(f"BIC '{z.bic}' ist ungültig und wird weggelassen.")
            z.bic = ""

    if not z.empfaenger:
        z.fehler.append("Kein Name des Zahlungsempfängers gefunden.")

    # Skonto: strukturiert > XRechnung-Konvention > Freitext
    if not kandidaten:
        kandidaten = sk.aus_xrechnung_text(z.zahlungsbedingungen, z.rechnungsdatum)
    if not kandidaten:
        kandidaten = sk.aus_freitext(z.zahlungsbedingungen, z.rechnungsdatum)
    z.betrag_voll = z.betrag
    if z.betrag is not None and z.betrag > 0 and (not z.fehler or z.nur_iban_fehlt):
        bestes, abgelaufen = sk.bestes(kandidaten, heute)
        if bestes:
            z.skonto = bestes
            z.skonto_setzen(True)
            z.hinweise.append(
                f"{bestes.beschreibung()} ({bestes.quelle}): {z.skonto_abzug:.2f} EUR werden abgezogen. "
                "Abwählbar."
            )
        elif abgelaufen:
            z.hinweise.append(
                f"Skontofrist abgelaufen ({abgelaufen[0].beschreibung()}), es wird der volle Betrag überwiesen."
            )
        elif "skonto" in (z.zahlungsbedingungen or "").lower():
            z.hinweise.append("Zahlungsbedingungen erwähnen Skonto, aber nicht auswertbar. Voller Betrag, bitte prüfen.")

    if z.ok and z.faellig and z.faellig < heute:
        z.hinweise.append(f"Fälligkeit {z.faellig:%d.%m.%Y} liegt in der Vergangenheit, Ausführung frühestens heute.")

    if z.zahlungsreferenz and rf_gueltig(z.zahlungsreferenz):
        z.rf_referenz = re.sub(r"\s+", "", z.zahlungsreferenz).upper()
    if z.zahlungsreferenz:
        z.verwendungszweck = z.zahlungsreferenz
    else:
        teile = [f"RE {z.rechnungsnummer}" if z.rechnungsnummer else "Rechnung"]
        if z.rechnungsdatum:
            teile.append(f"vom {z.rechnungsdatum:%d.%m.%Y}")
        z.verwendungszweck = " ".join(teile)
