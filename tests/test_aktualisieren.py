"""Isolierte Tests mit synthetischen Kursen und simulierten Python-Modulen."""
import argparse
import csv
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from data import aktualisieren as a


TAGE = ["2003-01-02", "2007-01-03", "2007-01-04", "2007-01-05"]


def kursdateien(quelle, werte):
    quelle.mkdir(parents=True, exist_ok=True)
    for name in a.ROH:
        with (quelle / name).open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Date", "Close"])
            for tag, wert in zip(TAGE, werte):
                if name.endswith(".json"):
                    tag = a.dt.date.fromisoformat(tag).strftime("%m/%d/%Y")
                writer.writerow([tag, wert])


def modul(name, *args):
    optionen = dict(zip(args[::2], args[1::2]))
    inputs = optionen.get("--inputs")
    output = optionen.get("--output")
    if name == "quellen":
        kursdateien(inputs, [1, 2, 3, 4])
        return json.dumps({"bis": TAGE[-1], "neu": {}})
    if name == "indikatoren":
        kurse = a.rohzeilen(inputs / a.ROH[0])[1]
        for datei, spalten in [("tage", a.TAGE), ("signale", a.SIGNALE)]:
            with (output / f"{datei}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=spalten, delimiter=";")
                writer.writeheader()
                vorlauf = 0
                for tag, (_, wert) in kurse.items():
                    vorlauf += int(wert)
                    if tag >= a.START:
                        row = dict.fromkeys(spalten, "1")
                        row["Datum"] = tag
                        if datei == "tage":
                            row.update(ADX14=f"{vorlauf},5", High="99", Close=wert)
                        writer.writerow(row)
    if name == "paare":
        for datei in a.BERICHTE[:-2]:
            (output / datei).write_text(max(a.handelstage(inputs)))
    if name == "auswertung":
        for datei in a.BERICHTE[-2:]:
            (output / datei).write_text((output / "E02.csv").read_text())


class Aktualisierung(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        kalender = patch.object(a, "ROHDATENSTART", a.dt.date(2007, 1, 1))
        kalender.start()
        self.addCleanup(kalender.stop)
        self.daten = Path(temp.name)
        self.archiv = self.daten / a.ARCHIV
        kursdateien(self.archiv / "inputs", [1, 2, 3, 4])
        (self.archiv / "SPX-Report.html").write_text("Archiv 2026")
        self.bericht = self.daten / "aktuell"
        self.db = self.daten / "spx.sqlite"
        mock = patch.object(a, "aufruf", side_effect=modul)
        self.call = mock.start()
        self.addCleanup(mock.stop)

    def lauf(self, von=None, bis=None, offline=True, inputs=None):
        args = argparse.Namespace(daten=self.daten, inputs=inputs, von=von, bis=bis, offline=offline)
        return a.aktualisieren(args)

    def sql(self, sql):
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(sql).fetchall()

    def test_vorlauf_inkrementell_und_datentypen(self):
        self.assertEqual(self.lauf(TAGE[2], TAGE[2])["gesamt"], 1)
        self.assertEqual(self.sql("SELECT Datum, ADX14 FROM tage"), [(TAGE[2], 6.5)])
        self.assertEqual((self.bericht / "aktuell.html").read_text(), TAGE[2])
        self.assertFalse((self.bericht / "SPX-Report.html").exists())
        self.assertEqual(self.lauf()["von"], TAGE[2])
        self.assertEqual(self.lauf()["gesamt"], 2)
        self.assertEqual(self.sql("SELECT COUNT(DISTINCT Datum) FROM signale"), [(2,)])
        self.assertEqual(self.sql("SELECT typeof(Close), typeof(Block), typeof(SPY_Volumen) FROM tage LIMIT 1"),
                         [("real", "text", "integer")])
        self.assertEqual(self.sql("SELECT typeof(SMA200) FROM signale LIMIT 1"), [("integer",)])
        self.assertEqual(self.sql("PRAGMA integrity_check"), [("ok",)])
        self.assertLessEqual(len(list((self.daten / ".staende").iterdir())), 2)

    def test_revision_erhaelt_randwerte_und_aendert_folgeindikator(self):
        self.lauf()
        quelle = self.daten / "extern"
        kursdateien(quelle, [8, 8, 9, 8])
        info = self.lauf(TAGE[2], TAGE[2], inputs=quelle)
        self.assertEqual((info["tage"], info["folgetage"]), (1, 1))
        self.assertEqual(self.sql("SELECT Close,ADX14 FROM tage ORDER BY Datum"),
                         [(2, 3.5), (9, 12.5), (4, 16.5)])
        self.assertEqual((self.bericht / "aktuell.html").read_text(), TAGE[2])
        self.assertNotIn(TAGE[3], (self.bericht / "tage.csv").read_text())
        self.lauf()
        self.assertEqual(self.sql("SELECT ADX14 FROM tage ORDER BY Datum DESC LIMIT 1"), [(16.5,)])

    def test_abruf_persistiert_und_ist_offline_nutzbar(self):
        kursdateien(self.archiv / "inputs", [1, 2, 3])
        self.lauf()
        self.lauf(offline=False)
        self.call.assert_any_call("quellen", "--inputs", self.call.call_args_list[3].args[2],
                                  "--from", TAGE[2])
        self.assertEqual(self.lauf()["gesamt"], 3)

    def test_fehler_beim_wechsel_erhaelt_alle_pfade(self):
        self.lauf()
        stand = self.db.resolve()
        with patch.object(a.os, "replace", side_effect=OSError("Fehler beim Wechsel")):
            with self.assertRaisesRegex(OSError, "Wechsel"):
                self.lauf(TAGE[1], TAGE[1])
        self.assertEqual(self.db.resolve(), stand)
        self.assertEqual((self.bericht / "aktuell.html").read_text(), TAGE[-1])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM tage"), [(3,)])

    def test_fehler_im_modul_und_leeres_fenster(self):
        self.lauf()
        stand = self.db.resolve()
        self.call.side_effect = ValueError("Abruf fehlgeschlagen")
        with self.assertRaisesRegex(ValueError, "Abruf"):
            self.lauf(offline=False)
        with self.assertRaisesRegex(ValueError, "Kein vollständiger"):
            self.lauf("2007-01-06")
        self.assertEqual(stand, self.db.resolve())

    def test_doppelte_tage_und_falsche_signale(self):
        for fehler in ("duplikat", "signal"):
            def defektes_modul(name, *args):
                modul(name, *args)
                if name == "indikatoren":
                    pfad = args[-1] / "signale.csv"
                    zeilen = pfad.read_text(encoding="utf-8-sig").splitlines()
                    if fehler == "duplikat":
                        zeilen.append(zeilen[-1])
                    else:
                        zeilen[-1] = zeilen[-1][:-1] + "2"
                    pfad.write_text("\n".join(zeilen))
            self.call.side_effect = defektes_modul
            with self.assertRaisesRegex(ValueError, "Doppelter|Ungültiges Signal"):
                self.lauf()
            self.assertFalse(self.db.exists())

    def test_gemeinsame_rohdatenluecke(self):
        for pfad in (self.archiv / "inputs").iterdir():
            zeilen = pfad.read_text().splitlines()
            del zeilen[-2]
            pfad.write_text("\n".join(zeilen))
        with self.assertRaisesRegex(ValueError, "fehlen, zuerst 2007-01-04"):
            self.lauf()
        self.assertFalse(self.db.exists())

    def test_feiertag_nur_bei_cboe_zulaessig(self):
        for pfad in (self.archiv / "inputs").iterdir():
            zeilen = pfad.read_text().splitlines()
            zeilen.insert(2, "01/02/2007,1" if pfad.suffix == ".json" else "2007-01-02,1")
            pfad.write_text("\n".join(zeilen))
        with self.assertRaisesRegex(ValueError, "unerwarteter Handelstag 2007-01-02"):
            self.lauf()
        self.assertFalse(self.db.exists())
        for pfad in (self.archiv / "inputs").glob("kurs_*.csv"):
            pfad.write_text(pfad.read_text().replace("2007-01-02,1\n", ""))
        self.assertEqual(self.lauf()["gesamt"], 3)

    def test_einzelne_fehlende_externe_zeile_keine_stille_uebernahme(self):
        self.lauf()
        stand = self.db.resolve()
        extern = self.daten / "extern"
        kursdateien(extern, [1, 2, 3, 4])
        pfad = extern / "kurs_SPY.csv"
        zeilen = pfad.read_text().splitlines()
        del zeilen[-2]
        pfad.write_text("\n".join(zeilen))
        with self.assertRaisesRegex(ValueError, "kurs_SPY.csv.*2007-01-04"):
            self.lauf(TAGE[1], TAGE[-1], inputs=extern)
        self.assertEqual(self.db.resolve(), stand)

    def test_frei_gelassenes_db_intervall_wird_gemeldet(self):
        self.lauf(bis=TAGE[1])
        self.assertEqual(self.lauf(TAGE[3])["luecken"], [TAGE[2]])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM tage"), [(2,)])
        self.assertEqual(self.lauf(TAGE[2])["luecken"], [])

    def test_fremde_verzeichnisse_bleiben_erhalten(self):
        fremd = self.daten / ".staende/lauf-privat"
        fremd.mkdir(parents=True)
        for _ in range(3):
            self.lauf()
        self.assertTrue(fremd.is_dir())

    def test_keine_parallelen_schreiber(self):
        with (self.daten / ".aktualisierung.lock").open("a") as sperre:
            a.fcntl.flock(sperre, a.fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "läuft bereits"):
                self.lauf()
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
