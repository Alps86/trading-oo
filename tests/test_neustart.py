"""E02-CLI gegen die ursprünglichen Trades und die beiden belegten Zusatzpfade."""
import csv
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from report.fenster import Tag, Trade, alle, basis, e02_signale, lauf, simuliere

ROOT = Path(__file__).resolve().parents[1]
ARCHIV = ROOT / "data/bestand/archiv/Freitagsvergleich/E02"
QUELLE = Path(os.environ.get("E02_INPUTS", ARCHIV)).resolve()


class TestBelegung(unittest.TestCase):
    def test_schlusstag_und_offener_zusatztrade(self):
        a, b, c = [date(2022, 1, i) for i in (3, 4, 5)]
        alt = Trade(a, b, D(10))
        neu = Trade(b, c, D(-20))
        tage = [Tag(a, D(2), alt), Tag(b, D(8), alt), Tag(c, D(0), None)]
        signale = {a: {a: tage[0], b: tage[1]}, b: {b: Tag(b, D(-30), neu), c: Tag(c, D(10), neu)}}
        voll = simuliere(tage, 1, 100000, 98000, signale)
        self.assertEqual((voll["netto_usd"], voll["zusatztrades"]), ("10.00", 0))
        offen = simuliere(tage[1:2], 1, 100000, 98000, signale)
        self.assertEqual((offen["altposition"], offen["zusatztrades"], offen["offen_usd"]),
                         (1, 1, "-30.00"))
        ende = simuliere(tage[1:], 1, 100000, 98000, signale)
        self.assertEqual((ende["netto_usd"], ende["dd_pct"]), ("-20.00", "0.030000000000"))


@unittest.skipUnless(QUELLE.is_dir() or "E02_INPUTS" in os.environ,
                     "Für E02 mit Geschwisterordnern E02_INPUTS setzen")
class TestNeustart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lauf = lauf(QUELLE)
        cls.signale = e02_signale(QUELLE, cls.lauf)

    def test_tageswerte(self):
        self.assertEqual(len(self.signale), 129)
        for tag, pnl in ((date(2019, 6, 3), ["-0.5", "97.5"]),
                         (date(2024, 4, 5), ["161.5", "-21.5"])):
            self.assertEqual([t.pnl for t in self.signale[tag].values()], list(map(D, pnl)))

    def test_keine_stille_ersatzrechnung(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                e02_signale(Path(tmp) / "E02", self.lauf)

    def test_geaenderte_kosten_oder_daten(self):
        with tempfile.TemporaryDirectory() as tmp:
            ziel = Path(tmp) / "E02"
            plan = ziel.parent / "E02Plan"
            plan.mkdir()
            for name in ("SHA256SUMS", "Eingaben.sha256", "E02.csv"):
                shutil.copyfile(QUELLE.parent / "E02Plan" / name, plan / name)
            daten = lauf(QUELLE)
            daten.parameter["entrySlippage"] = D("0")
            with self.assertRaisesRegex(ValueError, "Kosten"):
                e02_signale(ziel, daten)
            with (plan / "E02.csv").open("a") as f:
                f.write("x")
            with self.assertRaisesRegex(ValueError, "Prüfsumme"):
                e02_signale(ziel, self.lauf)

    def test_cli_alle_fenster(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, ROOT / "report/fenster.py", "--quelle", QUELLE,
                            "--output", tmp], check=True)
            with (Path(tmp) / "fenster.csv").open(encoding="utf-8") as f:
                neu = list(csv.DictReader(f))
        self.assertEqual(len(neu), 550)
        self.assertEqual(sum(int(r["zusatztrades"]) for r in neu), 19)
        for r, alt in zip(neu, alle(*basis(self.lauf)), strict=True):
            self.assertEqual(r["methode"], "E02-Signalneustart")
            self.assertEqual((r["start"], r["ende"], r["altposition"]),
                             (alt["start"], alt["ende"], str(alt["altposition"])))
            plus = 97 if r["start"] == "2019-06" else 140 if "2023-12" <= r["start"] <= "2024-04" else 0
            self.assertEqual(int(r["zusatztrades"]), int(bool(plus)))
            self.assertEqual(D(r["netto_usd"]), D(alt["netto_usd"]) + plus)
            self.assertEqual(int(r["einstiege"]), alt["einstiege"] + bool(plus))
            if not plus:
                for k, v in alt.items():
                    if k != "methode":
                        self.assertEqual(r[k], str(v), (k, r["start"], r["ende"]))


if __name__ == "__main__":
    unittest.main()
