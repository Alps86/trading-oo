# SPY-365DTE

Der SPX liefert die Signale für einen Long Call auf SPY. 365 Tage sind die **angestrebte Restlaufzeit beim Kauf**. Der Ausstieg folgt dem Signal der beim Kauf gewählten Quelle. Die [Regeln](../../docs/paare.md) stehen dort unter der historischen Kennung E02.

## Export aus dem Projektverzeichnis

```bash
python3 strategy/spy-365dte/export.py
python3 strategy/spy-365dte/export.py --from 2017-01-01 --bis 2026-12-30
```

Standardmäßig liest der Export `data/spx.sqlite` schreibgeschützt und schreibt nach `strategy/spy-365dte/csv/`. Eigene Pfade mit `--db DATEI` und `--output ORDNER` beziehen sich auf das Arbeitsverzeichnis. Die [Datenbank](../../docs/aktualisieren.md) muss alle Sitzungen ab 03.01.2007 enthalten. Lücken bis zum Stichtag brechen den Export ab.

- `--from` gilt einschließlich für den ersten möglichen Einstieg. Standard ist 01.01.2017. Das Fenster startet ohne Altposition. Ein neues Schlusssignal der unmittelbar vorherigen Sitzung erlaubt einen Einstieg am ersten Handelstag. Ein schon länger aktives Signal löst keinen nachträglichen Einstieg aus.
- `--bis` schließt den angegebenen Tag ein. Ohne Angabe zählt die letzte gespeicherte abgeschlossene Sitzung. Für heute gilt 18 Uhr New Yorker Zeit als Grenze. Wochenenden und Feiertage verschieben den Stichtag auf die vorherige Sitzung.
- Nur **`spy-365dte.csv`** in Option Omega (OO) als Ein- und Ausstiegstermine importieren. Jede Zeile enthält ein vollständiges Paar `OPEN_DATETIME,CLOSE_DATETIME` um jeweils 10 Uhr New Yorker Ortszeit in der Sitzung nach dem Signal. Eine reine Kopfzeile bedeutet null vollständige Paare.
- `offen.csv` zeigt offene Positionen und ausstehende Ein- oder Ausstiege. Ein noch ausstehender Einstieg hat keinen Ausführungstermin. Es gibt keinen erzwungenen Ausstieg am Fensterende.

## Historische Einstellungen in OO

Die CSV enthält nur Termine. Für die Wiederholung der historischen Konfiguration gelten zusätzlich die folgenden Werte aus dem archivierten `Freitagsvergleich/E02/get_saved_backtest.json`.

| Einstellung | Wert |
|---|---|
| Basiswert und Leg | SPY, Buy 1 Call, Delta 50, Ziel 365 DTE, exakte DTE aus |
| Zeitraum | 01.01.2017 bis 30.12.2026 für die Referenz, sonst das exportierte Fenster |
| Kapital | 100.000 USD Start, 100 % Allokation, 98.000 USD Capital per Contract, Marginprüfung aktiv |
| Kosten je Seite | 1,50 USD Gebühr und 0,10 USD Slippage im Optionskurs (10 USD pro Kontrakt) |
| Termine | Ein- und Ausstieg nach CSV, keine zusätzlichen Einstiege, Gewinnziele oder Stopps, keine Schließung bei Testende |

Der historische Lauf enthielt einen Kontrakt pro Trade. Die Kapitalvorgabe begrenzt den Verlust eines Calls nicht auf 1 % des Kontos. Das Skript berechnet ausschließlich Solltermine und hat keine Verbindung zu OO oder einem Broker.

## Strategiebericht

Mit privatem Archiv und Stichtag ab 31.12.2026 erzeugt `data/aktualisieren.py` aus den E02-Fenstern den [Strategiebericht](../../docs/robustheit.md#strategiebericht). Der lokale Link `strategy/spy-365dte/report.md` zeigt auf `data/aktuell/zeitfenster/report.md`. Ohne Zeitfenster entfällt der Link. Ein eigener Datenordner liefert nur `ORDNER/aktuell/zeitfenster/report.md`. Der CSV-Export ändert den Bericht nicht.

## Nachweis und Wiederholung

Maßgeblich für diese Strategie ist der SQLite-Export. Die 107 Tagesfelder enthalten Fließkommazahlen mit bis zu acht Nachkommastellen. Der historische Vergleich in `paare.py` berechnet direkt aus den Rohdaten mit voller Rechengenauigkeit. Künftige Signale unmittelbar an einer Schwelle können sich dadurch unterscheiden. Bis 30.12.2026 stimmen alle 127 Paare des Referenzfensters bytegenau mit `Freitagsvergleich/E02Plan/E02.csv` überein.

`herkunft.json` dokumentiert Fenster, wirksamen Stichtag, Zeilenzahlen und SHA-256 für Code, Tageswerte einschließlich Vorlauf und beide CSV-Dateien. Die Tageswerte werden nach Datum als kompaktes UTF-8-JSON mit sortierten Feldnamen und LF je Zeile gehasht. Spätere Sitzungen bleiben außen vor. Historische Datenkorrekturen ändern die Prüfsumme. Für einen reproduzierbaren Lauf ein festes Enddatum angeben und den Datenstand aufbewahren.

Der Export sperrt den Zielordner beim Ersetzen der drei Dateien und stellt bei Schreibfehlern den vorherigen Stand wieder her. Der Nachweis wird zuletzt veröffentlicht. Nach einem harten Abbruch nur einen Satz mit vorhandenem Nachweis und passenden CSV-Prüfsummen verwenden. Bei Unklarheit neu exportieren. Eine unterbrochene Sicherung kann im Zielordner unter `.vorher-*` liegen.

```bash
# Mit dem historischen Datenstand auch die 127 Referenzpaare prüfen
SPY_REFERENZ_DB=data/spx.sqlite python3 -m unittest discover -s tests -p test_strategy.py
```
