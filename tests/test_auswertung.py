"""Lokale Rechentests ohne Marktdaten oder Netz."""

import csv
from contextlib import redirect_stderr
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from report import auswertung as a


def day(iso, opening, close, signal):
    return a.Day(date.fromisoformat(iso), opening, close, (signal,) * 30)


def fixture(path, days):
    fields = sorted(a.REQUIRED) + [f"Wert{i}" for i in range(107 - len(a.REQUIRED))]
    with (path / "tage.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for d in days:
            row = dict.fromkeys(fields, "10,42")
            row.update(Datum=d.when, Open=d.opening, Close=d.close,
                       Low=min(d.opening, d.close), High=max(d.opening, d.close),
                       Phase_Schluss="Ruhig <Test>", Phase_vor_Open="Stress")
            writer.writerow(row)
    with (path / "signale.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Datum", *a.NAMES])
        writer.writerows([d.when, *d.signals] for d in days)


class Simulation(unittest.TestCase):
    def test_next_open_and_unrealized_drawdown(self):
        days = [day("2020-01-02", 75, 100, 1),
                day("2020-01-03", 105, 110, 1),
                day("2020-01-06", 120, 90, 0)]
        result, months = a.run(days, 0)
        fee = 990 * 105 * .0002
        high = 100000 + 990 * 5 - fee
        end = 100000 - 990 * 15 - fee
        self.assertAlmostEqual(result["Kosten"], fee)
        self.assertEqual(result["Offen"], 990)
        self.assertEqual(result["Abschluesse"], 0)
        self.assertIsNone(result["Treffer_pct"])
        self.assertAlmostEqual(result["DD_pct"], 100 * (1 - end / high))
        self.assertAlmostEqual(months[2020, 1], end)
        self.assertIsNone(result["CAGR_pct"])
        self.assertIsNone(result["MAR"])

    def test_reversal_pays_both_sides_and_sizes_before_gap(self):
        days = [day("2020-01-02", 100, 100, 1),
                day("2020-01-03", 100, 100, -1),
                day("2020-01-06", 101, 100, 0),
                day("2020-01-07", 101, 90, 1)]
        result, _ = a.run(days, 0)
        fees = .0002 * (990 * (100 + 101) + 989 * (101 + 101))
        self.assertAlmostEqual(result["Kosten"], fees)
        self.assertAlmostEqual(result["Endwert"], 100000 + 990 - fees)
        self.assertEqual(result["Einstiege"], result["Abschluesse"])
        self.assertEqual(result["Abschluesse"], 2)
        self.assertEqual(result["Treffer_pct"], 50)
        self.assertEqual(result["Offen"], 0)

    def test_benchmark_and_months(self):
        days = [day("2016-01-04", 80, 100, 0),
                day("2016-02-01", 100, 80, 0),
                day("2016-12-30", 80, 110, 0)]
        result, months = a.run(days)
        self.assertAlmostEqual(result["CAGR_pct"], 10)
        self.assertAlmostEqual(result["DD_pct"], 20)
        self.assertAlmostEqual(result["MAR"], .5)
        self.assertEqual(result["Kosten"], 0)
        heat = a.heatmap(months)
        for pct in ("-20,0", "37,5", "10,0"):
            self.assertIn(f">{pct}</td>", heat)
        self.assertIsNone(a.run(days, 0)[0]["MAR"])

    def test_reset_between_blocks_but_not_in_total(self):
        days = [day("2016-12-30", 100, 100, 1),
                day("2017-01-03", 100, 105, -1),
                day("2027-01-04", 107, 100, 1)]
        periods, _ = a.analyse(days)
        self.assertEqual(len(periods), 4)
        for label, rows in periods.items():
            self.assertEqual(len(rows), 31)
            r = next(row for row in rows if row["Signal"] == "RSI2")
            self.assertEqual(r["Einstiege"], 2 if label == "Gesamt" else 0)
            spx = next(row for row in rows if row["Signal"] == "SPX")
            expected = {"Gesamt": 0, "2007–2016": 0, "2017–2026": 5,
                        "ab 2027": 100 * (100 / 105 - 1)}
            self.assertAlmostEqual(spx["Rendite_pct"], expected[label])

    def test_prior_close_and_first_month(self):
        days = [day("2007-01-03", 105, 100, 1), day("2007-12-31", 100, 80, 1),
                day("2017-01-03", 81, 120, 0), day("2026-12-31", 120, 120, 1)]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "aktuell"
            path.mkdir()
            fixture(path, days)
            inputs = path.parent / "inputs"
            inputs.mkdir()
            (inputs / "kurs_GSPC.csv").write_text(
                "Date,Close\n2006-12-28,90\n2006-12-29,125.000048\n"
                "2007-01-03,100\n2007-12-31,82\n2017-01-03,120\n", encoding="utf-8-sig")
            a.export(path)
            page = (path / "aktuell.html").read_text(encoding="utf-8")
            self.assertIn("vorherigen Schlusskurs von 125,00", page)
            self.assertIn(">-20,0</td>", page)
            with (path / "backtests.csv").open(encoding="utf-8-sig") as f:
                spx = {r["Zeitraum"]: r for r in csv.DictReader(f, delimiter=";")
                       if r["Signal"] == "SPX"}
            for label, pct in (("Gesamt", -4), ("2007–2016", -36), ("2017–2026", 50)):
                self.assertAlmostEqual(a.number(spx[label]["Rendite_pct"]), pct)
            self.assertAlmostEqual(a.number(spx["Gesamt"]["DD_pct"]), 36)
            self.assertAlmostEqual(a.number(spx["Gesamt"]["CAGR_pct"]), 100 * (.96**.05 - 1))

    def test_invalid_prior_history(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "aktuell"
            inputs = path.parent / "inputs"
            inputs.mkdir()
            history = inputs / "kurs_GSPC.csv"
            first = date(2007, 1, 3)
            history.write_text("Date,Close\n2007-01-03,100\n")
            self.assertIsNone(a.previous_close(path, first))
            for data in ("2006-12-29,0\n", "2006-12-29,nan\n", "2006-12-29,125\n2006-12-29,126\n",
                         "2006-12-29,100\n2006-12-28,125\n", "2007-01-04,101\n"):
                history.write_text("Date,Close\n" + data + "2007-01-03,100\n")
                with self.assertRaises(ValueError):
                    a.previous_close(path, first)

    def test_export_and_order(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "aktuell"
            path.mkdir()
            fixture(path, [day("2007-01-03", 100, 100, -1), day("2007-02-01", 100, 90, 1),
                           day("2007-12-31", 115, 120, 1)])
            with redirect_stderr(StringIO()) as warnings:
                a.export(path)
            self.assertIn("Vortagskurs fehlt", warnings.getvalue())
            page = (path / "aktuell.html").read_text(encoding="utf-8")
            self.assertIn("Vortagskurs fehlt", page)
            self.assertIn("31.12.2007", page)
            self.assertIn("Ruhig &lt;Test&gt;", page)
            self.assertIn("10,42", page)
            self.assertNotIn("SPX-Report.html", page)
            (path / "SPX-Report.html").touch()
            with redirect_stderr(StringIO()):
                a.export(path)
            self.assertIn('href="SPX-Report.html"', (path / "aktuell.html").read_text(encoding="utf-8"))
            with (path / "backtests.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f, delimiter=";"))
            self.assertEqual(len(rows), 62)
            scores = [a.number(row["MAR"]) for row in rows[:31] if row["MAR"]]
            self.assertEqual(scores, sorted(scores, reverse=True))
            self.assertEqual(rows[0]["Signal"], "SPX")

    def test_reject_invalid_signal_date_or_price(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            valid = day("2027-01-04", 100, 100, 1)
            for days in ([day("2027-01-04", 100, 100, 0.1)], [valid, valid],
                         [day("2027-01-04", 0, 100, 1)]):
                fixture(path, days)
                with self.assertRaises(ValueError):
                    a.export(path)
            fixture(path, [valid])
            signals = path / "signale.csv"
            signals.write_text(signals.read_text().replace("2027-01-04", "2027-01-05"))
            with self.assertRaisesRegex(ValueError, "Datum"):
                a.export(path)


if __name__ == "__main__":
    unittest.main()
