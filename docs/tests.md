# Prüfung der SPX-Aktualisierung

Die lokalen Prüfungen liefen unter Linux mit Python 3.12.3 und SQLite 3.45.1. Die Online-Abnahme vom 01.01.2027, die spätere Korrektur des SPX-Vergleichs und der Test der E02-Schnittstelle sind getrennte Prüfschritte.

## Offline wiederholen

Die Tests arbeiten in temporären Ordnern. Im Projektverzeichnis alle Tests ausführen.

```bash
python3 -m unittest discover -s tests
```

Archivtests ohne die zugehörigen Eingaben werden übersprungen. Die Tests finden die Kursreihen unter `data/bestand/archiv/ZehnJahre/SPXSwing/inputs` und den historischen Export unter `data/bestand/archiv/Freitagsvergleich/E02`. Für abweichende Pfade die Variablen unten anpassen. Neben `E02` müssen `CSV01`, `CSV03` und `E02Plan` mit den [Eingaben für den Signalneustart](methodik.md) vorliegen. Die Prüfung des Archivberichts braucht zusätzlich das ursprüngliche HTML unter `data/bestand/archiv/ZehnJahre/SPXSwing/`. Ohne Node.js entfällt die optionale JavaScript-Prüfung.

```bash
kurse=data/bestand/archiv/ZehnJahre/SPXSwing/inputs
exportordner=data/bestand/archiv/Freitagsvergleich/E02
SPX_ARCHIV="data/bestand/archiv/ZehnJahre/SPXSwing" SPX_INPUTS="$kurse" SPX_TEST_INPUTS="$kurse" PAARE_INPUTS="$kurse" E02_INPUTS="$exportordner" python3 -m unittest discover -s tests -v
```

## Referenzstand der früheren Abnahme

Die damalige Prüfung umfasste 31 Tests für Aktualisierung, Auswertung, Integration und Archivbericht. Für den synthetischen Jahreswechsel setzt der historische Test die Uhr im CLI-Kindprozess auf den Abend des 08.01.2027.

- Der Lauf bis 24.12.2026 speicherte 5.027 Sitzungen. Die Wiederholung ab diesem Tag ersetzte zwei absichtlich verfälschte Werte und ergänzte vier Sitzungen. Alle 5.031 Datensätze beider Tabellen stimmten anschließend mit den CSV-Dateien überein. Integrität, Schlüssel und Signalwerte waren korrekt.
- 556 abgeschlossene Paare verteilen sich auf CSV01 (154), CSV03 (207), E02 (127) und P01 (68). Die Termine lagen jeweils um 10 Uhr New Yorker Zeit in der nächsten Sitzung nach dem Signal. CSV03 blieb mit Einstieg am 30.12.2026 offen.
- Ein synthetischer 04.01.2027 ergab 5.032 Zeilen und 124 Testzeilen in vier Zeiträumen. Das Programm übernahm den abweichenden Cboe-Schluss und erhielt den ursprünglichen Kurs separat. Die bisherigen geschlossenen Paare blieben identisch. Für den einzelnen Folgetag blieben CAGR und MAR leer.
- Geprüft wurden auch Stichtag, Wochenende, Wiederholung, Kurskorrekturen samt späterer EMA20-Wirkung, fehlende Sitzungen und unerwartete Feiertagszeilen. Bei Sperre, fehlerhaftem Volumen, ungültigem Zeitraum und erzwungenem SQL-Fehler blieben der aktive Verweis und die Dateien des veröffentlichten Standes erhalten.
- Vier Schnittstellentests simulieren die beiden E02-Modulaufrufe und prüfen Stichtag, Archivkopie, fehlende Logs, Aufrufreihenfolge und Abbruch bei unvollständiger Ausgabe. Der historische CLI-Test verwendet eine HTML-Platzhalterdatei ohne E02-Export.

## SPY-365DTE im vollständigen Offline-Lauf (Archivkennung E02)

Die damalige Probe vor der Revision mit dem privaten Archiv und den echten Modulen erzeugte 5.031 Handelstage. Die 550 Fenster in `fenster.csv` stimmten bytegleich mit der separat erzeugten Referenz überein. Die Kompakttabelle enthielt 20 Zeilen, die HTML-Kopie genau einen Abschnitt mit der ID `e02-fenster`. Das Archivoriginal blieb bytegleich. Für die Wiederholung wird neben den Kursen auch der historische SPX-Bericht mit dem E02-Export unter `data/bestand/archiv/` benötigt.

```bash
python3 data/aktualisieren.py --offline --from 2007-01-01 --bis 2026-12-31
```

Nach der Offline-Aktualisierung prüft dieser Lesetest den Referenzzeitraum in SQLite und die Zahl der Zeitfenster.

```bash
python3 - <<'PY'
import csv
import sqlite3

db = sqlite3.connect("file:data/spx.sqlite?mode=ro", uri=True)
for tabelle in ("tage", "signale"):
    sql = f"SELECT MIN(Datum), MAX(Datum), COUNT(*), COUNT(DISTINCT Datum) FROM {tabelle} WHERE Datum <= '2026-12-31'"
    zeile = db.execute(sql).fetchone()
    print(tabelle, *zeile)
    assert zeile == ("2007-01-03", "2026-12-31", 5031, 5031)
db.close()
for datei, anzahl in [("fenster.csv", 550), ("robustheit.csv", 20)]:
    with open("data/aktuell/zeitfenster/" + datei, encoding="utf-8", newline="") as f:
        assert sum(1 for _ in csv.DictReader(f)) == anzahl
PY
```

## Revision des Signalneustarts

Die frühere Referenz mit festem Tradepfad dient nur zum Vergleich. `test_fenster.py` prüft weiterhin diese Rechnung gegen den verschobenen Kontoverlauf. `test_neustart.py` prüft die neue Auswahl aus den archivierten Signalquellen einschließlich beider Tagespfade, der Sperre am Ausstiegstag und des Abbruchs bei fehlenden Eingaben. Die [Revision](methodik.md) ändert 19 Fenster, davon drei mit Januarstart. Der archivierte Gesamtlauf bleibt unverändert.

`test_robustheit.py` und `test_fensterbericht.py` prüfen unter anderem optionale Spalten, fehlende Nachweise und die bedingte Anzeige der Zusatztrades. Mit Node.js prüft der HTML-Test alle 550 Detailansichten einschließlich 467 USD netto für 2024. Die Prüfung umfasst die Programmlogik ohne visuelle Browserabnahme.

Nach der Aktualisierung lässt sich der neue Stand zusätzlich mit diesem Lesetest prüfen.

```bash
python3 - <<'PY'
import csv
with open("data/aktuell/zeitfenster/fenster.csv", encoding="utf-8", newline="") as f:
    rows = list(csv.DictReader(f))
assert len(rows) == 550 and {r["methode"] for r in rows} == {"E02-Signalneustart"}
extra = [r for r in rows if int(r["zusatztrades"]) > 0]
assert len(extra) == 19 and sum(int(r["januar"]) for r in extra) == 3
assert [r["netto_usd"] for r in extra if r["start"] == "2024-01" and r["jahre"] == "1"] == ["467.00"]
assert [r["netto_usd"] for r in rows if r["jahre"] == "10"] == ["23179.00"]
PY
```

## Online-Abgleich

Der damalige Erstlauf begann ohne Archiv, Datenbank oder Cache. Zum Wiederholen einen leeren, separaten Datenordner verwenden. Das feste Enddatum begrenzt den zweiten Lauf auf denselben Zeitraum wie damals.

```bash
python3 data/aktualisieren.py --daten data/onlineprobe --from 2007-01-01 --bis 2026-12-31
python3 data/aktualisieren.py --daten data/onlineprobe --from 2026-12-24 --bis 2026-12-31
```

Die 78.530 Rohzeilen von Yahoo Finance und Cboe stimmten numerisch mit dem Archiv überein. Für 03.01.2007 bis 31.12.2026 ergaben sich 5.031 Sitzungen und 150.930 übereinstimmende Signale. Tagesdaten, 23 dokumentierte Schlusskursabweichungen und die Terminlisten CSV01 und CSV03 waren bytegleich zum Archiv. Bei E02 und P01 prüfte der Online-Lauf die Terminfolge. Die [Dokumentation der Signale](paare.md) enthält den vollständigen Paarvergleich.

Der zweite Abruf umfasste fünf Sitzungen ohne Lücken oder Revisionen. 13 Eingaben und 11 Ausgaben blieben bytegleich. Die SQLite-Tabellen blieben inhaltsgleich. Die damalige Datenbankdatei unterschied sich lediglich in einem Kopfbyte.

## SPX-Startbasis und Grenzen

Die frühere Online-Fassung setzte beim ersten Schlusskurs jedes Blocks an. Die korrigierte [Auswertung](auswertung.md) berücksichtigt mit dem vorherigen Schluss auch den ersten Handelstag. Für 2007–2026 ergeben sich 412,28 % SPX-Rendite. Im separaten Archivvergleich stimmten alle gemeinsamen Ergebnisfelder der 93 Tests und 7.440 Monatsendwerte überein. Fehlt der Vortagskurs, kennzeichnet die Auswertung die abweichende Startbasis.

Die Prüfung belegt den damaligen Stand bis Ende 2026 einschließlich der historischen Schlusskurskorrektur vom 29.11.2018. Spätere Datenrevisionen, Verfügbarkeit der Anbieter, Stromausfälle und eine vollständige visuelle Browserprüfung sind damit nicht abgedeckt. Kein Prüfschritt erfordert eine neue Einreichung bei Option Omega.
