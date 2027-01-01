"""Archivkopie und Schnittstellen zu den optionalen E02-Auswertungen."""
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import call, patch

from data import aktualisieren as app


class Archivbericht(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.daten = Path(temp.name)
        self.ziel = self.daten / "aktuell"
        self.ziel.mkdir()
        self.bericht = self.daten / app.ARCHIV / "SPX-Report.html"
        self.bericht.parent.mkdir(parents=True)
        self.bericht.write_text("Archiv")
        self.kopie = self.ziel / self.bericht.name
        self.quelle = self.daten / "bestand/archiv/Freitagsvergleich/E02"
        self.quelle.mkdir(parents=True)
        self.log = self.quelle / "get_trade_log_0.json"
        self.kurve = self.quelle / "get_equity_curve_2017-01-01.json"
        self.log.write_text("{}")
        self.kurve.write_text("{}")
        self.fenster = self.ziel / "zeitfenster"

    @patch.object(app, "aufruf")
    def test_frueher_stichtag_oder_kein_bericht(self, modul):
        app.archivbericht(self.daten, self.ziel, "2026-12-30")
        self.assertFalse(self.kopie.exists())
        self.bericht.unlink()
        app.archivbericht(self.daten, self.ziel, "2027-01-04")
        self.assertFalse(self.kopie.exists())
        modul.assert_not_called()

    @patch.object(app, "aufruf")
    def test_fehlende_logs(self, modul):
        for datei in (self.log, self.kurve):
            with self.subTest(datei=datei.name), redirect_stderr(io.StringIO()) as hinweis:
                datei.unlink()
                app.archivbericht(self.daten, self.ziel, "2026-12-31")
                self.assertIn("E02", hinweis.getvalue())
                self.assertEqual(self.kopie.read_text(), "Archiv")
                self.assertFalse(self.fenster.exists())
                datei.write_text("{}")
        modul.assert_not_called()

    @patch.object(app, "aufruf")
    def test_nur_kopie_ergaenzen(self, modul):
        def aufruf(name, *args):
            if name == "robustheit":
                self.fenster.mkdir(exist_ok=True)
                for datei in ("fenster.csv", "robustheit.csv", "Robustheit.md"):
                    (self.fenster / datei).write_text("Test")
            elif name == "fensterbericht":
                self.assertEqual(args[-1].read_text(), "Archiv")
                args[-1].write_text("Archiv mit E02")

        modul.side_effect = aufruf
        for bis in ("2026-12-31", "2027-01-04"):
            with self.subTest(bis=bis):
                modul.reset_mock()
                app.archivbericht(self.daten, self.ziel, bis)
                self.assertEqual(modul.call_args_list, [
                    call("robustheit", "--quelle", self.quelle, "--output", self.fenster),
                    call("fensterbericht", "--csv", self.fenster / "fenster.csv",
                         "--bericht", self.kopie)])
                self.assertEqual(self.bericht.read_text(), "Archiv")
                self.assertEqual(self.kopie.read_text(), "Archiv mit E02")

    @patch.object(app, "aufruf")
    def test_unvollstaendige_ausgabe_bricht_ab(self, modul):
        self.fenster.mkdir()
        (self.fenster / "fenster.csv").write_text("Test")
        (self.fenster / "robustheit.csv").touch()
        with self.assertRaisesRegex(ValueError, "robustheit.csv"):
            app.archivbericht(self.daten, self.ziel, "2026-12-31")
        modul.assert_called_once()
