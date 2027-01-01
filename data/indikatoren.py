#!/usr/bin/env python3
"""SPX-Tagesdaten, 30 Schluss-Signale und acht Phasen aus lokalen Kursdateien."""
import argparse
import csv
import datetime as dt
import math
from pathlib import Path
import statistics as st
import tempfile

SEKTOREN = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")
NAMES = [
    "SMA_7_30", "EMA_20_50", "SMA200", "Supertrend", "Parabolic_SAR", "LinReg30",
    "DMI", "RSI14", "ROC20", "MACD_Hist", "Aroon", "TSI",
    "RSI2", "IBS", "BB20", "CCI20", "Stoch14", "Keltner",
    "Donchian10", "ATR_Spur", "Vortex", "DPO", "HMA20", "ER10",
    "Sektorbreite", "Breitenimpuls", "Volumenstrom", "VIX_Abstand",
    "Abwaertsvarianz", "Volumenschub",
]
PHASEN = (
    "Aufwärts stärker", "Aufwärts schwächer", "Abwärts stärker", "Abwärts schwächer",
    "Ruhig", "Unruhig", "Stress", "Erholung",
)
START = "2003-01-02"  # Start der rekursiven Glättung
AUSGABE = "2007-01-01"
NEUE_KURSREGEL = "2027-01-01"
KURS = ["Date", "Open", "High", "Low", "Close", "Volume"]
VIX = ["DATE", "OPEN", "HIGH", "LOW", "CLOSE"]
SPX = ["DATE", "SPX"]
# Fehlerhafte Eröffnungen im Bestand. Der verwendete Schluss liegt in der Spanne.
VIX_AUSNAHMEN = {
    "2004-10-26": (19.54, 16.87, 15.97, 16.39),
    "2004-11-08": (2.58, 14.48, 13.68, 13.8),
    "2006-02-08": (41.6, 13.61, 12.76, 12.83),
}


def zeilen(path, kopf):
    """Erwartet sortierte CSV, auch bei den beiden .json-Dateien."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != kopf:
            raise ValueError(f"{path.name}: erwartet {','.join(kopf)}")
        zuletzt = ""
        for row in reader:
            try:
                if len(row) != len(kopf):
                    raise ValueError(f"{len(kopf)} Felder erwartet")
                datum = (dt.date.fromisoformat(row[0]) if kopf == KURS else
                         dt.datetime.strptime(row[0], "%m/%d/%Y").date())
                tag = datum.isoformat()
                if kopf == KURS and (tag != row[0] or datum.weekday() > 4):
                    raise ValueError(f"ungültiger Handelstag {row[0]}")
                if tag <= zuletzt:
                    raise ValueError(f"doppeltes oder unsortiertes Datum {tag}")
                zuletzt = tag
                if tag < START:
                    continue
                werte = tuple(map(float, row[1:]))
                if not all(map(math.isfinite, werte)):
                    raise ValueError(f"{tag}: nicht endlicher Wert")
                if kopf == KURS:
                    o, h, l, c, vol = werte
                    if not 0 < l <= min(o, c) <= max(o, c) <= h:
                        raise ValueError(f"{tag}: ungültige OHLC-Spanne")
                    null_erlaubt = path.name == "kurs_GSPC.csv" and tag == "2023-05-24"
                    if not vol.is_integer() or vol < 0 or (not vol and not null_erlaubt):
                        raise ValueError(f"{tag}: ungültiges Volumen")
                elif min(werte) <= 0:
                    raise ValueError(f"{tag}: Indexwert muss positiv sein")
                elif kopf == VIX and VIX_AUSNAHMEN.get(tag) != werte:
                    o, h, l, c = werte
                    if not l <= min(o, c) <= max(o, c) <= h:
                        raise ValueError(f"{tag}: ungültige VIX-Spanne")
                yield tag, werte
            except ValueError as exc:
                raise ValueError(f"{path.name}, Zeile {reader.line_num}: {exc}") from exc


def lade(inputs):
    inputs = Path(inputs)
    gspc = dict(zeilen(inputs / "kurs_GSPC.csv", KURS))
    dates = list(gspc)
    if not dates or dates[0] != START or dates[-1] < AUSGABE:
        raise ValueError(f"kurs_GSPC.csv: Vorlauf ab {START} und Daten ab 2007 erforderlich")
    if sum(t < AUSGABE for t in dates) < 201:
        raise ValueError("kurs_GSPC.csv: zu wenig Vorlauf")
    for a, b in zip(dates, dates[1:]):
        if (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days > 7:
            raise ValueError(f"kurs_GSPC.csv: große Datenlücke {a} bis {b}")

    def passend(name, kopf):
        reihe = dict(zeilen(inputs / name, kopf))
        fehlt = gspc.keys() - reihe.keys()
        if fehlt:
            raise ValueError(f"{name}: Handelstag {min(fehlt)} fehlt")
        # Cboe führt auch einzelne Werte außerhalb des Aktienkalenders.
        if kopf == KURS:
            extra = reihe.keys() - gspc.keys()
            if extra:
                raise ValueError(f"{name}: abweichender Handelstag {min(extra)}")
        return [reihe[t] for t in dates]

    cboe = [x[0] for x in passend("SPX_CBOE.json", SPX)]
    vix = [x[3] for x in passend("VIX.json", VIX)]
    spy = passend("kurs_SPY.csv", KURS)
    sektoren = [[x[3] for x in passend(f"kurs_{s}.csv", KURS)] for s in SEKTOREN]
    o, h, l, original = [[round(x[k], 2) for x in gspc.values()] for k in range(4)]
    close = original.copy()
    for i, t in enumerate(dates):
        offiziell = round(cboe[i], 2)
        differenz = abs(offiziell-original[i])
        if t >= NEUE_KURSREGEL:
            if differenz > .001 * original[i]:
                raise ValueError(f"{t}: SPX-Schlüsse weichen um mehr als 0,1 % voneinander ab")
            close[i] = offiziell
        elif differenz > (min(8, .003 * original[i]) if t < "2022" else .005):
            raise ValueError(f"{t}: unplausible historische SPX-Schlussdifferenz")
        if t == "2018-11-29":
            if original[i] not in (2737.80, 2737.76):
                raise ValueError(f"{t}: historische Kurskorrektur nicht mehr anwendbar")
            close[i] = 2737.76
        if not 0 < l[i] <= close[i] <= h[i]:
            raise ValueError(f"{t}: verwendeter SPX-Schluss {close[i]} außerhalb Low/High")
    return dates, o, h, l, close, original, cboe, vix, spy, sektoren


def sign(x):
    return (x > 1e-10) - (x < -1e-10)


def div(a, b):
    return a / b if b else 0


def diff(x, y):
    return [a - b for a, b in zip(x, y)]


def delta(x):
    return [0] + diff(x[1:], x)


def ma(x, n):
    return [sum(x[max(0, i-n+1):i+1]) / min(i+1, n) for i in range(len(x))]


def ema(x, n, alpha=None):
    k = alpha or 2 / (n+1)
    a = x[0]
    out = []
    for val in x:
        a = k * val + (1-k) * a
        out.append(a)
    return out


def rma(x, n):
    return ema(x, n, 1/n)


def wma(x, n):
    out = []
    for i in range(len(x)):
        y = x[max(0, i-n+1):i+1]
        out.append(sum((j+1) * v for j, v in enumerate(y)) * 2 / (len(y) * (len(y)+1)))
    return out


def berechnen(inputs):
    """Rückgabe ab 2007 in voller Genauigkeit, Signalreihenfolge gemäß NAMES."""
    dates, O, H, L, C, original, cboe, vf, spy, sektoren = lade(inputs)
    dc, dh, dl = map(delta, (C, H, L))
    tr = [max(h-l, abs(h-c), abs(l-c)) for h, l, c in zip(H, L, [C[0]] + C)]
    fast5, a10, a14, slow50 = (rma(tr, n) for n in (5, 10, 14, 50))
    plus = rma([h if h > 0 and h > -l else 0 for h, l in zip(dh, dl)], 14)
    minus = rma([-l if l < 0 and -l > h else 0 for h, l in zip(dh, dl)], 14)
    dp = [100 * div(v, a) for v, a in zip(plus, a14)]
    dn = [100 * div(v, a) for v, a in zip(minus, a14)]
    adx = rma([100 * div(abs(p-n), p+n) for p, n in zip(dp, dn)], 14)

    def rsi(n):
        pos = rma([max(0, k) for k in dc], n)
        return [100 * div(a, b) for a, b in zip(pos, rma(list(map(abs, dc)), n))]

    r14, r2, r3 = map(rsi, (14, 2, 3))
    m7, m30, m200 = (ma(C, n) for n in (7, 30, 200))
    e20, e50 = ema(C, 20), ema(C, 50)
    mac = diff(ema(C, 12), ema(C, 26))
    ms = ema(mac, 9)
    hist = diff(mac, ms)
    tsi = [div(a, b) for a, b in zip(ema(ema(dc, 25), 13), ema(ema(list(map(abs, dc)), 25), 13))]
    hm = wma(diff([2*t for t in wma(C, 10)], wma(C, 20)), 4)
    sf, vol = [x[3] for x in spy], [int(x[4]) for x in spy]
    votes = [[sign(v-m) for v, m in zip(vals, ma(vals, 50))] for vals in sektoren]
    br = [sum(z) for z in zip(*votes)]
    hlc = [(h+l+c)/3 for h, l, c in zip(H, L, C)]
    rel = [a/c for a, c in zip(a14, C)]
    rb = ma(rel, 100)

    def phase(i):
        if not slow50[i]:
            raise ValueError(f"{dates[i]}: ATR50 ist null")
        if fast5[i]/slow50[i] > 1.25 or rel[i] > 1.5*rb[i]:
            return PHASEN[7] if C[i] > m7[i] and r14[i] > r14[i-3] else PHASEN[6]
        if adx[i] >= 20:
            weak = adx[i] < adx[i-3]
            if dp[i] > dn[i] and C[i] > e20[i]:
                return PHASEN[1] if weak else PHASEN[0]
            if dn[i] > dp[i] and C[i] < e20[i]:
                return PHASEN[3] if weak else PHASEN[2]
        return PHASEN[4] if rel[i] <= rb[i] else PHASEN[5]

    def volumen(i):
        fenster = vol[i-19:i+1]
        strom = sum(vol[j] * sign(sf[j]-sf[j-1]) for j in range(i-19, i+1))
        return strom / sum(fenster), vol[i] / st.mean(fenster)

    af = .02
    rise = C[1] > C[0]
    sar = L[0] if rise else H[0]
    edge = H[1] if rise else L[1]
    upper = lower = don = 0
    direction = atrdir = 1
    rg = [0.0] * len(dates)
    raw, sigs = [], {}
    for i in range(1, len(dates)):
        day, close, h, l = dates[i], C[i], H[i], L[i]
        sar += af * (edge-sar)
        if rise and sar > l:
            rise, sar, af, edge = False, max(h, edge), .02, l
        elif not rise and sar < h:
            rise, sar, af, edge = True, min(l, edge), .02, h
        elif rise and h > edge:
            edge, af = h, min(.2, af+.02)
        elif not rise and l < edge:
            edge, af = l, min(.2, af+.02)
        sar = min([sar]+L[max(0, i-2):i]) if rise else max([sar]+H[max(0, i-2):i])
        ub, lb = (h+l)/2 + 3*a10[i], (h+l)/2 - 3*a10[i]
        if ub < upper or C[i-1] > upper:
            upper = ub
        if lb > lower or C[i-1] < lower:
            lower = lb
        if direction == 1:
            direction = -1 if close > upper else 1
        else:
            direction = 1 if close < lower else -1
        stline = upper if direction > 0 else lower
        if i < 200:
            continue
        a = C[i-29:i+1]
        slope = sum((j-14.5)*v for j, v in enumerate(a)) / 2247.5
        rg[i] = st.mean(a) + 14.5*slope
        hh, ll = max(H[i-10:i]), min(L[i-10:i])
        don = 1 if close > hh else -1 if close < ll else don
        tl, th = max(C[i-9:i+1]) - 2*a14[i], min(C[i-9:i+1]) + 2*a14[i]
        atrdir = -1 if close < tl else 1 if close > th else atrdir
        if day < AUSGABE:
            continue
        x = C[i-19:i+1]
        sd, mid = st.pstdev(x), st.mean(x)
        z = div(close-mid, sd)
        t = hlc[i-19:i+1]
        tm = st.mean(t)
        cci = div(t[-1]-tm, .015*st.mean(abs(b-tm) for b in t))
        stlo, sthi = min(L[i-13:i+1]), max(H[i-13:i+1])
        sto = 100 * div(close-stlo, sthi-stlo)
        ku, kl = e20[i] + 2*a14[i], e20[i] - 2*a14[i]
        revh, revl = H[i-25:i+1][::-1], L[i-25:i+1][::-1]
        au, ad = 100 - 4*revh.index(max(revh)), 100 - 4*revl.index(min(revl))
        ar = au-ad
        tr_sum = sum(tr[i-13:i+1])
        if not tr_sum:
            raise ValueError(f"{day}: True Range über 14 Tage ist null")
        vi1 = sum(abs(H[j]-L[j-1]) for j in range(i-13, i+1)) / tr_sum
        vi2 = sum(abs(L[j]-H[j-1]) for j in range(i-13, i+1)) / tr_sum
        er = div(abs(close-C[i-10]), sum(map(abs, dc[i-9:i+1])))
        flow, vj = volumen(i-1)
        flow_now, mag = volumen(i)
        dnvol = div(sum(min(0, k)**2 for k in dc[i-19:i+1]), sum(k*k for k in dc[i-19:i+1]))
        vx, vm = vf[i-2], st.mean(vf[i-11:i-1])
        ibs = div(close-l, h-l) if h > l else 0.5

        vix_heute = st.mean(vf[i-9:i+1])
        vix_gestern = st.mean(vf[i-10:i])
        row = dict(
            Datum=day, Open=O[i], High=h, Low=l, Close=close,
            ADX14=adx[i], DI_Plus14=dp[i], DI_Minus14=dn[i], DI_Differenz=dp[i]-dn[i],
            ADX_3T_Aenderung=adx[i]-adx[i-3], DMI_Quelle="Berechnet",
            Sektorbreite=br[i], Breitenimpuls=br[i]-br[i-5],
            SPY_Volumenstrom=flow_now, SPY_Volumenschub=mag, SPY_Volumen=vol[i],
            VIX_Close=vf[i], VIX_SMA10=vix_heute, VIX_Abstand=vix_heute-vf[i],
            SMA7=m7[i], SMA30=m30[i], EMA20=e20[i], EMA50=e50[i], SMA200=m200[i],
            Supertrend=stline, Supertrend_Richtung=-direction, Parabolic_SAR=sar,
            LinReg30=rg[i], LinReg30_Aenderung=rg[i]-rg[i-1],
            RSI14=r14[i], ROC20_pct=100*(close/C[i-20]-1),
            MACD=mac[i], MACD_Signal=ms[i], MACD_Hist=hist[i],
            Aroon_Up=au, Aroon_Down=ad, Aroon_Oszillator=ar,
            TSI=tsi[i], RSI2=r2[i], IBS=ibs,
            BB20_Mitte=mid, BB20_oben=mid+sd*2, BB20_unten=mid-sd*2, BB20_Z=z,
            CCI20=cci, Stoch14=sto, Keltner_oben=ku, Keltner_unten=kl,
            Donchian10_oben=hh, Donchian10_unten=ll, Donchian_Richtung=don,
            ATR14=a14[i], ATR_Spur_unten=tl, ATR_Spur_oben=th, ATR_Spur_Richtung=atrdir,
            Vortex_Plus=vi1, Vortex_Minus=vi2, DPO_kausal=close-m30[i-16],
            HMA20=hm[i], HMA20_Aenderung=hm[i]-hm[i-1], ER10=er,
            Sektorbreite_T1=br[i-1], Breitenimpuls_T1=br[i-1]-br[i-6],
            SPY_Volumenstrom_T1=flow, VIX_T1=vf[i-1], VIX_T2=vx,
            VIX_SMA10_T2=vm, VIX_Abstand_T2=vm-vx, Abwaertsvarianz_Anteil=dnvol,
            SPY_Volumenschub_T1=vj, SPY_Volumen_T1=vol[i-1], RSI3=r3[i],
        )
        row.update({s+"_Stimme_T1": q[i-1] for s, q in zip(SEKTOREN, votes)})
        row.update(
            ADX14_lokal=adx[i], DI_Plus14_lokal=dp[i], DI_Minus14_lokal=dn[i],
            Vortex_Differenz=vi1-vi2, SMA7_minus_SMA30=m7[i]-m30[i],
            EMA20_minus_EMA50=e20[i]-e50[i], ATR5=fast5[i], ATR50=slow50[i],
            SMA5=st.mean(C[i-4:i+1]), VIX_SMA10_T1=vix_gestern,
            VIX_Abstand_T1=vix_gestern-vf[i-1],
        )
        row.update({s+"_Stimme": q[i] for s, q in zip(SEKTOREN, votes)})
        row.update(
            Close_Quelle=original[i], Phase_Schluss=phase(i), Phase_vor_Open=phase(i-1),
            Block=("Training" if day < "2017" else
                   "Validierung" if day < NEUE_KURSREGEL else "Fortschreibung"),
            Close_Cboe=cboe[i], Differenz_Cboe=round(close-round(cboe[i], 2), 2),
        )
        if len(row) != 107 or any(not math.isfinite(x) for x in row.values() if not isinstance(x, str)):
            raise ValueError(f"{day}: unvollständiges oder ungültiges Ergebnis")
        raw.append(row)
        # Entspricht der Reihenfolge von NAMES. Signalzeit ist der Tagesschluss.
        flags = [
            m7[i]-m30[i], e20[i]-e50[i], close-m200[i], -direction, close-sar, rg[i]-rg[i-1],
            dp[i]-dn[i], r14[i]-50, close-C[i-20], hist[i], ar, tsi[i],
            1 if r2[i] < 10 else -1 if r2[i] > 90 else 0,
            1 if round(ibs, 10) < .2 else -1 if round(ibs, 10) > .8 else 0,
            1 if z < -2 else -1 if z > 2 else 0,
            1 if cci < -100 else -1 if cci > 100 else 0,
            1 if sto < 20 else -1 if sto > 80 else 0,
            1 if close < kl else -1 if close > ku else 0,
            don, atrdir, vi1-vi2, close-m30[i-16], hm[i]-hm[i-1], close-C[i-10] if er > .3 else 0,
            br[i-1], br[i-1]-br[i-6], flow, vm-vx, .5-dnvol, dc[i-1] if vj > 1.5 else 0,
        ]
        sigs[day] = list(map(sign, flags))
    return raw, sigs


def schreibe(path, spalten, zeilen):
    def formatieren(x):
        return str(round(x, 8)).replace(".", ",") if isinstance(x, float) else x

    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(spalten)
        for zeile in zeilen:
            writer.writerow(map(formatieren, zeile))


def export(inputs, output):
    raw, sigs = berechnen(inputs)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        ziel = Path(temp)
        schreibe(ziel / "tage.csv", list(raw[0]), (r.values() for r in raw))
        schreibe(ziel / "signale.csv", ["Datum", *NAMES],
                 ([d, *s] for d, s in sigs.items()))
        schreibe(ziel / "abweichungen.csv",
                 ["Datum", "Close", "Close_Yahoo", "Close_Cboe", "Differenz_Cboe"],
                 ((r["Datum"], r["Close"], r["Close_Quelle"], r["Close_Cboe"], r["Differenz_Cboe"])
                  for r in raw if r["Differenz_Cboe"] or r["Close_Quelle"] != r["Close"]))
        for file in ziel.iterdir():
            file.replace(output / file.name)
    return len(raw), raw[-1]["Datum"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True, help="Ordner mit den 13 Kursdateien")
    parser.add_argument("--output", type=Path, required=True, help="Zielordner für die CSV-Dateien")
    args = parser.parse_args()
    try:
        anzahl, ende = export(args.inputs, args.output)
    except (ValueError, OSError, csv.Error, ArithmeticError) as exc:
        parser.error(str(exc))
    print(f"{anzahl} Handelstage bis {ende}, 107 Felder und {len(NAMES)} Signale")


if __name__ == "__main__":
    main()
