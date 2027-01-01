# Tageskurse für SPX

`quellen.py` lädt die 13 Rohreihen in einen eigenen Arbeitsordner. Es benötigt Python ab 3.10 mit IANA-Zeitzonen für `America/New_York`. Der reguläre Datenbanklauf übernimmt diese Aufgabe. Für isolierte Tests ab dem Projektverzeichnis eignen sich diese Aufrufe.

```bash
python3 data/quellen.py --inputs data/quellenprobe/inputs --bis 2026-12-31
python3 data/quellen.py --inputs data/quellenprobe/inputs
python3 data/quellen.py --inputs data/quellenprobe/inputs --from 2026-07-07 --bis 2026-07-07
python3 data/quellen.py --inputs data/quellenprobe/inputs --from 2003-01-01
python3 -m unittest discover -s tests -p 'test_quellen.py' -v
```

Der erste Aufruf erstellt bei Bedarf die vollständigen Reihen ab 2003 einschließlich Vorlauf. Der zweite füllt je Reihe ab der ersten fehlenden Sitzung bis zum letzten abgeschlossenen Handelstag auf. Bei einem aktuellen, vollständigen Bestand entfällt der Abruf. Der dritte prüft den angegebenen Tag erneut und ersetzt geänderte Werte. Der vierte prüft die gesamte genutzte Historie erneut. Die Tests laufen offline.

## Quellen und Spalten

| Datei | Herkunft | Verwendung |
| --- | --- | --- |
| `SPX_CBOE.json` | [Cboe SPX](https://www.cboe.com/us/indices/dashboard/spx/), [Tagesdatei](https://cdn.cboe.com/api/global/us_indices/daily_prices/SPX_History.csv) | CSV mit DATE und SPX. SPX ist der Schlusskurs. |
| `VIX.json` | [Cboe VIX](https://www.cboe.com/tradable_products/vix/vix_historical_data/), [Tagesdatei](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv) | CSV mit DATE, OPEN, HIGH, LOW, CLOSE. |
| `kurs_GSPC.csv` | [Yahoo Finance, ^GSPC](https://finance.yahoo.com/quote/%5EGSPC/history/) | Eröffnung, Hoch, Tief, eigener Schluss und Volumen. |
| `kurs_SPY.csv` und `kurs_XL?.csv` | [Yahoo Finance, Beispiel SPY](https://finance.yahoo.com/quote/SPY/history/) | Dieselben Tagesfelder für SPY, XLB, XLE, XLF, XLI, XLK, XLP, XLU, XLV und XLY. |

Die öffentliche Cboe-SPX-Tagesdatei liefert ausschließlich Schlussstände. [Cboe DataShop](https://datashop.cboe.com/main-channel-end-of-day-summary) bietet OHLC als eigenes Datenprodukt an. Der Import nutzt für SPX-OHLC und ETFs dieselbe Yahoo-Quelle wie der historische Import, direkt über den Chart-Endpunkt `query1.finance.yahoo.com/v8/finance/chart/`. Er liest Tageswerte aus `indicators.quote` ohne Dividendenanpassung. Yahoo kann historische Kurse nach Splits ändern. Der Endpunkt hat keine zugesicherte Verfügbarkeit. Bei Verbindungsfehlern oder Serverfehlern erfolgen höchstens zwei Wiederholungen. Bei Zugriffssperren bricht der Abruf ab.

## Stand und Revisionen

- Alle Datumsgrenzen gelten einschließlich und in New Yorker Ortszeit. Der aktuelle Tag zählt vorsichtshalber erst ab 18 Uhr, auch bei frühem Börsenschluss. Ein Wochenende, Feiertag oder noch offener Tag als `--bis` führt zur letzten vorherigen Sitzung. Ein zukünftiges Datum ist unzulässig.
- `--from` erlaubt den Ersatz vorhandener Werte bis zum Zieltag. Bestehende Werte davor und danach bleiben erhalten. Fehlende frühere Sitzungen werden für den Vorlauf ergänzt. Cboe liefert Gesamtdateien, Yahoo je betroffenem Symbol nur das benötigte Intervall mit einer Sitzung Überlappung. Abweichungen vor der Abrufgrenze führen zum Abbruch. Bei einem bestätigten Split die Historie mit passendem Beginn vollständig neu abrufen und die Revisionen prüfen.
- Bei Erfolg liefert stdout ein JSON-Objekt. `bis` nennt die letzte geprüfte Sitzung des Abrufzeitraums, `stand` die letzte vollständige Sitzung des Bestands. `neu` zählt ergänzte Rohzeilen pro Datei einschließlich etwaiger Cboe-Zusatztage. `revisionen` nennt Datei, Datum sowie alte und neue Werte in Spaltenreihenfolge ohne Datum. `abweichungen_spx_ab_2027` dokumentiert unterschiedliche Schlusskurse ab 2027. Beim direkten Aufruf das JSON für den Revisionsnachweis aufbewahren.
- Jede Reihe muss alle erwarteten [NYSE-Handelstage](https://www.nyse.com/trade/hours-calendars) seit 2003 enthalten. Der Kalender berücksichtigt Juneteenth ab 2022 und die außerordentlichen Schließungen 2004, 2007, 2012, 2018 und 2025. Neue Sondertermine müssen nach offizieller Bekanntgabe ergänzt werden. Fehlt eine Sitzung beim Anbieter, endet der Lauf mit Fehler. Keine Interpolation oder Fortschreibung von Kurswerten.
- Ungültige Datumsfolgen, Duplikate, Lücken, widersprüchliche OHLC-Werte und grobe Sprünge stoppen den Lauf. Die Prüfung umfasst alle 13 Reihen vor der ersten Änderung. Fehler erscheinen auf stderr mit Rückgabecode ungleich null. Beim Schreiben werden bereits getauschte Dateien bei regulären Fehlern zurückgesetzt. Nur einen Prozess je isoliertem Arbeitsordner verwenden. Bei Stromausfall oder hartem Prozessabbruch vor Übernahme die Arbeitskopie verwerfen.
- Der Abgleich der SPX-Schlüsse erfolgt auf zwei Nachkommastellen. Bis 2021 erlaubt die Prüfung aufgrund dokumentierter Originalabweichungen höchstens 0,3 % und maximal acht Punkte. Von 2022 bis 2026 müssen die gerundeten Schlüsse übereinstimmen. Ab 2027 muss der Cboe-Schluss innerhalb der Yahoo-Tagesspanne und höchstens 0,1 % vom Yahoo-Schluss entfernt sein. Beide Rohwerte bleiben separat erhalten. Die Indikatorberechnung trifft die Auswahl.

## Bekannte Besonderheiten und Nachweis

Die VIX-Reihe enthält zusätzliche Feiertagswerte und drei Eröffnungen außerhalb der ausgewiesenen Spanne am 26.10.2004, 08.11.2004 und 08.02.2006. Cboe enthält am Sonntag, 06.12.2026, einen zusätzlichen SPX-Wert von 7.297,07. Diese Zusatztage zählen nicht als Aktienhandelstage. Yahoo weist für ^GSPC am 24.05.2023 Volumen null aus. SPY muss durchgehend positives Volumen liefern. Bereits vorhandene Cboe-Daten vor 2003 bleiben außerhalb der Kursprüfung erhalten.

Am 01.01.2027 lief der HTTPS-Import in einem leeren Testordner bis 31.12.2026. Ab 2003 stimmten alle Datenfelder mit der archivierten Referenz überein. Das waren je 6.038 Yahoo-Zeilen, 6.039 SPX-Zeilen bei Cboe und 6.073 VIX-Zeilen. In einer zweiten Kopie wurden je 23 Schlusszeilen entfernt und online wieder ergänzt. Ein gezielt veränderter XLP-Volumenwert vom 07.07.2026 wurde im Ein-Tages-Neuabruf als einzige Revision ausgewiesen. Nach beiden Prüfungen waren alle 13 Dateien bytegleich zur Referenz. Für spätere Sitzungen gibt es bislang nur Offline-Prüffälle.
