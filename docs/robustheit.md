# Robustheit bei jedem neuen Backtest

Prüfe für jeden neuen Backtest, ob die Strategie in jedem Fenster ihre Trades neu auswählen kann. Dokumentiere ausdrücklich, wenn diese Neuberechnung fehlt. Die lokale Auswertung benötigt Python ab 3.10 mit Standardbibliothek. `fenster.py` und `robustheit.py` liegen nebeneinander.

```bash
python3 report/robustheit.py --quelle ORDNER_MIT_OO_EXPORT --output NEUER_ORDNER
```

Der Zielordner muss neu oder leer sein. Nach erfolgreicher Prüfung enthält er `fenster.csv` mit allen Einzelwerten, `robustheit.csv` mit 20 Vergleichszeilen und `Robustheit.md` mit Tabellen, Datenrand und Prüfsumme. Pro Wiederholung ein neues Ziel verwenden. Die Tests laufen mit `python3 -m unittest discover -s tests -p 'test_robustheit.py' -v`.

## OO-Daten und Grenzen

Erforderlich sind die Dateien eines geprüften Exports mit `SHA256SUMS`, `Befund.json`, `Risiko.csv`, `get_saved_backtest.json`, allen `get_trade_log_*.json` und `get_equity_curve_*.json`. Mindestens zwölf fortlaufende Monatsabschnitte, Beginn am Monatsersten. Den letzten Datenrand gesondert beachten, etwa den 30.12.2026 bei [SPY-365DTE](methodik.md) (Archivkennung E02).

**SPY-365DTE** verwendet zusätzlich die Nachbarverzeichnisse `E02Plan`, `CSV01` und `CSV03` mitsamt Prüfsummen. [Die Methodik](methodik.md) beschreibt die neu getroffene Auswahl aus archivierten Kandidaten und den Abgleich mit dem fortlaufenden Konto. Die Revision betrifft 19 von 550 Fenstern einschließlich 3 von 55 Kalenderfenstern. Die Hauptwerte des archivierten Gesamtlaufs bleiben unverändert.

Jedes Fenster startet ohne Altposition mit dem Startkapital des Tests. Die Simulation übernimmt die Tagesänderungen des Nettoinventarwerts (NLV) aufgenommener Trades einschließlich modellierter Kosten. Unter der exportierten Kapitalgrenze entfällt ein Einstieg. Die Grenze ist kein Verlustlimit. Offene Trades am Fensterende zählen zum letzten Tageswert. Der Gesamtexport muss ohne offene Position und ohne erzwungenen Schlussverkauf enden.

Vorausgesetzt sind 100 % Allokation, genau ein Kontrakt je Einstieg, keine Überschneidungen und getrennte Ein- und Ausstiegstage. Nur exportierte Signale, Kontrakte und Kurse sind bekannt. Bei `Fester Tradepfad` wird die Tradeauswahl nicht neu berechnet. Dadurch können nach dem Neustart zulässige Einstiege fehlen. Diese Teilprüfung reicht dann für einen vollständigen Signalneustart nicht aus. Intraday-Tiefs und abweichende Ausführungen bleiben unbekannt. Offene Optionswerte sind nicht unabhängig geprüft. Bei ungeeigneten Positions- oder Kapitalregeln eine passende Simulation verwenden und deren Einstellungen mit der Quelle aufbewahren.

## Andere Märkte und lokale Simulationen

```bash
python3 report/robustheit.py --csv SIMULATION.csv --output NEUER_ORDNER
```

Die Datei wird unverändert als `fenster.csv` übernommen. UTF-8, Komma als Trennzeichen, Dezimalpunkt. Beispiel eines einzelnen Fensters mit allen Pflichtfeldern folgt. Zusätzliche Spalten sind möglich.

```csv
start,ende,jahre,januar,erster_tag,letzter_tag,cagr_pct,dd_pct,mar,offen,blockiert
2024-01,2024-12,1,1,2024-01-02,2024-12-30,4.000000000000,2.000000000000,2.000000000000,0,0
```

- Für jeden möglichen Startmonat und jede mögliche Laufzeit von 1 bis 10 Jahren genau eine Zeile. Anfangs- und Endmonat zählen mit. `januar` ist 1 für Januarstarts, sonst 0. Die Datumsfelder nennen den ersten und letzten beobachteten Handelstag. `offen` zählt offene Trades am Ende, `blockiert` ausgelassene Einstiegssignale. Nur tatsächlich festgestellte Anzahlen eintragen.
- Das optionale Feld `methode` muss im gesamten Raster einheitlich sein. `E02-Signalneustart` kennzeichnet die beschriebene Rekonstruktion. `Fester Tradepfad` kennzeichnet die fehlende Neuauswahl. Bei fehlender oder unbekannter Kennung weist der Bericht auf den fehlenden Nachweis hin. `--csv` prüft die Handelslogik nicht. Die jeweilige Simulation und ihre Datengrundlage separat belegen.
- `zusatztrades` zählt optional pro Fenster die Einstiege, die im durchgehenden Konto fehlen. Nur bei positivem Vorkommen erscheinen Zusatzangaben im Bericht und die Spalten `zusatz_fenster` und `zusatztrades` in `robustheit.csv`. Erstere zählt betroffene Fenster, letztere alle Vorkommen einschließlich Wiederholungen in überlappenden Fenstern.
- CAGR = (Endwert / Startkapital)^(1 / Jahre) − 1. DD ist der maximale relative Rückgang des Tages-NLV vom bisherigen Hoch einschließlich Startkapital. Beide als Prozentwerte, DD positiv oder null. MAR = CAGR / DD, bei DD null Feld leer lassen. Kennzahlen aus ungerundeten Daten bilden und auf zwölf Nachkommastellen ausgeben.
- Geprüft werden Raster, Datumsbezug, Anzahlen und Kennzahlenkonsistenz. Vollständig entfernte Randmonate, einzelne fehlende Handelstage und fremde Modellregeln sind aus der Tabelle allein nicht überprüfbar.

## Strategiebericht

Erzeuge den Entwurf aus den geprüften Fenstern in einem eigenen privaten Laufordner. Die Beispiele zeigen den Erstbericht und einen späteren Vergleich in getrennten Ordnern. Verwende für jeden Kandidaten einen neuen Ordner.

```bash
umask 077
python3 -B report/strategiebericht.py --csv data/analysen/LAUF/fenster.csv --name NAME \
  --output data/analysen/LAUF/report.md
python3 -B report/strategiebericht.py --csv data/analysen/NEU/fenster.csv --name NAME \
  --output data/analysen/NEU/report.md \
  --referenz data/analysen/BASIS/fenster.csv --referenz-name VORVERSION
```

Sichere vor Änderungen Bericht und Fenstertabelle als Dateien zusammen mit Einstellungen, Datenstand, Code und Prüfsummen. Prüfe Startkapital, Kosten, Simulation und Datenbasis separat auf Gleichheit. Vergleiche identische Fenster je Laufzeit anhand von Median-MAR, Anteilen über 1 und 2, Verlusten, schwachen Fenstern, Drawdowns und Startabhängigkeit. Prüfe zusätzlich die Gewinnkonzentration über Einzeljahre und dokumentiere Rückschritte. Nur ein insgesamt besserer Bericht rechtfertigt den Wechsel. Bei Gleichstand, Rückschritt, gemischtem oder unvollständigem Befund bleibt die Referenz erhalten und der Kandidat im privaten Ordner.

Übernimm geprüfte Entwürfe nach `strategy/<slug>/report.md` ausschließlich mit dem Helfer von `$strategie-report`. Gib beim Wechsel dieselben Vergleichsargumente und mit `--vorher` die geprüfte SHA-256 des bisherigen Berichts an. Bei Abweichung abbrechen und den Stand erneut prüfen. Der Archivlauf für SPY-365DTE verwaltet seinen Bericht und Link automatisch. Schreibe nie direkt auf diesen Link.

## Vergleich lesen

Januarstarts bilden ganze Kalenderjahre nach Monatsraster ab. Das Monatsraster enthält Januar. Für zehn Jahre ab Januar ergeben sich **55 und 550 Fenster**. Nie addieren. Die überlappenden Fenster sind abhängig. Häufigkeiten beschreiben nur den historischen Zeitraum. Längere Fenster bleiben in der Eingabedatei, kürzere Datenreihen zeigen nicht verfügbare Laufzeiten mit N = 0.

- Verlustquote über alle Fenster mit CAGR < 0 als Verlust. Median, Minimum, Maximum und Anteile mit MAR strikt über 1 bzw. 2 beziehen sich auf definierte MAR-Werte. Undefinierte Werte werden separat gezählt. Leere Ergebnisfelder bedeuten fehlende Grundlage.
- Δ misst den größten absoluten MAR-Unterschied zwischen direkt benachbarten Starts gleicher Laufzeit. Kalenderstarts liegen ein Jahr, Monatsstarts einen Monat auseinander. Undefinierte Werte werden nie übersprungen. Bei Gleichstand zählt der früheste Start.
- Konzentration misst den Anteil des besten positiven Januar-Einzeljahrs an der Summe positiver Einzeljahresrenditen. Die Summe ohne dieses Jahr enthält auch Verluste. Beide Angaben stehen nur in der Zeile Januar, ein Jahr. Diese Neustarts ergeben keine verkettete Rendite.
- Das Markdown zählt Fenster mit offenen Trades bzw. blockierten Eintritten. Die CSV zählt zusätzlich die Ereignisse über die Fenster, mit möglichen Wiederholungen derselben Trades.
