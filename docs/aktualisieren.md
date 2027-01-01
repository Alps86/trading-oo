# SPX-Daten aktualisieren

Benötigt werden Python ab 3.10, SQLite ab 3.37, die Systemzeitzone `America/New_York` und ein lokales POSIX-Dateisystem mit symbolischen Links, atomarem Umbenennen und `flock`. Getestet unter Linux. Alle Befehle gelten ab dem Projektverzeichnis. Die Datenmodule liegen unter `data/`, die Berichtsprogramme unter `report/`.

## Start

```bash
# Erstaufbau mit Online-Abruf
python3 data/aktualisieren.py --from 2007-01-01

# Alternativ mit dem privaten Archiv
python3 data/aktualisieren.py --offline --from 2007-01-01 --bis 2026-12-31

# Nur die letzte Woche in einer getrennten, leeren Datenbank ablegen
python3 data/aktualisieren.py --offline --daten data/probe --inputs data/inputs --von 2026-12-24 --to 2026-12-31

# Online ab dem letzten gespeicherten Tag aktualisieren
python3 data/aktualisieren.py

# Einen Zeitraum erneut abrufen
python3 data/aktualisieren.py --from 2026-12-14 --bis 2026-12-18
```

Im Standardordner `data/` liegen auch die Skripte. Relative Pfade bei `--daten` und `--inputs` beziehen sich auf das aktuelle Arbeitsverzeichnis. Beim Erststart kann das [private Archiv](archiv.md) die 13 Kursdateien unter `data/bestand/archiv/ZehnJahre/SPXSwing/inputs/` bereitstellen. Alternativ nimmt `--inputs` einen externen Ordner mit denselben Dateinamen. Das Programm liest diesen Ordner nur. Ohne lokale Daten lädt der Online-Lauf die [Quellen](quellen.md) einschließlich Vorlauf ab 2003.

## Zeitraum und Folgeberechnung

- `--from` oder `--von` schließt den genannten Tag ein. Frühester Beginn ist der 1. Januar 2007. Ohne Angabe beginnt der Lauf mit dem letzten in SQLite gespeicherten Tag, bei leerer Datenbank mit dem 1. Januar 2007.
- `--bis` oder `--to` schließt den genannten Tag ein. Für einen Stichtag vor dem letzten Datenbanktag auch `--from` angeben. Wochenenden und Feiertage zählen nicht. Der laufende Tag gilt frühestens ab 18 Uhr New Yorker Zeit als abgeschlossen.
- `--offline` überspringt den Netzabruf. Ohne Enddatum zählt höchstens der letzte vorhandene abgeschlossene SPX-Tag. Bei explizitem Enddatum muss die letzte bis dahin abgeschlossene Sitzung im Bestand enthalten sein. Ein leeres Handelsfenster bricht den Lauf ab.
- Die lokale Kopie unter `data/inputs/` dient als Ausgangspunkt für weitere Läufe. Liegt bereits eine Kopie vor, ersetzt `--inputs` darin die am externen SPX-Bestand verfügbaren Daten im gewählten Zeitraum. Jede der 13 Reihen muss darin alle Handelstage abdecken. Im Online-Modus folgt der Netzabruf. Für lokale Korrekturen deshalb `--offline` verwenden.
- In einer leeren Datenbank werden ausschließlich die angeforderten Handelstage gespeichert. Frühere Zeilen bleiben bei Folgeläufen unverändert. Eine historische Korrektur kann spätere gleitende Werte ändern. Das Programm berechnet deshalb alle **bereits gespeicherten** Folgetage erneut. Es prüft, dass Tageswerte und Signale bis zum Stichtag mit und ohne spätere Daten übereinstimmen.
- Ein bewusst übersprungener Zeitraum in SQLite bleibt offen. Die Ausgabe nennt fehlende Handelstage zwischen erstem und letztem gespeicherten Datum unter `luecken`. Mit `--from` ab der ersten Lücke lässt sich der Bestand ergänzen. Fehlende Handelstage in den benötigten Rohreihen führen zum Abbruch.

## Ergebnisse lesen

Die aktive Strategie [SPY-365DTE](paare.md) trägt im Archiv die Kennung E02. CSV01, CSV03 und P01 dienen dem historischen Vergleich.

Die SQLite-Tabellen `tage` und `signale` enthalten 107 bzw. 31 Spalten einschließlich `Datum` als eindeutigen ISO-Textschlüssel. Kurse und gleitende Werte sind `REAL`, Stückzahlen und Signale `INTEGER`, Quellen und Marktphasen `TEXT`. Die 30 Signale haben die Werte −1, 0 oder 1. Am Ende prüft das Programm die Integrität der Datenbank, die Fremdschlüssel und die Zuordnung aller Handelstage.

`data/aktuell/` enthält die Gesamtberechnung ab 2007 bis zum Stichtag, auch wenn nur einzelne Tage in SQLite gespeichert wurden. Die Berechnung verwendet den vollständigen Vorlauf ab 2003. Vor der Berechnung werden spätere Kurse aus den temporären Eingabedateien entfernt.

| Ausgaben | Inhalt |
| --- | --- |
| `aktuell.html`, `backtests.csv` | [Auswertung](auswertung.md) bis zum Stichtag |
| `tage.csv`, `signale.csv`, `abweichungen.csv` | [Tagesdaten](indikatoren.md), Schluss-Signale und Kursvergleich |
| `E02.csv`, `P01.csv`, `CSV01.csv`, `CSV03.csv` | [Abgeschlossene Paare](paare.md) |
| `offen.csv`, `paarverlauf.csv` | Offene Signale und Verlauf |
| `SPX-Report.html` | Kopie des Archivberichts von Ende 2026, nur bei vorhandenem Original und Stichtag ab 31.12.2026. Mit E02-Export ergänzt um die Zeitfenster. |
| `zeitfenster/fenster.csv`, `zeitfenster/robustheit.csv`, `zeitfenster/Robustheit.md` | [Robustheitsprüfung](robustheit.md) für den archivierten E02-Export, nur zusammen mit der Berichtskopie |

Im Standardlauf öffnet `report/aktuell.html` die Übersicht. Die Einzeltests stehen in `report/backtests.csv`. Mit Archivkopie führt `report/spx.html` zum historischen Bericht mit lokalen Downloads unter `report/archiv/`. Die zugehörigen Tabellen liegen bei erfolgreicher E02-Auswertung unter `report/zeitfenster/`. Bei einem eigenen `--daten DIR` die Ergebnisse direkt unter `DIR/aktuell/` öffnen.

Die optionale Auswertung liest `data/bestand/archiv/Freitagsvergleich/E02/`. Fehlen Handelslog oder Kapitalkurven, erscheint ein Hinweis auf stderr und die Berichtskopie bleibt unverändert. Sind beide vorhanden, werden auch die Begleitdateien benötigt. Fehler bei der Berechnung oder beim Einbau der Zeitfenster verhindern den Wechsel des aktiven Standes. Die Originaldaten bleiben unverändert. Es werden keine OO-Tests gestartet.

Ein erfolgreicher Lauf schreibt eine JSON-Zeile auf stdout. `von` bezeichnet den angeforderten Start, `bis` den tatsächlich erreichten Handelstag, `tage` die Zahl der neu berechneten Sitzungen im Fenster, `folgetage` die anschließend fortgeschriebenen Sitzungen und `gesamt` die Zahl der gespeicherten Handelstage. `quellen` enthält den Online-Abrufbericht. Fehlermeldungen gehen an stderr.

## Konsistenz und Wiederholung

`data/spx.sqlite`, `data/inputs` und `data/aktuell` sind relative Links über `data/.stand`. Die Aktualisierung sperrt konkurrierende Läufe und erzeugt einen separaten Stand in `data/.staende/`. Erst nach allen Prüfungen wechselt der gemeinsame Link atomar. Bei einem Fehler vor dem Wechsel bleibt der alte Stand sichtbar. Nach Erfolg bleiben der neue und der vorherige Stand erhalten. Erst dann werden ältere, vom Programm markierte Laufordner bereinigt.

Zum Sichern den vollständigen Datenordner einschließlich versteckter Ordner und Links kopieren. Keine eigenen Dateien in den verwalteten Laufordnern ablegen. Die Datenbank nur zum Lesen öffnen und nach einer Aktualisierung neu verbinden. Für konsistente Lesezugriffe über mehrere Dateien während einer Aktualisierung den Link `data/.stand` einmal auflösen und diesen Pfad verwenden.

```bash
python3 -m unittest discover -s tests -p 'test_aktualisieren.py' -v
```

Die isolierten Tests simulieren Abruf und Berechnung. Für den zusätzlichen Abgleich mit dem privaten Bestand ergibt der Offline-Aufbau bis Ende 2026 je 5.031 verschiedene Handelstage in beiden Tabellen, die getrennte Wochenprobe bei leerer Datenbank je fünf.
