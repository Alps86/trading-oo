# trading-oo

## Verbindliche Arbeitsteilung

Der Hauptchat ist ausschließlich Orchestrator. Er koordiniert, delegiert und berichtet. Nur direkte Subagenten führen Arbeiten aus, einschließlich Recherche, Dateiänderungen, Umsetzung, Tests, Abnahme, Integration, Browser und Option Omega (OO). Subagenten delegieren nicht weiter.

Der Hauptchat beauftragt für jede sinnvoll abgegrenzte Aufgabe einen frischen Subagenten und bündelt kleine zusammengehörige Änderungen in einem Auftrag. Kontext und Übergaben bleiben knapp. Fehlt der Agentenzugang, hält der Hauptchat den Stand im Chat fest und meldet die Lücke. Er übernimmt die Arbeit nicht selbst.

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
- Nur ein Agent schreibt gleichzeitig in OO. Wähle `Create New Backtest` und im Dropdown `Tags (optional)` den Eintrag `Codex`. Nichts überschreiben, teilen oder handeln.
- Übernimm die CSV-Einstiege und aktiviere `CSV Exit Times`. Setze je Seite 1,50 USD Gebühr pro Kontrakt und 0,10 Preispunkte Slippage pro Paket an. Bei einem Call kosten Ein- und Ausstieg zusammen 23 USD. Ziehe bereits enthaltene Kosten im Nettoergebnis kein zweites Mal ab.
- Lies nach dem Speichern Einstellungen, Tag und Zeitraum zurück. Gleiche Ein- und Ausstiege, Kosten und Nettoergebnis mit den Sollwerten ab und dokumentiere Abweichungen.

## Robustheit
- Prüfe jeden neuen Backtest über den Gesamtzeitraum, in Teilzeiträumen und mit verschobenen Startdaten. Bisher untersucht wurde nur SPY-365DTE (Archivkennung E02).
- Starte jedes Fenster ohne Altpositionen. Nutze nur damals verfügbare Informationen und berücksichtige bei neuen Einstiegen das Kapital offener Positionen.
- Berechne die tägliche Netto-Equity einschließlich offener Positionen und aller Kosten. Simuliere abweichende Strategietypen regelgetreu neu. Eine lineare Rekonstruktion reicht dafür nicht aus.
- Nutze für geeignete OO-Exporte gemäß [Robustheitsprüfung](docs/robustheit.md) `python3 report/robustheit.py --quelle ORDNER_MIT_OO_EXPORT --output NEUER_ORDNER`.
- Berichte je Fensterlänge MAR-Median, MAR-Minimum mit Start- und Enddatum sowie die Anteile mit Nettoverlust, MAR > 1 und MAR > 2. Sortiere nach MAR absteigend und zeige CAGR vor Drawdown (DD).
- Zähle überlappende Daten in der Gesamtbilanz nur einmal. Überlappende Fenster sind keine unabhängige Validierung. Kennzeichne fehlende Daten und daraus entstehende Prüflücken.
