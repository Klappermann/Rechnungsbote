"""Rechnungsdetails für die Anzeige: Kopf, Parteien, Positionen, Steuern, Summen, Zahlung.

Liest CII (ZUGFeRD 1.0 und 2.x, Factur-X, XRechnung) und UBL (XRechnung, Peppol).
Nur zur Anzeige gedacht: Fehlt etwas, bleibt das Feld leer, es wird nie ein Fehler geworfen.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from lxml import etree

from .extract import _sicherer_parser

BELEGARTEN = {
    "326": "Teilrechnung",
    "380": "Rechnung",
    "381": "Gutschrift",
    "383": "Belastungsanzeige",
    "384": "Rechnungskorrektur",
    "386": "Vorauszahlungsrechnung",
    "389": "Gutschrift (Gutschriftverfahren)",
    "393": "Factoring-Rechnung",
    "396": "Factoring-Gutschrift",
    "751": "Rechnungsinformation",
    "875": "Teilschlussrechnung (Bau)",
    "876": "Teilrechnung (Bau)",
    "877": "Schlussrechnung (Bau)",
}
ZAHLARTEN = {
    "1": "nicht angegeben",
    "10": "Barzahlung",
    "20": "Scheck",
    "30": "Überweisung",
    "31": "Überweisung",
    "42": "Zahlung auf Bankkonto",
    "48": "Kartenzahlung",
    "49": "Lastschrift",
    "54": "Kreditkarte",
    "55": "Debitkarte",
    "57": "Dauerauftrag",
    "58": "SEPA-Überweisung",
    "59": "SEPA-Lastschrift",
    "97": "Verrechnung",
    "ZZZ": "sonstige",
}
STEUERARTEN = {
    "S": "Normalsatz",
    "AA": "ermäßigter Satz",
    "Z": "Nullsatz",
    "E": "steuerbefreit",
    "AE": "Reverse Charge",
    "K": "innergemeinschaftliche Lieferung",
    "G": "Ausfuhr",
    "O": "nicht steuerbar",
    "L": "IGIC (Kanaren)",
    "M": "IPSI (Ceuta/Melilla)",
}
EINHEITEN = {
    "C62": "Stk", "H87": "Stk", "XPP": "Stk", "EA": "Stk", "PCE": "Stk",
    "HUR": "Std", "MIN": "Min", "DAY": "Tag", "WEE": "Woche", "MON": "Monat", "ANN": "Jahr",
    "KGM": "kg", "GRM": "g", "TNE": "t", "MTR": "m", "KMT": "km", "MTK": "m²", "MTQ": "m³",
    "LTR": "l", "KWH": "kWh", "LS": "pauschal", "P1": "%", "SET": "Satz", "XBX": "Karton",
}


def _xp(pfad: str) -> str:
    return "/".join(t if t in ("", ".", "..") or t.startswith("@") else f"*[local-name()='{t}']"
                    for t in pfad.split("/"))


def _alle(knoten, pfad: str) -> list:
    return knoten.xpath(_xp(pfad)) if knoten is not None else []


def _eins(knoten, *pfade):
    for pfad in pfade:
        treffer = _alle(knoten, pfad)
        if treffer:
            return treffer[0]
    return None


def _text(knoten, *pfade) -> str:
    for pfad in pfade:
        k = _eins(knoten, pfad)
        if k is None:
            continue
        s = (k if isinstance(k, str) else "".join(k.itertext())).strip()
        if s:
            return " ".join(s.split())
    return ""


def _zahl(knoten, *pfade) -> Decimal | None:
    s = _text(knoten, *pfade)
    try:
        return Decimal(s) if s else None
    except ArithmeticError:
        return None


def _cii_datum(knoten, *pfade) -> dt.date | None:
    s = _text(knoten, *pfade)
    try:
        if len(s) == 8 and s.isdigit():
            return dt.datetime.strptime(s, "%Y%m%d").date()
        if len(s) >= 10:
            return dt.date.fromisoformat(s[:10])
    except ValueError:
        pass
    return None


def _iso_datum(knoten, *pfade) -> dt.date | None:
    s = _text(knoten, *pfade)
    try:
        return dt.date.fromisoformat(s[:10]) if s else None
    except ValueError:
        return None


def _mit_name(code: str, namen: dict) -> str:
    if not code:
        return ""
    return f"{namen[code]} ({code})" if code in namen else code


def _einheit(code: str) -> str:
    return EINHEITEN.get(code, code)


def _adresse(teile: list[str]) -> str:
    return ", ".join(t for t in teile if t)


def _leer() -> dict:
    return {
        "art": "", "nummer": "", "datum": None, "profil": "", "waehrung": "",
        "verkaeufer": "", "verkaeufer_adresse": "", "verkaeufer_steuer": "",
        "kaeufer": "", "kaeufer_adresse": "", "kaeufer_referenz": "", "bestellung": "",
        "zeitraum_von": None, "zeitraum_bis": None, "lieferdatum": None,
        "positionen": [], "steuern": [],
        "summe_positionen": None, "zuschlaege": None, "abschlaege": None, "steuerbasis": None,
        "steuer_gesamt": None, "brutto": None, "bezahlt": None, "faellig_betrag": None,
        "zahlart": "", "konten": [], "verwendungszweck": "", "zahlungsbedingungen": "", "faellig": None,
        "notizen": [],
    }


def lesen(xml: bytes | etree._Element) -> dict:
    """Details einer Rechnung als Wörterbuch. Bei unlesbarem XML ein leeres Gerüst."""
    d = _leer()
    try:
        w = xml if isinstance(xml, etree._Element) else etree.fromstring(xml, parser=_sicherer_parser())
        name = etree.QName(w).localname
        if name == "CrossIndustryInvoice":
            _cii(w, d, v2=True)
        elif name == "CrossIndustryDocument":
            _cii(w, d, v2=False)
        elif name in ("Invoice", "CreditNote"):
            _ubl(w, d, gutschrift=name == "CreditNote")
    except Exception:  # noqa: BLE001 - nur Anzeige, nie den Ablauf stören
        pass
    return d


def _cii(w, d: dict, v2: bool) -> None:
    if v2:
        dok = _eins(w, "ExchangedDocument")
        kontext = "ExchangedDocumentContext"
        trans = _eins(w, "SupplyChainTradeTransaction")
        vereinb = _eins(trans, "ApplicableHeaderTradeAgreement")
        liefer = _eins(trans, "ApplicableHeaderTradeDelivery")
        abr = _eins(trans, "ApplicableHeaderTradeSettlement")
        summen = _eins(abr, "SpecifiedTradeSettlementHeaderMonetarySummation")
        zeilen = _alle(trans, "IncludedSupplyChainTradeLineItem")
    else:
        dok = _eins(w, "HeaderExchangedDocument")
        kontext = "SpecifiedExchangedDocumentContext"
        trans = _eins(w, "SpecifiedSupplyChainTradeTransaction")
        vereinb = _eins(trans, "ApplicableSupplyChainTradeAgreement")
        liefer = _eins(trans, "ApplicableSupplyChainTradeDelivery")
        abr = _eins(trans, "ApplicableSupplyChainTradeSettlement")
        summen = _eins(abr, "SpecifiedTradeSettlementMonetarySummation")
        zeilen = _alle(trans, "IncludedSupplyChainTradeLineItem")

    d["art"] = _mit_name(_text(dok, "TypeCode"), BELEGARTEN)
    d["nummer"] = _text(dok, "ID")
    d["datum"] = _cii_datum(dok, "IssueDateTime/DateTimeString")
    d["profil"] = _text(w, f"{kontext}/GuidelineSpecifiedDocumentContextParameter/ID")
    d["notizen"] = [n for n in (" ".join("".join(k.itertext()).split()) for k in _alle(dok, "IncludedNote/Content")) if n]

    def partei(p) -> tuple[str, str]:
        a = _eins(p, "PostalTradeAddress")
        return _text(p, "Name"), _adresse([_text(a, "LineOne"), _text(a, "LineTwo"),
                                           " ".join(x for x in [_text(a, "PostcodeCode"), _text(a, "CityName")] if x),
                                           _text(a, "CountryID")])

    verk = _eins(vereinb, "SellerTradeParty")
    d["verkaeufer"], d["verkaeufer_adresse"] = partei(verk)
    d["verkaeufer_steuer"] = ", ".join(
        t for t in ("".join(k.itertext()).strip() for k in _alle(verk, "SpecifiedTaxRegistration/ID")) if t)
    d["kaeufer"], d["kaeufer_adresse"] = partei(_eins(vereinb, "BuyerTradeParty"))
    d["kaeufer_referenz"] = _text(vereinb, "BuyerReference")
    d["bestellung"] = _text(vereinb, "BuyerOrderReferencedDocument/IssuerAssignedID",
                           "BuyerOrderReferencedDocument/ID")
    d["lieferdatum"] = _cii_datum(liefer, "ActualDeliverySupplyChainEvent/OccurrenceDateTime/DateTimeString")
    d["zeitraum_von"] = _cii_datum(abr, "BillingSpecifiedPeriod/StartDateTime/DateTimeString")
    d["zeitraum_bis"] = _cii_datum(abr, "BillingSpecifiedPeriod/EndDateTime/DateTimeString")
    d["waehrung"] = _text(abr, "InvoiceCurrencyCode")

    for z in zeilen:
        lv = _eins(z, "SpecifiedLineTradeDelivery", "SpecifiedSupplyChainTradeDelivery")
        la = _eins(z, "SpecifiedLineTradeAgreement", "SpecifiedSupplyChainTradeAgreement")
        ls = _eins(z, "SpecifiedLineTradeSettlement", "SpecifiedSupplyChainTradeSettlement")
        d["positionen"].append({
            "nr": _text(z, "AssociatedDocumentLineDocument/LineID"),
            "name": _text(z, "SpecifiedTradeProduct/Name"),
            "artikel": _text(z, "SpecifiedTradeProduct/SellerAssignedID"),
            "menge": _zahl(lv, "BilledQuantity"),
            "einheit": _einheit(_text(lv, "BilledQuantity/@unitCode")),
            "preis": _zahl(la, "NetPriceProductTradePrice/ChargeAmount"),
            "netto": _zahl(ls, "SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount",
                           "SpecifiedTradeSettlementMonetarySummation/LineTotalAmount"),
            "steuersatz": _zahl(ls, "ApplicableTradeTax/RateApplicablePercent", "ApplicableTradeTax/ApplicablePercent"),
        })

    for s in _alle(abr, "ApplicableTradeTax"):
        d["steuern"].append({
            "art": _mit_name(_text(s, "CategoryCode"), STEUERARTEN),
            "satz": _zahl(s, "RateApplicablePercent", "ApplicablePercent"),
            "basis": _zahl(s, "BasisAmount"),
            "betrag": _zahl(s, "CalculatedAmount"),
            "grund": _text(s, "ExemptionReason"),
        })

    d["summe_positionen"] = _zahl(summen, "LineTotalAmount")
    d["zuschlaege"] = _zahl(summen, "ChargeTotalAmount")
    d["abschlaege"] = _zahl(summen, "AllowanceTotalAmount")
    d["steuerbasis"] = _zahl(summen, "TaxBasisTotalAmount")
    d["steuer_gesamt"] = _zahl(summen, "TaxTotalAmount")
    d["brutto"] = _zahl(summen, "GrandTotalAmount")
    d["bezahlt"] = _zahl(summen, "TotalPrepaidAmount")
    d["faellig_betrag"] = _zahl(summen, "DuePayableAmount")

    mittel = _alle(abr, "SpecifiedTradeSettlementPaymentMeans")
    d["zahlart"] = _mit_name(_text(mittel[0], "TypeCode") if mittel else "", ZAHLARTEN)
    for m in mittel:
        iban = _text(m, "PayeePartyCreditorFinancialAccount/IBANID")
        if iban:
            d["konten"].append({"iban": iban, "bic": _text(m, "PayeeSpecifiedCreditorFinancialInstitution/BICID"),
                                "name": _text(m, "PayeePartyCreditorFinancialAccount/AccountName")})
    d["verwendungszweck"] = _text(abr, "PaymentReference")
    bedingungen = _alle(abr, "SpecifiedTradePaymentTerms")
    d["zahlungsbedingungen"] = " | ".join(t for t in (_text(b, "Description") for b in bedingungen) if t)
    termine = [t for t in (_cii_datum(b, "DueDateDateTime/DateTimeString") for b in bedingungen) if t]
    d["faellig"] = max(termine) if termine else None


def _ubl(w, d: dict, gutschrift: bool) -> None:
    d["art"] = _mit_name(_text(w, "CreditNoteTypeCode" if gutschrift else "InvoiceTypeCode")
                         or ("381" if gutschrift else "380"), BELEGARTEN)
    d["nummer"] = _text(w, "ID")
    d["datum"] = _iso_datum(w, "IssueDate")
    d["profil"] = _text(w, "CustomizationID")
    d["waehrung"] = _text(w, "DocumentCurrencyCode")
    d["notizen"] = [n for n in (" ".join("".join(k.itertext()).split()) for k in _alle(w, "Note")) if n]

    def partei(p) -> tuple[str, str]:
        a = _eins(p, "PostalAddress")
        return (_text(p, "PartyLegalEntity/RegistrationName", "PartyName/Name"),
                _adresse([" ".join(x for x in [_text(a, "StreetName"), _text(a, "BuildingNumber")] if x),
                          _text(a, "AdditionalStreetName"),
                          " ".join(x for x in [_text(a, "PostalZone"), _text(a, "CityName")] if x),
                          _text(a, "Country/IdentificationCode")]))

    verk = _eins(w, "AccountingSupplierParty/Party")
    d["verkaeufer"], d["verkaeufer_adresse"] = partei(verk)
    d["verkaeufer_steuer"] = ", ".join(
        t for t in ("".join(k.itertext()).strip() for k in _alle(verk, "PartyTaxScheme/CompanyID")) if t)
    d["kaeufer"], d["kaeufer_adresse"] = partei(_eins(w, "AccountingCustomerParty/Party"))
    d["kaeufer_referenz"] = _text(w, "BuyerReference")
    d["bestellung"] = _text(w, "OrderReference/ID")
    d["lieferdatum"] = _iso_datum(w, "Delivery/ActualDeliveryDate")
    d["zeitraum_von"] = _iso_datum(w, "InvoicePeriod/StartDate")
    d["zeitraum_bis"] = _iso_datum(w, "InvoicePeriod/EndDate")

    for z in _alle(w, "CreditNoteLine" if gutschrift else "InvoiceLine"):
        menge = "CreditedQuantity" if gutschrift else "InvoicedQuantity"
        d["positionen"].append({
            "nr": _text(z, "ID"),
            "name": _text(z, "Item/Name"),
            "artikel": _text(z, "Item/SellersItemIdentification/ID"),
            "menge": _zahl(z, menge),
            "einheit": _einheit(_text(z, f"{menge}/@unitCode")),
            "preis": _zahl(z, "Price/PriceAmount"),
            "netto": _zahl(z, "LineExtensionAmount"),
            "steuersatz": _zahl(z, "Item/ClassifiedTaxCategory/Percent"),
        })

    for s in _alle(w, "TaxTotal/TaxSubtotal"):
        d["steuern"].append({
            "art": _mit_name(_text(s, "TaxCategory/ID"), STEUERARTEN),
            "satz": _zahl(s, "TaxCategory/Percent"),
            "basis": _zahl(s, "TaxableAmount"),
            "betrag": _zahl(s, "TaxAmount"),
            "grund": _text(s, "TaxCategory/TaxExemptionReason"),
        })

    summen = _eins(w, "LegalMonetaryTotal")
    d["summe_positionen"] = _zahl(summen, "LineExtensionAmount")
    d["zuschlaege"] = _zahl(summen, "ChargeTotalAmount")
    d["abschlaege"] = _zahl(summen, "AllowanceTotalAmount")
    d["steuerbasis"] = _zahl(summen, "TaxExclusiveAmount")
    d["steuer_gesamt"] = _zahl(w, "TaxTotal/TaxAmount")
    d["brutto"] = _zahl(summen, "TaxInclusiveAmount")
    d["bezahlt"] = _zahl(summen, "PrepaidAmount")
    d["faellig_betrag"] = _zahl(summen, "PayableAmount")

    mittel = _alle(w, "PaymentMeans")
    d["zahlart"] = _mit_name(_text(mittel[0], "PaymentMeansCode") if mittel else "", ZAHLARTEN)
    for m in mittel:
        iban = _text(m, "PayeeFinancialAccount/ID")
        if iban:
            d["konten"].append({"iban": iban, "bic": _text(m, "PayeeFinancialAccount/FinancialInstitutionBranch/ID"),
                                "name": _text(m, "PayeeFinancialAccount/Name")})
        if not d["verwendungszweck"]:
            d["verwendungszweck"] = _text(m, "PaymentID")
    d["zahlungsbedingungen"] = " | ".join(
        " ".join("".join(t.itertext()).split()) for t in _alle(w, "PaymentTerms/Note"))
    d["faellig"] = _iso_datum(w, "PaymentMeans/PaymentDueDate", "DueDate")
