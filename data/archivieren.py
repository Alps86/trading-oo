#!/usr/bin/env python3
"""Privaten SPX-Forschungsstand lokal kopieren, ohne Quellcode auszuführen."""
import argparse
import hashlib
import os
import re
import sqlite3
import stat
import tempfile
from contextlib import closing
from pathlib import Path


# Geprüfte relative Pfade. Änderungen des Inhalts sind zulässig, neue Dateien
# müssen explizit aufgenommen werden. Kein rekursives Kopieren fremder Bestände.
DATEIEN = """
[Freitagsvergleich/Abnahme]
Pruefung.csv SHA256SUMS abnahme.py gegenprobe.py
[Freitagsvergleich/Analysebericht]
Kontrolle.csv Kursbewegungen.csv README.md SHA256SUMS Stress.csv Trades.csv Vergleich.csv
Zeitkontrolle.csv kontrolle.py tests.py vergleich.py
[Freitagsvergleich/Attribution]
LEAPS-Befund.csv befund.inc befund.py
[Freitagsvergleich/Aufwaertstrend]
Befund.md Eingaben.sha256 Entwicklung.csv Festlegung.md Festlegung.sha256 Jahre.csv Nachbarn.csv
Paare.csv SHA256SUMS Signale.csv Stress.csv Tage.csv kontrolle.py pruefen.py
[Freitagsvergleich/Ausstiegsfilter]
A01.csv Befund.md Eingaben.sha256 Ereignisse.csv Fenster.csv Regime.csv SHA256SUMS Sensitivitaet.csv
Vergleich.csv export.py fenster.py pruefen.py regime.py
[Freitagsvergleich/Bericht]
LEAPS.csv bericht.py leaps.inc
[Freitagsvergleich/CSV01 Freitagsvergleich/CSV02 Freitagsvergleich/P01]
Befund.json Risiko.csv SHA256SUMS get_equity_curve_2017-01-01.json get_equity_curve_2019-01-01.json
get_equity_curve_2021-01-01.json get_equity_curve_2023-01-01.json get_equity_curve_2025-01-01.json
get_saved_backtest.json get_trade_log_0.json pruefen.py
[Freitagsvergleich/CSV01Analyse]
Befund.md Eingaben.sha256 Kontrollen.csv Paare.csv SHA256SUMS analyse.py
[Freitagsvergleich/CSV01Kosten]
Hinweise.md Konzentration.csv Kosten.csv Perioden.csv Quellen.csv SHA256SUMS Tageswerte.csv Top5.csv
kosten.py
[Freitagsvergleich/CSV03 Freitagsvergleich/CSV04]
Befund.json Risiko.csv SHA256SUMS get_equity_curve_2017-01-01.json get_equity_curve_2019-01-01.json
get_equity_curve_2021-01-01.json get_equity_curve_2023-01-01.json get_equity_curve_2025-01-01.json
get_saved_backtest.json get_trade_log_0.json
[Freitagsvergleich/CSVAbnahme]
Pruefung.json SHA256SUMS pruefe.py
[Freitagsvergleich/CustomExits]
F01.csv F02.csv F03.csv F04.csv F05.csv Kontrolle.tsv Methodik.md Offen.tsv SHA256SUMS signale.py
[Freitagsvergleich/D40 Freitagsvergleich/D60 Freitagsvergleich/E01 Freitagsvergleich/U01 Freitagsvergleich/U02]
Audit.csv Audit.json Befund.json Eingaben.sha256 Risiko.csv SHA256SUMS
get_equity_curve_2017-01-01.json get_equity_curve_2019-01-01.json get_equity_curve_2021-01-01.json
get_equity_curve_2023-01-01.json get_equity_curve_2025-01-01.json get_saved_backtest.json
get_trade_log_0.json pruefen.py
[Freitagsvergleich/E02]
Audit.csv Audit.json Befund.json Eingaben.sha256 Risiko.csv SHA256SUMS Vergleich.json
get_equity_curve_2017-01-01.json get_equity_curve_2019-01-01.json get_equity_curve_2021-01-01.json
get_equity_curve_2023-01-01.json get_equity_curve_2025-01-01.json get_saved_backtest.json
get_trade_log_0.json vergleich.py
[Freitagsvergleich/E02Plan]
Befund.md E02.csv Eingaben.sha256 Entfallen.csv Entscheidungen.csv Jahre.csv Nachbarn.csv SHA256SUMS
Stress.csv Tage.csv Trades.csv berechnen.py
[Freitagsvergleich/Einstiege]
Wechsel.csv erstellen.py
[Freitagsvergleich/Ergaenzung]
Auswahl.json Auswahlprotokoll.csv Befund.md Design.csv E01.csv Eingaben.sha256
Entwurf04_Auswahlprotokoll.csv Entwurf04_Jahre.csv Entwurf04_Paare.csv Entwurf04_Stress.csv
Entwurf04_Tage.csv Entwurf04_Trades.csv Entwurf04_Vergleich.csv Gruppen.csv Jahre.csv SHA256SUMS
Stress.csv Tage.csv Trades.csv Vergleich.csv abgleich.py gruppen.py pruefung.py
[Freitagsvergleich/Eroeffnung]
Audit.csv Befund.md Design.md Design.sha256 Eingaben.sha256 Entwicklung.csv Fixierung.json
Fixierung.sha256 Reproduktion.sha256 SHA256SUMS Tage.csv Varianten.csv Vorperiode.csv diagnose.py
pruefe.py
[Freitagsvergleich/F01 Freitagsvergleich/F02 Freitagsvergleich/F03 Freitagsvergleich/F04 Freitagsvergleich/F05]
002-run_backtest.in.json 002-run_backtest.json 003-get_backtest_status.in.json
003-get_backtest_status.json 004-get_backtest_results.in.json 004-get_backtest_results.json
005-save_backtest.in.json 005-save_backtest.json 006-get_saved_backtest.in.json
006-get_saved_backtest.json 007-get_trade_log.in.json 007-get_trade_log.json
008-get_equity_curve.in.json 008-get_equity_curve.json 009-get_equity_curve.in.json
009-get_equity_curve.json 010-get_equity_curve.in.json 010-get_equity_curve.json
011-get_equity_curve.in.json 011-get_equity_curve.json 012-get_equity_curve.in.json
012-get_equity_curve.json Endstand.json Phasen.json Risiko.json SAVE-VERSUCH.json SAVE.json
SHA256SUMS START.json Uebergabe.json
[Freitagsvergleich/Haltedauer]
Befund.md Eingaben.sha256 H01.csv Paare.csv SHA256SUMS Vergleich.csv haltedauer.py
[Freitagsvergleich/Impulsende]
Auswertung.csv Befund.md Eingaben.sha256 Fehler.csv Gepaart.csv Hypothese.md Markt.csv
Marktstatistik.csv SHA256SUMS Tageswerte.csv Verkuerzt.csv pruefen.py
[Freitagsvergleich/Laufzeiten]
Befund.txt Eingaben.sha256 SHA256SUMS Vorab.md pruefen.py
[Freitagsvergleich/MCPExits]
Auswertung.md Felder.txt SHA256SUMS Schema.json Treffer.txt auswertung.py
[Freitagsvergleich/Marktbreite]
Abgleich.csv Audit.csv Befund.md Design.md Eingaben.sha256 Fenster.csv Fixierung.sha256 Jahre.csv
OhneJahr.csv Proxy.csv SHA256SUMS Stress.csv Tage.csv Training.csv Training.sha256 Zuordnung.csv
modell.py rechnen.py
[Freitagsvergleich/Optionenvergleich]
Befund.md Drawdown.csv Eingaben.sha256 SHA256SUMS Tage.csv Trades.csv Vergleich.csv Vorab.md
basis.py vergleich.py
[Freitagsvergleich/P01Abnahme]
Befund.md Eingaben.sha256 Konzentration.csv SHA256SUMS Stress.csv Vorabend.csv pruefe.py
[Freitagsvergleich/Phasenfilter]
Audit.csv Befund.md Eingaben.sha256 Jahre.csv P01.csv SHA256SUMS Stress.csv Tage.csv Vergleich.csv
phasen.py
[Freitagsvergleich/Plaene]
F01.json F02.json F03.json F04.json F05.json Namen.json SHA256SUMS
[Freitagsvergleich/RegelpruefungE01]
Befund.md Eingaben.sha256 Entscheidungen.csv Paare.csv Rekonstruktion.csv SHA256SUMS Tage.csv
Vergleich.csv pruefen.py
[Freitagsvergleich/Sitzungsprofile]
Befund.md Eingaben.sha256 SHA256SUMS pruefen.py
[Freitagsvergleich/Trendende]
Auswertung.csv Befund.md Eingaben.sha256 Fehler.csv Gepaart.csv SHA256SUMS Tageswerte.csv
Verkuerzt.csv Vorfestlegung.md X01.csv auswertung.py
[Freitagsvergleich/Trendkontext]
Audit.csv Auswahl.md Befund.md Design.csv Design.sha256 Eingaben.sha256 Jahre.csv Pruefung.csv
Rang.csv SHA256SUMS Tage.csv trend.py
[Freitagsvergleich/VergleichSPY]
Kontrolle.csv Kursbewegungen.csv Quellen.csv README.md SHA256SUMS Trades.csv Vergleich.csv
kontrolle.py tests.py vergleich.py
[Freitagsvergleich/Vorperiode]
Befund.md Eingaben.sha256 Paare.csv SHA256SUMS Tage.csv Vergleich.csv pruefen.py
[Freitagsvergleich/Wechselsignal]
Auswahl.md Befund.md Eingaben.sha256 Ereignisse.csv Exploration3.csv Fixierung.sha256 Freigabe.json
Horizonte.csv Jahre.csv Kandidaten.json Kontrolle.txt SHA256SUMS Stress.csv Tage-2007-2016.csv
Tage-2007-2026.csv Tage-2017-2026.csv Trades-2007-2016.csv Trades-2007-2026.csv Trades-2017-2026.csv
Training.csv Vergleich.csv Walkforward.csv engine.py kontrolle.py proto.py proto2.py proto3.py
pruefen.py robust.py select_models.py
[Freitagsvergleich/Zeitbericht]
Befund.md SHA256SUMS
[Freitagsvergleich/Zeitfenster]
Befund.md Eingaben.sha256 Grenzen.csv SHA256SUMS U01.csv U02.csv plan.py pruefen.py selbsttest.py
[Freitagsvergleich/Zielvergleich]
Befund.md Eingaben.sha256 Peaks.csv SHA256SUMS Schwellen.csv Signale.csv Stress.csv Tageswerte.csv
Vergleich.csv Z01.csv pruefen.py zielvergleich.py
[GrueneWoche/Bericht]
Wochenput.csv bericht.py woche.inc
[GrueneWoche/Kontrolle]
Planpruefung.json SHA256SUMS pruefen.py signaltest.py
[GrueneWoche/Plan]
G01.json Montage.csv SHA256SUMS
[GrueneWoche/Werkzeug]
kalender.py
[Lang365/Freitag]
Befund.json SHA256SUMS get_equity_curve_2017-01-01.json get_equity_curve_2019-01-01.json
get_equity_curve_2021-01-01.json get_equity_curve_2023-01-01.json get_equity_curve_2025-01-01.json
get_saved_backtest.json get_trade_log_0.json pruefen.py
[Lang365/LE01]
002-run_backtest.in.json 002-run_backtest.json 003-get_backtest_status.in.json
003-get_backtest_status.json 004-get_backtest_results.in.json 004-get_backtest_results.json
005-save_backtest.in.json 005-save_backtest.json 006-get_saved_backtest.in.json
006-get_saved_backtest.json 007-get_trade_log.in.json 007-get_trade_log.json
008-get_equity_curve.in.json 008-get_equity_curve.json 009-get_equity_curve.in.json
009-get_equity_curve.json 010-get_equity_curve.in.json 010-get_equity_curve.json
011-get_equity_curve.in.json 011-get_equity_curve.json 012-get_equity_curve.in.json
012-get_equity_curve.json Endstand.json Risiko.json SAVE-VERSUCH.json SAVE.json SHA256SUMS
START.json Uebergabe.json
[Lang365/Plan]
Befund.md LE01.json SHA256SUMS
[Long20/AbnahmeATM]
Abnahme.md Befund.tsv SHA256SUMS Szenarien.tsv
[Long20/AmGeld]
L01.json L02.json L03.json L04.json L05.json L06.json L07.json L08.json L09.json L10.json L11.json
L12.json L13.json L14.json L15.json L16.json L17.json L18.json L19.json L20.json Namen.json Plan.md
Regeln.tsv SHA256SUMS Zweite-L02.json Zweite-Regel.tsv erstellen.py
[Long20/Anzeige]
Optionen.csv bericht.py optionen.inc
[Long20/Kontrolle]
Hinweise.md Kontrolle.csv Long20-L01.json Long20-L02.json Long20-L03.json Long20-L04.json
Long20-L05.json Long20-L06.json Long20-L07.json Long20-L08.json Long20-L09.json Long20-L10.json
Long20-L11.json Long20-L12.json Long20-L13.json Long20-L14.json Long20-L15.json Long20-L16.json
Long20-L17.json Long20-L18.json Long20-L19.json Long20-L20.json LongZwei-L01.json LongZwei-L02.json
LongZwei-L03.json LongZwei-L04.json LongZwei-L05.json LongZwei-L06.json LongZwei-L07.json
LongZwei-L08.json LongZwei-L09.json LongZwei-L10.json LongZwei-L11.json LongZwei-L12.json
LongZwei-L13.json LongZwei-L14.json LongZwei-L15.json LongZwei-L16.json LongZwei-L17.json
LongZwei-L18.json LongZwei-L19.json LongZwei-L20.json kontrolliere.py prueftest.py
[Long20/L01 Long20/L02 LongZwei/L01]
002-run_backtest.in.json 002-run_backtest.json 003-get_backtest_status.in.json
003-get_backtest_status.json 004-get_backtest_results.in.json 004-get_backtest_results.json
005-save_backtest.in.json 005-save_backtest.json 006-get_saved_backtest.in.json
006-get_saved_backtest.json 007-get_trade_log.in.json 007-get_trade_log.json
008-get_equity_curve.in.json 008-get_equity_curve.json 009-get_equity_curve.in.json
009-get_equity_curve.json 010-get_equity_curve.in.json 010-get_equity_curve.json
011-get_equity_curve.in.json 011-get_equity_curve.json 012-get_equity_curve.in.json
012-get_equity_curve.json Phasen.json Risiko.json SAVE-VERSUCH.json SAVE.json SHA256SUMS START.json
Uebergabe.json
[Long20/Plaene LongZwei/Plaene]
L01.json L02.json L03.json L04.json L05.json L06.json L07.json L08.json L09.json L10.json L11.json
L12.json L13.json L14.json L15.json L16.json L17.json L18.json L19.json L20.json Namen.json
Regeln.tsv SHA256SUMS
[Serie31/K26 Serie31/K27]
002-run_backtest.in.json
[Serie31/Zugang Signal30/Zugang]
Schema.json
[Signal30/Regeln]
A01.json A02.json A03.json A04.json A05.json A06.json A07.json A08.json A09.json A10.json B01.json
B02.json B03.json B04.json B05.json B06.json B07.json B08.json B09.json B10.json Befund.md C01.json
C02.json C03.json C04.json C05.json C06.json C07.json C08.json C09.json C10.json Regeln.tsv
SHA256SUMS erstellen.py
[Signal30/Signale]
A-75.txt A-Positiv.txt A.csv A.txt B-75.txt B-Positiv.txt B.csv B.txt Befund.md C-75.txt
C-Positiv.txt C.csv C.txt Jahre.csv Nachweis.csv SHA256SUMS signale.py
[ZehnJahre/SPXSwing]
Abgleich.csv Ausfuehrung.csv Ausschluss-Training.csv Auswahl.json Auswahl.sha256 Bausteine.csv
Ereignisse.csv F01.csv F02.csv F03.csv F04.csv F05.csv Filter-Tests.csv Filter.json Filter.sha256
Folgen-Auswahl.json Folgen-Auswahl.sha256 Folgen-Backtests.csv Folgen-Training.csv
Fortschritt-Auswahl.json Fortschritt-Auswahl.sha256 Fortschritt-Tests.csv Fortschritt-Training.csv
Fruehwarnung-Test.csv Grenzpruefung.csv Jahre.csv Kombi-Tests.csv Kombi.json Kombi.sha256
Kontrolle-Ausfuehrung.csv Kontrolle-Indikatoren.csv Kontrolle-Kurse.csv Kontrolle-Signale.csv
Kontrolle-Versatz.csv LEAPS-Befund.csv LEAPS.csv Laufprotokoll.txt Lokal.csv Longrang-Einstiege.csv
Longrang-Paare.csv Longrang.csv Longregime-Tests.csv Longregime-Training.csv
Longregime-Varianten.csv Longregime-Wirkung.csv Longregime.json Longregime.sha256
Mischungen-Training.csv Mix-Tage.csv Mix-Trades.csv Monate.csv NeueModelle.csv Offen.tsv
Optionen.csv Paarvergleich.csv Phasenbeitraege.csv Phasenwechsel.csv Rangliste95.csv
Richtungen-Tage.csv Richtungen.csv SHA256SUMS SPX-2007-2016.csv SPX-2007-2026.csv SPX-2017-2026.csv
SPX-2021-2022.csv SPX-20J.sqlite SPX-Abweichungen.csv SPX-Felder.csv SPX-Indikatoren-2021-2022.csv
SPX-Indikatoren.csv SPX-Perioden.csv SPX-Quellenvergleich.csv SPX-Report.html SPX-Swing.pine
SPX-Tage.csv SPX-Tagesdetails.csv SPX-Wochen.csv SPX-Wochen.sqlite Schutz-Tests.csv
Schutz-Training.csv Schutz-Vergleich.csv Schutz.json Schutz.sha256 Seitencheck.csv Sequenzen.csv
Stoerprobe-Tests.csv Stoerprobe-Training.csv Stoerprobe-Varianten.csv Stoerprobe-Wirkung.csv
Stoerprobe.json Stoerprobe.sha256 Tagesprotokoll.csv Top10-Zeitraeume.csv Top10.csv Training.csv
Umschichtung-Tests.csv Umschichtung-Training.csv Umschichtung.json Umschichtung.sha256
Validierung.csv Vergleich.md Verluste-Pruefung.csv Verluste-Training.csv Vorlauf-Auswahl.json
Vorlauf-Ereignisse.csv Vorlauf-Training.csv Vorlauf-Vergleich.csv Wochenprotokoll.csv Wochenput.csv
abnahme.py aktuell.py analyse.inc archiv.py attribut.py beitrag.inc beitrag.py berechnung.py
bericht.py csvvergleich.py daten20.py export.py folgen.py fortschritt.py gegenprobe.py grenzen.py
heat.py indices.py kombi.py kompakt.py kontrolle.py laden.py longrang.inc longrang.py longregime.py
modell.py optionenrang.py portfolioanalyse.py pruefe.js rang.py reihen.py richtungen.py
richtungsbericht.py risiko.inc risiko.py schutz.py seitencheck.py sim.py stoerprobe.py tage.py
timing.inc top.py uebergang.inc umschichtung.py update.sh verlauf.py verluste.py vorlauf.inc
vorlauf.py wochen.py zeit.inc zeit.py
[ZehnJahre/SPXSwing/inputs]
SPXOHLC.json SPX_CBOE.json SPY.csv VIX.json XLB.csv XLE.csv XLF.csv XLI.csv XLK.csv XLP.csv XLU.csv
XLV.csv XLY.csv etf.csv kurs_GSPC.csv kurs_SPY.csv kurs_XLB.csv kurs_XLE.csv kurs_XLF.csv
kurs_XLI.csv kurs_XLK.csv kurs_XLP.csv kurs_XLU.csv kurs_XLV.csv kurs_XLY.csv
"""


def auswahl():
    pfade = set()
    for abschnitt in DATEIEN.strip().split("[")[1:]:
        ordner, namen = abschnitt.split("]")
        for d in ordner.split():
            for n in namen.split():
                pfad = Path(d, n)
                if pfad.is_absolute() or ".." in pfad.parts or pfad in pfade:
                    raise ValueError(f"Unzulässige Pfadangabe {pfad}")
                pfade.add(pfad)
    return sorted(pfade)


def absolut(pfad):
    pfad = pfad.expanduser()
    if pfad.resolve() != Path(os.path.abspath(pfad)):
        raise ValueError(f"Keine symbolischen Links im Pfad {pfad}")
    return pfad.resolve()


def stand(quelle, pfade):
    zustand = {}
    for rel in pfade:
        p = quelle / rel
        s = p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or p.resolve() != p:
            raise ValueError(f"Keine eigenständige reguläre Datei {rel}")
        if p.suffix == ".sqlite" and any(p.parent.glob(p.name + "-*")):
            raise ValueError(f"SQLite-Begleitdateien vorhanden, Datenbank zuerst schließen {rel}")
        zustand[rel] = s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    # Aktuelle Kandidaten müssen vollständig übernommen werden. Neue Testordner
    # sonst erst prüfen, bevor die Rangliste stillschweigend verkürzt wird.
    for p in (quelle / "Freitagsvergleich").glob("*/get_saved_backtest.json"):
        if p.relative_to(quelle) not in zustand:
            raise ValueError("Weiteren OO-Test vor Übernahme in DATEIEN prüfen")
    return zustand


WARNUNG = re.compile(
    rb"cookie|authorization|api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|"
    rb"session[_-]?id|owner[_-]?id|user[_-]?(?:name|id)|account[_-]?id|password|passwort|"
    rb"private key|bearer |github_pat_|ghp_|sk-proj-|@[a-z0-9.-]+[.][a-z]{2,}|"
    rb"""['"](?:token|secret|email|credentials|passwd)['"]\s*[:=]"""
)

SCHEMATA = {
    "SPX-Wochen.sqlite": "2d126edea8796ff3b7e45ff6a4db910483941bd62f253d97dd5d02484ec5299c",
    "SPX-20J.sqlite": "033a8d20eeb88859b5a0c8c9bc2a19b0e4c05044f51a7b18338e61a44789745d",
}


def kontrolliere(rel, daten):
    if b"\x00" in daten or daten.startswith(b"PK\x03\x04"):
        raise ValueError(f"Unerwartete Binärdaten {rel}")
    daten.decode("utf-8")
    # Keine Ausgabe von Trefferwerten. Diese Heuristik ergänzt die Positivliste.
    if WARNUNG.search(daten.lower()):
        raise ValueError(f"Datenschutzprüfung erforderlich für {rel}")


def datenbank(p, rel):
    with closing(sqlite3.connect(p.as_uri() + "?immutable=1&mode=ro", uri=True)) as db:
        schema = db.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()
        if sha(repr(schema).encode()) != SCHEMATA[p.name]:
            raise ValueError(f"Abweichendes Datenbankschema {rel}")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"SQLite-Integritätsfehler {rel}")
        for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            texte = set()
            for row in db.execute(f'SELECT * FROM "{t}"'):
                for wert in row:
                    if isinstance(wert, str):
                        texte.add(wert)
                    elif isinstance(wert, bytes):
                        raise ValueError(f"Unerwartete Binärwerte {rel}")
            kontrolliere(rel, "\n".join(texte).encode())


def sha(daten):
    return hashlib.sha256(daten).hexdigest()


def kopieren(quelle, ziel):
    quelle, ziel = absolut(quelle), absolut(ziel)
    if ziel.exists() and (not ziel.is_dir() or any(ziel.iterdir())):
        raise ValueError("Ziel muss neu oder leer sein")
    pfade = auswahl()
    if any(ziel.is_relative_to(quelle / rel.parent) for rel in pfade):
        raise ValueError("Ziel liegt in einem Quellordner")
    vorher = stand(quelle, pfade)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".spx-", dir=ziel.parent) as temp:
        basis = Path(temp)
        (basis / ".gitignore").write_bytes(b"*\n")
        zeilen = ["Pfad\tBytes\tSHA256\n"]
        summen = {}
        for rel in pfade:
            daten = (quelle / rel).read_bytes()
            if rel.suffix != ".sqlite":
                kontrolliere(rel, daten)
            p = basis / "archiv" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(daten)
            if p.suffix == ".sqlite":
                datenbank(p, rel)
            name = p.relative_to(basis).as_posix()
            summen[name] = sha(daten)
            zeilen.append(f"{name}\t{len(daten)}\t{summen[name]}\n")
        (basis / "INVENTAR.tsv").write_text("".join(zeilen), encoding="utf-8")
        for datei in (".gitignore", "INVENTAR.tsv"):
            summen[datei] = sha((basis / datei).read_bytes())
        for datei, erwartet in summen.items():
            if sha((basis / datei).read_bytes()) != erwartet:
                raise ValueError(f"Kopierfehler bei {datei}")
        manifest = "".join(f"{h}  {n}\n" for n, h in sorted(summen.items())).encode()
        (basis / "SHA256SUMS").write_bytes(manifest)
        if vorher != stand(quelle, pfade):
            raise ValueError("Quelldaten während der Kopie geändert")
        # POSIX ersetzt nur ein leeres Zielverzeichnis, auch bei parallelem Start.
        basis.replace(ziel)
    print(f"{len(pfade)} Dateien, {sum(x[2] for x in vorher.values())} Bytes")
    print(f"{sha(manifest)}  {ziel / 'SHA256SUMS'}")


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--quelle", required=True, type=Path, help="work oder archiv")
    cli.add_argument("--ziel", required=True, type=Path, help="Neues oder leeres Verzeichnis")
    args = cli.parse_args()
    try:
        kopieren(args.quelle, args.ziel)
    except (OSError, ValueError, sqlite3.Error) as exc:
        cli.error(str(exc))
