"""Standardbericht und paarweiser Vergleich mit synthetischen Fensterdaten."""
import csv
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from report import strategiebericht as sb


def raster(monatszahl, beginn=0):
    def monat(i):
        j, m = divmod(i + beginn, 12)
        return f"{2000 + j}-{m + 1:02d}"

    zeilen = []
    for jahre in range(1, monatszahl // 12 + 1):
        for i in range(monatszahl - 12 * jahre + 1):
            start, ende = monat(i), monat(i + 12 * jahre - 1)
            zeilen.append(dict(start=start, ende=ende, jahre=jahre, januar=int(start.endswith("-01")),
                               erster_tag=start + "-02", letzter_tag=ende + "-28", cagr_pct=1,
                               dd_pct=1, mar=1, offen=0, blockiert=0))
    return zeilen


def daten(zeilen):
    f = io.StringIO()
    writer = csv.DictWriter(f, fieldnames=zeilen[0].keys())
    writer.writeheader()
    writer.writerows(zeilen)
    return f.getvalue().encode()


class Strategiebericht(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.csv = Path(tmp.name) / "privat.csv"
        self.ref = Path(tmp.name) / "referenz.csv"
        self.ziel = Path(tmp.name) / "neu" / "report.md"

    def test_vollstaendige_matrix_und_durchgehender_lauf(self):
        rows = [dict(w, netto_usd=100, einstiege=3, abschluesse=3, methode="E02-Signalneustart",
                     zusatztrades=int(i < 14)) for i, w in enumerate(raster(120))]
        rows[-1].update(netto_usd=11234, einstiege=123, abschluesse=122, offen=1, blockiert=2)
        raw = daten(rows[::-1])
        text = sb.bericht(raw, "Beispiel")
        self.assertIn("Datenstand 28.12.2009", text)
        self.assertIn("02.01.2000 bis 28.12.2009 | 11.234,00 | 1,000000 | 1,000000 | 1,000000 | 123 | 122 | 1 | 2", text)
        self.assertIn("14 von 550 Fenstern", text)
        self.assertIn("2 von 55 Kalenderfenstern", text)
        self.assertIn("10,0 % der Summe", text)
        matrix = text.split("## Jahresmatrix")[1].split("## Verteilung")[0]
        self.assertEqual(matrix.count("1,000"), 55)
        self.assertIn("| 1 | 109 | 0 |", text)
        self.assertIn("| 10 | 1 | 0 |", text)
        self.assertIn(hashlib.sha256(raw).hexdigest(), text)
        self.assertIn("Erste Version als Referenz", text)
        self.assertNotIn("](", text)

    def test_extern_mit_undefiniertem_mar_und_strikten_grenzen(self):
        rows = raster(16, 2)
        for w, x in zip(rows, [1, 2, None, -1, 3], strict=True):
            w.update(mar=x, cagr_pct=x or 0, dd_pct=int(x is not None))
        rows[0].update(offen=2, blockiert=3)
        text = sb.bericht(daten(rows), "Extern")
        self.assertIn("Externe Fenstersimulation", text)
        self.assertIn("Kein einzelnes Fenster", text)
        self.assertIn("Kein vollständiges Kalenderfenster", text)
        self.assertIn("| 1 | 5 | 1 | -1,000 (02.06.2000 bis 28.05.2001) | 1,500 | 3,000 | 20,0 | 50,0 | 25,0 | 2 | 3 |", text)
        self.assertNotIn("Korrektur", text)

    def test_fester_tradepfad_ohne_drawdown(self):
        text = sb.bericht(daten([dict(raster(12)[0], methode="Fester Tradepfad", mar="", dd_pct=0)]), "Fest")
        self.assertIn("Fester Tradepfad", text)
        self.assertIn("kein MAR definiert", text)
        self.assertNotIn("Korrektur", text)
        self.assertNotIn("Niedrigster MAR", text)

    def test_vergleich_zeigt_nachteile_trotz_besserem_gesamt_mar(self):
        rows = raster(24)
        rows[0].update(mar=-1, dd_pct=2, cagr_pct=-2)
        rows[1].update(mar="", dd_pct=0)
        rows[-1].update(mar=3, cagr_pct=3)
        ref = daten(raster(24)[::-1])
        text = sb.bericht(daten(rows), "Version 2", ref, "Version 1")
        self.assertIn("Gesamtzeitraum ist **besser**", text)
        self.assertIn("| 1 | 13 | 0 | 11 | 1 | 1 |", text)
        self.assertIn("| 2 | 1 | 1 | 0 | 0 | 0 |", text)
        self.assertIn("| Alle Fenster | 14 | 1 | 11 | 1 | 1 | 1,000 / 1,000 | -1,000 / 1,000 | 2,000 / 1,000", text)
        self.assertIn("Größter MAR-Rückgang um 2,000000 im Zeitraum 02.01.2000 bis 28.12.2000", text)
        self.assertIn("Größter DD-Anstieg um 1,000000 Prozentpunkte", text)
        self.assertIn(hashlib.sha256(ref).hexdigest(), text)
        self.assertIn("manuell abgleichen", text)
        self.assertNotIn("Erste Version", text)
        self.assertIn("**Gemischter Befund.** Das Urteil bleibt offen. Bisherige Referenz beibehalten.", text)
        self.assertIn("| Januar | 1 | 2 | 2 / 2 | 50,0 / 0,0 | 0,0 / 0,0 | 0,0 / 0,0 | "
                      "2,000 (01.2000 → 01.2001) / 0,000 (01.2000 → 01.2001) |", text)
        self.assertIn("| Monat | 2 | 1 | 1 / 1 | 0,0 / 0,0 | 100,0 / 0,0 | 100,0 / 0,0 | – / – |", text)
        self.assertIn("**Aktuell.** 2001 lieferte 100,0 %", text)
        self.assertIn("einschließlich Verlusten -2,000 Prozentpunkte", text)
        self.assertIn("**Referenz.** 2000 lieferte 50,0 %", text)

    def test_vergleich_nenner_je_version_und_kein_sprung_ueber_luecken(self):
        def reihe(werte):
            return daten([dict(w, mar=x, cagr_pct=x or 0, dd_pct=int(x is not None))
                          for w, x in zip(raster(16, 2), werte, strict=True)])

        text = sb.bericht(reihe([1, 2, None, -1, 3]), "Neu", reihe([3, 2, 1, 3, 2]), "Alt")
        self.assertIn("| Monat | 1 | 5 | 4 / 5 | 20,0 / 0,0 | 50,0 / 80,0 | 25,0 / 40,0 | "
                      "4,000 (06.2000 → 07.2000) / 2,000 (05.2000 → 06.2000) |", text)
        self.assertIn("**Referenz.** Keine positiven Kalenderjahre", text)
        text = sb.bericht(reihe([1, None, 3, None, 1]), "Neu", reihe([None] * 5), "Alt")
        self.assertIn("| Monat | 1 | 5 | 3 / 0 | 0,0 / 0,0 | 33,3 / – | 33,3 / – | – / – |", text)

    def test_hoehere_konzentration_trotz_besserem_mar_ist_gemischt(self):
        rows = raster(24)
        for w in rows:
            w.update(mar=2, cagr_pct=2)
        rows[0].update(mar=2, dd_pct=2, cagr_pct=4)
        ref = [dict(w, mar=1, cagr_pct=2, dd_pct=2) for w in raster(24)]
        text = sb.bericht(daten(rows), "Neu", daten(ref), "Alt")
        self.assertIn("Fenster mit niedrigerem MAR · 0. Fenster mit höherem DD · 0.", text)
        self.assertIn("**Aktuell.** 2000 lieferte 66,7 %", text)
        self.assertIn("**Gemischter Befund.**", text)
        self.assertNotIn("Gemischter Befund", sb.bericht(daten(rows), "Neu", daten(rows), "Alt"))

    def test_vergleich_verlangt_passende_grenzen_und_beide_argumente(self):
        raw = daten(raster(12))
        for ref in [raster(12, 1), raster(13), [dict(raster(12)[0], letzter_tag="2000-12-29")]]:
            with self.assertRaisesRegex(ValueError, "Vergleich abgelehnt"):
                sb.bericht(raw, "Neu", daten(ref), "Alt")
        luecke = raster(24)
        del luecke[5]
        with self.assertRaisesRegex(ValueError, "Unvollständiges Monatsraster"):
            sb.bericht(daten(raster(24)), "Neu", daten(luecke), "Alt")
        for args in [(None, "Alt"), (raw, None)]:
            with self.assertRaises(ValueError):
                sb.bericht(raw, "Neu", *args)

    def test_fehlerhafte_eingaben(self):
        rows = raster(24)
        for fehler in [rows[1:], rows + rows[:1], [dict(rows[0], erster_tag="2000-01-03"), *rows[1:]],
                       [dict(rows[0], netto_usd=-1)], [dict(rows[0], netto_usd="NaN")],
                       [dict(rows[0], einstiege=2, abschluesse=1)],
                       [dict(rows[0], netto_usd=2, realisiert_usd=1, offen_usd=0)],
                       [dict(rows[0], mar=3)], [dict(rows[0], dd_pct=-1)]]:
            with self.assertRaises(ValueError):
                sb.bericht(daten(fehler), "Neu")
        with self.assertRaises(ValueError):
            sb.bericht(daten(rows), "Neu\n[fremd](extern)")

    def test_cli_wiederholbar_und_ohne_private_pfade(self):
        self.csv.write_bytes(daten(raster(12)))
        self.ref.write_bytes(self.csv.read_bytes())
        cmd = [sys.executable, sb.__file__, "--csv", self.csv, "--name", "Lokal", "--output", self.ziel,
               "--referenz", self.ref, "--referenz-name", "Bisher"]
        subprocess.run(cmd, check=True)
        text = self.ziel.read_bytes()
        self.assertIn(b"Gesamtzeitraum ist **gleich**", text)
        self.assertNotIn(b"privat.csv", text)
        self.assertNotIn(bytes(self.csv.parent), text)
        subprocess.run(cmd, check=True)
        self.assertEqual(self.ziel.read_bytes(), text)
        self.ref.write_bytes(daten(raster(13)))
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(self.ziel.read_bytes(), text)

    def test_ausgabe_schuetzt_fremde_dateien_und_bestehenden_stand(self):
        self.csv.write_bytes(daten(raster(12)))
        self.ref.symlink_to(self.csv)
        for ziel in [self.csv, self.ref]:
            with self.assertRaises(ValueError):
                sb.ausgabe(self.csv, "A", ziel)
        sb.ausgabe(self.csv, "A", self.ziel)
        text = self.ziel.read_bytes()
        with self.assertRaises(ValueError):
            sb.ausgabe(self.csv, "B", self.ziel)
        with patch.object(sb.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            sb.ausgabe(self.csv, "A", self.ziel)
        self.assertEqual(self.ziel.read_bytes(), text)
        self.assertEqual(list(self.ziel.parent.iterdir()), [self.ziel])
