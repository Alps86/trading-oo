#!/usr/bin/env python3
"""SPX-Daten laden, berechnen und als konsistenten Stand veröffentlichen."""
import argparse
import csv
import datetime as dt
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
if __package__:
    from .quellen import START as ROHDATENSTART, handelstag, stichtag
else:
    sys.dont_write_bytecode = True
    from quellen import START as ROHDATENSTART, handelstag, stichtag

BASIS = Path(__file__).resolve().parent
REPORT = BASIS.parent / "report"
SKRIPTE = {"quellen": BASIS, "indikatoren": BASIS, "paare": BASIS.parent / "strategy/spy-365dte",
           "auswertung": REPORT, "robustheit": REPORT, "fensterbericht": REPORT,
           "strategiebericht": REPORT}
START = "2007-01-01"
ARCHIV_ENDE = "2026-12-31"
ARCHIV = Path("bestand/archiv/ZehnJahre/SPXSwing")
ROH = [f"kurs_{k}.csv" for k in "GSPC SPY XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()]
ROH += ["VIX.json", "SPX_CBOE.json"]
ZIELE = ("inputs", "aktuell", "spx.sqlite")
REPORT_LINKS = {"aktuell.html": "aktuell.html", "backtests.csv": "backtests.csv",
                "spx.html": "SPX-Report.html", "zeitfenster": "zeitfenster", "archiv": "archiv"}
BERICHTE = "E02.csv P01.csv CSV01.csv CSV03.csv offen.csv paarverlauf.csv backtests.csv aktuell.html".split()
TEXT = {"Datum", "DMI_Quelle", "Phase_Schluss", "Phase_vor_Open", "Block"}
GANZ = {"SPY_Volumen", "SPY_Volumen_T1", "Sektorbreite", "Sektorbreite_T1",
        "Breitenimpuls", "Breitenimpuls_T1", "Aroon_Up", "Aroon_Down", "Aroon_Oszillator"}
TAGE = """
Datum Open High Low Close ADX14 DI_Plus14 DI_Minus14 DI_Differenz ADX_3T_Aenderung DMI_Quelle
Sektorbreite Breitenimpuls SPY_Volumenstrom SPY_Volumenschub SPY_Volumen VIX_Close VIX_SMA10
VIX_Abstand SMA7 SMA30 EMA20 EMA50 SMA200 Supertrend Supertrend_Richtung Parabolic_SAR
LinReg30 LinReg30_Aenderung RSI14 ROC20_pct MACD MACD_Signal MACD_Hist Aroon_Up Aroon_Down
Aroon_Oszillator TSI RSI2 IBS BB20_Mitte BB20_oben BB20_unten BB20_Z CCI20 Stoch14
Keltner_oben Keltner_unten Donchian10_oben Donchian10_unten Donchian_Richtung ATR14
ATR_Spur_unten ATR_Spur_oben ATR_Spur_Richtung Vortex_Plus Vortex_Minus DPO_kausal HMA20
HMA20_Aenderung ER10 Sektorbreite_T1 Breitenimpuls_T1 SPY_Volumenstrom_T1 VIX_T1 VIX_T2
VIX_SMA10_T2 VIX_Abstand_T2 Abwaertsvarianz_Anteil SPY_Volumenschub_T1 SPY_Volumen_T1 RSI3
XLB_Stimme_T1 XLE_Stimme_T1 XLF_Stimme_T1 XLI_Stimme_T1 XLK_Stimme_T1 XLP_Stimme_T1
XLU_Stimme_T1 XLV_Stimme_T1 XLY_Stimme_T1 ADX14_lokal DI_Plus14_lokal DI_Minus14_lokal
Vortex_Differenz SMA7_minus_SMA30 EMA20_minus_EMA50 ATR5 ATR50 SMA5 VIX_SMA10_T1
VIX_Abstand_T1 XLB_Stimme XLE_Stimme XLF_Stimme XLI_Stimme XLK_Stimme XLP_Stimme XLU_Stimme
XLV_Stimme XLY_Stimme Close_Quelle Phase_Schluss Phase_vor_Open Block Close_Cboe
Differenz_Cboe
""".split()
SIGNALE = """
Datum SMA_7_30 EMA_20_50 SMA200 Supertrend Parabolic_SAR LinReg30 DMI RSI14 ROC20 MACD_Hist
Aroon TSI RSI2 IBS BB20 CCI20 Stoch14 Keltner Donchian10 ATR_Spur Vortex DPO HMA20 ER10
Sektorbreite Breitenimpuls Volumenstrom VIX_Abstand Abwaertsvarianz Volumenschub
""".split()


def datum(wert):
    if dt.date.fromisoformat(wert).isoformat() != wert:
        raise ValueError(f"Datum {wert!r} bitte als JJJJ-MM-TT angeben")
    return wert


def aufruf(modul, *argumente):
    prozess = subprocess.run([sys.executable, "-B", SKRIPTE[modul] / f"{modul}.py", *argumente],
                             text=True, stdout=subprocess.PIPE)
    if prozess.returncode:
        raise ValueError(f"{modul}.py abgebrochen (Code {prozess.returncode}): {prozess.stdout[-500:]}")
    return prozess.stdout


def rohzeilen(pfad):
    """Cboe-Dateien tragen im Bestand trotz CSV-Inhalt die Endung .json."""
    with pfad.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        kopf = next(reader, None)
        if not kopf:
            raise ValueError(f"Leere Rohdatei {pfad}")
        zeilen = {}
        letzter = ""
        for row in reader:
            if len(row) != len(kopf):
                raise ValueError(f"Fehler in {pfad.name}, Zeile {reader.line_num}")
            tag = (dt.datetime.strptime(row[0], "%m/%d/%Y").date().isoformat()
                   if pfad.suffix == ".json" else datum(row[0]))
            if tag <= letzter:
                raise ValueError(f"{pfad.name} enthält doppelte oder unsortierte Daten bei {tag}")
            zeilen[tag] = row
            letzter = tag
        return kopf, zeilen


def sitzungen(bis, von=None):
    tag = max(ROHDATENSTART, dt.date.fromisoformat(von)) if von else ROHDATENSTART
    ende = dt.date.fromisoformat(bis)
    erwartet = set()
    while tag <= ende:
        if handelstag(tag):
            erwartet.add(tag.isoformat())
        tag += dt.timedelta(days=1)
    return erwartet


def rohkopie(quelle, ziel, bis, *, alt=None, von=None, pruefbis=None):
    """Stichtagskopie oder gezielter Austausch eines Intervalls im bisherigen Cache."""
    ziel.mkdir()
    erwartet = sitzungen(bis, von)
    for name in ROH:
        kopf, neu = rohzeilen(quelle / name)
        fehlt = erwartet.difference(neu)
        if fehlt:
            raise ValueError(f"{name}: {len(fehlt)} Handelstage fehlen, zuerst {min(fehlt)}")
        if name.startswith("kurs_"):
            anfang = von or ROHDATENSTART.isoformat()
            # Feiertage am Ende des verlangten Zeitraums liegen ggf. nach
            # der letzten abgeschlossenen Börsensitzung.
            extra = sorted(t for t in neu if anfang <= t <= (pruefbis or bis)
                           and t not in erwartet and not handelstag(dt.date.fromisoformat(t)))
            if extra:
                raise ValueError(f"{name}: unerwarteter Handelstag {extra[0]}")
        if alt:
            altkopf, daten = rohzeilen(alt / name)
            if altkopf != kopf:
                raise ValueError(f"Abweichende Kopfzeile in {name}")
            neu = {t: r for t, r in neu.items() if von <= t <= bis}
            if name == ROH[0] and any(von <= t <= bis and t not in neu for t in daten):
                raise ValueError("Externe Rohdaten verlieren Handelstage im Bestand")
            daten.update(neu)
        else:
            daten = {t: r for t, r in neu.items() if t <= bis}
        with (ziel / name).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(kopf)
            writer.writerows(daten[t] for t in sorted(daten))


def handelstage(inputs):
    return [t for t in rohzeilen(inputs / ROH[0])[1] if t >= START]


def laden(args, ziel, von):
    cache = args.daten / "inputs"
    quelle = args.inputs or (cache if cache.exists() else args.daten / ARCHIV / "inputs")
    bis = stichtag(dt.date.fromisoformat(args.bis) if args.bis else None).isoformat()
    if args.inputs and cache.exists() and not quelle.samefile(cache):
        extern = handelstage(quelle)
        if not extern or extern[-1] < von:
            raise ValueError("Keine passenden externen SPX-Tage")
        if args.offline and args.bis and extern[-1] < bis:
            raise ValueError(f"Externe Rohdaten enden vor {bis}")
        bis = min(bis, extern[-1])
        rohkopie(quelle, ziel, bis, alt=cache, von=von, pruefbis=args.bis)
    else:
        ziel.mkdir()
        if args.inputs or quelle.exists() or args.offline:
            for name in ROH:
                shutil.copyfile(quelle / name, ziel / name)
    info = {}
    if not args.offline:
        optionen = ["--bis", args.bis] if args.bis else []
        info = json.loads(aufruf("quellen", "--inputs", ziel, "--from", von, *optionen))
        bis = datum(info["bis"])
        if args.bis and bis > args.bis:
            raise ValueError("Quellen überschreiten den angeforderten Stichtag")
    tage = handelstage(ziel)
    fenster = [tag for tag in tage if tag <= bis]
    if not fenster or fenster[-1] < von:
        raise ValueError("Kein vollständiger SPX-Handelstag im angeforderten Zeitraum")
    if (info or args.bis) and fenster[-1] != bis:
        raise ValueError(f"Letzter Handelstag {bis} fehlt in kurs_GSPC.csv")
    return fenster, tage, info


def typ(spalte, signale):
    if spalte == "Datum" or (not signale and spalte in TEXT):
        return "TEXT"
    if signale or spalte in GANZ or "_Stimme" in spalte or spalte.endswith("_Richtung"):
        return "INTEGER"
    return "REAL"


def wert(s, art):
    if not s.strip():
        raise ValueError("Leerfeld")
    if art == "TEXT":
        return s
    if art == "INTEGER":
        return int(s)
    zahl = float(s.replace(",", "."))
    if not math.isfinite(zahl):
        raise ValueError(f"Nicht endlicher Wert {s!r}")
    return zahl


def einlesen(ordner, tabelle, tage):
    signale = tabelle == "signale"
    spalten = SIGNALE if signale else TAGE
    typen = [typ(k, signale) for k in spalten]
    daten = {}
    with (ordner / f"{tabelle}.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter=";", strict=True)
        if next(reader, None) != spalten:
            raise ValueError(f"Unerwartete Spalten in {tabelle}.csv")
        for row in reader:
            try:
                werte = tuple(wert(s, art) for s, art in zip(row, typen, strict=True))
                tag = datum(werte[0])
                if tag in daten:
                    raise ValueError(f"Doppelter Tag {tag}")
                if signale and not set(werte[1:]) <= {-1, 0, 1}:
                    raise ValueError(f"Ungültiges Signal am {tag}")
                if not signale:
                    o, h, l, c = werte[1:5]
                    if not 0 < l <= min(o, c) <= max(o, c) <= h:
                        raise ValueError(f"Ungültige Kurse am {tag}")
                daten[tag] = werte
            except ValueError as exc:
                raise ValueError(f"{tabelle}.csv Zeile {reader.line_num}: {exc}") from exc
    if list(daten) != tage:
        raise ValueError(f"{tabelle}.csv und SPX-Handelstage weichen ab")
    return daten


def berechnen(inputs, ausgabe, tage):
    ausgabe.mkdir()
    aufruf("indikatoren", "--inputs", inputs, "--output", ausgabe)
    return {t: einlesen(ausgabe, t, tage) for t in ("tage", "signale")}


def speichern(db, daten, termine):
    with db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        for tabelle, spalten in (("tage", TAGE), ("signale", SIGNALE)):
            signal = tabelle == "signale"
            definition = ["Datum TEXT NOT NULL PRIMARY KEY" +
                          (" REFERENCES tage(Datum)" if signal else "")]
            for k in spalten[1:]:
                check = f' CHECK ("{k}" IN (-1,0,1))' if signal else ""
                definition.append(f'"{k}" {typ(k, signal)} NOT NULL{check}')
            db.execute(f'CREATE TABLE IF NOT EXISTS {tabelle} ({",".join(definition)}) STRICT')
            platz = ",".join("?" for _ in spalten)
            update = ",".join(f'"{k}"=excluded."{k}"' for k in spalten[1:])
            sql = (f'INSERT INTO {tabelle} ({",".join(spalten)}) VALUES ({platz}) '
                   f'ON CONFLICT(Datum) DO UPDATE SET {update}')
            db.executemany(sql, (daten[tabelle][tag] for tag in termine))
        if (db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or db.execute("PRAGMA foreign_key_check").fetchone()
                or db.execute("SELECT Datum FROM tage EXCEPT SELECT Datum FROM signale").fetchone()):
            raise ValueError("SQLite-Integritätsprüfung fehlgeschlagen")
        return db.execute("SELECT COUNT(*) FROM tage").fetchone()[0]


def archivlinks(original, kopie):
    """Lokale Downloads aus der Berichtskopie erreichen, auch über report/spx.html."""
    inhalt = kopie.read_text(encoding="utf-8")
    namen = set(re.findall(r'href="([\w.-]+\.(?:csv|tsv|json|sqlite))"', inhalt))
    ziel = kopie.parent / "archiv"
    for name in sorted(namen):
        datei = original.parent / name
        if datei.is_file() and not datei.is_symlink():
            ziel.mkdir(exist_ok=True)
            (ziel / name).symlink_to(os.path.relpath(datei, ziel))
            inhalt = inhalt.replace(f'href="{name}"', f'href="archiv/{name}"')
        else:
            inhalt = inhalt.replace(f'href="{name}"', 'title="Archivdatei fehlt"')
    if namen:
        kopie.write_text(inhalt, encoding="utf-8")


def archivbericht(daten, ausgabe, bis):
    bericht = daten / ARCHIV / "SPX-Report.html"
    if bis < ARCHIV_ENDE or not bericht.is_file():
        return
    kopie = ausgabe / bericht.name
    shutil.copyfile(bericht, kopie)
    archivlinks(bericht, kopie)
    if daten == BASIS:
        (ausgabe / "spx.html").symlink_to(kopie.name)
    quelle = daten / "bestand/archiv/Freitagsvergleich/E02"
    if not any(quelle.glob("get_trade_log_*.json")) or not any(quelle.glob("get_equity_curve_*.json")):
        print("Hinweis: E02-Handelslog oder Kapitalkurve fehlt. "
              "Der Archivbericht bleibt ohne Zeitfenster.", file=sys.stderr)
        return
    ziel = ausgabe / "zeitfenster"
    aufruf("robustheit", "--quelle", quelle, "--output", ziel)
    for name in ("fenster.csv", "robustheit.csv", "Robustheit.md"):
        if not (ziel / name).stat().st_size:
            raise ValueError(f"{name} ist leer")
    aufruf("fensterbericht", "--csv", ziel / "fenster.csv", "--bericht", kopie)
    markdown = ziel / "report.md"
    aufruf("strategiebericht", "--csv", ziel / "fenster.csv", "--name", "SPY-365DTE",
           "--output", markdown)
    if markdown.is_symlink() or not markdown.is_file() or not markdown.read_bytes().strip():
        raise ValueError("report.md fehlt oder ist leer")


def erstellen(args, stand):
    ausgabe = stand / "aktuell"
    inputs = stand / "inputs"
    alt = args.daten / "spx.sqlite"
    with closing(sqlite3.connect(stand / "spx.sqlite")) as db:
        vorhanden = set()
        if alt.exists():
            with closing(sqlite3.connect(alt.as_uri() + "?mode=ro", uri=True)) as quelle:
                quelle.backup(db)
            vorhanden = {row[0] for row in db.execute("SELECT Datum FROM tage")}
        von = args.von or max(vorhanden, default=START)
        if args.bis and args.bis < von:
            raise ValueError("Für einen früheren Stichtag bitte auch --from vor oder am Stichtag angeben")
        fenster, tage, info = laden(args, inputs, von)
        bis = fenster[-1]
        if not vorhanden.issubset(tage):
            raise ValueError("Rohdaten decken den bisherigen SQLite-Bestand nicht ab")
        mit_update = [tag for tag in fenster if tag >= von]
        spaeter = sorted(tag for tag in vorhanden if tag > bis)
        with tempfile.TemporaryDirectory(dir=stand) as temp:
            schnitt = Path(temp) / "stichtag"
            rohkopie(inputs, schnitt, bis, pruefbis=args.bis)
            werte = berechnen(schnitt, ausgabe, fenster)
            aufruf("paare", "--inputs", schnitt, "--output", ausgabe)
            archivbericht(args.daten, ausgabe, bis)
            aufruf("auswertung", "--output", ausgabe)
            for name in BERICHTE:
                if not (ausgabe / name).stat().st_size:
                    raise ValueError(f"{name} ist leer")
            # Rekursive Indikatoren können sich nach dem korrigierten
            # Intervall ändern. Nur bereits gespeicherte Folgetage ersetzen.
            if spaeter:
                folge_inputs = Path(temp) / "folge_inputs"
                rohkopie(inputs, folge_inputs, spaeter[-1])
                folge = berechnen(folge_inputs, Path(temp) / "folge",
                                  [t for t in tage if t <= spaeter[-1]])
                for tabelle in werte:
                    if any(werte[tabelle][tag] != folge[tabelle][tag] for tag in fenster):
                        raise ValueError(f"Stichtagsabweichung bei {tabelle}")
                werte = folge
            gesamt = speichern(db, werte, mit_update + spaeter)
        bestand = vorhanden.union(mit_update)
        luecken = sorted(sitzungen(max(bestand), min(bestand)) - bestand)
    return {"von": von, "bis": bis, "tage": len(mit_update), "folgetage": len(spaeter),
            "luecken": luecken,
            "gesamt": gesamt, "datenbank": str(alt),
            "bericht": str((REPORT if args.daten == BASIS else args.daten / "aktuell") / "aktuell.html"),
            "quellen": info}


def berichtslinks(stand):
    """Nur verwaltete relative Links ändern, unbekannte Pfade nie überschreiben."""
    strategie = BASIS.parent / "strategy/spy-365dte"
    for ordner in (REPORT, strategie.parent, strategie):
        if ordner.is_symlink() or not ordner.is_dir():
            raise ValueError(f"Ungültiger Berichtsordner {ordner}")
    pfade = {REPORT / name: datei for name, datei in REPORT_LINKS.items()}
    pfade[strategie / "report.md"] = "zeitfenster/report.md"
    links = {}
    for link, datei in pfade.items():
        ziel = Path(os.path.relpath(BASIS / "aktuell" / datei, link.parent))
        benoetigt = (stand / "aktuell" / datei).exists()
        if link.is_symlink() and link.readlink() == ziel:
            if not benoetigt:
                links[link] = (ziel, False)
        elif benoetigt:
            if link.exists() or link.is_symlink():
                raise ValueError(f"Fremder Pfad {link}")
            links[link] = (ziel, True)
    return links


def aktualisieren(args):
    daten = args.daten.resolve()
    args.daten = daten
    daten.mkdir(parents=True, exist_ok=True)
    with (daten / ".aktualisierung.lock").open("a") as sperre:
        try:
            fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Eine andere Aktualisierung läuft bereits") from None
        zeiger = daten / ".stand"
        ordner = daten / ".staende"
        ordner.mkdir(exist_ok=True)
        if ordner.is_symlink() or (zeiger.is_symlink() and
                (not zeiger.is_dir() or zeiger.resolve().parent != ordner)):
            raise ValueError("Ungültiger Stand im Datenordner")
        if zeiger.exists() and not zeiger.is_symlink():
            raise ValueError(f"Fremder Pfad {zeiger}")
        for name in ZIELE:
            link = daten / name
            if link.is_symlink():
                if link.readlink() != Path(".stand") / name:
                    raise ValueError(f"Fremder Link {link}")
            elif link.exists():
                raise ValueError(f"{link} bereits anderweitig belegt. Separaten --daten Ordner wählen")
            if zeiger.exists() and not link.exists():
                raise ValueError(f"Unvollständiger Bestand: {link}")
        vorgaenger = zeiger.resolve()
        stand = Path(tempfile.mkdtemp(dir=ordner, prefix="lauf-"))
        neu, entfernt = {}, {}
        try:
            (stand / ".spx-stand").write_text(stand.name, encoding="utf-8")
            ergebnis = erstellen(args, stand)
            links = berichtslinks(stand) if daten == BASIS else {}
            for name in ZIELE:
                link = daten / name
                if not link.is_symlink():
                    links[link] = (Path(".stand") / name, True)
            for link, (ziel, anlegen) in links.items():
                if anlegen:
                    link.symlink_to(ziel)
                    neu[link] = ziel
                elif link.readlink() == ziel:
                    link.unlink()
                    entfernt[link] = ziel
            # Ein einziges rename für Rohdaten, Datenbank und Bericht zusammen.
            wechsel = stand / ".wechsel"
            wechsel.symlink_to(stand.relative_to(daten))
            os.replace(wechsel, zeiger)
        finally:
            if zeiger.resolve() != stand:
                for link, ziel in neu.items():
                    if link.is_symlink() and link.readlink() == ziel:
                        link.unlink()
                for link, ziel in entfernt.items():
                    if not link.is_symlink() and not link.exists():
                        link.symlink_to(ziel)
                shutil.rmtree(stand, ignore_errors=True)
        # Erst nach dem Wechsel und nur nachweislich eigene Stände löschen.
        try:
            for alt in ordner.glob("lauf-*"):
                marke = alt / ".spx-stand"
                if (alt not in {stand, vorgaenger} and not alt.is_symlink() and alt.is_dir()
                        and not marke.is_symlink() and marke.is_file()
                        and marke.read_bytes() == alt.name.encode("utf-8")):
                    shutil.rmtree(alt)
        except OSError as exc:
            print(f"Hinweis: Bereinigung alter Stände unvollständig: {exc}", file=sys.stderr)
        return ergebnis


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", "--von", dest="von", type=datum, metavar="JJJJ-MM-TT",
                        help="Ab diesem Tag ersetzen, sonst ab letztem DB-Tag oder 2007-01-01")
    parser.add_argument("--bis", "--to", type=datum, metavar="JJJJ-MM-TT",
                        help="Letzter gewünschter Handelstag (inklusive)")
    parser.add_argument("--daten", type=Path, default=BASIS, help="Datenordner (Standard: data/ neben den Skripten)")
    parser.add_argument("--inputs", type=Path, help="Externer Ordner mit 13 Rohdateien")
    parser.add_argument("--offline", action="store_true", help="Nur vorhandene Daten verwenden")
    args = parser.parse_args()
    if args.von and args.von < START:
        parser.error(f"--from frühestens {START}")
    try:
        ergebnis = aktualisieren(args)
    except (OSError, sqlite3.Error, csv.Error, ValueError, KeyError) as exc:
        sys.exit(f"Aktualisierung abgebrochen: {exc}")
    if ergebnis["luecken"]:
        fehlend = ergebnis["luecken"]
        print(f"Hinweis: SQLite enthält {len(fehlend)} fehlende Handelstage, "
              f"erster {fehlend[0]}, letzter {fehlend[-1]}. Mit --from gezielt ergänzen.",
              file=sys.stderr)
    print(json.dumps(ergebnis, ensure_ascii=False))


if __name__ == "__main__":
    main()
