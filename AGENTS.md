# trading-oo

## Verbindliche Arbeitsteilung

Der Hauptchat (Main-Agent) koordiniert, delegiert und berichtet. **Nur der Hauptchat nutzt Browser Use.** Er führt alle Browseraktionen selbst aus, einschließlich der Bedienung von Option Omega (OO), des CSV-Uploads, des Teststarts und der Kontrolle im Browser.

Alle Arbeiten außerhalb des Browsers wie Recherche, Dateiänderungen, Umsetzung, lokale Tests, Abnahme und Integration führen ausschließlich direkte Subagenten aus. Sie delegieren nicht weiter. Der Hauptchat beauftragt dafür je sinnvoll abgegrenzter Aufgabe einen frischen Subagenten und bündelt kleine zusammengehörige Änderungen in einem Auftrag. Kontext und Übergaben bleiben knapp. Fehlt der Agentenzugang, hält der Hauptchat den Stand im Chat fest und meldet die Lücke. Er übernimmt die Aufgaben der Subagenten nicht selbst.

## Strategieentwicklung

Ziel sind rund 20 eigenständige Strategien für ein späteres diversifiziertes Portfolio. Zähle Varianten derselben Idee zusammen. Aktuell zählt SPY-365DTE als eine Strategie. Lege kein Portfolio an.
Prüfe zeitliche Überschneidungen offener Trades und parallele Drawdowns. Vergleiche Basiswerte und Märkte, Strategietypen, Laufzeiten sowie Vega- und Theta-Profile in Aufwärts-, Abwärts- und Seitwärtsphasen (Range).

Entwickle und prüfe derzeit jede Strategie einzeln. Ob und wie viele Positionen gleichzeitig offen sein dürfen, wird später je Strategie festgelegt. Setze kein pauschales Limit. Übernimm bei Reproduktionen die tatsächlichen Einstellungen des Referenztests einschließlich leerer Felder.

Plane für die spätere Umsetzung **pro Trade rund 1 % des jeweils aktuellen Nettovermögens** unmittelbar vor dem Einstieg ein. Berechne dafür den tatsächlichen maximalen Verlust einschließlich Kosten für alle Beine und Pakete dieses Einstiegs zusammen. Margin und Capital per Contract sind dafür kein Maß. In der Forschung gilt 1 % als Richtwert. Dokumentiere Überschreitungen, ohne allein deshalb Strategien auszuschließen oder Tests künstlich anzupassen. Weise das Gesamtrisiko aller gleichzeitig offenen Trades separat aus.

## Lokaler Ablauf
- Starte alle Befehle im Projektstamm mit Python ab 3.10. Lege jede fertige Strategie in einem eigenen, kleingeschriebenen Ordner unter `strategy/` ab.
- Nutze `data/` für Daten und Aktualisierung, `report/` für Auswertungen, `tests/` für Tests und `docs/` für die Methodik. Halte Daten, Exporte und erzeugte Berichte aus Git heraus.
- Baue die Historie mit `python3 data/aktualisieren.py --from 2007-01-01 --bis JJJJ-MM-TT` auf. Zum Fortsetzen entfällt `--from`. Beide Grenzen zählen mit. Verwende für reproduzierbare Läufe ein festes `--bis` und bewahre den Datenstand auf.
- Exportiere [SPY-365DTE](strategy/spy-365dte/README.md) mit `python3 strategy/spy-365dte/export.py --from 2017-01-01 --bis JJJJ-MM-TT`. Prüfe Änderungen lokal mit `python3 -m unittest discover -s tests`.
- Prüfe in `strategy/spy-365dte/csv/` zuerst Fenster, Stichtag, Zeilenzahlen und beide CSV-Prüfsummen (SHA-256) gegen `herkunft.json`. Prüfe dann für jedes Paar `OPEN_DATETIME,CLOSE_DATETIME`, ob beide Termine jeweils um 10 Uhr New Yorker Zeit am Handelstag nach ihrem Signal liegen.
- Importiere nur vollständige Paare aus `spy-365dte.csv`. `offen.csv` dokumentiert offene und ausstehende Vorgänge. Erzwinge keinen Ausstieg am Fensterende.

## Option Omega
- Nutze für Browser Use den Skill `$option-omega-csv`. Starte nur beauftragte private Einzeltests, keine 0DTE. Vermeide unbeabsichtigte Doppelläufe.
- Nur der Hauptchat schreibt in OO. Führe Schreibvorgänge nacheinander aus. Wähle `Create New Backtest` und im Dropdown `Tags (optional)` den Eintrag `Codex`. Nichts überschreiben, teilen oder handeln.
- Übernimm die CSV-Einstiege und aktiviere `CSV Exit Times`. Setze je Seite 1,50 USD Gebühr pro Kontrakt und 0,10 Preispunkte Slippage pro Paket an. Bei einem Call kosten Ein- und Ausstieg zusammen 23 USD. Ziehe bereits enthaltene Kosten im Nettoergebnis kein zweites Mal ab.
- Lies nach dem Speichern Einstellungen, Tag und Zeitraum zurück. Gleiche Ein- und Ausstiege, Kosten und Nettoergebnis mit den Sollwerten ab und dokumentiere Abweichungen.

## Strategiebericht und Optimierung
- Der Hauptchat beauftragt für jeden neuen oder geänderten, geprüften Backtest einen direkten Subagenten mit `$strategie-report`. Erstelle den einheitlichen lokalen Bericht unter `strategy/<slug>/report.md` nach [diesem Ablauf](docs/robustheit.md#strategiebericht). Der erste Bericht bildet die Referenz.
- Sichere vor jeder Optimierung den bisherigen Bericht, `fenster.csv`, Datenstand, Einstellungen und Simulationscode separat. Vergleiche bei gleichen Fenstern, gleichem Startkapital, gleichen Kosten, gleicher Simulationsmethode und identischer Datenbasis. Dokumentiere die geänderten Strategieregeln.
- Eine Version ist nur besser, wenn der standardisierte Bericht insgesamt besser ausfällt. Vergleiche je Laufzeit Median-MAR, Breite der Stärke, schwache Fenster und Drawdown sowie die Gewinnkonzentration über Einzeljahre. Benenne Verschlechterungen ausdrücklich. Gesamt-MAR allein genügt nie. Bei gemischtem oder unvollständigem Befund bleibt das Urteil offen und die bisherige Referenz erhalten.

## Robustheit
- Prüfe jeden neuen Backtest über den Gesamtzeitraum, in Teilzeiträumen und mit verschobenen Startdaten. Bisher untersucht wurde nur SPY-365DTE (Archivkennung E02).
- Ein Gesamt-MAR über 1 in zehn Jahren allein bestätigt keine Strategie. Prüfe vor der Auswahl, ob die Stärke über verschiedene Startdaten und Laufzeiten anhält oder nur im gewählten Zeitraum auftritt.
- Prüfe bei zehn Kalenderjahren jedes Einzeljahr und alle zusammenhängenden Fenster von 2 bis 10 Jahren (Jahr 1+2, 2+3 usw.). Das ergibt 55 Kalenderfenster. Starte zusätzlich monatsweise für jede volle Laufzeit von 1 bis 10 Jahren. Bei 120 Monaten ab Januar sind es insgesamt 550 Fenster einschließlich der 55 Kalenderfenster mit Januarstart.
- Starte jedes Fenster ohne Altpositionen. Berechne Signale mit dem nötigen Vorlauf nur aus damals verfügbaren Daten. Erzeuge Einstiege neu und berücksichtige dabei das Kapital offener Positionen. Das Filtern der Trades des Gesamtlaufs reicht nicht aus.
- Berechne die tägliche Netto-Equity (NLV) einschließlich aller Kosten und offener Positionen, auch am Fensterende. Simuliere abweichende Strategietypen regelgetreu neu. Eine lineare Rekonstruktion reicht dafür nicht aus.
- Nutze für geeignete OO-Exporte gemäß [Robustheitsprüfung](docs/robustheit.md) `python3 report/robustheit.py --quelle ORDNER_MIT_OO_EXPORT --output NEUER_ORDNER`.
- Berichte je Fensterlänge MAR-Median, MAR-Minimum mit Start- und Enddatum sowie die Anteile mit Nettoverlust, MAR > 1 und MAR > 2. Sortiere nach MAR absteigend und zeige CAGR vor Drawdown (DD).
- Zähle überlappende Daten in der Gesamtbilanz nur einmal. Überlappende Fenster sind keine unabhängige Validierung. Kennzeichne fehlende Daten und daraus entstehende Prüflücken.
- Ein einzelnes Jahr oder Fenster mit MAR unter 1 ist zulässig. Es gilt kein Mindest-MAR je Fenster. Zeige Verlust- und Schwächephasen, ihre Häufigkeit und Tiefe sowie die Abhängigkeit von Startdatum und einzelnen Spitzenjahren. Zeigt sich die Stärke nur punktuell, gilt die Strategie nicht als robust.
