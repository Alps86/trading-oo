# Privates SPX-Forschungsarchiv

Das Archiv enthält den lokalen SPX-Bericht mit beiden SQLite-Datenbanken, Kursreihen,
Modellen, Skripten und Tabellen. Die Optionsauswertung nutzt die privaten Exporte in
`Freitagsvergleich`, `Lang365`, `Long20` und `LongZwei`. Die Wochenstudie in
`GrueneWoche` enthält den Plan für G01. Der Test blieb gestoppt. Aus `Signal30` und
`Serie31` sind nur die ausgewählten Grundlagen für die Signalregeln enthalten.

## Kopie anlegen und prüfen

Im Projektverzeichnis ausführen. Für den Standardlauf ist `ZIEL=data/bestand`. Die Variable `WORK` muss auf das
ruhende Quellverzeichnis `work` oder auf `archiv` einer vorhandenen Kopie zeigen.
Für `ZIEL` jeweils einen neuen oder leeren lokalen Ordner außerhalb des Quellordners wählen.

```bash
python3 -B data/archivieren.py --quelle "${WORK:?}" --ziel "${ZIEL:?}"
(cd "$ZIEL" && sha256sum --quiet -c SHA256SUMS && sha256sum SHA256SUMS)
```

Der Kopierer führt keine Quellskripte aus und braucht nur Python mit SQLite. Die
Positivliste `DATEIEN` legt alle relativen Pfade fest. Für zusätzliche Auswertungen
und Skripte die Liste nach Prüfung erweitern. Ein unbekannter get_saved_backtest.json
im Freitagsvergleich blockiert die Kopie. Geänderte Datenbankschemata, SQLite-Begleitdateien,
Links, fehlende Dateien und während der Kopie veränderte Eingaben führen zum Abbruch.
Nach Prüfung der Kopie wird der vorbereitete Ordner im selben Dateisystem umbenannt.

`INVENTAR.tsv` enthält Pfad, Bytezahl und SHA-256 je Nutzdatei. Das übergeordnete
`SHA256SUMS` prüft zusätzlich Inventar und lokale `.gitignore`. Den angezeigten
Manifesthash für spätere Vergleiche getrennt aufbewahren. Historische Manifeste in
Unterordnern bleiben als Herkunftsnachweis unverändert. Im Erststand betreffen
118 Verweise ausgelassene Betriebsdateien und Altsicherungen. Ein weiterer Verweis
in `Freitagsvergleich/CSVAbnahme/SHA256SUMS` bezieht sich auf ein früheres
`bericht.py`. Maßgeblich für die Kopie ist das übergeordnete Manifest.

## Bericht offline reproduzieren

`bericht.py` erzeugt das HTML mit aktueller Ortszeit, kopiert Downloadtabellen und
schreibt Dateien in `Freitagsvergleich/Analysebericht`. Deshalb eine zweite Arbeitskopie
verwenden. Vor dem Ausführen müssen die Skripte aus einer vertrauenswürdigen Quelle stammen.

```bash
python3 -B data/archivieren.py --quelle "${ZIEL:?}/archiv" --ziel "${PROBE:?}"
cmp "$ZIEL/SHA256SUMS" "$PROBE/SHA256SUMS"
(cd "$PROBE/archiv/ZehnJahre/SPXSwing" && python3 -B bericht.py && node pruefe.js)
(cd "$PROBE/archiv/Freitagsvergleich/Analysebericht" && python3 -B tests.py && sha256sum --quiet -c SHA256SUMS)
```

Für den vollständigen lokalen Rechenlauf aus den vorhandenen Daten zusätzlich

```bash
(cd "${PROBE:?}/archiv/ZehnJahre/SPXSwing" && PYTHONDONTWRITEBYTECODE=1 bash update.sh)
```

Erstprüfung unter Linux mit Python 3.12.3, Node.js 24.21.0, Bash und GNU sha256sum.
Zwei Kopien ergaben dasselbe Manifest für 1.109 Dateien mit 85.000.710 Bytes.
Report, JavaScript-Prüfung, 13 Tests der Optionsauswertung und `update.sh` bestanden.
Nach dem vollständigen Lauf änderten sich nur der Zeitstempel im HTML und die
zugehörige Prüfsumme im SPXSwing-Ordner.

## Grenzen und Datenschutz

Private Backtest-Kennungen, simulierte Handelsprotokolle, Kapitalverläufe und
Kursdaten bleiben lokal. Die Ordner sind nur für den Besitzer zugänglich.
Die lokale `.gitignore` enthält `*`. Der Inhalt ist unverschlüsselt. Weder
weitergeben noch zur Versionierung erzwingen. Die Suche nach typischen Zugangsdaten
und E-Mail-Adressen ergänzt die Dateiauswahl, sie garantiert keine Anonymisierung.

Der Kopierer lässt Zugangsskripte, Kontingentdaten, fremde Kataloge, Cachedateien
und die ZIP-Datei `inputs/ETF.json` aus. Die extrahierte SPY-Reihe liegt als
`inputs/etf.csv` vor. Die historische Extraktion über `indices.py` würde das ZIP
benötigen. Ein erneuter Kursabruf über `laden.py` benötigt yfinance und Netzwerk.
Einzelne historische Plangeneratoren und Kontrollen referenzieren externe OO-Hilfen
oder eine lokale jsonschema-Installation. Diese werden für die geprüften Läufe
nicht benötigt. Der Archivtest ruft keinen Dienst auf und startet keine Backtests.
