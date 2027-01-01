"""Archivkopie und Schnittstellen zu den optionalen E02-Auswertungen."""
import argparse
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
            elif name == "strategiebericht":
                args[-1].write_text("# SPY-365DTE")

        modul.side_effect = aufruf
        for bis in ("2026-12-31", "2027-01-04"):
            with self.subTest(bis=bis):
                modul.reset_mock()
                app.archivbericht(self.daten, self.ziel, bis)
                self.assertEqual(modul.call_args_list, [
                    call("robustheit", "--quelle", self.quelle, "--output", self.fenster),
                    call("fensterbericht", "--csv", self.fenster / "fenster.csv",
                         "--bericht", self.kopie),
                    call("strategiebericht", "--csv", self.fenster / "fenster.csv",
                         "--name", "SPY-365DTE", "--output", self.fenster / "report.md")])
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

    @patch.object(app, "aufruf")
    def test_strategiebericht_ist_pflicht(self, modul):
        self.fenster.mkdir()
        for name in ("fenster.csv", "robustheit.csv", "Robustheit.md"):
            (self.fenster / name).write_text("Test")
        markdown = self.fenster / "report.md"
        for fall in ("fehlt", "leer", "Link"):
            with self.subTest(fall=fall):
                if fall == "leer":
                    markdown.touch()
                if fall == "Link":
                    markdown.unlink()
                    markdown.symlink_to(self.bericht)
                with self.assertRaisesRegex(ValueError, "report.md"):
                    app.archivbericht(self.daten, self.ziel, "2026-12-31")


class Strategielink(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.daten = self.root / "data"
        self.report = self.root / "report"
        self.report.mkdir()
        self.link = self.root / "strategy/spy-365dte/report.md"
        self.link.parent.mkdir(parents=True)
        mock = patch.multiple(app, BASIS=self.daten, REPORT=self.report)
        mock.start()
        self.addCleanup(mock.stop)

    def lauf(self, inhalt, daten=None):
        def erstellen(args, stand):
            (stand / "inputs").mkdir()
            (stand / "spx.sqlite").touch()
            (stand / "aktuell").mkdir()
            if inhalt:
                pfad = stand / "aktuell/zeitfenster/report.md"
                pfad.parent.mkdir()
                pfad.write_text(inhalt)

        with patch.object(app, "erstellen", erstellen):
            app.aktualisieren(argparse.Namespace(daten=daten or self.daten))

    def test_stabiler_link_und_wechsel_ohne_archiv(self):
        self.lauf("Alt")
        self.assertEqual(self.link.readlink(), Path("../../data/aktuell/zeitfenster/report.md"))
        self.assertEqual(self.link.read_text(), "Alt")
        inode = self.link.lstat().st_ino
        self.lauf("Neu")
        self.assertEqual(self.link.lstat().st_ino, inode)
        self.assertEqual(self.link.read_text(), "Neu")
        with patch.object(app.os, "replace", side_effect=OSError("Fehler beim Wechsel")):
            with self.assertRaisesRegex(OSError, "Wechsel"):
                self.lauf(None)
        self.assertEqual(self.link.read_text(), "Neu")
        self.lauf(None)
        self.assertFalse(self.link.is_symlink())
        self.assertFalse((self.report / "zeitfenster").is_symlink())

    def test_fremde_pfade_bleiben_erhalten(self):
        self.link.write_text("Privat")
        with self.assertRaisesRegex(ValueError, "Fremder Pfad"):
            self.lauf("Neu")
        self.assertEqual(self.link.read_text(), "Privat")
        self.link.unlink()
        self.link.symlink_to("fremd.md")
        with self.assertRaisesRegex(ValueError, "Fremder Pfad"):
            self.lauf("Neu")
        self.assertEqual(self.link.readlink(), Path("fremd.md"))
        self.assertFalse((self.daten / ".stand").is_symlink())

    def test_keine_umleitung_des_strategieordners(self):
        fremd = self.root / "fremd"
        self.link.parent.rename(fremd)
        self.link.parent.symlink_to(fremd)
        with self.assertRaisesRegex(ValueError, "Berichtsordner"):
            self.lauf("Neu")
        self.assertFalse((fremd / "report.md").is_symlink())

    def test_eigene_daten_ohne_projektlinks(self):
        extern = self.root / "probe"
        self.lauf("Extern", extern)
        self.assertEqual((extern / "aktuell/zeitfenster/report.md").read_text(), "Extern")
        self.assertFalse(self.link.is_symlink())
        self.assertFalse((self.report / "zeitfenster").is_symlink())
        self.lauf("Projekt")
        self.lauf(None, extern)
        self.assertEqual(self.link.read_text(), "Projekt")
