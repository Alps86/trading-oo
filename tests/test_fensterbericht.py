"""Lokale Integrationsprüfung. Nur Berichtskopien im Testordner bearbeiten."""
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from report import fenster, fensterbericht as fb

ARCHIV = Path(__file__).resolve().parents[1] / "data/bestand/archiv"
BASE = Path(os.environ.get("SPX_ARCHIV", ARCHIV / "ZehnJahre/SPXSwing")).resolve()
QUELLE = Path(os.environ.get("E02_INPUTS", ARCHIV / "Freitagsvergleich/E02")).resolve()


class Fensterdaten(unittest.TestCase):
    def test_optionale_spalten(self):
        fields = "start ende jahre januar cagr_pct dd_pct mar netto_usd einstiege abschluesse offen blockiert altposition"
        with tempfile.TemporaryDirectory() as tmp:
            pfad = Path(tmp) / "fenster.csv"
            for extra in ([], [0, "Fester Tradepfad"], [1, "E02-Signalneustart"], [-1, ""], [2, ""]):
                with pfad.open("w", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(fields.split() + (["zusatztrades", "methode"] if extra else []))
                    for y in fb.YEARS:
                        for i in range(121 - 12*y):
                            writer.writerow([fb.month(i), fb.month(i+12*y-1), y, int(i%12 == 0),
                                             1, 1, 1, 1000, 1, 1, 0, 0, 0] + extra)
                if extra and extra[0] not in (0, 1):
                    with self.assertRaises(ValueError):
                        fb.load(pfad)
                    continue
                section = fb.section(fb.load(pfad))
                self.assertEqual("Zusatztrade" in section, bool(extra and extra[0]))
                self.assertEqual("nicht nachgewiesen" in section, not extra)
                self.assertEqual("nicht neu ausgewählt" in section, bool(extra and extra[0] == 0))


@unittest.skipUnless(BASE.is_dir() and QUELLE.is_dir(),
                     "Benötigt den archivierten SPX-Bericht und die E02-Daten")
class Fensterbericht(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.original = BASE / "SPX-Report.html"
        self.content = self.original.read_bytes()
        self.report = self.work / self.original.name
        shutil.copyfile(self.original, self.report)
        self.csv = self.work / "fenster.csv"
        subprocess.run([sys.executable, fenster.__file__, "--quelle", QUELLE,
                        "--output", self.work], check=True)
        subprocess.run([sys.executable, fb.__file__, "--csv", self.csv,
                        "--bericht", self.report], check=True)
        self.page = self.report.read_text()
        for href in set(re.findall('href="([^"#]+)"', self.page)):
            if not href.startswith("https://"):
                self.assertTrue((BASE / href).is_file(), href)
                (self.work / href).symlink_to(BASE / href)

    @unittest.skipUnless(shutil.which("node"), "JavaScript-Prüfung benötigt Node.js")
    def test_javascript(self):
        subprocess.run(["node", BASE / "pruefe.js"], check=True, cwd=self.work)
        subprocess.run(["node", "-e", CHECK_JS], check=True, cwd=self.work)

    def test_report(self):
        page = self.page
        fb.update(self.report, self.csv)
        self.assertEqual(page, self.report.read_text())
        self.assertEqual((page.count(fb.NAV), page.count(fb.BEGIN), page.count(fb.END)), (1, 1, 1))
        before, tail = page.split(fb.BEGIN)
        section, after = tail.split(fb.END)
        self.assertEqual((before.replace(fb.NAV, "") + after).encode(), self.content)
        self.assertIn("<h2>SPY-365DTE", section)
        self.assertIn("19 von 550 Fenstern", section)
        self.assertIn("3 mit Januarstart", section)
        self.assertEqual(fb.insert(page.replace(fb.NAV, fb.OLD_NAV), fb.load(self.csv)), page)
        self.assertEqual(section.count('data-e02f="'), 75)
        self.assertEqual(section.count('class="e02f-bar"'), 10)
        for label in ("10,1 % <small>(11)", "3,1 % <small>(3)", "50,5 % <small>(55)", "16,4 % <small>(10)"):
            self.assertIn(label, section)
        self.assertLess(section.index("CAGR</dt>"), section.index("Drawdown</dt>"))
        lines = self.csv.read_text().splitlines()
        for bad in (lines[:-1], lines + [lines[1]], lines[:1] + [lines[1].replace("2017-12", "2018-01")] + lines[2:]):
            broken = self.work / "inkorrekt.csv"
            broken.write_text("\n".join(bad))
            with self.assertRaises(ValueError):
                fb.update(self.report, broken)
            self.assertEqual(page, self.report.read_text())
        self.assertEqual(self.original.read_bytes(), self.content)


CHECK_JS = r"""
const assert = require('node:assert/strict');
const page = require('node:fs').readFileSync('SPX-Report.html','utf8').split('<!-- e02f-beginn -->')[1].split('<!-- e02f-ende -->')[0];
const elements = Object.fromEntries([...page.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],{}]));
const byId = name => elements['e02f-'+name], section = elements['e02-fenster'];
const buttons = [...page.matchAll(/data-e02f="([^"]+)" aria-label="([^"]+)"/g)]
 .map(m=>({dataset:{e02f:m[1]},label:m[2],setAttribute(k,v){this[k]=v}}));
section.querySelectorAll = () => buttons;
byId('panel').scrollIntoView = () => {};
require('node:vm').runInNewContext(page.split('<script>')[1].split('</script>')[0],
  {document:{getElementById:name=>elements[name]}});
assert.equal(byId('title').textContent,'01/2017 – 12/2026 · MAR 1,459');
assert.equal(byId('v0').textContent,'2,107 %');
assert.equal(byId('v1').textContent,'1,444 %');
assert.equal(byId('v2').textContent,'23.179,00 USD');
assert.equal(byId('v3').textContent,127);
for(const button of buttons){
 section.onclick({target:button});
 assert(button.label.endsWith(byId('title').textContent));
 assert.equal(button['aria-pressed'],'true');
}
const seen = new Set();
let extra = 0;
for (let y=1; y<=10; y++){
 const duration=byId('years'),start=byId('start');
 duration.value=y; duration.onchange();
 assert.equal(start.innerHTML.split('<option ').length-1,121-y*12);
 for (let i=0; i<=120-y*12; i++){
   start.value=i; start.onchange();
   const label = byId('title').textContent;
   if (byId('v8').textContent) {
     assert(byId('v8').textContent.startsWith('1 Zusatztrade '));
     extra++;
   }
   if (label.startsWith('01/2024 – 12/2024')) {
     assert.equal(byId('v2').textContent,'467,00 USD');
     assert(byId('v8').textContent);
   }
   assert(!seen.has(label)); seen.add(label);
   const month = m=>String(m%12+1).padStart(2,'0')+'/'+(2017+Math.floor(m/12));
   assert(label.startsWith(month(i)+' – '+month(i+y*12-1)+' · MAR '));
   assert.equal(byId('v3').textContent,byId('v4').textContent+byId('v5').textContent);
 }
}
assert.equal(seen.size,550);
assert.equal(extra,19);
console.log('OK · 55 Kalenderzellen, 20 Extremwerte, 550 Detailansichten');
"""

if __name__ == "__main__":
    unittest.main()
