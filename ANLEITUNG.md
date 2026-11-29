# Rechnungsbote: Anleitung für Anwender

Der Rechnungsbote liest E-Rechnungen (ZUGFeRD, Factur-X, XRechnung) und macht daraus eine
SEPA-Überweisungsdatei (**pain.001.001.09**). Diese Datei importieren Sie in Ihre
Banking-Software (z. B. Profi cash) oder ins Online-Banking und geben die Überweisungen dort
wie gewohnt frei. Der Rechnungsbote selbst überweist nichts und hat keinen Zugang zu Ihrer Bank.

Technische Details für Entwickler stehen in der [README](README.md).

> **Wichtig:** Der Rechnungsbote wird kostenlos und **ohne jede Gewährleistung** bereitgestellt
> (MIT-Lizenz, siehe [`LICENSE`](LICENSE), unverbindliche deutsche Übersetzung in
> [`LIZENZ.de.md`](LIZENZ.de.md)). Prüfen Sie jede Überweisung vor der Freigabe in Ihrer
> Banking-Software: Empfänger, IBAN, Betrag und Ausführungsdatum.

ZUGFeRD® ist eine eingetragene Marke des Forum elektronische Rechnung Deutschland (FeRD) e. V.
Der Rechnungsbote ist kein offizielles Produkt des FeRD und wird von ihm weder unterstützt noch
zertifiziert.

## Was Sie brauchen

- Einen Windows-PC (Windows 10 oder 11). Python oder andere Zusatzprogramme sind **nicht** nötig.
- E-Rechnungen als PDF mit eingebetteter XML (ZUGFeRD/Factur-X) oder als reine XML-Datei (XRechnung).
- Eine Banking-Software oder ein Online-Banking, das SEPA-Dateien im Format pain.001.001.09 annimmt.

## Installation

1. Auf der Seite [Releases](https://github.com/Klappermann/Rechnungsbote/releases/latest) unter
   „Assets“ die Datei `Rechnungsbote-<Version>-windows.zip` herunterladen.
2. Die ZIP an einen beliebigen Ort entpacken (Rechtsklick → „Alle extrahieren…“), z. B. in den
   eigenen Benutzerordner. Wichtig: den ganzen Ordner `Rechnungsbote` behalten, nicht nur die exe.
3. Im Ordner `Rechnungsbote` die Datei `rbote.exe` doppelklicken.

Es öffnet sich ein schwarzes Konsolenfenster und der Browser mit der Oberfläche
(`http://127.0.0.1:8765`). **Zum Beenden das Konsolenfenster schließen.**

Meldet Windows „Der Computer wurde durch Windows geschützt“, liegt das daran, dass das Programm
(noch) nicht digital signiert ist. Weiter über „Weitere Informationen“ und „Trotzdem ausführen“.

**Update:** Die neue ZIP von der Releases-Seite laden und den Ordner über den alten entpacken. Ihre Daten liegen woanders
(siehe „Wo Ihre Daten liegen“) und bleiben erhalten.

## Erster Start

1. **Ersten Benutzer anlegen.** Er wird Administrator. Das Passwort braucht mindestens 10 Zeichen.
2. **Wiederherstellungsschlüssel ausdrucken oder notieren** und sicher aufbewahren. Er ist der
   einzige Weg zurück, wenn alle Passwörter vergessen sind.
3. Im Menü die **Einstellungen** (Zahnrad) öffnen und das eigene Konto eintragen: Name, IBAN, BIC
   und Ort. Die IBAN muss genau so auch in Ihrer Banking-Software angelegt sein.

## Rechnungen überweisen

1. **Hochladen:** Rechnungen in den Ablagebereich ziehen oder hineinklicken und Dateien auswählen.
   Mehrere Dateien auf einmal sind möglich.
2. **Prüfen:** Die Tabelle zeigt je Rechnung Empfänger, IBAN, Betrag, Verwendungszweck und
   Ausführungsdatum. „Details anzeigen“ öffnet die ganze Rechnung mit allen Positionen.
   - **Rot** markierte Rechnungen können nicht überwiesen werden (z. B. Gutschrift, Lastschrift,
     Fremdwährung, ungültige IBAN). Fehlt nur die IBAN, können Sie sie von Hand eintragen.
   - **Gelb** markierte Rechnungen sind nicht vorausgewählt. Setzen Sie den Haken nur, wenn Sie
     sie geprüft haben. Gründe sind z. B. eine mögliche **Doppelzahlung** oder eine **neue
     Bankverbindung** eines bekannten Lieferanten. Letzteres ist ein typisches Betrugsmuster:
     Fragen Sie im Zweifel beim Lieferanten nach, aber nicht über die Kontaktdaten aus der Rechnung.
   - **Skonto** wird automatisch abgezogen, solange die Frist läuft, und lässt sich je Rechnung
     abwählen. Ist es mit „bitte prüfen“ markiert, wurde es aus dem Rechnungstext gelesen.
   - Betrag und Verwendungszweck lassen sich vor dem Erzeugen ändern.
3. **pain.001-Datei erzeugen.** Die Datei landet in Ihrem Download-Ordner.
4. **In der Banking-Software importieren** (in Profi cash als SEPA-Auftragsdatei) und dort freigeben.
5. Die heruntergeladene Datei danach löschen, sie enthält Zahlungsdaten.

## Lieferanten und Historie

Jede erzeugte Datei wird protokolliert. Unter „Lieferanten & Historie“ sehen Sie, an wen wann
welcher Betrag gegangen ist. Daraus erkennt der Rechnungsbote Doppelzahlungen und neue
Bankverbindungen. Protokolliert wird beim Erzeugen der Datei, nicht beim Import in die Bank.

## Benutzer und Rollen

- **Administratoren** dürfen zusätzlich Einstellungen ändern (u. a. das eigene Konto), Daten
  löschen und Benutzer verwalten.
- **Benutzer** dürfen Rechnungen einlesen, Dateien erzeugen und suchen.

Nach 30 Minuten ohne Aktivität werden Sie abgemeldet. **Passwort vergessen:** Ein Administrator
setzt es unter „Benutzer“ neu. Sind alle Passwörter vergessen, hilft der Wiederherstellungsschlüssel
(Link auf der Anmeldeseite). Ohne beides sind die Daten nicht mehr lesbar.

## Wo Ihre Daten liegen

Lieferantenstamm, Historie und Einstellungen liegen in `%LOCALAPPDATA%\Rechnungsbote`
(z. B. `C:\Users\Anna\AppData\Local\Rechnungsbote`), nicht im Programmordner. Den genauen Pfad
zeigt **Einstellungen → Datenordner**.

- `rechnungsbote.tresor`: Lieferantenstamm und Historie, verschlüsselt (AES-256).
- `rechnungsbote.tresor.bak`: der vorletzte Stand, ebenfalls verschlüsselt.
- `konfiguration.json`: Ihre Einstellungen und Kontodaten, **nicht** verschlüsselt.
- `rechnungsbote.tresor.sperre`: zeigt an, dass der Rechnungsbote gerade läuft (siehe unten). Bleibt
  sie nach einem Absturz liegen, stört sie nicht.

**Datensicherung:** Die Datei `rechnungsbote.tresor` regelmäßig kopieren, z. B. auf einen USB-Stick.

### Anderer Datenordner, z. B. gemeinsam für mehrere Benutzer

Standardmäßig hat jeder Windows-Benutzer seinen eigenen Datenordner. Sollen mehrere Personen
(auch an verschiedenen PCs) mit demselben Lieferantenstamm und derselben Historie arbeiten, legen
Sie die Daten in einen Ordner, den alle erreichen, z. B. `D:\Daten\Rechnungsbote` oder eine
Netzwerkfreigabe wie `\\server\buchhaltung\Rechnungsbote`. Jede Person meldet sich dort mit ihrem
eigenen Benutzer an.

**Am einfachsten mit einer Verknüpfung:**

1. Rechtsklick auf `rbote.exe` → „Verknüpfung erstellen“ (bzw. „Weitere Optionen anzeigen“ →
   „Verknüpfung erstellen“) und die Verknüpfung z. B. auf den Desktop legen.
2. Rechtsklick auf die Verknüpfung → „Eigenschaften“. Im Feld **Ziel** hinter den Pfad zur exe
   ein Leerzeichen und `--datenordner` mit dem gewünschten Ordner anhängen, z. B.:

   ```
   "C:\Users\Anna\Rechnungsbote\rbote.exe" --datenordner "D:\Daten\Rechnungsbote"
   ```

   Anführungszeichen sind nötig, wenn ein Pfad Leerzeichen enthält.
3. Den Rechnungsboten künftig nur noch über diese Verknüpfung starten. Ob der richtige Ordner
   verwendet wird, sieht ein Administrator unter **Einstellungen → Datenordner**.

In der Eingabeaufforderung geht dasselbe mit `rbote web --datenordner D:\Daten\Rechnungsbote`.

**Alternativ dauerhaft für einen Windows-Benutzer** über die Umgebungsvariable
`RECHNUNGSBOTE_DATEN`: Windows-Suche → „Umgebungsvariablen für dieses Konto bearbeiten“ → „Neu…“,
Name `RECHNUNGSBOTE_DATEN`, Wert der Ordner. Dann reicht wieder ein Doppelklick auf `rbote.exe`.
Wer nur einzelne Dateien woanders ablegen will, kann statt des ganzen Ordners
`RECHNUNGSBOTE_TRESOR` (Pfad zur Datei `rechnungsbote.tresor`) bzw. `RECHNUNGSBOTE_KONFIG`
(Pfad zur Datei `konfiguration.json`) setzen.

Bitte beachten:

- **Immer nur an einem PC gleichzeitig.** Der Rechnungsbote lädt den Tresor beim Anmelden und
  schreibt ihn beim Speichern als Ganzes zurück. Damit dabei nichts verloren geht, lässt er sich
  mit demselben Datenordner nur einmal starten. Ein zweiter Start meldet „Der Rechnungsbote läuft
  bereits mit diesem Datenordner“ und nennt Rechner und Windows-Benutzer, an dem er gerade läuft.
  Dort das Konsolenfenster schließen, dann geht es hier.
- Den Ordner nur für die Personen freigeben, die mit dem Rechnungsboten arbeiten.
  `konfiguration.json` mit Ihren Kontodaten ist nicht verschlüsselt.
- Die Einstellungen (u. a. das Auftraggeberkonto) liegen ebenfalls in diesem Ordner und gelten
  damit für alle. Ein Administrator richtet sie einmal ein.

## Datenschutz

- Der Rechnungsbote läuft nur auf Ihrem PC. Er sendet nichts ins Internet und ist von anderen
  Rechnern im Netz aus nicht erreichbar.
- Hochgeladene Rechnungen bleiben nur im Arbeitsspeicher und werden beim Abmelden verworfen.
- **Auskunft (Art. 15 DSGVO):** Unter „Lieferanten & Historie“ nach Name, USt-IdNr., IBAN oder
  Rechnungsnummer suchen und die Treffer als CSV herunterladen.
- **Löschen (Art. 17 DSGVO):** Treffer auswählen und löschen. Gelöscht wird endgültig.
- **Löschfristen:** In den Einstellungen festlegen, nach wie vielen Jahren alte Lieferanten und
  Überweisungen automatisch gelöscht werden (Standard 3 Jahre).
- Nicht verschlüsselt sind die heruntergeladenen pain.001-Dateien und CSV-Auskünfte sowie
  `konfiguration.json`. Für den ganzen PC empfiehlt sich zusätzlich BitLocker.

## Grenzen

- Ein Auftraggeberkonto.
- Die erzeugte Datei wird vor der Ausgabe gegen das Schema und die Regeln der Deutschen
  Kreditwirtschaft geprüft. Einzelne Banken können eigene Vorgaben haben.
- Skonto aus freiem Rechnungstext ist eine Schätzung und als solche markiert.
- Die PDF-Signatur bzw. PDF/A-3-Konformität wird nicht geprüft, nur die eingebettete XML gelesen.

## Kommandozeile (optional)

In einer Eingabeaufforderung im Programmordner:

```
rbote                                   Oberfläche starten (wie Doppelklick)
rbote web --port 8766                   Oberfläche auf anderem Port
rbote umwandeln A.pdf B.pdf -o ueberweisungen.xml -b BENUTZER
rbote umwandeln *.pdf -o ueberweisungen.xml --ohne-historie
rbote --help                            alle Möglichkeiten
```
