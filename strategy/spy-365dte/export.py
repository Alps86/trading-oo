#!/usr/bin/env python3
"""SPY-365DTE – vollständige Option-Omega-Termine aus lokalen SPX-Tagesdaten."""
import argparse
import csv
import fcntl
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parents[1]
if __package__:
    from . import paare
else:
    sys.path.insert(0, str(PROJEKT))
    import paare
from data import aktualisieren, quellen

NAME = "spy-365dte.csv"
MODELL = "E02"
VORLAUF = "2007-01-03"


def lesen(db, von, bis):
    """Prüfe die vollständige Historie bis zum Stichtag in einer Leseabfrage."""
    if von <= VORLAUF or (bis and bis < von):
        raise ValueError(f"--from muss nach {VORLAUF} und spätestens an --bis liegen")
    ende = quellen.stichtag(date.fromisoformat(bis) if bis else None).isoformat()
    if bis and ende < bis and quellen.handelstag(date.fromisoformat(bis)):
        raise ValueError(f"Sitzung am {bis} noch nicht abgeschlossen")
    tage = []
    digest = hashlib.sha256()
    with closing(sqlite3.connect(db.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as con:
        cursor = con.execute("SELECT * FROM tage WHERE Datum BETWEEN ? AND ? ORDER BY Datum",
                             (VORLAUF, ende))
        spalten = [feld[0] for feld in cursor.description]
        if spalten != aktualisieren.TAGE:
            raise ValueError("Tabelle tage entspricht nicht dem erwarteten Schema mit 107 Feldern")
        for zeile in cursor:
            tag = dict(zip(spalten, zeile))
            if any(x is None or (isinstance(x, float) and round(x, 8) != x) for x in zeile):
                raise ValueError(f"{tag['Datum']}: fehlende Daten oder mehr als acht Nachkommastellen")
            daten = json.dumps(tag, ensure_ascii=False, allow_nan=False, sort_keys=True,
                               separators=(",", ":"))
            digest.update((daten + "\n").encode())
            tage.append(tag)
    if not tage or tage[0]["Datum"] != VORLAUF:
        raise ValueError(f"Vollständiger Vorlauf ab {VORLAUF} erforderlich")
    if not bis:
        ende = tage[-1]["Datum"]
    erwartet = aktualisieren.sitzungen(ende, VORLAUF)
    ist = {tag["Datum"] for tag in tage}
    if erwartet != ist:
        raise ValueError(f"Fehlender oder unerwarteter Handelstag: {min(erwartet ^ ist)}")
    if tage[-1]["Datum"] < von:
        raise ValueError("Keine abgeschlossene Sitzung im gewählten Zeitraum")
    return tage, digest.hexdigest()


def schreiben(pfad, kopf, zeilen):
    with pfad.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(kopf)
        writer.writerows(zeilen)
    return hashlib.sha256(pfad.read_bytes()).hexdigest()


def veroeffentlichen(db, ort, ziel):
    """Sperre konkurrierende Schreiber. Nur ein kompletter Satz erhält ein Manifest."""
    dateien = (NAME, "offen.csv", "herkunft.json")
    fd = os.open(ziel, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for datei in dateien:
            pfad = ziel / datei
            if pfad.is_symlink() or (pfad.exists() and (not pfad.is_file() or pfad.samefile(db))):
                raise ValueError(f"Unzulässiges Ausgabeziel: {pfad}")
        alt = Path(mkdtemp(prefix=".vorher-", dir=ziel))
        ersetzt = []
        try:
            for name in reversed(dateien):
                if (ziel / name).exists():
                    (ziel / name).replace(alt / name)
            for name in dateien:
                ersetzt.append(name)
                (ort / name).replace(ziel / name)
        except BaseException:
            for name in reversed(ersetzt):
                (ziel / name).unlink(missing_ok=True)
            for name in dateien:
                if (alt / name).exists():
                    (alt / name).replace(ziel / name)
            alt.rmdir()
            raise
        for pfad in alt.iterdir():
            pfad.unlink()
        alt.rmdir()
    finally:
        os.close(fd)


def export(db, ziel, von=paare.START, bis=None):
    tage, digest = lesen(db, von, bis)
    modelle, offen = paare.berechnen(tage, start=von)
    paare_oo = [(p.einstieg.termin + " 10:00", p.termin_aus + " 10:00") for p in modelle[MODELL]]
    offen = [zeile for zeile in offen if zeile[0] == MODELL]
    code = [Path(p).resolve() for p in (__file__, paare.__file__, aktualisieren.__file__, quellen.__file__)]
    nachweis = {
        "strategie": "SPY-365DTE", "modell": MODELL, "from": von, "bis": bis,
        "stichtag": tage[-1]["Datum"], "zeitzone": quellen.NY.key,
        "vorlauf_ab": VORLAUF, "sitzungen": len(tage), "tage_sha256": digest,
        "paare": len(paare_oo), "offen_oder_ausstehend": len(offen),
        "code_sha256": {p.relative_to(PROJEKT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in code},
    }
    ziel.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ziel) as tmp:
        ort = Path(tmp)
        nachweis["csv_sha256"] = {
            NAME: schreiben(ort / NAME, ("OPEN_DATETIME", "CLOSE_DATETIME"), paare_oo),
            "offen.csv": schreiben(ort / "offen.csv", ("Modell", "Quelle", "Signal_Ein",
                                  "OPEN_DATETIME", "Stichtag", "Status"), offen),
        }
        (ort / "herkunft.json").write_text(
            json.dumps(nachweis, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        veroeffentlichen(db, ort, ziel)
    return nachweis


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="von", default=paare.START, type=aktualisieren.datum,
                        help="Frühester Einstieg, inklusive (Standard 2017-01-01)")
    parser.add_argument("--bis", type=aktualisieren.datum,
                        help="Enddatum inklusive (Standard letzte gespeicherte abgeschlossene Sitzung)")
    parser.add_argument("--db", type=Path, default=PROJEKT / "data/spx.sqlite")
    parser.add_argument("--output", type=Path, default=ORDNER / "csv")
    args = parser.parse_args()
    try:
        ergebnis = export(args.db, args.output, args.von, args.bis)
    except (OSError, sqlite3.Error, ValueError, ArithmeticError, csv.Error) as exc:
        parser.error(str(exc))
    print(f"{ergebnis['stichtag']} | {ergebnis['paare']} Paare | "
          f"{ergebnis['offen_oder_ausstehend']} offen oder ausstehend | {args.output / NAME}")


if __name__ == "__main__":
    main()
