"""Lokale Tests ohne Abrufe. Bestandsvergleich mit Archiv oder SPX_TEST_INPUTS."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from data import indikatoren as ind

DATA = Path(__file__).resolve().parents[1] / "data"
ARCHIV = DATA / "bestand/archiv/ZehnJahre/SPXSwing/inputs"
INPUTS = Path(os.environ.get("SPX_TEST_INPUTS", ARCHIV)).resolve()
FILES = [f"kurs_{s}.csv" for s in ("GSPC", "SPY", *ind.SEKTOREN)] + ["SPX_CBOE.json", "VIX.json"]
# Ermittelt mit der archivierten Fassung daten20.py, keine Referenz aus dem Prüfling.
HASHES = {
    "tage.csv": "dc9abf25fdfed3b11e3c2c086d096f66216cbc734a042452085b77f7a04fa914",
    "signale.csv": "5dc85353aede0e18c453ea362be80fd380d40e2056a23087b59109a2342a0bc4",
    "abweichungen.csv": "2e33d8f5d234a8a7e0f6bdf0a9203757b5f26b64c23127df85682d07f93ea97f",
}
FULL = "1d5c9754b4420adba95b16d7bb140d739f6796094748fefc7a6d67dfedbe0af5"


def kurse(tag, price, cboe):
    usa = tag.strftime("%m/%d/%Y")
    ohlc = f"{price-1},{price+2},{price-2},{price}"
    return [f"{tag},{ohlc},1000"] * 11 + [f"{usa},{cboe}", f"{usa},18,20,16,19"]


def cli(pfad):
    return subprocess.run(
        [sys.executable, "-B", str(DATA / "indikatoren.py"), "--inputs", "in", "--output", "out"],
        cwd=pfad, capture_output=True, text=True, check=False,
    )


class Basis(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pfad = Path(temp.name)
        self.quelle = self.pfad / "in"
        self.quelle.mkdir()
        self.ziel = self.pfad / "out"


class Synthetisch(Basis):
    def setUp(self):
        super().setUp()
        # Künstlicher Werktagskalender, keine historischen Kurse.
        rows = [[",".join(ind.KURS)] * 11 + [",".join(ind.SPX), ",".join(ind.VIX)]]
        tag = dt.date(2003, 1, 2)
        while tag <= dt.date(2007, 1, 4):
            if tag.weekday() < 5:
                price = 100 + len(rows) / 10
                rows.append(kurse(tag, price, price+.01))
            tag += dt.timedelta(days=1)
        for name, spalte in zip(FILES, zip(*rows)):
            (self.quelle / name).write_text("\n".join(spalte)+"\n")

    def test_kurzlauf_und_fremdes_arbeitsverzeichnis(self):
        cmd = cli(self.pfad)
        self.assertEqual(cmd.returncode, 0, cmd.stderr)
        raw, sigs = ind.berechnen(self.quelle)
        self.assertEqual(len(raw), 4)
        self.assertEqual(len(raw[-1]), 107)
        self.assertEqual(len(sigs[raw[-1]["Datum"]]), 30)
        self.assertEqual(raw[-1]["Close"], raw[-1]["Close_Quelle"])
        self.assertEqual(raw[-1]["Sektorbreite"], 9)
        self.assertAlmostEqual(raw[-1]["SMA7"], raw[-1]["Close"]-.3)
        self.assertEqual(raw[-1]["Phase_vor_Open"], raw[-2]["Phase_Schluss"])
        self.assertEqual(set(HASHES), {p.name for p in self.ziel.iterdir()})

    def test_ungueltige_reihen(self):
        for name, fehler in [
            ("kurs_XLK.csv", lambda x: x[:-1]),
            ("kurs_SPY.csv", lambda x: x + [x[-1]]),
            ("kurs_GSPC.csv", lambda x: x[:1] + x[2:]),
            ("kurs_XLF.csv", lambda x: x[:-1] + ["2007-01-04,1,1,2,1,100"]),
            ("kurs_SPY.csv", lambda x: x[:-1] + ["2007-01-04,1,1,1,1,0"]),
            ("VIX.json", lambda x: x[:-1] + ["01/04/2007,9,10,8,NaN"]),
            ("SPX_CBOE.json", lambda x: x[:-1] + ["01/04/2007,inf"]),
            ("SPX_CBOE.json", lambda x: x[:-1] + ["01/04/2007,"]),
            ("kurs_XLY.csv", lambda x: ["falscher Kopf"] + x[1:]),
        ]:
            with self.subTest(datei=name):
                path = self.quelle / name
                original = path.read_text()
                path.write_text("\n".join(fehler(original.splitlines()))+"\n")
                with self.assertRaises(ValueError):
                    ind.berechnen(self.quelle)
                path.write_text(original)

    def test_fehler_laesst_ausgaben_unveraendert(self):
        self.ziel.mkdir()
        datei = self.ziel / "tage.csv"
        datei.write_text("alt")
        (self.quelle / "VIX.json").unlink()
        cmd = cli(self.pfad)
        self.assertNotEqual(cmd.returncode, 0)
        self.assertIn("VIX.json", cmd.stderr)
        self.assertEqual(datei.read_text(), "alt")
        self.assertEqual(list(self.ziel.iterdir()), [datei])


@unittest.skipUnless(INPUTS.is_dir() or "SPX_TEST_INPUTS" in os.environ,
                     "Für den Vollvergleich SPX_TEST_INPUTS auf den historischen Rohdatenordner setzen")
class Bestand(Basis):
    def setUp(self):
        super().setUp()
        for name in FILES:
            shutil.copyfile(INPUTS / name, self.quelle / name)

    def test_alle_ausgabebytes(self):
        cmd = cli(self.pfad)
        self.assertEqual(cmd.returncode, 0, cmd.stderr)
        for name, digest in HASHES.items():
            with self.subTest(datei=name):
                self.assertEqual(hashlib.sha256((self.ziel / name).read_bytes()).hexdigest(), digest)

    def test_vollpraezision_und_zukunft(self):
        raw, sigs = ind.berechnen(self.quelle)
        self.assertEqual(len(raw), 5031)
        self.assertEqual(set(ind.PHASEN), {r["Phase_Schluss"] for r in raw})
        self.assertEqual([r["Phase_Schluss"] for r in raw[:-1]], [r["Phase_vor_Open"] for r in raw[1:]])
        enc = json.dumps(raw, separators=(",", ":"), ensure_ascii=False).encode()
        self.assertEqual(hashlib.sha256(enc).hexdigest(), FULL)

        # Neue synthetische Kurse, vom Yahoo-Schluss abweichender Cboe-Schluss.
        for name, row in zip(FILES, kurse(dt.date(2027, 1, 4), 7200, 7201.25)):
            with (self.quelle / name).open("a") as f:
                f.write(row+"\n")
        neu, flags = ind.berechnen(self.quelle)
        self.assertEqual(len(neu), 5032)
        self.assertTrue(all(x == y for x, y in zip(neu, raw)))
        self.assertTrue(all(flags[t] == v for t, v in sigs.items()))
        self.assertEqual(neu[-1]["Datum"], "2027-01-04")
        self.assertEqual(neu[-1]["Block"], "Fortschreibung")
        self.assertEqual(neu[-1]["Close"], 7201.25)
        self.assertEqual(neu[-1]["Close_Quelle"], 7200)
        self.assertEqual(neu[-1]["Phase_vor_Open"], raw[-1]["Phase_Schluss"])
        self.assertAlmostEqual(neu[-1]["SMA7"], (7201.25+sum(r["Close"] for r in raw[-6:]))/7)
        self.assertEqual(len(flags["2027-01-04"]), 30)

        path = self.quelle / "SPX_CBOE.json"
        original = path.read_text()
        for fehler, erwartung in [(7203, "außerhalb"), (7999, "0,1 %")]:
            path.write_text(original.replace("01/04/2027,7201.25", f"01/04/2027,{fehler}"))
            with self.assertRaisesRegex(ValueError, erwartung):
                ind.berechnen(self.quelle)


if __name__ == "__main__":
    unittest.main()
