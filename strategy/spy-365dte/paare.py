"""Kausale SPX-Schlusssignale und OO-Termine zur nächsten Sitzung, 10 Uhr ET."""
from __future__ import annotations

import argparse
import csv
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

MODELLE = ("CSV01", "CSV03", "E02", "P01")
PHASEN = ("Aufwärts stärker", "Aufwärts schwächer", "Abwärts stärker",
          "Abwärts schwächer", "Ruhig", "Unruhig", "Stress", "Erholung")
FELDER = ("Close SMA7 EMA20_minus_EMA50 SMA200 DI_Plus14_lokal DI_Minus14_lokal "
          "RSI14 MACD_Hist HMA20_Aenderung ATR5 ATR14 ATR50 ADX14_lokal "
          "VIX_T2 VIX_Abstand_T2 Breitenimpuls_T1 IBS ATR_Spur_Richtung").split()
START = "2017-01-01"
EPS = 1e-10


@dataclass(frozen=True)
class Einstieg:
    quelle: str
    signal: str
    termin: str


@dataclass(frozen=True)
class Paar:
    einstieg: Einstieg
    signal_aus: str
    termin_aus: str


def pruefen(tag, vorher):
    datum = tag.get("Datum", "")
    d = date.fromisoformat(datum)
    if d.isoformat() != datum or d.weekday() > 4 or (vorher and datum <= vorher["Datum"]):
        raise ValueError(f"{datum}: ungültiger oder nicht aufsteigender Sitzungstag")
    if tag.get("Phase_Schluss") not in PHASEN or tag.get("Phase_vor_Open") not in PHASEN:
        raise ValueError(f"{datum}: unbekannte Phase")
    if vorher and tag["Phase_vor_Open"] != vorher["Phase_Schluss"]:
        raise ValueError(f"{datum}: Phase passt nicht zum Vortag")
    for feld in FELDER:
        x = tag.get(feld)
        if type(x) not in (int, float) or not math.isfinite(x):
            raise ValueError(f"{datum}: ungültiges Feld {feld}")
    if min(tag[k] for k in ("Close", "ATR5", "ATR14", "ATR50", "VIX_T2")) <= 0:
        raise ValueError(f"{datum}: Kurs, ATR und VIX müssen positiv sein")
    if not (0 <= tag["IBS"] <= 1 and 0 <= tag["ADX14_lokal"] <= 100
            and tag["ATR_Spur_Richtung"] in (-1, 1)):
        raise ValueError(f"{datum}: IBS, ADX oder ATR-Richtung außerhalb des Wertebereichs")


def schlusswechsel(tage):
    """Erst bei Änderung des Vorzeichens entsteht ein Auftrag. Keine Aufstockung."""
    tief = {}
    druck = None
    kern = False
    aktiv = set()
    vorher = None
    for i, t in enumerate(tage):
        pruefen(t, vorher)
        phase = PHASEN.index(t["Phase_Schluss"]) + 1
        alt = PHASEN.index(t["Phase_vor_Open"]) + 1
        c = t["Close"]
        frueh = sum((t["HMA20_Aenderung"] > EPS, t["MACD_Hist"] > EPS, c > t["SMA7"])) >= 2
        trend = sum((t["EMA20_minus_EMA50"] > EPS, c - t["SMA200"] > EPS,
                     t["DI_Plus14_lokal"] - t["DI_Minus14_lokal"] > EPS,
                     t["RSI14"] - 50 > EPS)) >= 3
        risiko = max(t["ATR5"] / c, t["ATR14"] / c, t["VIX_T2"] / 1600)
        if phase in (3, 7):
            druck = i
        erholung = ((druck is not None and i - druck <= 10 and phase in (1, 2, 4, 5, 6))
                    or (alt in (4, 6, 8) and phase in (1, 2, 5)))
        if risiko > .015 or not (frueh or trend):
            kern = False
        elif frueh and erholung:
            kern = True

        ibs = round(t["IBS"], 9)
        tiefschluss = vorher is not None and c < vorher["Close"] and ibs < .2
        warnung = t["Breitenimpuls_T1"] < 0 and t["VIX_Abstand_T2"] < -EPS
        for quelle, erlaubt, aus in (
            ("CSV01", t["ATR_Spur_Richtung"] < 0, phase in (7, 8)),
            ("CSV03", not (frueh and trend), warnung),
        ):
            # Erneuerung hat Vorrang. Die gerundete Modellgröße kann null sein.
            if tiefschluss and erlaubt:
                if round(8 * .02 / risiko) > 0:
                    tief[quelle] = i
                else:
                    tief.pop(quelle, None)
            elif quelle in tief and (aus or ibs > .75 or i - tief[quelle] >= 8):
                del tief[quelle]
        jetzt = set(tief)
        if kern:
            jetzt.add("CSV03")
        yield t, jetzt - aktiv, aktiv - jetzt
        vorher, aktiv = t, jetzt


def berechnen(tage, start=START):
    """Je Modell ein unabhängiges Buch. Am Schluss stehen nur Aufträge für morgen fest."""
    paare = {modell: [] for modell in MODELLE}
    positionen = {}
    auftraege = {}
    stichtag = None
    for tag, neu, ende in schlusswechsel(tage):
        datum = tag["Datum"]
        if datum >= start:
            for modell, quelle in auftraege.items():
                if modell in positionen:
                    paare[modell].append(Paar(positionen.pop(modell), stichtag, datum))
                else:
                    positionen[modell] = Einstieg(quelle, stichtag, datum)
        stichtag = datum
        stark = tag["ADX14_lokal"] > 25
        wahl = "CSV03" if stark else ("CSV01" if tag["ATR5"] / tag["ATR50"] <= 1.20 else None)
        kandidaten = {"CSV01": "CSV01", "CSV03": "CSV03",
                      "P01": "CSV03" if stark else None, "E02": wahl}
        auftraege = {}
        for modell, quelle in kandidaten.items():
            # Die Position sperrt bis einschließlich ihres Ausführungstags beim Verkauf.
            if modell in positionen:
                offen = positionen[modell].quelle
                if offen in ende:
                    auftraege[modell] = offen
            elif quelle in neu:
                auftraege[modell] = quelle
    if not stichtag:
        raise ValueError("Keine Sitzung vorhanden")
    if stichtag < start:
        return paare, []
    offen = []
    for modell in MODELLE:
        if modell in positionen:
            pos = positionen[modell]
            status = "Ausstieg ausstehend" if modell in auftraege else "Offen"
            offen.append((modell, pos.quelle, pos.signal, pos.termin + " 10:00", stichtag, status))
        elif modell in auftraege:
            offen.append((modell, auftraege[modell], stichtag, "", stichtag, "Einstieg ausstehend"))
    return paare, offen


def export(ziel: Path, paare, offen):
    ziel.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ziel) as tmp:
        def schreiben(datei, kopf, zeilen):
            with (Path(tmp) / datei).open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, lineterminator="\n")
                writer.writerow(kopf)
                writer.writerows(zeilen)

        verlauf = []
        for modell in MODELLE:
            zeilen = []
            for p in paare[modell]:
                op = p.einstieg.termin + " 10:00"
                cl = p.termin_aus + " 10:00"
                zeilen.append((op, cl))
                verlauf.append((modell, p.einstieg.quelle, p.einstieg.signal, op, p.signal_aus, cl))
            schreiben(modell + ".csv", ["OPEN_DATETIME", "CLOSE_DATETIME"], zeilen)
        schreiben("paarverlauf.csv", ["Modell", "Quelle", "Signal_Ein", "OPEN_DATETIME",
                                      "Signal_Aus", "CLOSE_DATETIME"], verlauf)
        schreiben("offen.csv", ["Modell", "Quelle", "Signal_Ein", "OPEN_DATETIME",
                                "Stichtag", "Status"], offen)
        for datei in Path(tmp).iterdir():
            datei.replace(ziel / datei.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from data.indikatoren import berechnen as indikatoren
    try:
        tage, _ = indikatoren(args.inputs)
        if not tage or tage[0]["Datum"] != "2007-01-03":
            raise ValueError("Vollständiger Vorlauf ab 03.01.2007 erforderlich")
        paare, offen = berechnen(tage)
        export(args.output, paare, offen)
    except (OSError, ValueError, KeyError, csv.Error, ArithmeticError) as exc:
        parser.error(str(exc))
    print(tage[-1]["Datum"], *(f"{m}={len(paare[m])}" for m in MODELLE), f"offen={len(offen)}")


if __name__ == "__main__":
    main()
