"""E02-Regressionsprüfungen und kleine künstliche Grenzfälle."""
import json
import os
import unittest
from datetime import date
from pathlib import Path

from report.fenster import Tag, Trade, alle, lade, simuliere

ARCHIV = Path(__file__).resolve().parents[1] / "data/bestand/archiv/Freitagsvergleich/E02"
QUELLE = Path(os.environ.get("E02_INPUTS", ARCHIV)).resolve()


@unittest.skipUnless(QUELLE.is_dir() or "E02_INPUTS" in os.environ,
                     "Für den Archivvergleich E02_INPUTS setzen")
class TestE02(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = alle(*lade(QUELLE))

    def test_vollzeitraum(self):
        r = self.rows[-1]
        self.assertEqual((r["einstiege"], r["gewinner"], r["verlierer"], r["haltetage"]),
                         (127, 85, 42, 725))
        self.assertEqual((r["netto_usd"], r["handelstage"], str(r["letzter_tag"])),
                         ("23179.00", 2512, "2026-12-30"))
        self.assertAlmostEqual(float(r["dd_pct"]), 1.4435030196347287, places=11)
        self.assertAlmostEqual(float(r["mar"]), 1.459342485203878, places=11)

    def test_verteilung(self):
        self.assertEqual(len({(r["start"], r["ende"]) for r in self.rows}), 550)
        self.assertEqual(sum(r["januar"] for r in self.rows), 55)
        self.assertEqual(sum(r["offen"] for r in self.rows), 128)
        self.assertEqual(sum(r["altposition"] for r in self.rows), 71)
        self.assertEqual(sum(r["sperrtage"] + r["blockiert"] for r in self.rows), 0)
        self.assertEqual(min(float(r["min_konto_vor_signal_usd"]) for r in self.rows), 98542)
        self.assertEqual(sum(float(r["mar"]) < 0 for r in self.rows), 14)

    def test_jahreswechsel(self):
        r, s = [r for r in self.rows if r["jahre"] == 1 and r["start"] in ("2023-01", "2024-01")]
        self.assertEqual((r["realisiert_usd"], r["offen_usd"], r["netto_usd"]),
                         ("-127.00", "2273.50", "2146.50"))
        self.assertEqual((s["altposition"], s["netto_usd"]), (1, "327.00"))

    def test_alle_gegen_verschobene_originalkurve(self):
        # Unabhängige Rechnung aus NLV-Niveaus ab dem ersten neuen Einstieg.
        # Das gilt hier, weil im E02-Datensatz kein Signal ausfällt.
        nlv = {}
        for file in sorted(QUELLE.glob("get_equity_curve_*.json")):
            for d, wert, vorher, *_ in json.loads(file.read_text())["points"]:
                nlv[d] = (wert, vorher)
        trades = json.loads((QUELLE / "get_trade_log_0.json").read_text())["trades"]
        for r in self.rows:
            einstiege = [t[0] for t in trades if r["start"] <= t[0][:7] <= r["ende"]]
            self.assertEqual(len(einstiege), r["einstiege"])
            basis = nlv[einstiege[0]][1]
            hoch = 100000
            dd = 0
            for d, (wert, _) in nlv.items():
                if einstiege[0] <= d <= str(r["letzter_tag"]):
                    konto = 100000 + wert - basis
                    hoch = max(hoch, konto)
                    dd = max(dd, 1-konto/hoch)
            self.assertEqual(float(r["netto_usd"]), konto-100000)
            self.assertAlmostEqual(float(r["dd_pct"]), 100*dd, places=10)
            cagr = (konto/100000)**(1/r["jahre"])-1
            self.assertAlmostEqual(float(r["cagr_pct"]), 100*cagr, places=10)
            self.assertAlmostEqual(float(r["mar"]), cagr/dd, places=10)


class TestGrenzen(unittest.TestCase):
    def test_kaufgrenze(self):
        tage = []
        for i, pnl in ((1, -2000), (3, -1), (5, 800)):
            a, b = date(2020, 1, i), date(2020, 1, i+1)
            t = Trade(a, b, pnl)
            tage.extend([Tag(a, pnl, t), Tag(b, 0, t)])
        r = simuliere(tage, 1, 100000, 98000)
        self.assertEqual((r["einstiege"], r["blockiert"], r["sperrtage"]), (2, 1, 2))
        self.assertEqual((r["netto_usd"], r["dd_pct"]), ("-2001.00", "2.001000000000"))

    def test_kein_drawdown(self):
        a, b = date(2020, 1, 2), date(2020, 1, 3)
        t = Trade(a, b, 100)
        r = simuliere([Tag(a, 100, t), Tag(b, 0, t)], 1, 100000, 98000)
        self.assertEqual(r["mar"], "")

    def test_anderer_zeitraum(self):
        tage = [Tag(date(2020+i//12, 1+i%12, 1), 0, None) for i in range(3, 135)]
        rows = alle(tage, 50000, 49000)
        self.assertEqual((len(rows), rows[-1]["jahre"], rows[-1]["januar"]), (671, 11, 0))


if __name__ == "__main__":
    unittest.main()
