"""Offline-Tests mit künstlichen Zahlen ausschließlich als Prüfdaten."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from data import quellen as q


D1, D2, D3 = (date(2003, 1, n) for n in (2, 3, 6))
JETZT = datetime(2003, 1, 6, 18, tzinfo=q.NY)


def werte(symbol):
    if symbol == "SPX":
        return ["100"]
    if symbol == "VIX":
        return ["15", "16", "14", "15"]
    return ["99", "101", "98", "100", "1234"]


def beispieldaten(symbol, ab, bis):
    return {d: werte(symbol) for d in (D1, D2, D3) if ab <= d <= bis}


class Kalender(unittest.TestCase):
    def test_sonderschliessungen_und_feiertage(self):
        for d in ("2004-06-11", "2007-01-02", "2012-10-29", "2012-10-30",
                  "2018-12-05", "2025-01-09", "2026-04-03", "2026-07-03",
                  "2027-03-26", "2027-07-05", "2027-11-25", "2027-12-24",
                  "2026-06-19", "2026-12-06"):
            self.assertFalse(q.handelstag(date.fromisoformat(d)), d)
        for d in ("2021-06-18", "2027-12-31", "2026-12-24"):
            self.assertTrue(q.handelstag(date.fromisoformat(d)), d)

    def test_puffer_und_wochenende(self):
        self.assertEqual(q.stichtag(jetzt=JETZT), D3)
        self.assertEqual(q.stichtag(jetzt=JETZT.replace(hour=17, minute=59)), D2)
        self.assertEqual(q.stichtag(date(2003, 1, 5), JETZT), D2)
        with self.assertRaises(ValueError):
            q.stichtag(D3 + q.TAG, JETZT)


class Quellen(unittest.TestCase):
    def test_csv_duplikat_und_sortierung(self):
        for d in ("01/02/2003", "01/01/2003"):
            with self.assertRaises(ValueError):
                q.csv_lesen("SPX", f"DATE,SPX\n01/02/2003,100\n{d},100\n")

    def test_yahoo(self):
        meta = {"symbol": "SPY", "currency": "USD", "exchangeTimezoneName": q.NY.key,
                "dataGranularity": "1d"}
        quote = {"open": [99], "high": [101], "low": [98], "close": [100], "volume": [1234]}
        result = {"meta": meta, "timestamp": [int(JETZT.timestamp())],
                  "indicators": {"quote": [quote]}}
        with patch.object(q, "abruf", side_effect=lambda url: json.dumps(
                {"chart": {"result": [result]}})):
            self.assertEqual(q.herunterladen("SPY", D3, D3), {D3: werte("SPY")})
            for ungueltig in ([None], [], [100, 100]):
                quote["close"] = ungueltig
                with self.assertRaises(ValueError):
                    q.herunterladen("SPY", D3, D3)
            quote["close"] = [100]
            with self.assertRaises(ValueError):
                q.herunterladen("XLF", D3, D3)

    def test_unzulaessige_kurse(self):
        for i, x in [(0, "0"), (1, "99"), (2, "nan"), (3, "inf"), (4, "0")]:
            zeile = werte("SPY")
            zeile[i] = x
            with self.assertRaises(ValueError):
                q.pruefen("SPY", {D1: zeile}, {D1})
        with self.assertRaises(ValueError):
            q.pruefen("SPX", {D1: ["100"], D2: ["10"]}, {D1, D2})

    def test_zusatzzeilen_sind_keine_sitzungen(self):
        sonntag = date(2026, 12, 6)
        q.pruefen("SPX", {sonntag: ["7297.070000"]}, set())
        q.pruefen("VIX", {date(2026, 7, 3): werte("VIX")}, set())
        with self.assertRaises(ValueError):
            q.pruefen("SPX", {sonntag: ["7297.070000"]}, {date(2026, 12, 7)})
        with self.assertRaises(ValueError):
            q.pruefen("SPY", {sonntag: werte("SPY")}, set())


class Fortschreibung(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pfad = Path(tmp.name) / "inputs"
        mock = patch.object(q, "herunterladen", side_effect=beispieldaten)
        self.download = mock.start()
        self.addCleanup(mock.stop)

    def lauf(self, ab=None, bis=None):
        return q.aktualisieren(self.pfad, ab, bis, JETZT)

    def stand(self):
        return {p.name: p.read_bytes() for p in self.pfad.iterdir()}

    def test_initialisierung_warmup_und_wiederholung(self):
        ergebnis = self.lauf(ab=D3)
        self.assertEqual(ergebnis["bis"], str(D3))
        self.assertEqual(ergebnis["neu"], dict.fromkeys(q.DATEIEN.values(), 3))
        self.assertEqual(self.download.call_count, 13)
        self.download.reset_mock()
        self.assertFalse(any(self.lauf()["neu"].values()))
        self.download.assert_not_called()

    def test_nachladen_je_datei_und_luecke(self):
        self.lauf()
        for symbol, tag in [("SPY", D2), ("XLY", D3)]:
            pfad = self.pfad / q.DATEIEN[symbol]
            pfad.write_text("".join(z for z in pfad.read_text().splitlines(True)
                                    if not z.startswith(str(tag))))
        self.download.reset_mock()
        ergebnis = self.lauf()
        self.assertEqual(sum(ergebnis["neu"].values()), 2)
        self.assertEqual(self.download.call_count, 2)
        self.download.assert_any_call("SPY", D1, D3)
        self.download.assert_any_call("XLY", D2, D3)

    def test_gezielte_revision_mit_erhalt_vorher_und_nachher(self):
        self.lauf()
        original = self.stand()
        pfad = self.pfad / q.DATEIEN["XLP"]
        pfad.write_text(pfad.read_text().replace(f"{D2},99,", f"{D2},99.5,"))
        ergebnis = self.lauf(ab=D2, bis=D2)
        self.assertEqual(ergebnis["stand"], str(D3))
        self.assertEqual(ergebnis["bis"], str(D2))
        self.assertEqual(len(ergebnis["revisionen"]), 1)
        self.assertEqual(ergebnis["revisionen"][0]["alt"][0], "99.5")
        self.assertEqual(self.stand(), original)

    def test_fehler_ohne_teilupdate(self):
        self.lauf(bis=D2)
        original = self.stand()
        for fehler in ("veraltet", "kalender", "revision", "netz", "spx"):
            def defekt(symbol, ab, bis):
                daten = beispieldaten(symbol, ab, bis)
                if symbol == "XLY":
                    if fehler == "veraltet":
                        del daten[D3]
                    elif fehler == "kalender":
                        daten[D2 + q.TAG] = werte(symbol)
                    elif fehler == "revision":
                        daten[D2][4] = "1235"
                    elif fehler == "netz":
                        raise TimeoutError("Offline")
                if symbol == "SPX" and fehler == "spx":
                    daten[D3] = ["101"]
                return daten
            self.download.side_effect = defekt
            with self.subTest(fehler=fehler), self.assertRaises(ValueError):
                self.lauf()
            self.assertEqual(self.stand(), original)

    def test_abbruch_waehrend_speichern(self):
        self.lauf(bis=D2)
        original = self.stand()
        ersetzen = os.replace

        def abbrechen(quelle, ziel):
            if ziel.name == "kurs_SPY.csv":
                raise OSError("Schreibfehler")
            ersetzen(quelle, ziel)

        with patch.object(os, "replace", side_effect=abbrechen), self.assertRaises(OSError):
            self.lauf()
        self.assertEqual(self.stand(), original)

    def test_zukuenftiger_bestand_bleibt_unveraendert(self):
        self.lauf()
        original = self.stand()
        with self.assertRaises(ValueError):
            q.aktualisieren(self.pfad, jetzt=JETZT.replace(hour=17))
        self.assertEqual(self.stand(), original)

    def test_cboe_ab_2027(self):
        d = date(2027, 1, 4)
        jetzt = datetime(2027, 1, 4, 18, tzinfo=q.NY)
        with patch.object(q, "START", d):
            for wert in ("100.02", "100.20"):
                self.download.side_effect = lambda s, ab, bis: {d: [wert] if s == "SPX" else werte(s)}
                if wert == "100.02":
                    bericht = q.aktualisieren(self.pfad, jetzt=jetzt)
                    self.assertEqual(bericht["abweichungen_spx_ab_2027"][0]["cboe"], 100.02)
                else:
                    with self.assertRaises(ValueError):
                        q.aktualisieren(self.pfad, ab=d, jetzt=jetzt)


if __name__ == "__main__":
    unittest.main()
