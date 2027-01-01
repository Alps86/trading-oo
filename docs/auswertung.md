# SPX-Tagessignale

`python3 report/auswertung.py --output DIR` liest aus dem angegebenen Ordner die zueinander passenden Dateien `tage.csv` (107 Tagesfelder) und `signale.csv` (Datum und 30 Richtungen gemäß `NAMES`). Beide verwenden UTF-8 mit BOM, Semikolon und Dezimalkomma. Abweichende Tage, doppelte Daten, fehlerhafte Kurse oder Signale außerhalb von −1, 0 und +1 beenden den Lauf mit Fehler. Python ab 3.10 genügt. Netz, Konten und Zusatzpakete sind entbehrlich.

Im selben Ordner entstehen `backtests.csv` und `aktuell.html`. Der Bericht zeigt die jüngste Phase, ausgewählte Kennzahlen und die Richtung aller Regeln am Ende des gewählten Zeitraums. Ist `SPX-Report.html` vorhanden, führt ein Link zum archivierten Hauptbericht. Die Auswahl von Zeitraum und Monatsansicht funktioniert lokal mit JavaScript. Standardansichten sind der gesamte Zeitraum und die SPX-Monatsrenditen.

## Modell

Jede Regel startet separat mit 100.000 USD ohne Position. Berechnet werden der gesamte Datenstand, 2007–2016, 2017–2026 und ab 2027, jeweils nur bei vorhandenen Daten. Die Gesamtreihe läuft ohne Neustart über die Blockgrenzen. Teilblöcke beginnen ohne Übernahme des Signals aus dem Vorblock. Der erste handelbare Auftrag folgt auf den ersten Schlusskurs im Block.

- +1 steht für Long, −1 für Short und 0 für glatt. Bei einer Änderung wird zur nächsten verfügbaren Eröffnung geschlossen und gegebenenfalls neu eröffnet. Die Stückzahl ist der ganzzahlige Anteil von 99 % des Kapitals zum Signalschluss geteilt durch den Schlusskurs. Sie bleibt bis zum Wechsel konstant. Kurslücken können das tatsächliche Gewicht erhöhen. Die Rechnung unterstellt weder Marginprüfung noch eine garantierte Verlustgrenze.
- Pro Kauf und Verkauf fallen 0,02 % des Umsatzes an. Beim Wechsel der Richtung entstehen beide Kosten. Dividenden, Zinsen, Leihgebühren und gesonderte Ausführungseffekte fehlen.
- Der kostenfreie SPX berücksichtigt bereits die Bewegung am ersten Handelstag jedes Blocks. Das Kapital wird täglich mit dem Verhältnis von aktuellem zu vorherigem Schlusskurs multipliziert. Der erste Vortagskurs stammt aus `DIR/../inputs/kurs_GSPC.csv` (Komma als Feldtrenner, Spalten `Date` und `Close`). Verwendet wird der auf zwei Nachkommastellen gerundete Schlusskurs der Zeile unmittelbar vor dem Startdatum. Später beginnende Blöcke nutzen den letzten Schlusskurs vor Blockbeginn aus `tage.csv`.
- Fehlt die Kursdatei oder beginnt sie erst am Starttag, setzt der SPX beim ersten Schlusskurs der Tagesdatei an. Die Bewegung an diesem Tag entfällt dann auch im ersten Monat und im ersten Jahr. Die Konsole und `aktuell.html` weisen darauf hin. Eine vorhandene Kursdatei ohne passendes Startdatum oder mit ungültigem Vorlauf führt zum Abbruch.
- **Max. DD** ist der größte prozentuale Verlust relativ zum bis dahin höchsten Schlusskapital, beginnend beim Startwert. Offene Gewinne und Verluste fließen täglich ein. Intraday-Tiefs sind darin nicht enthalten. Offene Positionen werden am Ende weder verkauft noch als abgeschlossener Trade gezählt. Treffer sind positive Ergebnisse geschlossener Positionen nach Kosten. **Offen** enthält die signierte Stückzahl. Beim Index entfallen Handelskennzahlen.
- **CAGR** ergibt sich aus dem Verhältnis von Endwert zu Startwert potenziert mit dem Kehrwert der Kalenderjahre, abzüglich eins. Beginnt der Block bis 5. Januar, zählt er ab Jahresbeginn. Ende Dezember zählt auch der letzte Freitag vor einem Jahresende am Wochenende als volles Jahr. Andere Teiljahre gehen anteilig nach Kalendertagen ein. Bei weniger als einem Jahr entfallen CAGR und MAR. **MAR** ist CAGR geteilt durch Max. DD und bleibt bei DD null leer. Sortiert wird nach ungerundeter MAR absteigend, fehlende Werte zuletzt, bei Gleichstand nach Gesamtrendite und dann Signalname.
- Monatsrenditen nutzen je Regel das Verhältnis zum letzten Monatsende, im ersten Monat zum Startkapital. Jahreswerte beziehen sich entsprechend auf das vorherige Jahresende. Die Heatmap verwendet die durchgehende Gesamtreihe und zeigt auch angebrochene Monate und Jahre bis zum letzten vorhandenen Schluss.

Diese Auswertung simuliert Positionen zum SPX-Kurs. Sie enthält weder Optionspreise noch Griechen, Laufzeiten oder reale Ausführungen. Die Rangfolge beschreibt historische Einzeltests. Die Auswahl des höchsten Werts unter 30 Regeln kann durch Zufall begünstigt sein.

## Lokale Prüfung

`python3 -m unittest discover -s tests -p 'test_auswertung.py' -v` prüft mit synthetischen Kursen Ausführungszeitpunkt, Kosten, Stückzahl, offene Verluste, Treffer, Kalendergrenzen, Index, Monatswerte, Export und fehlerhafte Eingaben.

Für die 5.031 Handelstage vom 03.01.2007 bis 31.12.2026 wurden der SPX und die 30 Signalreihen aus `daten20.py` mit `SPXSwing/sim.py` über `run(..., detail=True, verify=True)` verglichen. Unter Python 3.12.3 stimmten alle gemeinsamen Ergebnisfelder der 93 Tests und die 240 Monatsendwerte jeder Gesamtreihe exakt überein. Die Spalte `Kosten_pct` weist beim SPX den tatsächlich berechneten Kostensatz von 0 % aus. Die historische `Abgleich.csv` nennt dort pauschal 0,02 %, obwohl auch dort keine Indexkosten anfielen.

| SPX | Vorheriger Handelstag | Schlusskurs | Rendite | CAGR | Max. DD | MAR |
|---|---|---:|---:|---:|---:|---:|
| 2007–2026 | 29.12.2006 | 1.418,30 | 412,28 % | 8,51 % | 56,78 % | 0,14991 |
| 2007–2016 | 29.12.2006 | 1.418,30 | 57,85 % | 4,67 % | 56,78 % | 0,08227 |
| 2017–2026 | 30.12.2016 | 2.238,83 | 224,53 % | 12,49 % | 33,92 % | 0,36825 |
