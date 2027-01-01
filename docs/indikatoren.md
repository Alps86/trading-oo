# Tagesindikatoren und Marktphasen

```bash
python3 data/indikatoren.py --inputs data/bestand/archiv/ZehnJahre/SPXSwing/inputs --output data/probe/indikatoren
```

Der Aufruf arbeitet offline mit der Python-Standardbibliothek. Von einem anderen Arbeitsverzeichnis aus die Pfade entsprechend angeben. Für den exakten Vergleich mit dem Bestand wurde CPython 3.12.3 verwendet. Andere Versionen können bei Gleitkommasummen abweichen.

Die Berechnung beginnt mit dem 02.01.2003 und nutzt die ersten vier Jahre als Vorlauf. Sie schreibt ab 2007 bis zum letzten vorhandenen GSPC-Tag. Die Spalte `Block` bezeichnet 2007–2016 als Training, 2017–2026 als Validierung und alle späteren Tage als Fortschreibung.

| Ausgabe | Inhalt |
| --- | --- |
| `tage.csv` | 107 Felder einschließlich Datum, OHLC, Indikatoren, Phasen und Quellenvergleich |
| `signale.csv` | Datum und 30 Richtungen in der Reihenfolge von `indikatoren.NAMES`. +1 positiv, −1 negativ, 0 neutral |
| `abweichungen.csv` | Jeder Tag mit Abweichung des verwendeten SPX-Schlusses von Yahoo oder Cboe auf zwei Nachkommastellen |

CSV-Dateien verwenden UTF-8 mit BOM, Semikolon und Dezimalkomma. Die Ausgabe rundet auf höchstens acht Nachkommastellen. Für volle Genauigkeit liefert `raw, sigs = indikatoren.berechnen(inputs)` die Liste der Tagesdatensätze und ein Wörterbuch mit den 30 Signalen je ISO-Datum.

## Eingaben und Sonderfälle

Erforderlich sind die elf Dateien `kurs_SYMBOL.csv` für GSPC, SPY, XLB, XLE, XLF, XLI, XLK, XLP, XLU, XLV und XLY sowie `VIX.json` und `SPX_CBOE.json`. Auch die beiden letzten Dateien enthalten CSV. Für die Aktienreihen gelten identische Handelstage ab 02.01.2003. Zusätzliche Cboe-Zeilen, etwa der SPX-Eintrag vom Sonntag, 06.12.2026, erzeugen keinen Handelstag. Der Abgleich mit dem Börsenkalender erfolgt in `quellen.py`. Eine in allen Dateien fehlende einzelne Sitzung erkennt das Indikatormodul allein nicht.

Fehlende Quellwerte, Duplikate, Reihenfolgefehler, nicht endliche Zahlen und inkonsistente Handelsspannen führen zum Abbruch. Historische Ausnahmen sind das ungenutzte GSPC-Volumen von null am 24.05.2023 sowie drei auffällige VIX-Eröffnungen am 26.10.2004, 08.11.2004 und 08.02.2006. Vom VIX wird nur der Schluss verwendet.

- Bis einschließlich 2026 gelten die auf zwei Stellen gerundeten Yahoo-Kurse wie in `daten20.py`. Am 29.11.2018 übernimmt der Nachbau den historischen Sonderwert 2.737,76 anstelle von 2.737,80. Dies reproduziert den alten Rechenstand. Beide Eingangsquellen im Archiv zeigen 2.737,80.
- In den 5.031 Ausgabetagen weicht der verwendete Schluss 23-mal von Cboe ab. Die größte absolute Differenz beträgt 7,89 Punkte am 28.02.2019. Am 29.09.2008 liegt der Cboe-Schluss 0,03 Punkte unter dem Yahoo-Tief. Bis 2021 liegt die Plausibilitätsgrenze zwischen Yahoo und Cboe bei höchstens acht Punkten und 0,3 %. Für 2022–2026 ist Cent-Gleichheit erforderlich.
- Ab 2027 dient der auf zwei Stellen gerundete Cboe-Schluss als `Close`. Er muss innerhalb der gerundeten GSPC-Spanne und höchstens 0,1 % vom Yahoo-Schluss entfernt liegen. Andernfalls bricht die Berechnung ab. `Close_Quelle` bleibt der gerundete Yahoo-Schluss, `Close_Cboe` enthält den Cboe-Wert und `Differenz_Cboe` vergleicht den verwendeten Schluss mit dem gerundeten Cboe-Wert.

## Zeitbezug und Regeln

Das Datum einer Signalzeile ist der **Schlusstag**. Eine darauf basierende Ausführung ist frühestens für die nächste Sitzung vorgesehen. `Phase_vor_Open` verwendet ausschließlich die Schlussphase des vorherigen Handelstags. T1 und T2 bedeuten einen bzw. zwei Handelstage Rückstand.

| Nr. | Signalregeln in Spaltenreihenfolge |
| --- | --- |
| 1–6 | Vorzeichen von SMA7 − SMA30, EMA20 − EMA50, Schluss − SMA200, Supertrend-Richtung (ATR10 × 3), Schluss − SAR und Änderung des 30-Tage-Regressionsendpunkts |
| 7–12 | Vorzeichen von DI+ − DI−, RSI14 − 50, 20-Tage-Kursänderung, MACD-Histogramm, Aroon-Oszillator und TSI |
| 13–18 | Unterhalb der unteren Grenze +1, oberhalb der oberen −1, sonst 0. RSI2 mit 10/90, IBS mit 0,2/0,8, Bollinger-Z mit −2/+2, CCI20 mit −100/+100, Stoch14 mit 20/80 und Schluss relativ zum Keltner-Kanal EMA20 ± 2 ATR14 |
| 19–24 | Donchian-Ausbruch über zehn vorherige Tage, ATR-Spur, Vortex-Differenz, Schluss − SMA30 von vor 16 Tagen, HMA20-Änderung und Richtung über zehn Tage bei ER10 > 0,3 |
| 25–30 | Sektorbreite T1 gegen SMA50, ihr Fünf-Tage-Impuls T1, SPY-Volumenstrom T1 über 20 Tage, VIX-SMA10 minus VIX jeweils T2, 0,5 minus Anteil der Abwärtsvarianz und GSPC-Tagesrichtung T1 bei SPY-Volumenschub T1 > 1,5 |

Die acht Phasen werden in dieser Reihenfolge bestimmt. Die relative ATR ist ATR14 geteilt durch den Schluss, ihr Referenzwert das 100-Tage-Mittel.

1. Bei ATR5 / ATR50 > 1,25 oder relativer ATR über dem 1,5-Fachen der Referenz gilt **Stress**. Bei Schluss über SMA7 und gestiegenem RSI14 gegenüber vor drei Tagen gilt stattdessen **Erholung**.
2. Ab ADX14 von 20 bestimmen DI+ > DI− und Schluss über EMA20 einen Aufwärtstrend. Für den Abwärtstrend gelten beide Vergleiche umgekehrt. Bei geringerem ADX als vor drei Tagen heißt die Phase „schwächer“, sonst „stärker“.
3. In allen übrigen Fällen gilt **Ruhig** bei relativer ATR höchstens auf Referenzniveau, sonst **Unruhig**.

## Prüfung

```bash
python3 -m unittest discover -s tests -p 'test_indikatoren.py' -v
# Alternativ mit eigenem Pfad zum unveränderten Archivstand
SPX_TEST_INPUTS=/pfad/zu/SPXSwing/inputs python3 -m unittest discover -s tests -p 'test_indikatoren.py' -v
```

Drei synthetische Tests laufen ohne Archiv. Zwei weitere Tests benötigen den oben genannten Archivordner oder `SPX_TEST_INPUTS`. Sie prüfen alle Ausgabebytes, alle 5.031 × 107 Felder in voller Genauigkeit und sämtliche 150.930 Signale anhand von SHA-256-Referenzen der historischen Berechnung. Die Referenz für die Signale entstand durch Export von `daten20.sigs` je Datum in `daten20.raw` mit der Kopfzeile `Datum` und `daten20.NAMES`. Die Prüfsumme für die volle Genauigkeit bezieht sich auf die kompakte UTF-8-JSON-Darstellung von `daten20.raw`. Die zugrunde liegende Version von `daten20.py` hatte SHA-256 `e461d6f0b5fc7211d918ca4d0f98e4c41aa3e1f46293f4cf971d385ba5f6ca94`.

Ein angehängter synthetischer Handelstag am 04.01.2027 prüft den Jahreswechsel, den Cboe-Vorrang, die Berechnung bis zum neuen Ende und die Unveränderlichkeit aller älteren Werte und Signale. Der Vergleich belegt die Reproduktion der lokalen Berechnung. Er belegt weder Übereinstimmung mit externen Plattformen noch eine Handelswirkung.
