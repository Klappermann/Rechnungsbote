# Rechnungsbote (Version 0.7)

Liest E-Rechnungen (ZUGFeRD 1.0/2.x, Factur-X, XRechnung als CII oder UBL) und erzeugt daraus eine SEPA-Überweisungsdatei im Format **pain.001.001.09**, die man im Online-Banking oder in einer Banking-Software (z. B. per EBICS/FinTS) hochladen kann. Das Programm heißt *Rechnungsbote*, die Programmdatei kurz `rbote.exe`. Im Code heißt das Python-Paket weiterhin `zugferd2pain`.

**Anwender** finden die Bedienungsanleitung in [ANLEITUNG.md](ANLEITUNG.md), eine Übersicht auf der Projektseite <https://klappermann.github.io/Rechnungsbote/>. Diese README richtet sich an alle, die das Programm selbst bauen, aus dem Quelltext starten oder weiterentwickeln wollen.

Lizenz: MIT, ohne jede Gewährleistung (siehe [Lizenz](#lizenz)). Kein offizielles Produkt des FeRD (siehe [Marken](#marken)).

## Start unter Windows ohne Python (rbote.exe)

1. Die ZIP `Rechnungsbote-<Version>-windows.zip` besorgen: fertig gebaut unter [Releases](https://github.com/Klappermann/Rechnungsbote/releases/latest), oder selbst mit `build.bat` (siehe unten) in `dist\`.
2. Entpacken, im Ordner `Rechnungsbote` die Datei `rbote.exe` doppelklicken. Es öffnet sich ein Fenster und der Browser auf `http://127.0.0.1:8765`. Zum Beenden das Fenster schließen.
3. Meldet Windows „Der Computer wurde durch Windows geschützt“: „Weitere Informationen“ → „Trotzdem ausführen“. Das Programm ist (noch) nicht digital signiert.

### Automatischer Build (GitHub Actions)

Im öffentlichen Repository baut `.github/workflows/windows-exe.yml` die exe bei jedem Push auf `main` mit `build.bat` auf einem Windows-Runner, macht einen Probelauf (Umwandeln einer Testrechnung, Start der Web-Oberfläche) und legt die ZIP als Artefakt des Laufs ab. Ein zweiter Job prüft `start.bat` mit einer defekten `.venv`. Für ein Release:

```
git tag v0.7.0
git push origin v0.7.0
```

Dann hängt der Workflow die ZIP an das Release `v0.7.0` an. Die Versionsnummer im Tag sollte zu `__version__` in `zugferd2pain/__init__.py` passen.

### rbote.exe selbst bauen (Windows)

Voraussetzung: Python 3.10 oder neuer (python.org) und dieses Repository (z. B. per `git clone` oder als ZIP von GitHub).

1. Im Repository-Ordner `build.bat` doppelklicken (oder in der Eingabeaufforderung aufrufen).
2. Das Skript legt beim ersten Mal eine eigene Bau-Umgebung `.venv-build` an, installiert die Pakete aus `requirements.txt` plus PyInstaller und pytest, lässt die Tests laufen, baut die exe, macht einen kurzen Probelauf (`rbote --version`) und packt eine ZIP.
3. Ergebnis: `dist\Rechnungsbote\rbote.exe` (den ganzen Ordner `Rechnungsbote` weitergeben, nicht nur die exe) und `dist\Rechnungsbote-<Version>-windows.zip`.

Optionen: `build.bat --ohne-tests` (schneller), `build.bat --ohne-pause` (Fenster wartet am Ende nicht). Python wird wie bei `start.bat` gesucht (`PYTHON`, `python`, `py -3`). Ein bestimmtes Python wählen: vorher `set PYTHON=C:\Pfad\zu\python.exe`. Beteiligte Dateien: `build.bat`, `rbote.py` (Startprogramm), `rbote.spec` (PyInstaller-Bauanleitung), `tools\python_finden.bat` (sucht Python), `tools\version_info.py` (Dateieigenschaften der exe), `tools\LIESMICH.txt` (kommt in den Programmordner).


## Start unter Windows mit Python

1. Python 3.10 oder neuer installieren (python.org, Haken bei „Add python.exe to PATH“ setzen).
2. Den Repository-Ordner irgendwohin kopieren.
3. `start.bat` doppelklicken. Beim ersten Start wird die Python-Umgebung `.venv` eingerichtet; bei jedem Start werden fehlende Pakete aus `requirements.txt` nachinstalliert. Danach öffnet sich der Browser auf `http://127.0.0.1:8765`.

`start.bat` sucht Python in dieser Reihenfolge: Umgebungsvariable `PYTHON`, dann `python`, dann den Python-Launcher `py -3`. Der Launcher ist also nicht nötig. Eine vorhandene, aber defekte `.venv` (z. B. nach einer Neuinstallation von Python) wird erkannt und neu angelegt. Eine `.bat`-Datei läuft immer in der Eingabeaufforderung (cmd), auch wenn man sie aus PowerShell mit `.\start.bat` startet. Parameter werden durchgereicht, z. B. `start.bat web --port 8766`.

**Die .venv selbst benutzen (Kommandozeile):** `start.bat` braucht keine aktivierte Umgebung, es ruft direkt `.venv\Scripts\python.exe` auf. Deshalb ändert sich der Prompt nach `start.bat` auch nicht: Eine `.bat`-Datei läuft in einem eigenen cmd-Prozess und kann das aufrufende PowerShell- oder cmd-Fenster nicht aktivieren. Wer im Terminal arbeiten möchte, aktiviert die Umgebung einmal pro Fenster:

| Terminal | Aktivieren | danach |
| --- | --- | --- |
| Eingabeaufforderung (cmd) | `.venv\Scripts\activate.bat` | `rbote --help`, `rbote umwandeln …`, `python -m pytest` |
| PowerShell | `.venv\Scripts\Activate.ps1` | wie oben |

Am Prompt steht dann `(.venv)`. Beenden mit `deactivate`. Meldet PowerShell, dass Skripte deaktiviert sind, einmalig `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` ausführen. Ohne Aktivieren geht es auch: `.venv\Scripts\rbote.exe --help`. Der Befehl `rbote` kommt in die `.venv`, weil `start.bat` das Projekt mit `pip install -e .` installiert; Änderungen am Code wirken dadurch sofort.

## Erste Schritte

1. Beim ersten Start den ersten Benutzer anlegen (wird Administrator) und den angezeigten **Wiederherstellungsschlüssel** ausdrucken oder notieren. Danach unter **Einstellungen** einmal Name, IBAN, BIC und Ort des eigenen Kontos eintragen (wird in `konfiguration.json` im Datenordner gespeichert, siehe unten).
2. Rechnungen hochladen, prüfen, ggf. Skonto abwählen, Betrag oder Verwendungszweck anpassen, „pain.001-Datei erzeugen“.
3. Die Datei in **Profi cash** als SEPA-Auftragsdatei importieren und dort wie gewohnt freigeben. Das Auftraggeberkonto muss in Profi cash mit derselben IBAN angelegt sein.

Die Oberfläche lauscht nur auf `127.0.0.1`, ist also von anderen Rechnern im Netz nicht erreichbar. Hochgeladene Rechnungen bleiben nur im Arbeitsspeicher.

### Datenordner

Tresor und Einstellungen liegen in einem festen Ordner je Windows-Benutzer, unabhängig davon, von wo das Programm gestartet wird:

- Windows: `%LOCALAPPDATA%\Rechnungsbote` (z. B. `C:\Users\Anna\AppData\Local\Rechnungsbote`)
- macOS: `~/Library/Application Support/Rechnungsbote`, Linux: `~/.local/share/Rechnungsbote`

Der genaue Pfad steht unter **Einstellungen → Datenordner**. Ein anderer Ort geht mit `--datenordner ORDNER` (z. B. `rbote web --datenordner D:\Daten\Rechnungsbote`) oder der Umgebungsvariablen `RECHNUNGSBOTE_DATEN`; einzelne Dateien mit `RECHNUNGSBOTE_TRESOR` und `RECHNUNGSBOTE_KONFIG`. Die alten Namen `ZUGFERD2PAIN_…` gelten weiter.

**Umzug von älteren Versionen:** Beim Start holt das Programm bestehende Dateien in den Datenordner: aus `%LOCALAPPDATA%\zugferd2pain` (Version 0.6) sowie aus Arbeits- und Programmordner (bis 0.5); `zugferd2pain.tresor` heißt danach `rechnungsbote.tresor`. Jede Datei wird kopiert und Byte für Byte verglichen. Erst danach wird die alte Datei in `….umgezogen` umbenannt, sie wird nicht gelöscht. Liegt im Datenordner schon eine andere Datei gleichen Namens, wird nichts überschrieben; das Konsolenfenster zeigt dann einen Hinweis. Wenn alles läuft, können die `.umgezogen`-Dateien gelöscht werden.

## Kommandozeile

Mit der exe `rbote …`, mit Python `python -m zugferd2pain …` (gleiche Parameter):

```
rbote                                         Web-Oberfläche starten (wie Doppelklick)
rbote web --port 8766 --kein-browser          anderer Port, ohne Browser
rbote umwandeln rechnung1.pdf rechnung2.pdf -o ueberweisungen.xml -b BENUTZER
rbote umwandeln Eingang\*.pdf -o ueberweisungen.xml --ohne-historie
rbote --datenordner D:\Daten\Rechnungsbote …
rbote --help    /    rbote umwandeln --help    /    rbote --version
```

## Was das Programm macht

1. **XML aus der PDF holen:** sucht `factur-x.xml`, `zugferd-invoice.xml`, `ZUGFeRD-invoice.xml` oder `xrechnung.xml` unter den eingebetteten Dateien, sonst jede andere eingebettete XML, die wie eine Rechnung aussieht. Reine XML-Dateien (XRechnung) gehen auch.
2. **Zahlungsdaten lesen:**

   | pain.001 | Herkunft in der Rechnung (EN 16931) |
   |---|---|
   | Empfänger (`Cdtr/Nm`) | Kontoinhaber BT-85 (wegen Empfängerüberprüfung), sonst Zahlungsempfänger BT-59, sonst Verkäufer BT-27 |
   | IBAN / BIC | BT-84 / BT-86; nennt die Rechnung mehrere Bankverbindungen, gibt es in der Prüftabelle eine Auswahlliste (vorausgewählt: die IBAN, an die schon einmal gezahlt wurde, sonst die erste gültige) |
   | Betrag | Fälliger Betrag BT-115 (sonst Brutto minus Anzahlung), abzüglich Skonto, solange die Frist läuft |
   | Verwendungszweck | Verwendungszweck BT-83, sonst „RE {Nr} vom {Datum}“, bei Skonto ergänzt um „abzgl. … Skonto“ |
   | Strukturierte Referenz | BT-83, wenn es eine gültige RF-Referenz (ISO 11649) ist: `Strd/CdtrRefInf` statt Freitext |
   | EndToEndId | Rechnungsnummer BT-1 |
   | Ausführungsdatum | je Fälligkeit BT-9; mit Skonto am letzten Tag der Skontofrist (Wochenende → Freitag davor); frühestens heute, sonst Wochenende → Montag |
   | Empfängeradresse | strukturiert aus BT-35..BT-40, nur wenn Ort und Land vorhanden |

3. **Prüfen und aussortieren** (rot markiert, landet nicht in der Datei): Gutschriften, Lastschrift-/Karten-/Barzahlung, Fremdwährung, Betrag ≤ 0, ungültige IBAN, IBAN außerhalb SEPA. Fehlt nur die IBAN (z. B. Profil MINIMUM), kann sie von Hand eingetragen werden; ist der Lieferant bekannt, ist sie aus dem Lieferantenstamm vorbelegt.
   **Warnungen** (gelb, nicht vorausgewählt, nur mit bewusstem Haken): mögliche Doppelzahlung (im selben Stapel oder laut Historie schon einmal ausgegeben), **neue Bankverbindung** eines bekannten Lieferanten (typisches Betrugsmuster; bei mehreren Bankverbindungen nur, wenn keine davon bekannt ist) und Gutschriften im Gutschriftverfahren (Belegart 389).
   Bei mehreren Zahlungsbedingungen gilt die späteste Nettofälligkeit; ein Datum im Skonto-Block ist der Skontotermin.
   **Skonto** wird erkannt aus der XRechnung-Angabe `#SKONTO#TAGE=..#PROZENT=..#`, aus den strukturierten EXTENDED-Feldern (Frist als Tage oder als Datum) und, als „bitte prüfen“ markiert, aus Freitext wie „3 % Skonto innerhalb 10 Tagen“. Läuft die Frist noch, wird es abgezogen; je Rechnung abwählbar.
4. **pain.001.001.09 schreiben**, eine `PmtInf`-Gruppe je Ausführungstag, `SvcLvl SEPA`, `ChrgBr SLEV`, Texte auf SEPA-Zeichensatz bereinigt, und **vor der Ausgabe gegen das DK-Schema `pain.001.001.09_GBIC_5.xsd` sowie die zusätzlichen Regeln der DK-Spezifikation (DFÜ-Abkommen Anlage 3, V26.11) geprüft** (`zugferd2pain/dk_regeln.py`: Zeichensatz, Schrägstriche in Referenzen, Kontrollsummen, IBAN-Prüfziffer, TARGET-Geschäftstage, Verwendungszweck entweder strukturiert oder unstrukturiert u. a.). Eine ungültige Datei wird nie ausgegeben.

## Lieferantenstamm und Historie

Jede erzeugte Datei wird protokolliert: Lieferant (Schlüssel: USt-IdNr./Steuernummer, sonst Name), Rechnungsnummer, IBAN, Betrag, Skonto, Ausführungstag, Datei. Unter „Lieferanten & Historie“ ist beides einsehbar, je Spalte sortierbar (Klick auf die Überschrift) und die Überweisungen lassen sich nach Datei (MsgId) gruppieren, mit Anzahl und Summe je Datei. Protokolliert wird beim Erzeugen der Datei, nicht beim Upload in Profi cash.

## Datenschutz (DSGVO)

- **Verschlüsselung:** Lieferantenstamm und Historie liegen in `rechnungsbote.tresor` im Datenordner, verschlüsselt mit AES-256-GCM. Entschlüsselt werden die Daten nur im Arbeitsspeicher, nie auf die Festplatte. Daneben liegt `rechnungsbote.tresor.bak` mit dem vorletzten Stand (ebenfalls verschlüsselt). Für eine Datensicherung genügt es, die `.tresor`-Datei zu kopieren.
- **Anmeldung:** Ohne Anmeldung ist keine Seite erreichbar. Jeder Benutzer hat ein eigenes Passwort (mindestens 10 Zeichen); aus dem Passwort wird per scrypt der Schlüssel abgeleitet, der den Datenschlüssel entsperrt. Es gibt also keine Passwortdatei, die man knacken könnte, ohne die Verschlüsselung zu brechen. Nach 30 Minuten ohne Aktivität wird abgemeldet; ist niemand mehr angemeldet, wird der Tresor gesperrt und auch hochgeladene Rechnungen werden aus dem Speicher entfernt.
- **Rollen:** *Administratoren* dürfen zusätzlich Einstellungen ändern (u. a. das eigene Konto, auf das alle Zahlungen laufen), Daten löschen und Benutzer verwalten. *Benutzer* dürfen Rechnungen einlesen, Dateien erzeugen und suchen.
- **Passwort vergessen:** Ein Administrator kann es unter „Benutzer“ neu setzen. Sind alle Passwörter vergessen, hilft der Wiederherstellungsschlüssel (Link auf der Anmeldeseite). Ohne beides sind die Daten nicht mehr lesbar, auch nicht für uns.
- **Auskunft (Art. 15):** Suchfeld über Lieferantenstamm und Überweisungen (Name, USt-IdNr., IBAN, Rechnungsnummer, MsgId); die Treffer lassen sich als CSV herunterladen.
- **Löschung (Art. 17):** Treffer auswählen und löschen, bei Lieferanten wahlweise samt aller Überweisungen an sie. Gelöscht wird endgültig. Ein Löschprotokoll hält nur fest, wann wer wie viele Einträge gelöscht hat.
- **Löschfristen:** In den Einstellungen: Lieferanten ohne neue Rechnung seit x Jahren und Überweisungen älter als y Jahre werden automatisch gelöscht (Standard je 3 Jahre, 0 = nie), nach jeder Anmeldung und dann täglich.
- **Schutz der Oberfläche:** nur `127.0.0.1`. Anfragen mit fremdem Host (DNS-Rebinding) werden abgewiesen. Jedes Formular trägt ein zufälliges Token je Sitzung (CSRF-Schutz), und die Herkunft (Origin) muss genau diese Seite inklusive Port sein; so können auch andere Programme auf demselben Rechner keine Aktionen auslösen. Benutzernamen dürfen nur Buchstaben, Ziffern, Leerzeichen und `. @ - _` enthalten.
- **Nicht abgedeckt:** die erzeugten pain.001-Dateien und Auskunft-CSVs, die im Download-Ordner landen (bitte nach dem Import in Profi cash löschen), sowie `konfiguration.json` mit den eigenen Kontodaten. Für den ganzen Rechner empfiehlt sich zusätzlich BitLocker.

Kommandozeile mit Historie: `rbote umwandeln … -b BENUTZER` (das Passwort wird abgefragt) oder `--ohne-historie`.

## Tests

```
pip install pytest
pytest
```

Mit `ZUGFERD_KORPUS=<Pfad zu github.com/ZUGFeRD/corpus>` läuft zusätzlich ein Test über die öffentlichen Beispielrechnungen.
`tests/test_beispiele.py` prüft die Rechnungen im Ordner `Beispiele` (die offiziellen ZUGFeRD-Beispiele des FeRD). Der Ordner gehört nicht zum Repository; fehlt er, wird der Test übersprungen.

## Annahmen und Grenzen des Prototyps

- Ein Auftraggeberkonto (in den Einstellungen); mehrere Konten sind für später vorgesehen.
- Zeichensatz standardmäßig nach Deutscher Kreditwirtschaft (Umlaute, ß und & bleiben erhalten); in den Einstellungen auf den SEPA-Basiszeichensatz umstellbar.
- Einzelbuchungen (`BtchBookg=false`), in den Einstellungen umstellbar.
- Geprüft wird gegen das **DK-Schema GBIC_5** und die DK-Regeln, die das Schema nicht abbildet. Einzelne Banken können darüber hinaus eigene Vorgaben haben. Ein Test-Upload bei der eigenen Bank steht noch aus.
- Ausführungstermine über 15 Kalendertage in der Zukunft werden in der Prüfansicht markiert: Banken müssen solche Aufträge laut DK-Spezifikation nicht verarbeiten.
- Ohne BIC des eigenen Kontos wird `NOTPROVIDED` eingetragen. Für Profi cash empfiehlt sich, die BIC einzutragen.
- Skonto aus Freitext ist eine Heuristik und als solche markiert. Skonto wird vom fälligen Betrag gerechnet, außer die Rechnung nennt einen Basisbetrag.
- Das Ausführungsdatum wird auf TARGET-Geschäftstage gelegt (ohne Wochenende, Neujahr, Karfreitag, Ostermontag, 1. Mai, 25./26. Dezember). Regionale Feiertage spielen für SEPA keine Rolle.
- Die PDF-Signatur bzw. PDF/A-3-Konformität wird nicht geprüft, nur das eingebettete XML gelesen.

## Lizenz

Der Rechnungsbote steht unter der [MIT-Lizenz](LICENSE). Er wird „wie besehen“ bereitgestellt, ohne Gewährleistung und ohne Haftung der Autoren. Eine unverbindliche deutsche Übersetzung liegt in [LIZENZ.de.md](LIZENZ.de.md); maßgeblich ist der englische Text.

Das mitgelieferte Schema `zugferd2pain/schemas/pain.001.001.09_GBIC_5.xsd` stammt von der Deutschen Kreditwirtschaft (DK) bzw. basiert auf ISO 20022; es unterliegt nicht der MIT-Lizenz. Die Testrechnungen in `tests/daten` mit Positionen stammen aus der XRechnung-Testsuite der KoSIT (Apache-2.0). Das Zahnrad-Symbol der Oberfläche stammt aus [Lucide](https://lucide.dev) (ISC).

### Marken

ZUGFeRD® ist eine eingetragene Marke des Forum elektronische Rechnung Deutschland (FeRD) e. V. Der Rechnungsbote ist kein Produkt des FeRD und wird von ihm weder herausgegeben noch unterstützt oder zertifiziert. Weitere genannte Namen wie Factur-X, XRechnung, EBICS oder Profi cash gehören ihren jeweiligen Inhabern und dienen hier nur zur Beschreibung der unterstützten Formate und Programme.

### Lizenzangaben je Datei

Welche Lizenz für welche Datei gilt, steht nach dem [REUSE-Standard](https://reuse.software) in `REUSE.toml`, die Lizenztexte liegen in `LICENSES/`.

### Lizenzen der Fremdbestandteile

Die rbote.exe enthält außer dem eigenen Code den Python-Interpreter, die Pakete aus `requirements.txt` (mit ihren Abhängigkeiten) und den Starter von PyInstaller. Beim Bauen erzeugt `tools/lizenzen.py` daraus die Datei `DRITTLIZENZEN.txt` mit allen Lizenztexten; sie liegt im Programmordner und in der ZIP.

### Automatische Prüfungen

- **Bei jedem Push** (Workflow „Lizenzen und Sicherheit“): Die Lizenzen aller Programm-Pakete werden mit `pip-licenses` gegen die Freigabeliste `tools/lizenzen_erlaubt.txt` geprüft (unter Linux und Windows), `reuse lint` prüft die Lizenzangaben jeder Datei, `pip-audit` sucht bekannte Sicherheitslücken in den Abhängigkeiten. Bei Pull Requests prüft zusätzlich die Dependency Review von GitHub neu hinzukommende Abhängigkeiten.
- **Monatlich und auf Knopfdruck** (Workflow „ScanCode“): ScanCode durchsucht den Quelltext und die mitgelieferten Pakete nach Lizenztexten und Copyright-Vermerken. Bekannte, geprüfte Funde stehen mit Begründung in `tools/scancode_erwartet.txt`; alles andere lässt den Lauf fehlschlagen. Die Berichte liegen als Artefakt am Lauf.
- **Lokal**: `build.bat` prüft die Lizenzen ebenfalls, bevor es die exe baut. Einzeln: `python tools/lizenzen.py pruefen` (braucht `pip install pip-licenses`) und `pip install reuse && reuse lint`.

Taucht eine neue Lizenz auf, bitte erst klären, ob sie mit der MIT-Lizenz verträglich ist, und dann die Freigabeliste ergänzen oder das Paket ersetzen.

## Webseite

Die Projektseite <https://klappermann.github.io/Rechnungsbote/> liegt als schlichtes HTML/CSS im Ordner `webseite/` (ohne Skripte, Cookies, Tracker oder fremde Schriften). Im öffentlichen Repository veröffentlicht sie `.github/workflows/pages.yml` per GitHub Pages, sobald sich auf `main` etwas in `webseite/` ändert (in den Repository-Einstellungen unter *Settings → Pages* muss als *Source* „GitHub Actions“ gewählt sein). Lokal ansehen: `webseite/index.html` im Browser öffnen. Die Bilder in `webseite/bilder/` sind Aufnahmen der Oberfläche mit den Testrechnungen aus `tests/daten` und erfundenen Kontodaten; dort nie Aufnahmen mit echten Rechnungen ablegen.

## Mitmachen und Sicherheit

Beiträge sind willkommen, siehe [CONTRIBUTING.md](CONTRIBUTING.md) (Beiträge stehen unter der MIT-Lizenz, Commits mit `Signed-off-by` nach dem Developer Certificate of Origin). Sicherheitslücken bitte **nicht** als öffentliches Issue melden, sondern vertraulich wie in [SECURITY.md](SECURITY.md) beschrieben.

Zu jedem Release gehört eine Stückliste (SBOM) im Format CycloneDX (`Rechnungsbote-<Version>-sbom.cdx.json`, auch als `rechnungsbote.cdx.json` im Programmordner). Sie wird beim Bauen von `tools/lizenzen.py sbom` erzeugt und nennt alle Bestandteile der exe mit Version und Lizenz. Dependabot schlägt monatlich gesammelte Updates für die Python-Pakete und die GitHub Actions vor (`.github/dependabot.yml`).
