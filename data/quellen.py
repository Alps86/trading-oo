#!/usr/bin/env python3
"""SPX-Rohdaten ab 2003 fortschreiben. Siehe QUELLEN.md für Quellen und Grenzen."""
import argparse
import csv
import json
import math
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TAG = timedelta(days=1)
START = date(2003, 1, 1)
YAHOO = "^GSPC SPY XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
DATEIEN = {"SPX": "SPX_CBOE.json", "VIX": "VIX.json",
           **{s: f"kurs_{s.lstrip('^')}.csv" for s in YAHOO}}
KOPF = {"SPX": "DATE,SPX", "VIX": "DATE,OPEN,HIGH,LOW,CLOSE",
        **dict.fromkeys(YAHOO, "Date,Open,High,Low,Close,Volume")}
SONDERSCHLUSS = set(map(date.fromisoformat, (
    "2004-06-11", "2007-01-02", "2012-10-29", "2012-10-30",
    "2018-12-05", "2025-01-09")))
# Im Originalbestand dokumentierte VIX-Eröffnungen außerhalb der Handelsspanne.
VIX_AUSNAHMEN = {
    date(2004, 10, 26): (19.54, 16.87, 15.97, 16.39),
    date(2004, 11, 8): (2.58, 14.48, 13.68, 13.8),
    date(2006, 2, 8): (41.6, 13.61, 12.76, 12.83),
}


def karfreitag(jahr):
    # Gregorianische Osterformel nach Meeus/Jones/Butcher
    a = jahr % 19
    b, c = divmod(jahr, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat, rest = divmod(h + l - 7 * m + 114, 31)
    return date(jahr, monat, rest + 1) - 2 * TAG


@cache
def feiertage(jahr):
    def beobachtet(monat, tag):
        d = date(jahr, monat, tag)
        return d + {5: -TAG, 6: TAG}.get(d.weekday(), 0 * TAG)

    def wochentag(monat, ab, ziel=0):
        d = date(jahr, monat, ab)
        return d + ((ziel - d.weekday()) % 7) * TAG

    neujahr = date(jahr, 1, 1)
    tage = {neujahr + (neujahr.weekday() == 6) * TAG, wochentag(1, 15),
            wochentag(2, 15), karfreitag(jahr), wochentag(5, 25), beobachtet(7, 4),
            wochentag(9, 1), wochentag(11, 22, 3), beobachtet(12, 25)}
    if jahr >= 2022:
        tage.add(beobachtet(6, 19))
    return tage | SONDERSCHLUSS


def handelstag(d):
    return d.weekday() < 5 and d not in feiertage(d.year)


def stichtag(bis=None, jetzt=None):
    ortszeit = (jetzt or datetime.now(NY)).astimezone(NY)
    d = ortszeit.date()
    if bis and bis > d:
        raise ValueError(f"--bis {bis} liegt in der Zukunft")
    if ortszeit.hour < 18:
        d -= TAG
    d = min(d, bis or d)
    while not handelstag(d):
        d -= TAG
    if d < START:
        raise ValueError("Keine abgeschlossene Sitzung ab 2003")
    return d


def abruf(url):
    anfrage = Request(url, headers={"User-Agent": "Mozilla/5.0 (SPX historical prices)"})
    for versuch in range(3):
        try:
            with urlopen(anfrage, timeout=30) as antwort:
                if antwort.status != 200 or not antwort.url.startswith("https://"):
                    raise ValueError("Unerwartete HTTP-Antwort")
                return antwort.read().decode("utf-8-sig")
        except (URLError, TimeoutError, ConnectionError) as exc:
            if versuch == 2 or (isinstance(exc, HTTPError) and exc.code < 500):
                raise
            time.sleep(2 ** versuch)


def csv_lesen(symbol, text, ab=None, bis=None):
    zeilen = csv.reader(text.splitlines(), strict=True)
    if next(zeilen, None) != KOPF[symbol].split(","):
        raise ValueError("Falscher CSV-Kopf")
    daten = {}
    letzter = date.min
    for zeile in zeilen:
        if len(zeile) != KOPF[symbol].count(",") + 1:
            raise ValueError(f"Falsche Spaltenzahl nach {letzter}")
        datum, *werte = zeile
        if symbol in YAHOO:
            d = iso_datum(datum)
        else:
            d = datetime.strptime(datum, "%m/%d/%Y").date()
        if d <= letzter:
            raise ValueError(f"Duplikat oder Reihenfolgefehler am {d}")
        letzter = d
        if (ab is None or ab <= d) and (bis is None or d <= bis):
            daten[d] = werte
    return daten


def herunterladen(symbol, ab, bis):
    if symbol not in YAHOO:
        url = f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{symbol}_History.csv"
        return csv_lesen(symbol, abruf(url), ab, bis)

    def epoch(d):
        return int(datetime.combine(d, datetime.min.time(), NY).timestamp())

    parameter = urlencode({"period1": epoch(ab), "period2": epoch(bis + TAG), "interval": "1d"})
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?{parameter}"
    chart = json.loads(abruf(url))["chart"]
    if chart.get("error"):
        raise ValueError(f"Yahoo meldet {chart['error']}")
    result, = chart["result"]
    meta = result["meta"]
    if (meta["symbol"], meta["dataGranularity"], meta["exchangeTimezoneName"],
            meta["currency"]) != (symbol, "1d", NY.key, "USD"):
        raise ValueError("Unerwartetes Symbol, Intervall, Zeitzone oder Währung")
    quote_data, = result["indicators"]["quote"]
    spalten = [quote_data[k] for k in ("open", "high", "low", "close", "volume")]
    daten = {}
    for zeit, *werte in zip(result["timestamp"], *spalten, strict=True):
        d = datetime.fromtimestamp(zeit, NY).date()
        if not ab <= d <= bis or (daten and d <= next(reversed(daten))):
            raise ValueError(f"Unerwartetes oder doppeltes Yahoo-Datum {d}")
        if any(type(x) not in (int, float) for x in werte):
            raise ValueError(f"Fehlender oder ungültiger Kurs am {d}")
        daten[d] = list(map(str, werte))
    return daten


def pruefen(symbol, daten, soll):
    fehlend = soll - daten.keys()
    if fehlend:
        raise ValueError(f"Veraltet oder lückenhaft, fehlt ab {min(fehlend)}")
    vorige = None
    for d, zeile in sorted(daten.items()):
        if d < START and symbol not in YAHOO:
            continue  # historischer Cboe-Vorlauf außerhalb der Auswertung
        if d not in soll:
            if symbol == "VIX" and d.weekday() < 5 and d in feiertage(d.year):
                pass
            elif symbol == "SPX" and d == date(2026, 12, 6) and float(zeile[0]) == 7297.07:
                continue
            else:
                raise ValueError(f"Unerwarteter Kalendertag {d}")
        kurse = tuple(map(float, zeile[:4]))
        if not all(math.isfinite(x) and x > 0 for x in kurse):
            raise ValueError(f"Ungültiger Kurs am {d}")
        c = kurse[-1]
        if len(kurse) == 4:
            o, h, l, c = kurse
            if not l <= min(o, c) <= max(o, c) <= h:
                if symbol != "VIX" or VIX_AUSNAHMEN.get(d) != kurse:
                    raise ValueError(f"OHLC widersprüchlich am {d}")
            if h / l > (5 if symbol == "VIX" else 1.8):
                raise ValueError(f"Unplausible Tagesbreite am {d}")
        if symbol in YAHOO:
            volumen = int(zeile[4])
            if volumen < 0 or (volumen == 0 and (symbol, d) != ("^GSPC", date(2023, 5, 24))):
                raise ValueError(f"Ungültiges Volumen am {d}")
        unten, oben = (0.25, 4) if symbol == "VIX" else (0.60, 1.40)
        if vorige and not unten <= c / vorige <= oben:
            raise ValueError(f"Kurssprung am {d}, Split oder Datenfehler prüfen")
        vorige = c


def zeilentext(symbol, d, werte):
    datum = d.isoformat() if symbol in YAHOO else d.strftime("%m/%d/%Y")
    return ",".join([datum, *werte])


def laden(symbol, alt, soll, bis, ab, protokoll):
    fehlend = soll - alt.keys()
    if any(d > bis for d in fehlend):
        raise ValueError(f"Unvollständiger Bestand nach --bis {bis}")
    anfang = min(fehlend, default=None)
    if ab:
        anfang = min(anfang or ab, ab)
    daten = alt.copy()
    if anfang:
        # Eine Sitzung überlappen, damit Splits/Revisionssprünge auffallen.
        davor = max((d for d in soll if d < anfang), default=None)
        start = davor or anfang
        neu = herunterladen(symbol, start, bis)
        luecken = {d for d in soll if start <= d <= bis} - neu.keys()
        if luecken:
            raise ValueError(f"Quelle veraltet oder lückenhaft, fehlt ab {min(luecken)}")
        for d, werte in neu.items():
            if d in alt:
                try:
                    gleich = list(map(float, alt[d])) == list(map(float, werte))
                except ValueError:
                    gleich = False
                if gleich:
                    continue
                if not ab or d < ab:
                    raise ValueError(f"Abweichung am {d} vor Abrufgrenze, --from prüfen")
                protokoll.append({"datei": DATEIEN[symbol], "datum": str(d),
                                  "alt": alt[d], "neu": werte})
            daten[d] = werte
    pruefen(symbol, daten, soll)
    return daten


def speichern(pfad, aenderungen):
    # Der Aufrufer arbeitet in einer isolierten Kopie. Erst nach allen Prüfungen
    # die Dateien tauschen, bei regulären Schreibfehlern bereits getauschte zurück.
    with tempfile.TemporaryDirectory(dir=pfad) as tmp:
        tmp = Path(tmp)
        for name, inhalt in aenderungen.items():
            (tmp / name).write_bytes(inhalt)
            if (pfad / name).exists():
                os.link(pfad / name, tmp / (name + ".bak"))
        fertig = []
        try:
            for name in aenderungen:
                os.replace(tmp / name, pfad / name)
                fertig.append(name)
        except BaseException:
            for name in reversed(fertig):
                backup = tmp / (name + ".bak")
                if backup.exists():
                    os.replace(backup, pfad / name)
                else:
                    (pfad / name).unlink()
            raise


def aktualisieren(pfad, ab=None, bis=None, jetzt=None):
    ziel = stichtag(bis, jetzt)
    if ab and (ab < START or ab > ziel):
        raise ValueError("--from muss zwischen 2003-01-01 und dem Enddatum liegen")
    cache = {}
    stand = ziel
    for symbol, name in DATEIEN.items():
        quelle = pfad / name
        if quelle.is_symlink():
            raise ValueError(f"{name} ist ein Symlink")
        try:
            inhalt = quelle.read_bytes() if quelle.exists() else b""
            alt = csv_lesen(symbol, inhalt.decode("utf-8-sig")) if inhalt else {}
        except (ValueError, csv.Error) as exc:
            raise ValueError(f"{name}: {exc}") from exc
        stand = max(stand, max((d for d in alt if handelstag(d)), default=ziel))
        cache[symbol] = alt
    if stand > stichtag(None, jetzt):
        raise ValueError(f"Bestand enthält offene oder zukünftige Sitzung {stand}")
    soll = {d for n in range((stand - START).days + 1) if handelstag(d := START + n * TAG)}
    bericht = {"bis": str(ziel), "stand": str(stand), "neu": {},
               "revisionen": [], "abweichungen_spx_ab_2027": []}
    aenderungen = {}
    for symbol, name in DATEIEN.items():
        alt = cache[symbol]
        try:
            daten = laden(symbol, alt, soll, ziel, ab, bericht["revisionen"])
        except Exception as exc:
            raise ValueError(f"{name}: {exc}") from exc
        cache[symbol] = daten
        bericht["neu"][name] = len(daten) - len(alt)
        if daten != alt:
            zeilen = [KOPF[symbol]] + [zeilentext(symbol, d, v) for d, v in sorted(daten.items())]
            aenderungen[name] = ("\n".join(zeilen) + "\n").encode()
    for d in sorted(soll):
        yahoo = round(float(cache["^GSPC"][d][3]), 2)
        cboe = round(float(cache["SPX"][d][0]), 2)
        # Bis 2021 gibt es bekannte Originaldifferenzen von bis zu 7,89 Punkten.
        if d.year >= 2027 and yahoo != cboe:
            hoch, tief = (round(float(x), 2) for x in cache["^GSPC"][d][1:3])
            if not tief <= cboe <= hoch or abs(yahoo - cboe) > 0.001 * yahoo:
                raise ValueError(f"SPX-Schlusskurs {d} außerhalb Toleranz")
            bericht["abweichungen_spx_ab_2027"].append(
                {"datum": str(d), "yahoo": yahoo, "cboe": cboe})
        elif abs(yahoo - cboe) > (min(8, 0.003 * yahoo) if d.year <= 2021 else 0.005):
            raise ValueError(f"SPX-Schlusskurs {d} widersprüchlich, Yahoo {yahoo}, Cboe {cboe}")
    if aenderungen:
        pfad.mkdir(parents=True, exist_ok=True)
        speichern(pfad, aenderungen)
    return bericht


def iso_datum(text):
    d = date.fromisoformat(text)
    if d.isoformat() != text:
        raise ValueError("Format YYYY-MM-DD erwartet")
    return d


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True, help="Isolierter Rohdatenordner")
    parser.add_argument("--from", type=iso_datum, dest="ab", help="Neuabruf ab YYYY-MM-DD")
    parser.add_argument("--bis", type=iso_datum, help="Inklusive YYYY-MM-DD")
    args = parser.parse_args()
    try:
        ergebnis = aktualisieren(args.inputs, args.ab, args.bis)
    except Exception as exc:
        sys.exit(f"Quellenaktualisierung abgebrochen: {exc}")
    print(json.dumps(ergebnis, ensure_ascii=False))


if __name__ == "__main__":
    main()
