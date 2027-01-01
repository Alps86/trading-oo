"""Lokale Tests und optionaler Bytevergleich des vollständigen historischen Standes."""
import hashlib
import os
import unittest
from datetime import date, timedelta
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from data import indikatoren

paare = import_module("strategy.spy-365dte.paare")

ARCHIV = Path(__file__).resolve().parents[1] / "data/bestand/archiv/ZehnJahre/SPXSwing/inputs"
INPUTS = Path(os.environ.get("PAARE_INPUTS", ARCHIV)).resolve()


def tag(i, **werte):
    datum = date(2017, 1, 3) + timedelta(days=i + 2 * ((i + 1) // 5))
    t = dict(Datum=datum.isoformat(), Phase_Schluss="Ruhig", Phase_vor_Open="Ruhig",
             Close=1000, SMA7=1000, EMA20_minus_EMA50=-1, SMA200=1010,
             DI_Plus14_lokal=10, DI_Minus14_lokal=15, RSI14=45, MACD_Hist=-1,
             HMA20_Aenderung=-1, ATR5=12, ATR14=10, ATR50=10, ADX14_lokal=25,
             VIX_T2=16, VIX_Abstand_T2=1, Breitenimpuls_T1=1, IBS=.5, ATR_Spur_Richtung=-1)
    return dict(t, **werte)


def beispiel(**werte):
    return [tag(0), tag(1, **dict(dict(Close=990, IBS=.1), **werte)),
            tag(2, IBS=.8), tag(3)]


class SignalTest(unittest.TestCase):
    def test_schluss_vor_termin(self):
        tage = beispiel()
        for i, status in enumerate([None, "Einstieg ausstehend", "Ausstieg ausstehend", None], 1):
            p, offen = paare.berechnen(tage[:i])
            self.assertEqual(len(p["E02"]), int(i == 4))
            self.assertEqual([x[-1] for x in offen if x[0] == "E02"], [status] if status else [])
            if i == 2:
                self.assertTrue(all(x[3] == "" for x in offen))
        self.assertEqual(p["E02"], [paare.Paar(paare.Einstieg("CSV01", "2017-01-04", "2017-01-05"),
                                              "2017-01-05", "2017-01-06")])
        self.assertEqual(p["P01"], [])

    def test_schwellen(self):
        for adx, atr, wahl in [(25, 12, "CSV01"), (25, 12.000001, None), (25.000001, 15, "CSV03")]:
            p, _ = paare.berechnen(beispiel(ADX14_lokal=adx, ATR5=atr))
            self.assertEqual([s.einstieg.quelle for s in p["E02"]], [wahl] if wahl else [])
            self.assertEqual(len(p["P01"]), int(adx > 25))
        for kw in [dict(IBS=.20), dict(Close=1000), dict(VIX_T2=600)]:
            p, _ = paare.berechnen(beispiel(**kw))
            self.assertFalse(any(p.values()))

    def test_sperre_am_ausstiegstag(self):
        tage = [tag(0), tag(1, Close=990, IBS=.1, SMA7=950, HMA20_Aenderung=1, RSI14=60,
                            SMA200=980, EMA20_minus_EMA50=1),
                tag(2, Close=980, IBS=.1, ATR_Spur_Richtung=1, Phase_Schluss="Stress", ADX14_lokal=30),
                tag(3, Phase_vor_Open="Stress", IBS=.8), tag(4)]
        p, _ = paare.berechnen(tage)
        self.assertEqual(len(p["E02"]), 1)
        self.assertEqual(p["E02"], p["CSV01"])
        self.assertEqual(p["P01"][0].einstieg.termin, p["E02"][0].termin_aus)

    def test_erneuerung_und_acht_sitzungen(self):
        tage = [tag(0), tag(1, Close=990, IBS=.1),
                tag(2, Close=980, IBS=.1, Breitenimpuls_T1=-1, VIX_Abstand_T2=-1)]
        tage += [tag(i, IBS=.75) for i in range(3, 12)]
        p, _ = paare.berechnen(tage)
        for modell in ("CSV01", "CSV03"):
            self.assertEqual(len(p[modell]), 1)
            self.assertEqual(p[modell][0].signal_aus, tage[10]["Datum"])

    def test_kern_und_risiko(self):
        tage = [tag(0, Phase_Schluss="Stress"),
                tag(1, Phase_vor_Open="Stress", MACD_Hist=1, HMA20_Aenderung=1, ADX14_lokal=26),
                tag(2, HMA20_Aenderung=1, MACD_Hist=1, ATR5=15, IBS=.9),
                tag(3, HMA20_Aenderung=1, MACD_Hist=1, ATR5=15.001), tag(4)]
        p, _ = paare.berechnen(tage)
        self.assertEqual(p["P01"], p["E02"])
        self.assertEqual(p["P01"][0].signal_aus, tage[3]["Datum"])
        self.assertEqual(p["P01"][0].termin_aus, "2017-01-09")

    def test_keine_uebernahme_alter_positionen(self):
        tage = beispiel()
        tage[0]["Datum"], tage[1]["Datum"], tage[2]["Datum"] = "2016-12-28", "2016-12-29", "2016-12-30"
        for n in (1, 2, 3, 4):
            p, o = paare.berechnen(tage[:n])
            self.assertFalse(any(p.values()) or o)

    def test_fortschreibung_ohne_erfundenen_handelstag(self):
        tage = beispiel()
        for t, datum in zip(tage, ("2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05")):
            t["Datum"] = datum
        with TemporaryDirectory() as tmp:
            ziel = Path(tmp)
            for laenge in [2, 3, 4, 2]:
                paare.export(ziel, *paare.berechnen(tage[:laenge]))
                text = (ziel / "E02.csv").read_text()
                self.assertEqual(len(text.splitlines()), 2 if laenge == 4 else 1)
                if laenge == 4:
                    self.assertIn("2027-01-04 10:00,2027-01-05 10:00", text)
                if laenge == 2:
                    self.assertNotIn("2027", (ziel / "offen.csv").read_text())

    def test_datenfehler(self):
        with self.assertRaises(ValueError):
            paare.berechnen([])
        for kw in [dict(Datum="2017-01-03"), dict(Datum="2017-01-07"), dict(Datum="2017-01-02"),
                   dict(Phase_Schluss="?"), dict(Phase_vor_Open="Stress"), dict(ADX14_lokal=float("nan")),
                   dict(ATR50=0), dict(VIX_T2=None), dict(IBS=1.1)]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                paare.berechnen([tag(0), tag(1, **kw)])


# Kontrollsummen der extern erzeugten OO-Referenzen. Ausschließlich in den Tests.
REFERENZEN = {
    "CSV01": (154, "8edb20b7f9e67faa7b2742a6c9047476f286928332e013171af57ef28444e5b9"),
    "CSV03": (207, "2b3ed1bc6c2064547f46f963679c1641adf7ebc568406fc365c539620ebcd720"),
    "E02": (127, "9b476fd784d28d626795de6ebb900a42ec35e585efcdb43eb9fd659eeec6e18b"),
    "P01": (68, "b8e62a6b1554b95e374e4fa48dc0d14bf653bc43b5647f877aac131307bd764b"),
}


@unittest.skipUnless(INPUTS.is_dir() or "PAARE_INPUTS" in os.environ,
                     "Historischer Datenstand via PAARE_INPUTS")
class HistorieTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw, _ = indikatoren.berechnen(INPUTS)
        cls.tage = [t for t in raw if t["Datum"] <= "2026-12-30"]
        cls.paare, cls.offen = paare.berechnen(cls.tage)

    def test_referenzdateien(self):
        self.assertEqual(self.tage[-1]["Datum"], "2026-12-30")
        with TemporaryDirectory() as tmp:
            paare.export(Path(tmp), self.paare, self.offen)
            for modell, (anzahl, digest) in REFERENZEN.items():
                self.assertEqual(len(self.paare[modell]), anzahl)
                daten = (Path(tmp) / (modell + ".csv")).read_bytes()
                self.assertEqual(hashlib.sha256(daten).hexdigest(), digest)
        self.assertEqual(self.offen, [("CSV03", "CSV03", "2026-12-29", "2026-12-30 10:00",
                                       "2026-12-30", "Offen")])
        self.assertEqual(sum(p.einstieg.quelle == "CSV01" for p in self.paare["E02"]), 60)

    def test_zeitliche_praefixe(self):
        for ende in ["2017-03-31", "2017-04-03", "2017-04-04", "2019-06-03",
                     "2020-03-16", "2024-04-05", "2026-12-29"]:
            tage = [t for t in self.tage if t["Datum"] <= ende]
            p, offen = paare.berechnen(tage)
            for m, voll in self.paare.items():
                self.assertEqual(p[m], [s for s in voll if s.termin_aus <= ende])
                for s in voll:
                    if s.einstieg.signal <= ende < s.termin_aus:
                        pos = s.einstieg
                        zeit = pos.termin + " 10:00" if pos.termin <= ende else ""
                        status = ("Einstieg ausstehend" if not zeit else
                                  "Ausstieg ausstehend" if s.signal_aus == ende else "Offen")
                        self.assertIn((m, pos.quelle, pos.signal, zeit, ende, status), offen)


if __name__ == "__main__":
    unittest.main()
