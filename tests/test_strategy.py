"""SPY-365DTE – lokale End-to-End-Prüfung mit kleinem SQLite-Bestand."""
import csv
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from data import aktualisieren

strategie = import_module("strategy.spy-365dte.export")
KOPF = b"OPEN_DATETIME,CLOSE_DATETIME\n"
BEGINN = "2007-01-04"


def dateien(pfad):
    return {p.name: p.read_bytes() for p in pfad.iterdir()}


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ordner = Path(tmp.name)
        self.db = self.ordner / "SPX #1.sqlite"
        self.ziel = self.ordner / "csv"
        termine = sorted(aktualisieren.sitzungen("2007-01-10", "2007-01-01"))
        daten = {"tage": {}, "signale": {}}
        for tag in termine:
            t = dict.fromkeys(aktualisieren.TAGE, 1)
            t.update(Datum=tag, Phase_Schluss="Ruhig", Phase_vor_Open="Ruhig",
                     Close=1000, SMA7=1000, ATR5=12, ATR14=10, ATR50=10, ADX14_lokal=25,
                     VIX_T2=16, IBS=.5, ATR_Spur_Richtung=-1)
            if tag == BEGINN:
                t.update(Close=990, IBS=.1)
            if tag == "2007-01-08":
                t.update(IBS=.8)
            daten["tage"][tag] = list(t.values())
            daten["signale"][tag] = [tag] + [0] * (len(aktualisieren.SIGNALE) - 1)
        with closing(sqlite3.connect(self.db)) as db:
            aktualisieren.speichern(db, daten, termine)

    def aendern(self, sql):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(sql)

    def test_cli_wiederholbar_und_nur_lesend(self):
        zuvor = self.db.read_bytes()
        for ordner in ("csv", "kopie"):
            subprocess.run([sys.executable, "-B", strategie.__file__, "--db", self.db.name,
                            "--from", BEGINN, "--output", ordner],
                           cwd=self.ordner, check=True, capture_output=True)
        self.assertEqual(self.db.read_bytes(), zuvor)
        bestand = dateien(self.ziel)
        self.assertEqual(bestand, dateien(self.ordner / "kopie"))
        self.assertEqual(set(bestand), {"spy-365dte.csv", "offen.csv", "herkunft.json"})
        self.assertEqual(bestand["spy-365dte.csv"], KOPF + b"2007-01-05 10:00,2007-01-09 10:00\n")
        nachweis = json.loads(bestand["herkunft.json"])
        self.assertEqual(nachweis["stichtag"], "2007-01-10")
        self.assertEqual(nachweis["from"], BEGINN)
        self.assertNotIn(str(self.ordner), bestand["herkunft.json"].decode())
        for name in ("spy-365dte.csv", "offen.csv"):
            self.assertEqual(hashlib.sha256(bestand[name]).hexdigest(), nachweis["csv_sha256"][name])
        for pfad, digest in nachweis["code_sha256"].items():
            self.assertEqual(hashlib.sha256((strategie.PROJEKT / pfad).read_bytes()).hexdigest(), digest)

    def test_stichtag_ignoriert_folgetage(self):
        strategie.export(self.db, self.ziel, BEGINN, "2007-01-07")
        zuvor = dateien(self.ziel)
        self.aendern("DELETE FROM tage WHERE Datum > '2007-01-05'")
        strategie.export(self.db, self.ziel, BEGINN, "2007-01-07")
        self.assertEqual(zuvor, dateien(self.ziel))
        self.aendern("UPDATE tage SET RSI2=20 WHERE Datum='2007-01-03'")
        strategie.export(self.db, self.ziel, BEGINN, "2007-01-07")
        self.assertNotEqual(json.loads(zuvor["herkunft.json"])["tage_sha256"],
                            json.loads((self.ziel / "herkunft.json").read_bytes())["tage_sha256"])

    def test_keine_altposition_aber_neuer_einstieg_am_ersten_tag(self):
        self.assertEqual(strategie.export(self.db, self.ziel, "2007-01-05")["paare"], 1)
        n = strategie.export(self.db, self.ziel, "2007-01-08")
        self.assertEqual((n["paare"], n["offen_oder_ausstehend"]), (0, 0))

    def test_kein_kuenstlicher_termin(self):
        for bis, status, ein in [(BEGINN, "Einstieg ausstehend", ""),
                                 ("2007-01-05", "Offen", "2007-01-05 10:00"),
                                 ("2007-01-08", "Ausstieg ausstehend", "2007-01-05 10:00")]:
            with self.subTest(bis=bis):
                strategie.export(self.db, self.ziel, BEGINN, bis)
                self.assertEqual((self.ziel / "spy-365dte.csv").read_bytes(), KOPF)
                with (self.ziel / "offen.csv").open(encoding="utf-8") as f:
                    self.assertEqual(list(csv.reader(f))[1:], [["E02", "CSV01", BEGINN, ein, bis, status]])

    def test_unzulaessige_zeitraeume(self):
        for von, bis in [(BEGINN, "9999-12-31"), (BEGINN, "2007-01-11"), ("2007-01-06", "2007-01-07"),
                         ("2007-01-08", BEGINN), ("2007-01-03", BEGINN)]:
            with self.subTest(von=von, bis=bis), self.assertRaises(ValueError):
                strategie.export(self.db, self.ziel, von, bis)
        self.assertFalse(self.ziel.exists())

    def test_luecke_und_vorlauf(self):
        strategie.export(self.db, self.ziel, BEGINN)
        zuvor = dateien(self.ziel)
        for tag, meldung in [("2007-01-05", "2007-01-05"), ("2007-01-03", "Vorlauf")]:
            self.aendern(f"DELETE FROM tage WHERE Datum='{tag}'")
            with self.assertRaisesRegex(ValueError, meldung):
                strategie.export(self.db, self.ziel, "2007-01-09")
            self.assertEqual(zuvor, dateien(self.ziel))

    def test_gesperrter_export_und_schreibfehler(self):
        strategie.export(self.db, self.ziel, BEGINN)
        zuvor = dateien(self.ziel)
        fd = os.open(self.ziel, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                strategie.export(self.db, self.ziel, BEGINN, BEGINN)
        finally:
            os.close(fd)
        self.assertEqual(zuvor, dateien(self.ziel))
        original = Path.replace

        def abbrechen(quelle, ziel):
            if ziel == self.ziel / "offen.csv" and not quelle.parent.name.startswith(".vorher-"):
                raise OSError("Schreibfehler")
            return original(quelle, ziel)

        with patch.object(Path, "replace", abbrechen), self.assertRaisesRegex(OSError, "Schreibfehler"):
            strategie.export(self.db, self.ziel, BEGINN, BEGINN)
        self.assertEqual(zuvor, dateien(self.ziel))

    def test_sqlite_praezision_an_der_adx_grenze(self):
        self.aendern("UPDATE tage SET ADX14_lokal=25.00000001 WHERE Datum='2007-01-04'")
        strategie.export(self.db, self.ziel, BEGINN, BEGINN)
        self.assertIn("E02,CSV03", (self.ziel / "offen.csv").read_text())
        self.aendern("UPDATE tage SET ADX14_lokal=25.000000001 WHERE Datum='2007-01-04'")
        with self.assertRaisesRegex(ValueError, "Nachkommastellen"):
            strategie.export(self.db, self.ziel, BEGINN, BEGINN)

    def test_fehlende_datenbank_nicht_anlegen(self):
        db = self.ordner / "fehlt.sqlite"
        with self.assertRaises(FileNotFoundError):
            strategie.export(db, self.ziel)
        self.assertFalse(db.exists())


@unittest.skipUnless("SPY_REFERENZ_DB" in os.environ, "Historische Prüfung mit SPY_REFERENZ_DB")
class HistorieTest(unittest.TestCase):
    def test_bytegleich_mit_e02plan(self):
        with TemporaryDirectory() as tmp:
            n = strategie.export(Path(os.environ["SPY_REFERENZ_DB"]), Path(tmp), bis="2026-12-30")
            self.assertEqual((n["sitzungen"], n["paare"], n["offen_oder_ausstehend"]), (5030, 127, 0))
            csv_daten = (Path(tmp) / "spy-365dte.csv").read_bytes()
            self.assertEqual(hashlib.sha256(csv_daten).hexdigest(),
                             "9b476fd784d28d626795de6ebb900a42ec35e585efcdb43eb9fd659eeec6e18b")


if __name__ == "__main__":
    unittest.main()
