# Sicherheit

## Sicherheitslücken melden

Bitte melden Sie Sicherheitslücken **nicht** als öffentliches Issue, sondern vertraulich über
GitHub: im Repository unter **Security → Report a vulnerability**
([direkt zum Formular](https://github.com/Klappermann/Rechnungsbote/security/advisories/new)).
Die Meldung sieht nur der Betreuer des Projekts.

Hilfreich sind:

- betroffene Version (`rbote --version`) und Windows-Version,
- eine Beschreibung der Lücke und ihrer möglichen Folgen,
- Schritte zum Nachvollziehen, möglichst mit Beispieldateien **ohne echte Bank- oder Personendaten**.

Der Rechnungsbote ist ein ehrenamtlich gepflegtes Projekt. Ich bemühe mich, eine Meldung
innerhalb von zwei Wochen zu beantworten, und spreche den Zeitpunkt einer Veröffentlichung mit
Ihnen ab, sobald eine Korrektur bereitsteht.

## Unterstützte Versionen

Korrekturen gibt es für die jeweils neueste Version unter
[Releases](https://github.com/Klappermann/Rechnungsbote/releases). Bitte prüfen Sie vor einer
Meldung, ob die Lücke dort noch besteht.

## Was in den Bereich fällt

Zum Beispiel:

- Zugriff auf die Weboberfläche von außen, obwohl sie nur auf `127.0.0.1` lauscht,
- Umgehen der Anmeldung oder der Benutzerrechte in der Oberfläche,
- Auslesen des verschlüsselten Tresors (Lieferantenstamm, Historie) ohne Passwort,
- präparierte PDF- oder XML-Rechnungen, die Code ausführen, Dateien außerhalb des Datenordners
  lesen oder schreiben oder eine falsche Überweisung erzeugen, ohne dass die Prüfansicht warnt.

Nicht dazu gehören Fehler in der Banking-Software, in die die pain.001-Datei importiert wird,
und Warnungen von Virenscannern, die nur darauf beruhen, dass die rbote.exe nicht signiert ist.
