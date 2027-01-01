# SPY-365DTE für Option Omega

[SPY-365DTE](../strategy/spy-365dte/README.md) ist die einzige aktive Strategie. Ihre interne Kennung im Archiv lautet E02. Aus der lokalen Datenbank `data/spx.sqlite` lassen sich die Solltermine für den historischen Vergleich exportieren.

```bash
python3 strategy/spy-365dte/export.py --from 2017-01-01 --bis 2026-12-30
```

Der Export benötigt alle Handelstage ab dem 03.01.2007 in SQLite. `--from` begrenzt den frühesten Einstieg. Ohne `--bis` endet der Export mit der letzten verfügbaren abgeschlossenen Sitzung. Andere Pfade lassen sich mit `--db` und `--output` angeben.

Unter `strategy/spy-365dte/csv/` liegt die Importdatei `spy-365dte.csv` für OO. Die Begleitdateien `offen.csv` und `herkunft.json` bleiben lokal. Die [Zeitfensteranalyse](methodik.md) benötigt zusätzlich die Handels- und Kontodaten des archivierten OO-Laufs.

## Signalregeln und historische Vergleiche

`strategy/spy-365dte/paare.py` berechnet die Signalmodelle für SPY-365DTE und die historischen Vergleiche CSV01, CSV03 und P01. Die folgenden Befehle verwenden die Rohkurse und testen die Referenzen.

```bash
python3 strategy/spy-365dte/paare.py --inputs data/inputs --output data/probe/paare
python3 -m unittest discover -s tests -p 'test_paare.py' -v
PAARE_INPUTS=data/bestand/archiv/ZehnJahre/SPXSwing/inputs python3 -m unittest discover -s tests -p 'test_paare.py' -v
```

Mit dem vollständigen Kursbestand im Archiv oder unter `PAARE_INPUTS` prüfen die Tests zusätzlich den historischen Datenstand bis einschließlich 30.12.2026. Die übrigen Tests nutzen synthetische Grenzfälle. Das Indikatormodul liegt unter `data/indikatoren.py`. Der Pfad hinter `--inputs` enthält dieselben lokalen Rohdaten wie beim Indikatorlauf.

Der Rohdatenlauf baut die vier Modelle aus den ungerundeten Tageswerten von `indikatoren.berechnen` ab 03.01.2007 neu auf. Der Vorlauf der Indikatoren beginnt 2003. Änderungen an historischen Kursen können Paare rückwirkend verändern. Der Sitzungskalender folgt den geprüften Kurszeilen. Eine in sämtlichen Reihen fehlende Sitzung lässt sich damit allein nicht sicher erkennen. Eine Historie bis vor 2017 liefert nur Kopfzeilen.

## Ausgaben des Rohdatenlaufs

- `CSV01.csv`, `CSV03.csv`, `E02.csv`, `P01.csv` enthalten vollständige Paare mit `OPEN_DATETIME,CLOSE_DATETIME` im Format `YYYY-MM-DD 10:00` in New Yorker Ortszeit. Alle Dateien verwenden UTF-8 ohne BOM, Komma und LF.
- `paarverlauf.csv` nennt zusätzlich das Quellmodell und die beiden auslösenden Handelsschlüsse.
- `offen.csv` trennt offene Positionen von ausstehenden Ein- und Ausstiegen. Ein ausstehender Einstieg hat keinen Ausführungstermin. Bei ausstehendem Ausstieg bleibt die Position bis zur nächsten belegten Sitzung offen. Der Stichtag ist das letzte verfügbare Schlussdatum.

Die Schlussentscheidung gilt für 10 Uhr ET der folgenden belegten Sitzung. Ab 2017 zählen ausschließlich neue Wechsel von null auf positiv. Der erste Wechsel zurück auf null beendet die Position. Bei durchgehend positivem Ziel gibt es keine Aufstockung. Die Exporte beschreiben Solltermine. Tatsächliche Ausführungen, Verfall, Kosten und Gewinne erfordern eigene Optionsdaten.

## Regeln

Ein Tiefsignal setzt einen fallenden SPX-Schluss und IBS unter 0,20 voraus. IBS wird auf neun Dezimalstellen gerundet. Das Signal erneuert vorrangig das Zeitfenster. Ohne Erneuerung endet der Anteil nach acht Sitzungen, bei IBS über 0,75 oder beim modellspezifischen Frühausstieg. Das Risikomaß R ist das Maximum aus ATR5/Schluss, ATR14/Schluss und VIX von vor zwei Sitzungen geteilt durch 1600. Der Anteil ist nur positiv, wenn die auf ganze Achtel gerundete Größe `round(8 * 0.02 / R)` positiv ist.

- **CSV01, ATR-Wende** verlangt eine negative ATR-Spurrichtung. Stress oder Erholung beendet den Anteil vorzeitig.
- **CSV03, Phasendruck** verlangt für das Tiefsignal, dass Früh- und Trendbestätigung nicht gemeinsam vorliegen. Vorzeitiger Ausstieg bei sinkender Sektorbreite von T−6 auf T−1 und VIX über seinem Zehntagesmittel an T−2. Zusätzlich zählt ein eigenständiger Erholungskern. Er startet mit Frühbestätigung innerhalb von zehn Sitzungen nach Phase 3 oder 7 in Phase 1, 2, 4, 5 oder 6 oder direkt von 4, 6 oder 8 nach 1, 2 oder 5. R über 1,5 % oder das Fehlen beider Bestätigungen deaktiviert den Kern. Die Phasennummern entsprechen der Reihenfolge in `PHASEN`.
- Frühbestätigung erfordert zwei aus steigender HMA20, positivem MACD-Histogramm und Schluss über SMA7. Trendbestätigung erfordert drei aus EMA20 über EMA50, Schluss über SMA200, DI+ über DI− und RSI14 über 50.
- **P01** übernimmt neue CSV03-Signale nur bei lokalem ADX14 über 25.
- **SPY-365DTE** (E02) wählt bei lokalem ADX14 über 25 ausschließlich neue CSV03-Signale. Sonst sind neue CSV01-Signale bei ATR5/ATR50 höchstens 1,20 zulässig. Eine Position sperrt bis einschließlich ihres Ausstiegstags. Blockierte Signale verfallen. Der Ausstieg folgt in beiden Modellen der beim Einstieg gewählten Quelle.

## Reproduktion

Die Vergleichsdateien aus dem früheren Freitagsvergleich dienen nur der Kontrolle. Die Tests speichern deren SHA-256-Werte. Alle 556 Paare einschließlich Uhrzeiten und Dateiformat stimmten bytegenau.

| Modell | Historische Referenz | Paare bis 30.12.2026 |
|---|---|---:|
| CSV01 | CustomExits/F01.csv | 154 |
| CSV03 | CustomExits/F03.csv | 207 |
| E02 | E02Plan/E02.csv | 127 |
| P01 | Phasenfilter/P01.csv | 68 |

E02 enthält 60 CSV01- und 67 CSV03-Paare. Die Modellzuordnung stimmte für alle 127 mit E02Plan/Trades.csv überein. Am 30. und 31.12.2026 blieb ausschließlich CSV03 vom 30.12. offen. Die Tests vergleichen sieben verkürzte Zeitreihen mit dem Gesamtlauf. Zusätzlich wurden für 03.01.2007, 04.04.2017, 05.04.2024 und 29.12.2026 sämtliche Rohdateien vor der Berechnung gekürzt. Tageswerte, Paare und offene Signale blieben identisch mit dem entsprechenden Ausschnitt. Die damalige Verfügbarkeit einzelner Kurskorrekturen bleibt ungeprüft.
