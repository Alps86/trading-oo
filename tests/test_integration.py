"""Offline-Abnahme per CLI. Der Volltest liest das Archiv oder SPX_INPUTS."""
import csv
import datetime as dt
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from data.quellen import handelstag

BASE = Path(__file__).resolve().parents[1]
ARCHIVE = Path("bestand/archiv/ZehnJahre/SPXSwing")
FILES = "GSPC SPY XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
MODELS = {"CSV01": 154, "CSV03": 207, "E02": 127, "P01": 68}
# Nur die Uhr der CLI festsetzen, damit die Probe auch vor Januar 2027 läuft.
CLOCK = """
from data import aktualisieren as app
class Uhr(app.dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2027, 1, 8, 20, tzinfo=tz)
from data import quellen
quellen.datetime = app.dt.datetime = Uhr
app.main()
"""


def fixture(path):
    # Der Kalender wird separat durch feste Sollzahlen im historischen Test geprüft.
    path.mkdir()
    day = dt.date(2003, 1, 2)
    sessions = []
    while day <= dt.date(2007, 1, 12):
        if handelstag(day):
            sessions.append(day)
        day += dt.timedelta(days=1)
    prices = ["Date,Open,High,Low,Close,Volume"]
    vix, spx = ["DATE,OPEN,HIGH,LOW,CLOSE"], ["DATE,SPX"]
    for i, d in enumerate(sessions):
        x = 1000 + (i % 7)
        prices.append(f"{d},{x},{x+5},{x-5},{x+1},123456")
        vix.append(f"{d:%m/%d/%Y},19,22,18,20")
        spx.append(f"{d:%m/%d/%Y},{x+1}")
    for name in FILES:
        (path / f"kurs_{name}.csv").write_text("\n".join(prices) + "\n")
    for name, rows in (("VIX", vix), ("SPX_CBOE", spx)):
        (path / f"{name}.json").write_text("\n".join(rows) + "\n")


def remove_day(p):
    rows = p.read_bytes().splitlines(True)
    p.write_bytes(b"".join(r for r in rows if not r.startswith((b"01/10/2007,", b"2007-01-10,"))))


def digest(path):
    return {p.relative_to(path): hashlib.sha256(p.read_bytes()).digest()
            for p in path.rglob("*") if p.is_file()}


def records(file, delimiter=","):
    with file.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=delimiter))


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "daten"
        self.src = self.root / "inputs"
        self.out = self.data / "aktuell"
        self.db = self.data / "spx.sqlite"
        self.pointer = self.data / ".stand"

    def cli(self, *args, fail=False, clock=False):
        before = self.pointer.resolve() if self.pointer.exists() else None
        if fail and before:
            snapshot = digest(before)
        cmd = ["-c", CLOCK] if clock else ["-m", "data.aktualisieren"]
        proc = subprocess.run([sys.executable, *cmd, "--offline", "--daten", self.data,
                               "--inputs", self.src, *args], cwd=BASE, capture_output=True,
                              text=True, timeout=240)
        if fail:
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertIn("abgebrochen", proc.stderr)
            if before:
                self.assertEqual(self.pointer.resolve(), before)
                self.assertEqual(digest(before), snapshot)
            else:
                self.assertFalse(any((self.data / name).exists()
                                     for name in ("spx.sqlite", "aktuell", "inputs", ".stand")))
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotEqual(before, self.pointer.resolve())
        for name in ("spx.sqlite", "aktuell", "inputs"):
            self.assertEqual((self.data / name).resolve(), self.pointer.resolve() / name)
        return json.loads(proc.stdout)

    def test_atomare_fehler(self):
        fixture(self.src)
        self.cli("--bis", "2007-01-05")
        self.cli("--from", "2007-01-05", "--bis", "2007-01-04", fail=True)
        with (self.data / ".aktualisierung.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("bereits", self.cli(fail=True))
        # Nach dem Einfügen in tage scheitert der Schreibvorgang in signale.
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""CREATE TRIGGER abbrechen BEFORE INSERT ON signale
                          BEGIN SELECT RAISE(ABORT, 'Testabbruch'); END""")
        self.assertIn("Testabbruch", self.cli(fail=True))
        file = self.src / "kurs_SPY.csv"
        file.write_text(file.read_text().replace(",123456", ",NaN"))
        self.assertIn("SPY", self.cli(fail=True))

    def test_gemeinsame_luecke(self):
        fixture(self.src)
        for file in self.src.iterdir():
            remove_day(file)
        self.cli(fail=True)

    def test_einzelluecke_trotz_cache(self):
        fixture(self.src)
        self.cli()
        remove_day(self.src / "kurs_SPY.csv")
        self.cli("--from", "2007-01-10", fail=True)

    def test_korrektur_und_folgetage(self):
        fixture(self.src)
        self.cli()
        with closing(sqlite3.connect(self.db)) as db:
            old = db.execute("SELECT EMA20 FROM tage ORDER BY Datum DESC LIMIT 1").fetchone()
        for name in ("kurs_GSPC.csv", "SPX_CBOE.json"):
            file = self.src / name
            lines = file.read_text().splitlines()
            for i, line in enumerate(lines):
                if line.startswith(("2007-01-10,", "01/10/2007,")):
                    row = line.split(",")
                    k = 4 if name.endswith("csv") else 1
                    row[k] = str(int(row[k]) + 1)
                    lines[i] = ",".join(row)
            file.write_text("\n".join(lines) + "\n")
        info = self.cli("--from", "2007-01-10", "--bis", "2007-01-10")
        self.assertEqual((info["tage"], info["folgetage"], info["gesamt"]), (1, 2, 8))
        self.assertEqual(records(self.out / "tage.csv", ";")[-1]["Datum"], "2007-01-10")
        with closing(sqlite3.connect(self.db)) as db:
            value, = db.execute("SELECT EMA20 FROM tage WHERE Datum='2007-01-12'").fetchone()
            self.assertAlmostEqual(value - old[0], 2/21 * (19/21)**2, places=7)

    def test_stichtag_und_wiederholung(self):
        fixture(self.src)
        self.cli("--bis", "2007-01-16", fail=True)
        info = self.cli("--bis", "2007-01-07")  # Sonntag
        self.assertEqual((info["bis"], info["gesamt"]), ("2007-01-05", 3))
        self.verify_tables(3)
        self.assertIn("05.01.2007", (self.out / "aktuell.html").read_text())
        info = self.cli("--from", "2007-01-05", "--bis", "2007-01-12")
        self.assertEqual((info["tage"], info["gesamt"]), (6, 8))
        previous = digest(self.out.resolve())
        info = self.cli("--from", "2007-01-05", "--bis", "2007-01-12")
        self.assertEqual((info["tage"], info["gesamt"]), (6, 8))
        self.verify_tables(8)
        self.assertEqual(previous, digest(self.out.resolve()))

    def test_feiertag(self):
        fixture(self.src)
        for file in self.src.iterdir():
            line = file.read_text().splitlines()[-1]
            with file.open("a") as out:
                print(line.replace("2007-01-12", "2007-01-15")
                      .replace("01/12/2007", "01/15/2007"), file=out)
        self.cli(fail=True)

    def verify_tables(self, count):
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tage JOIN signale USING(Datum)")
                             .fetchone()[0], count)
            for table, width in (("tage", 107), ("signale", 31)):
                result = db.execute(f"SELECT * FROM {table} ORDER BY Datum")
                self.assertEqual(len(result.description), width)
                with (self.out / (table + ".csv")).open(encoding="utf-8-sig", newline="") as file:
                    reader = csv.reader(file, delimiter=";")
                    self.assertEqual(next(reader), [field[0] for field in result.description])
                    n = 0
                    for row, vals in zip(reader, result, strict=True):
                        n += 1
                        parsed = tuple(type(v)(x if isinstance(v, str) else x.replace(",", "."))
                                       for x, v in zip(row, vals, strict=True))
                        self.assertEqual(parsed, vals)
                        if table == "signale":
                            self.assertTrue(set(vals[1:]) <= {-1, 0, 1})
                    self.assertEqual(n, count)

    def verify_reports(self, end, blocks):
        rows = records(self.out / "backtests.csv", ";")
        self.assertEqual(len(rows), blocks * 31)
        self.assertEqual(max(x["Bis"] for x in rows), end)
        self.assertEqual(len({(r["Zeitraum"], r["Signal"]) for r in rows}), len(rows))
        page = (self.out / "aktuell.html").read_text(encoding="utf-8")
        self.assertIn(f"Stand {dt.date.fromisoformat(end):%d.%m.%Y}", page)
        self.assertIn('href="backtests.csv"', page)
        self.assertEqual('href="SPX-Report.html"' in page, end >= "2026-12-31")
        self.assertEqual("ab 2027" in page, blocks == 4)
        return rows

    def test_historie(self):
        archive = BASE / "data" / ARCHIVE / "inputs"
        if not archive.exists() and not os.getenv("SPX_INPUTS"):
            self.skipTest("Für den 20-Jahres-Test SPX_INPUTS setzen")
        src = Path(os.environ.get("SPX_INPUTS", archive)).resolve()
        self.assertTrue(src.is_dir(), str(src))
        # Ein echtes Nachholen simulieren, bei dem auch die Rohdateien vorher enden.
        self.src.mkdir()
        names = [f"kurs_{symbol}.csv" for symbol in FILES] + ["VIX.json", "SPX_CBOE.json"]
        for name in names:
            lines = (src / name).read_bytes().splitlines(True)
            cut = b"12/24/2026," if name.endswith("json") else b"2026-12-24,"
            last = next(i for i, line in enumerate(lines) if line.startswith(cut))
            (self.src / name).write_bytes(b"".join(lines[:last+1]))
        folder = self.data / ARCHIVE
        folder.mkdir(parents=True)
        (folder / "SPX-Report.html").write_text("<p>Testarchiv</p>")
        first = self.cli("--bis", "2026-12-24", clock=True)
        self.assertEqual((first["gesamt"], first["bis"]), (5027, "2026-12-24"))
        self.verify_reports("2026-12-24", 3)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE tage SET SMA7=0 WHERE Datum='2026-12-24'")
            db.execute("UPDATE signale SET RSI14=0 WHERE Datum='2026-12-24'")
        self.src = src
        info = self.cli("--bis", "2026-12-31", clock=True)
        self.assertEqual((info["von"], info["bis"], info["tage"], info["gesamt"]),
                         ("2026-12-24", "2026-12-31", 5, 5031))
        self.assertFalse(info["luecken"])
        self.verify_tables(5031)
        self.verify_reports("2026-12-31", 3)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT SMA7, signale.RSI14 FROM tage JOIN signale "
                                        "USING(Datum) WHERE Datum='2026-12-24'").fetchone(),
                             (7278.37285714, 1))
            days = [d for d, in db.execute("SELECT Datum FROM tage ORDER BY Datum")]
            self.assertEqual((days[0], days[-1]), ("2007-01-03", "2026-12-31"))
            self.assertEqual(db.execute("SELECT COUNT(DISTINCT substr(Datum,1,4)) FROM tage")
                             .fetchone()[0], 20)
        following = dict(zip(days, days[1:]))
        pairs = records(self.out / "paarverlauf.csv")
        self.assertEqual(len(pairs), sum(MODELS.values()))
        for model, count in MODELS.items():
            events = records(self.out / (model + ".csv"))
            self.assertEqual(len(events), count)
            for event, pair in zip(events, (r for r in pairs if r["Modell"] == model), strict=True):
                for signal, key in (("Signal_Ein", "OPEN_DATETIME"), ("Signal_Aus", "CLOSE_DATETIME")):
                    self.assertEqual(event[key], pair[key])
                    self.assertEqual(event[key], following[pair[signal]] + " 10:00")
        self.assertEqual([(r["Modell"], r["OPEN_DATETIME"], r["Status"])
                          for r in records(self.out / "offen.csv")],
                         [("CSV03", "2026-12-30 10:00", "Offen")])
        # Rein synthetischer Folgetag mit abweichenden SPX-Schlusskursen.
        self.src = self.root / "zusatz"
        shutil.copytree(self.data / "inputs", self.src)
        for name in names:
            file = self.src / name
            last = file.read_text().splitlines()[-1]
            line = last.replace("2026-12-31", "2027-01-04").replace("12/31/2026", "01/04/2027")
            if name == "SPX_CBOE.json":
                line = "01/04/2027,7266.11"
            with file.open("a") as out:
                print(line, file=out)
        info = self.cli("--bis", "2027-01-04", clock=True)
        self.assertEqual((info["gesamt"], info["bis"]), (5032, "2027-01-04"))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT Close, Close_Quelle, Block FROM tage "
                                        "WHERE Datum='2027-01-04'").fetchone(),
                             (7266.11, 7265.61, "Fortschreibung"))
        rows = self.verify_reports("2027-01-04", 4)
        new = [r for r in rows if r["Zeitraum"] == "ab 2027"]
        self.assertEqual(len(new), 31)
        self.assertTrue(all(not r["MAR"] and not r["CAGR_pct"] for r in new))
        self.assertEqual([r for r in records(self.out / "paarverlauf.csv")
                          if r["CLOSE_DATETIME"][:10] <= "2026-12-31"], pairs)


if __name__ == "__main__":
    unittest.main()
