"""Lokale Tests ohne OO-Zugang oder bestehende Backtests."""
import csv
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from report import robustheit as rb


def raster(monatszahl, beginn=0):
    def monat(i):
        j, m = divmod(i + beginn, 12)
        return f"{2000 + j}-{m + 1:02d}"

    for jahre in range(1, monatszahl // 12 + 1):
        for i in range(monatszahl - 12 * jahre + 1):
            start, ende = monat(i), monat(i + 12 * jahre - 1)
            yield dict(start=start, ende=ende, jahre=jahre, januar=int(start.endswith("-01")),
                       erster_tag=start + "-02", letzter_tag=ende + "-28", cagr_pct=1,
                       dd_pct=1, mar=1, offen=0, blockiert=0)


class TestRobustheit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.csv = Path(tmp.name) / "simulation.csv"
        self.ziel = Path(tmp.name) / "neu"

    def schreibe(self, zeilen, extra=()):
        with self.csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=[*rb.PFLICHT, *extra])
            writer.writeheader()
            writer.writerows(zeilen)

    def daten(self, zeilen):
        self.schreibe(zeilen)
        return rb.auswerten(rb.lade(self.csv))

    def test_zehn_jahre_in_beiden_rastern(self):
        daten = self.daten(reversed(list(raster(120))))
        self.assertEqual(len(daten), 20)
        self.assertEqual([r["fenster"] for r in daten[:10]], list(range(10, 0, -1)))
        self.assertEqual([r["fenster"] for r in daten[10:]], list(range(109, 0, -12)))
        self.assertEqual(daten[-1]["min_von"], date(2000, 1, 2))

    def test_mehr_als_zehn_jahre(self):
        daten = self.daten(raster(132))
        self.assertEqual([daten[9]["fenster"], daten[-1]["fenster"]], [2, 13])

    def test_monatsstart_ausserhalb_januar_und_fehlende_laufzeiten(self):
        daten = self.daten(raster(12, beginn=2))
        self.assertEqual(daten[0]["fenster"], 0)
        self.assertIsNone(daten[0]["verlust_pct"])
        self.assertEqual(daten[10]["fenster"], 1)
        self.assertIsNone(daten[11]["mar_median"])

    def test_strikte_grenzen_offene_positionen_und_undefinierte_werte(self):
        zeilen = list(raster(16))
        for w, x in zip(zeilen, [1, 2, None, -1, 3], strict=True):
            w.update(mar=x, cagr_pct=x if x is not None else 0, dd_pct=int(x is not None))
        zeilen[0].update(offen=2, blockiert=3)
        r = self.daten(zeilen)[10]
        self.assertEqual((r["mar_definiert"], r["mar_undefiniert"]), (4, 1))
        self.assertEqual((r["mar_median"], r["mar_min"], r["mar_max"]), (D("1.5"), -1, 3))
        self.assertEqual((r["min_von"], r["min_bis"]), (date(2000, 4, 2), date(2001, 3, 28)))
        self.assertEqual((r["verlust_pct"], r["mar_gt1_pct"], r["mar_gt2_pct"]), (20, 50, 25))
        self.assertEqual((r["offen_fenster"], r["offen_trades"]), (1, 2))
        self.assertEqual((r["blockiert_fenster"], r["blockierte_eintritte"]), (1, 3))

    def test_sprung_nicht_ueber_undefinierte_werte(self):
        zeilen = list(raster(14))
        zeilen[1].update(dd_pct=0, mar="")
        zeilen[2].update(mar=4, cagr_pct=4)
        self.assertIsNone(self.daten(zeilen)[10]["mar_sprung_max"])

    def test_nur_undefinierte_werte(self):
        zeilen = list(raster(12))
        zeilen[0].update(cagr_pct=0, dd_pct=0, mar="")
        r = self.daten(zeilen)[0]
        self.assertEqual((r["mar_undefiniert"], r["verlust_pct"]), (1, 0))
        for feld in ("bestes_jahr", "mar_min", "min_von", "mar_median", "mar_gt1_pct"):
            self.assertIsNone(r[feld])

    def test_konzentration_schliesst_verluste_nur_im_nenner_aus(self):
        zeilen = list(raster(36))
        zeilen[12].update(mar=3, cagr_pct=3)
        zeilen[24].update(mar=-2, cagr_pct=-2, dd_pct=1)
        r = self.daten(zeilen)[0]
        self.assertEqual(r["bestes_jahr"], 2001)
        self.assertEqual(r["anteil_positive_jahresrenditen_pct"], 75)
        self.assertEqual(r["summe_ohne_bestes_jahr_pp"], -1)
        self.assertEqual((r["mar_sprung_max"], r["sprung_zu"]), (5, date(2002, 1, 2)))

    def test_luecke_und_duplikat_ohne_teilausgabe(self):
        zeilen = list(raster(24))
        for fehler in [[], zeilen[:1] + zeilen[2:], zeilen + zeilen[:1]]:
            self.schreibe(fehler)
            with self.assertRaises(ValueError):
                rb.ausgabe(None, self.csv, self.ziel)
            self.assertFalse(self.ziel.exists())

    def test_ungueltige_werte(self):
        for feld, wert in [("mar", ""), ("mar", "NaN"), ("mar", 2), ("dd_pct", -1),
                           ("dd_pct", 0), ("cagr_pct", "inf"), ("januar", 0),
                           ("blockiert", -1), ("offen", "1.5"), ("jahre", 2),
                           ("start", "2000-02"), ("letzter_tag", "2001-01-03")]:
            with self.subTest(feld=feld, wert=wert), self.assertRaises(ValueError):
                self.daten([{**next(raster(12)), feld: wert}])

    def test_zusatztrades_und_methode(self):
        for methode, n, hinweis in [("Fester Tradepfad", 0, "nicht neu ausgewählt"),
                                    ("E02-Signalneustart", 2, "1 von 2 Fenstern")]:
            zeilen = list(raster(13))
            for i, w in enumerate(zeilen):
                w.update(methode=methode, zusatztrades=n if i == 0 else 0)
            self.schreibe(zeilen, ("methode", "zusatztrades"))
            fenster = rb.lade(self.csv)
            daten = rb.auswerten(fenster)
            text = rb.bericht(daten, fenster, True, "test")
            self.assertIn(hinweis, text)
            self.assertEqual("Zusatztrades" in text, n > 0)
            self.assertEqual("zusatztrades" in daten[0], n > 0)
            if n:
                self.assertEqual([(r["zusatz_fenster"], r["zusatztrades"])
                                  for r in (daten[0], daten[10], daten[11])], [(1, 2), (1, 2), (0, 0)])

    def test_ungueltige_zusatztrades_und_methodenmix(self):
        for n in (-1, 2, "", "0.5"):
            self.schreibe([dict(next(raster(12)), zusatztrades=n, einstiege=1)], ("zusatztrades", "einstiege"))
            with self.assertRaises(ValueError):
                rb.lade(self.csv)
        self.schreibe([dict(w, methode=str(i)) for i, w in enumerate(raster(13))], ("methode",))
        with self.assertRaises(ValueError):
            rb.lade(self.csv)

    def test_cli_mit_kopie_und_schutz_vor_ueberschreiben(self):
        self.schreibe(raster(12))
        self.ziel.mkdir()
        cmd = [sys.executable, rb.__file__, "--csv", self.csv, "--output", self.ziel]
        subprocess.run(cmd, check=True)
        self.assertEqual({p.name for p in self.ziel.iterdir()},
                         {"fenster.csv", "robustheit.csv", "Robustheit.md"})
        self.assertEqual((self.ziel / "fenster.csv").read_bytes(), self.csv.read_bytes())
        text = (self.ziel / "Robustheit.md").read_text()
        self.assertIn("Externe Fenstersimulation", text)
        self.assertIn("nicht nachgewiesen", text)
        self.assertNotIn("Zusatztrades", text)
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
