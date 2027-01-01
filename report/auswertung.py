"""Neu berechenbare Einzeltests für SPX-Tagessignale, ohne externe Pakete."""

import argparse
import csv
import math
import sys
from calendar import isleap
from dataclasses import dataclass
from datetime import date
from html import escape
from itertools import zip_longest
from pathlib import Path

START = 100_000.0
FEE = 0.0002
NAMES = (
    "SMA_7_30 EMA_20_50 SMA200 Supertrend Parabolic_SAR LinReg30 DMI RSI14 "
    "ROC20 MACD_Hist Aroon TSI RSI2 IBS BB20 CCI20 Stoch14 Keltner Donchian10 "
    "ATR_Spur Vortex DPO HMA20 ER10 Sektorbreite Breitenimpuls Volumenstrom "
    "VIX_Abstand Abwaertsvarianz Volumenschub"
).split()
COLUMNS = (
    "Zeitraum Von Bis Signal Kosten_pct CAGR_pct DD_pct MAR Rendite_pct "
    "Einstiege Abschluesse Gewinne Treffer_pct Offen Kosten Endwert"
).split()
METRICS = {
    "ADX 14": "ADX14", "+DI / −DI": "DI_Plus14 DI_Minus14", "RSI 14": "RSI14",
    "ATR 14": "ATR14", "SMA 7 / 30": "SMA7 SMA30", "SMA 200": "SMA200",
    "VIX": "VIX_Close", "Sektorbreite": "Sektorbreite",
}
REQUIRED = {"Datum", "Open", "High", "Low", "Close", "Phase_Schluss", "Phase_vor_Open",
            *" ".join(METRICS.values()).split()}


@dataclass(frozen=True)
class Day:
    when: date
    opening: float
    close: float
    signals: tuple[int, ...]


def number(value):
    x = float(value.replace(",", "."))
    if not math.isfinite(x):
        raise ValueError(f"Unzulässige Zahl {value!r}")
    return x


def read_data(directory):
    days = []
    with ((directory / "tage.csv").open(encoding="utf-8-sig", newline="") as prices,
          (directory / "signale.csv").open(encoding="utf-8-sig", newline="") as signals):
        prices = csv.DictReader(prices, delimiter=";")
        signals = csv.DictReader(signals, delimiter=";")
        fields = prices.fieldnames or []
        if len(set(fields)) != 107 or len(fields) != 107 or not REQUIRED <= set(fields):
            raise ValueError("tage.csv benötigt die 107 Tagesfelder")
        if signals.fieldnames != ["Datum", *NAMES]:
            raise ValueError("signale.csv benötigt Datum und die 30 Signalnamen in Originalreihenfolge")
        for line, (p, s) in enumerate(zip_longest(prices, signals), 2):
            if not p or not s or p["Datum"] != s["Datum"]:
                raise ValueError(f"Zeile {line} hat kein gemeinsames Datum")
            if None in p or None in s or None in p.values() or None in s.values():
                raise ValueError(f"Zeile {line} hat eine abweichende Feldzahl")
            when = date.fromisoformat(p["Datum"])
            if when.isoformat() != p["Datum"] or when.year < 2007 or (days and when <= days[-1].when):
                raise ValueError(f"Datum {when} außerhalb der chronologischen Folge ab 2007")
            o, h, low, c = (number(p[key]) for key in ("Open", "High", "Low", "Close"))
            if not 0 < low <= min(o, c) <= max(o, c) <= h:
                raise ValueError(f"Unplausible Tageskurse am {when}")
            values = tuple(number(s[key]) for key in NAMES)
            if not set(values) <= {-1, 0, 1}:
                raise ValueError(f"Ungültiges Signal am {when}")
            days.append(Day(when, o, c, tuple(map(int, values))))
            latest = p
    if not days:
        raise ValueError("Keine Handelstage")
    if not latest["Phase_Schluss"].strip() or not latest["Phase_vor_Open"].strip():
        raise ValueError("Aktuelle Phase fehlt")
    return days, latest


def previous_close(directory, first):
    """Lies nur bis zum Starttag. Der Vorlauf enthält Rohkurse mit Nachkommastellen."""
    path = directory.resolve().parent / "inputs" / "kurs_GSPC.csv"
    try:
        source = path.open(encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        return None
    with source:
        reader = csv.DictReader(source)
        fields = reader.fieldnames or []
        if not {"Date", "Close"} <= set(fields) or len(set(fields)) != len(fields):
            raise ValueError(f"{path} benötigt eindeutige Spalten Date und Close")
        previous = close = None
        for line, row in enumerate(reader, 2):
            if None in row or None in row.values():
                raise ValueError(f"{path} hat eine abweichende Feldzahl in Zeile {line}")
            when = date.fromisoformat(row["Date"])
            if when.isoformat() != row["Date"] or (previous and when <= previous):
                raise ValueError(f"{path} hat kein fortlaufendes Datum in Zeile {line}")
            if when == first:
                return close
            if when > first:
                break
            previous = when
            close = round(number(row["Close"]), 2)
            if close <= 0:
                raise ValueError(f"{path} hat einen ungültigen Schlusskurs am {when}")
    raise ValueError(f"{path} enthält den ersten Handelstag {first} nicht")


def duration(first, last):
    """Kalenderjahre ab Jahresbeginn, solange der Block Anfang Januar startet."""
    start = first.year if first.timetuple().tm_yday <= 5 else (
        first.year + (first.timetuple().tm_yday - 1) / (365 + isleap(first.year)))
    december = date(last.year, 12, 31)
    if last.weekday() == 4 and (december - last).days <= 2:
        last = december
    end = last.year + last.timetuple().tm_yday / (365 + isleap(last.year))
    return end - start


def run(days, index=None, previous=None):
    """Signal zum Schluss, Änderung zur nächsten Eröffnung. None bezeichnet den Index."""
    cash = equity = peak = START
    lots = prior = entries = closed = wins = 0
    fees = drawdown = 0.0
    month_ends = {}
    for i, today in enumerate(days):
        if index is None:
            if previous is not None:
                equity *= today.close / previous
            previous = today.close
        elif i:
            yesterday = days[i - 1]
            target = yesterday.signals[index]
            if target != prior:
                prior = target
                daily_fees = 0.0
                if lots:
                    cost = abs(lots) * today.opening * FEE
                    cash += lots * today.opening - cost
                    daily_fees += cost
                    closed += 1
                    wins += cash > basis
                    lots = 0
                if target:
                    # Stückzahl steht bereits am Vortag fest, auch beim Richtungswechsel.
                    lots = int(target * equity * 0.99 / yesterday.close)
                    basis = cash
                    cost = abs(lots) * today.opening * FEE
                    daily_fees += cost
                    cash -= lots * today.opening + cost
                    entries += bool(lots)
                fees += daily_fees
            equity = cash + lots * today.close
            if equity <= 0:
                raise ValueError(f"Kapital aufgebraucht am {today.when} bei {NAMES[index]}")
        peak = max(peak, equity)
        drawdown = max(drawdown, 100 * (1 - equity / peak))
        month_ends[today.when.year, today.when.month] = equity

    years = duration(days[0].when, days[-1].when)
    cagr = 100 * ((equity / START) ** (1 / years) - 1) if years >= 1 else None
    result = dict(
        Von=days[0].when.isoformat(), Bis=days[-1].when.isoformat(),
        Signal="SPX" if index is None else NAMES[index], Kosten_pct=0 if index is None else FEE * 100,
        CAGR_pct=cagr, DD_pct=drawdown, MAR=cagr / drawdown if drawdown and cagr is not None else None,
        Rendite_pct=equity / (START / 100) - 100, Einstiege=entries, Abschluesse=closed, Gewinne=wins,
        Treffer_pct=100 * wins / closed if closed else None, Offen=lots, Kosten=fees, Endwert=equity,
    )
    return result, month_ends


def analyse(days, previous=None):
    periods = {}
    monthly = {}
    for label, lo, hi in (("Gesamt", 2007, 9999), ("2007–2016", 2007, 2016),
                          ("2017–2026", 2017, 2026), ("ab 2027", 2027, 9999)):
        block = [d for d in days if lo <= d.when.year <= hi]
        if not block:
            continue
        first = days.index(block[0])
        base = days[first - 1].close if first else previous
        rows = []
        for index in [None, *range(len(NAMES))]:
            result, ends = run(block, index, base)
            if label == "Gesamt":
                monthly[result["Signal"]] = ends
            rows.append(dict(Zeitraum=label, **result))
        # Auch ohne MAR sind die Regeln reproduzierbar geordnet.
        periods[label] = sorted(rows, key=lambda x: (
            x["MAR"] is None, -(x["MAR"] or 0), -x["Rendite_pct"], x["Signal"]))
    return periods, monthly


def german(value, places=2):
    if value is None:
        return "–"
    return f"{value:,.{places}f}".translate(str.maketrans(".,", ",."))


def display_date(iso):
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def table(head, body):
    labels = "".join(f'<th scope="col">{item}</th>' for item in head.split("|"))
    return (f'<div class="scroll" tabindex="0"><table><thead><tr>{labels}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def ranking(rows, latest):
    body = []
    directions = {0: "Neutral", 1: "Long", -1: "Short"}
    for row in rows:
        name = row["Signal"]
        label = "SPX · Index" if name == "SPX" else name.replace("_", " ")
        flag = "–" if name == "SPX" else directions[latest[NAMES.index(name)]]
        fields = [german(row[k]) for k in ("MAR", "CAGR_pct", "DD_pct", "Rendite_pct")]
        fields += (["–"] * 4 if name == "SPX" else [
            german(row["Treffer_pct"], 1), german(row["Abschluesse"], 0),
            german(row["Offen"], 0), german(row["Kosten"], 0)])
        body.append(f'<tr class="{"index" if name == "SPX" else ""}"><th scope="row">{label}</th>'
                    + "".join(f"<td>{x}</td>" for x in fields)
                    + f'<td class="{flag}">{flag}</td></tr>')
    return table("Signal|MAR|CAGR %|Max. DD %|Gesamt %|Treffer %|Trades|Offen (Stk.)|Kosten USD|Am Schluss", body)


def heatmap(ends):
    def cell(value):
        if value is None:
            return '<td>–</td>'
        tint = "20,168,139" if value >= 0 else "231,87,94"
        alpha = min(0.65, 0.075 * abs(value))
        return f'<td style="background:rgba({tint},{alpha:.2f})">{german(value, 1)}</td>'

    previous = START
    body = []
    for year in sorted({key[0] for key in ends}):
        base = previous
        cells = []
        for month in range(1, 13):
            end = ends.get((year, month))
            cells.append(cell(None if end is None else 100 * (end / previous - 1)))
            if end is not None:
                previous = end
        body.append(f'<tr><th scope="row">{year}</th>{"".join(cells)}'
                    + cell(100 * (previous / base - 1)) + "</tr>")
    return table("Jahr|Jan|Feb|Mär|Apr|Mai|Jun|Jul|Aug|Sep|Okt|Nov|Dez|Jahr %", reversed(body))


STYLE = """
*{box-sizing:border-box}body{background:#0b141f;color:#e5edf8;max-width:1250px;margin:auto;
font:14px/1.5 system-ui;padding:18px;font-variant-numeric:tabular-nums}
nav,header{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
nav{padding-bottom:10px;border-bottom:1px solid #27394b}nav span{margin-right:auto}
a,.Long{color:#74e9c5}a{text-underline-offset:3px}.Short{color:#ffa5a9}
h1,h2,p{margin:6px 0}h1{font-size:clamp(23px,3vw,32px);letter-spacing:-.7px}h2{font-size:19px}
section{background:#111f2f;border:1px solid #27394b;border-radius:12px;padding:14px;margin:12px 0}
p,small,summary,nav,th,.Neutral{color:#b4c6d9}small{font-size:13px}
aside{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
aside div{border-left:2px solid #395269;padding-left:10px}strong{display:block;font-size:17px}
summary,select{cursor:pointer}select{font:inherit;background:#193047;border:1px solid #466783;
color:white;padding:5px;border-radius:5px}label{margin-left:auto}
.scroll{overflow:auto;max-height:68vh}table{border-collapse:separate;border-spacing:0;width:100%;font-size:13px}
th,td{text-align:right;border-bottom:1px solid #27394b;padding:5px 8px;white-space:nowrap}
th{position:sticky;background:#111f2f;font-weight:550}thead th{top:0;z-index:2;background:#203449}
th:first-child{text-align:left;left:0}thead th:first-child{z-index:3}
tbody th{color:#e5edf8}tbody tr:hover,tbody tr:hover th{background:#1b344c}
.index td,.index th{color:#8acbff}td:nth-child(2){font-weight:600}
@media(max-width:700px){body{padding:9px}section{padding:10px}aside{grid-template-columns:1fr 1fr}
header{gap:4px}label{margin-left:0}td,th{padding:5px 6px}}
"""


def selector(label, options):
    choices = "".join(f"<option>{opt}</option>" for opt in options)
    return (f'<label>{label} <select autocomplete="off" onchange="'
            'for(const [i,t] of this.closest(\'section\').querySelectorAll(\'article\').entries())'
            f' t.hidden=i!==this.selectedIndex">{choices}</select></label>')


def report(days, latest, periods, monthly, archive, previous=None, archive_name="SPX-Report.html"):
    when = display_date(latest["Datum"])
    historical = f'<a href="{escape(archive_name)}">Hauptbericht ↗</a>' if archive else ""
    metrics = []
    for label, keys in METRICS.items():
        value = " / ".join(german(number(latest[k]), 0 if k == "Sektorbreite" else 2)
                           for k in keys.split())
        metrics.append(f"<div><small>{label}</small><strong>{value}</strong></div>")
    rankings = []
    for label, rows in periods.items():
        info = rows[0]
        start, end = display_date(info["Von"]), display_date(info["Bis"])
        hidden = "" if label == "Gesamt" else " hidden"
        signals = next(d.signals for d in reversed(days) if d.when.isoformat() == info["Bis"])
        short = " · Unter einem Jahr bleiben CAGR und MAR offen." if info["CAGR_pct"] is None else ""
        rankings.append(f'<article{hidden}><p>{start} – {end} · 30 Regeln und SPX{short}</p>'
                        f'{ranking(rows, signals)}</article>')
    maps = "".join(f'<article{"" if name == "SPX" else " hidden"}>{heatmap(ends)}</article>'
                   for name, ends in monthly.items())
    phase = escape(latest["Phase_Schluss"])
    before = escape(latest["Phase_vor_Open"])
    benchmark = (f"SPX ab dem vorherigen Schlusskurs von {german(previous)} Punkten."
                 if previous is not None else
                 "SPX ab dem ersten Schlusskurs der Tagesdatei. Der Vortagskurs fehlt.")
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SPX · Tagessignale vom {when}</title><style>{STYLE}</style></head>
<body><nav><span>SPX &nbsp; / &nbsp; {german(len(days), 0)} Handelstage · Stand {when}</span>
<a href="#tests">Einzeltests</a><a href="#monate">Monate</a><a href="backtests.csv">CSV ↓</a>{historical}</nav>
<h1>SPX {german(days[-1].close)} &nbsp;·&nbsp; {phase}</h1>
<p>Phase vor Eröffnung &nbsp; {before} &nbsp; → &nbsp; zum Schluss &nbsp; {phase}</p>
<section><aside>{''.join(metrics)}</aside></section>
<section id="tests"><header><h2>Tagessignale nach MAR</h2>{selector('Zeitraum', periods)}</header>
<p>Jede Regel handelt separat zur nächsten Eröffnung. Die letzte Spalte zeigt das Schlusssignal am Blockende.
Der SPX ist ein kostenfreier Kursindex. Diese Tests bilden keine Optionen ab.</p>
<p>{benchmark} Später beginnende Blöcke nutzen den letzten Schlusskurs vor Blockbeginn.</p>
<details><summary>Ausführung, Kosten und Kennzahlen</summary>
<p>Je Block 100.000 USD Startkapital, zunächst ohne Position. Bei Signalwechsel 99 % des letzten
Schlusskapitals geteilt durch den letzten Schlusskurs, auf ganze Stücke abgerundet.
Neutral stellt glatt. Long und Short kosten je Kauf und Verkauf 0,02 % vom Umsatz.
Keine Dividenden, Zinsen oder Leihkosten.</p>
<p>Max. DD misst den größten Rückgang vom bisherigen Höchststand auf Schlusskursbasis,
einschließlich offener Positionen. MAR ist CAGR geteilt durch Max. DD. Trades und Trefferquote
zählen nur geschlossene Positionen nach Kosten. Negative Stückzahlen stehen für Short.
Ein Strich bedeutet fehlenden oder nicht definierten Wert.</p></details>
{''.join(rankings)}</section>
<section id="monate"><header><h2>Monatsrenditen in %</h2>{selector('Gesamter Zeitraum', monthly)}</header>
<p>Durchgehende Rechnung seit {display_date(days[0].when.isoformat())} einschließlich offener Positionen.
Der letzte Monat und das letzte Jahr reichen bis {when}. Grün zeigt Gewinne, Rot Verluste.</p>
{maps}</section></body></html>"""


def export(directory):
    days, latest = read_data(directory)
    previous = previous_close(directory, days[0].when)
    if previous is None:
        print("SPX: Vortagskurs fehlt. Berechnung ab dem ersten Schlusskurs der Tagesdatei.",
              file=sys.stderr)
    periods, monthly = analyse(days, previous)
    original = directory / "SPX-Report.html"
    alias = directory / "spx.html"
    name = alias.name if original.is_file() and alias.is_file() and alias.samefile(original) else original.name
    page = report(days, latest, periods, monthly, original.is_file(), previous, name)
    with (directory / "backtests.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out, delimiter=";")
        writer.writerow(COLUMNS)
        for rows in periods.values():
            for row in rows:
                writer.writerow(str(round(x, 8)).replace(".", ",") if isinstance(x, float) else x
                                for x in (row[k] for k in COLUMNS))
    (directory / "aktuell.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Ordner mit tage.csv und signale.csv")
    args = parser.parse_args()
    try:
        export(args.output)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
