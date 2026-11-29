# Mitmachen

Danke, dass Sie zum Rechnungsboten beitragen möchten! Fehlerberichte, Verbesserungsvorschläge und
Pull Requests sind willkommen. Sicherheitslücken bitte nicht öffentlich melden, sondern wie in
[SECURITY.md](SECURITY.md) beschrieben.

## Lizenz der Beiträge und Developer Certificate of Origin

Der Rechnungsbote steht unter der [MIT-Lizenz](LICENSE). Mit einem Beitrag stellen Sie ihn unter
dieselbe Lizenz.

Jeder Commit braucht eine Zeile `Signed-off-by` mit Ihrem Namen und Ihrer E-Mail-Adresse. Damit
bestätigen Sie das [Developer Certificate of Origin 1.1](https://developercertificate.org/), kurz
gesagt:

- Sie haben den Beitrag selbst geschrieben oder dürfen ihn unter der MIT-Lizenz weitergeben,
- Sie wissen, dass der Beitrag samt `Signed-off-by` öffentlich und dauerhaft gespeichert wird.

Maßgeblich ist der englische Text unter dem Link. Die Zeile fügt Git automatisch an:

```
git commit -s -m "fix(pain001): Verwendungszweck auf 140 Zeichen kürzen"
```

Übernehmen Sie bitte keinen Code, keine Symbole und keine Testdaten aus fremden Quellen, ohne
deren Herkunft und Lizenz im Pull Request zu nennen. Fremde Dateien brauchen einen Eintrag in
`REUSE.toml`.

## Commits

- [Conventional Commits](https://www.conventionalcommits.org/de/) auf Deutsch:
  `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `ci`, optional mit Bereich in Klammern,
  z. B. `feat(web): Rechnungen per Drag & Drop hochladen`.
- Kurze erste Zeile, bei Bedarf ein Absatz darunter, der das Warum erklärt.
- Ein Commit pro logischer Änderung.
- Schreibweise „E-Rechnung“.

## Vor dem Pull Request

```
pip install -r requirements.txt pytest pip-licenses reuse
python -m pytest -q
python tools/lizenzen.py pruefen
reuse lint
```

Die GitHub Actions führen dieselben Prüfungen bei jedem Pull Request aus (außerdem `pip-audit`
und die Dependency Review). Ein Pull Request lässt sich erst zusammenführen, wenn alle grün sind.

Testdaten dürfen **keine echten Bank- oder Personendaten** enthalten. Verwenden Sie die
Beispiel-IBANs aus den vorhandenen Tests.
