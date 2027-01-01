# trading-oo

Das Projekt berechnet aus SPX-Tageskursen 30 Signale und acht Marktphasen. Die Strategie **[SPY-365DTE](strategy/spy-365dte/README.md)** liefert Ein- und Ausstiegstermine für Option Omega (OO). Alle Auswertungen laufen lokal. Kein Befehl startet einen OO-Test.

## Schnellstart

Vorausgesetzt sind Python ab 3.10 mit Standardbibliothek, SQLite ab 3.37, die Zeitzone `America/New_York` und ein POSIX-Dateisystem mit `flock`, symbolischen Links und atomarem Umbenennen. Im Projektverzeichnis ausführen.

```bash
# Erstaufbau mit Kursen von Yahoo Finance und Cboe
python3 data/aktualisieren.py --from 2007-01-01

# Später ab dem letzten gespeicherten Handelstag fortsetzen
python3 data/aktualisieren.py

# Solltermine aus der lokalen Datenbank exportieren
python3 strategy/spy-365dte/export.py --from 2017-01-01 --bis 2026-12-30
```

Beide Datumsgrenzen zählen mit. Ohne Enddatum aktualisiert das Programm bis zur letzten abgeschlossenen Börsensitzung. Der Export benötigt die vollständige Historie ab 2007. Mit dem [privaten Archiv](docs/archiv.md) ist auch ein Offline-Aufbau möglich.

```bash
python3 data/aktualisieren.py --offline --from 2007-01-01 --bis 2026-12-31
python3 -m unittest discover -s tests
```

## Ergebnisse

| Lokaler Pfad | Inhalt |
| --- | --- |
| `data/spx.sqlite` | Handelstage und Signale in den Tabellen `tage` und `signale` |
| `strategy/spy-365dte/csv/spy-365dte.csv` | Solltermine für OO |
| `strategy/spy-365dte/report.md` | Lokaler [Strategiebericht](docs/robustheit.md#strategiebericht) bei erfolgreicher E02-Archivauswertung |
| `report/aktuell.html` und `report/backtests.csv` | Aktuelle Übersicht und lokale SPX-Einzeltests |
| `report/spx.html` und `report/zeitfenster/` | Historischer Bericht und Zeitfenster bei vorhandenem Archiv und Stichtag ab 31.12.2026 |

Der archivierte OO-Lauf für SPY-365DTE (interne Kennung E02) endet am 30.12.2026. Neue Solltermine verlängern seine 550 überlappenden Zeitfenster nicht. Private Daten und generierte Berichte bleiben lokal.

[Aktualisieren](docs/aktualisieren.md) · [Datenquellen](docs/quellen.md) · [Indikatoren](docs/indikatoren.md) · [Signalregeln und Vergleiche](docs/paare.md) · [SPX-Backtests](docs/auswertung.md) · [Zeitfenster](docs/methodik.md) · [Robustheit](docs/robustheit.md) · [Tests](docs/tests.md)
