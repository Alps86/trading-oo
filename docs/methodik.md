# SPY-365DTE · Jahresfenster aus Tageswerten

Der historische OO-Export trägt die interne Kennung E02.

## Reproduktion

Die folgenden Befehle laufen ab dem Projektverzeichnis mit Python ab 3.10 und der Standardbibliothek. Sie verwenden ausschließlich lokale Daten.

```bash
python3 report/fenster.py --quelle data/bestand/archiv/Freitagsvergleich/E02 --output report/probe
python3 -m unittest discover -s tests -p 'test_neustart.py' -v
python3 -m unittest discover -s tests -p 'test_fenster.py' -v
```

Der Quellenpfad ist frei wählbar. Für Kennzahlen je Fensterlänge siehe [Robustheitsprüfung](robustheit.md). Die CLI erzeugt nur `fenster.csv` in UTF-8 mit Komma als Trennzeichen, Dezimalpunkt und zwölf Nachkommastellen für Rendite, Drawdown und MAR.

## Daten und Grenzen

Neben `E02` müssen die drei Nachbarverzeichnisse `CSV01`, `CSV03` und `E02Plan` vorliegen. Jeder OO-Export enthält `get_saved_backtest.json`, `get_trade_log_*.json`, `get_equity_curve_*.json`, `Befund.json` und `Risiko.csv`. Aus `E02Plan` werden `E02.csv`, `Entscheidungen.csv` und `Eingaben.sha256` gelesen. Die verwendeten Dateien werden gegen die jeweilige `SHA256SUMS` geprüft. Fehlen die Zusatzquellen für E02, bricht der Lauf ab.

**Signalneustart** bedeutet, dass Tradeauswahl und Belegung je Fenster neu beginnen. Grundlage sind die archivierten Einstiegskandidaten von CSV01 und CSV03. Die [Signalregeln](paare.md) verwenden den protokollierten ADX14 und das Verhältnis ATR5/ATR50 vom vorigen Handelsschluss. Bei ADX14 über 25 kommt nur CSV03 infrage, sonst CSV01 bei ATR5/ATR50 höchstens 1,20. Der Vorlauf bleibt erhalten. Indikatoren und Grundsignale beider Modelle werden nicht neu berechnet. Auch ein Einstieg um 10 Uhr New Yorker Zeit am ersten Handelstag kann auf dem vorangegangenen Schluss beruhen.

Eine Position sperrt andere Einstiege bis einschließlich ihres Ausstiegstags. Das beim Einstieg gewählte Modell bestimmt den Ausstieg. Der jeweilige OO-Einzeltrade liefert den Optionskontrakt, die Ausführungen und die täglichen Änderungen des Nettoinventarwerts (NLV). Die Rekonstruktion beruht auf historischen Simulationen. Es gab keine separaten OO-Läufe je Fenster und keine unabhängige Prüfung der Optionskurse.

Für spätere Läufe müssen die gleiche Exportstruktur, chronologisch geordnete vollständige Seiten, alle Signalpaare und mindestens zwölf fortlaufende Monatsabschnitte vorliegen. Der erste Monat beginnt am Ersten. Der letzte Monat reicht bis zum belegten Datenrand, auch wenn dieser vor Monatsende liegt. Bei abweichendem Datenrand diesen in jeder Darstellung nennen. Startkapital, Kaufgrenze und Laufzeit kommen aus den Eingaben. Unterstützt sind 100 % Allokation, ein Kontrakt je Einstieg und getrennte Handelstage für Ausstieg und nächsten Einstieg. Der Gesamtlauf muss ohne Restposition und ohne Zwangsverkauf enden. Bei überlappenden Trades, untertägigen Einstiegen und Ausstiegen am selben Tag oder Platz für mehrere Kontrakte am Signal bricht die Berechnung ab. Solche Strategien erfordern andere Positionsdaten oder eine eigene Simulation.

**Bei neuen Tests gilt die E02-Auswahl nur für dieselbe Strategie.** Der Modus `Fester Tradepfad` setzt nur das Konto zurück und prüft bereits exportierte Einstiege. Die Trades werden nicht neu ausgewählt. Kennzeichne diese Einschränkung im Ergebnis und prüfe vor einer vollständigen Robustheitsbewertung mit einer passenden Simulation, welche Trades nach jedem Neustart zulässig sind. Fehlende Kandidaten, Kurse oder Tageswerte als Lücke dokumentieren.

## Berechnung

- Jeder Monatsstart erhält alle noch möglichen Laufzeiten von 12, 24, 36 usw. Monaten. Anfangs- und Endmonat zählen mit. Bei E02 ergeben 120 Monate von Januar 2017 bis Dezember 2026 genau 109 + 97 + 85 + 73 + 61 + 49 + 37 + 25 + 13 + 1 = **550 Fenster**. Die 55 Kalenderjahreskombinationen sind über `januar=1` enthalten. Es gibt keine Stichprobenziehung. Der letzte verfügbare Handelstag ist der **30.12.2026**. Der 31.12. wird nicht ergänzt.
- Jedes Fenster beginnt mit 100.000 USD und ohne Altposition. `altposition=1` kennzeichnet einen bereits vorher eröffneten Trade im Original, dessen gesamte weitere Entwicklung im Fenster entfällt. `methode=E02-Signalneustart` bezeichnet die neue Auswahl. `zusatztrades` zählt aufgenommene Trades, die im fortlaufenden Konto fehlen. Sie sind in `einstiege` enthalten.
- Vor jedem Einstieg muss das freie Konto mindestens 98.000 USD betragen. `blockiert` zählt nur wegen der Kapitalgrenze ausgelassene Einstiegssignale, `sperrtage` alle Handelstage mit freiem Konto unter dieser Grenze bei Tagesbeginn. Die Grenze löst keinen vorzeitigen Ausstieg aus. Das kleinste Konto vor einem Signal steht in `min_konto_vor_signal_usd`. Die Kaufgrenze ist kein Verlustlimit.
- Dem Kontostand werden die täglichen OO-Veränderungen der tatsächlich aufgenommenen Trades zugeordnet, einschließlich Ein- und Ausstiegstag. Bei E02 sind Gebühren von 1,50 USD und modellierte Slippage von 10 USD je Seite bereits im ursprünglichen Lauf berücksichtigt. Ein am letzten Tag noch offener Trade geht mit seinem Tageswert in die Bilanz ein. Es erfolgt kein zusätzlicher Kostenabzug oder erfundener Verkauf.
- `netto_usd` ist Endwert minus Startkapital und entspricht `realisiert_usd` plus `offen_usd`. `gewinner`, `verlierer` und `neutral` zählen nur abgeschlossene Trades. `haltetage` summiert die Kalendertagsdifferenzen ab Einstieg bis zum Ausstieg oder letzten beobachteten Handelstag. `haltetage_mittel` teilt durch die Zahl der Einstiege, einschließlich am Ende offener Trades.
- Für n Jahre ist CAGR = (Endwert / Startkapital)^(1/n) − 1. Das Tageshoch des Kontos beginnt beim Startkapital und steigt bei neuen Höchstständen. DD ist der größte relative Rückgang vom jeweils bisherigen Hoch zum Tages-NLV. `cagr_pct` und `dd_pct` stehen in Prozent, DD als positiver Betrag. MAR = CAGR / DD, bei DD = 0 bleibt das Feld leer. Intraday-Schwankungen sind in diesem DD nicht erfasst.
- Die Fenster überlappen stark. Häufigkeiten beschreiben den gewählten historischen Zeitraum. Sie liefern keine unabhängigen Versuche oder künftigen Gewinnwahrscheinlichkeiten.

## Abgleich

Die CLI prüft Zeitreihenfolge, Tagesänderungen, Salden, Handelstage, Trades und Kosten. Der fortlaufende Nachbau aus den beiden Vergleichsläufen muss die 127 E02-Trades bis auf den kontobedingten Saldo und den gesamten täglichen E02-Verlauf reproduzieren. Das Minimum vor einem Signal liegt in den Fenstern bei 98.542 USD. Kein Einstieg entfällt an der Kapitalgrenze. 71 Fenster beginnen mit einer auszuschließenden Altposition, 128 enden mit einer offenen Position.

### Revision der Fenster

Die frühere Berechnung verschob den archivierten E02-Kontoverlauf ab dem ersten übernommenen Trade. Sie übersah zwei im Gesamtlauf durch eine Position gesperrte Einstiege. In `E02Plan/Entscheidungen.csv` stehen beide als `Belegt`. Nach einem Neustart ohne diese Positionen kommen die folgenden OO-Einzeltrades zum Zug. Die Tagesänderungen enthalten die Kosten.

| Modell | Einstieg und Ausstieg um 10 Uhr ET | Tagesänderungen in USD | Netto in USD | Betroffene Fenster |
|---|---|---:|---:|---|
| CSV03 | 03.–04.06.2019 | −0,50 und +97,50 | +97,00 | 7 ab Juni 2019 |
| CSV01 | 05.–08.04.2024 | +161,50 und −21,50 | +140,00 | 12 mit Start Dezember 2023 bis April 2024 |

Damit ändern sich **19 von 550 Fenstern**, darunter **3 von 55 Kalenderfenstern** (2024, 2024–2025 und 2024–2026). Für 2024 steigt das rekonstruierte Netto von 327 auf 467 USD. Die Hauptwerte des archivierten Gesamtlaufs bleiben unverändert.

| Zeitraum | Netto in USD | Besonderheit |
|---|---:|---|
| 2017–2026 | 23.179,00 | 2.512 Handelstage, 127 Abschlüsse, CAGR 2,106565 %, DD 1,443503 %, MAR 1,459342 |
| 2023 | 2.146,50 | −127,00 realisiert und 2.273,50 offen |
| 2024 | 467,00 | Neustart ohne Position vom 03.11.2023, mit CSV01-Einstieg vom 05.04.2024. Im fortlaufenden Konto 3.471,50 |
| Juni 2025 bis Mai 2026 | 7.483,50 | Davon 4.907,50 offen, höchster MAR von 6,587355 |

Die Tests decken zusätzlich die Kaufgrenze einschließlich Gleichheit, fehlenden Drawdown und ein künstliches Zeitraster mit elf Jahren und Aprilstart ab.
