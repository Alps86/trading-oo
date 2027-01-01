"""Ergänzt eine Kopie des SPX-Berichts um die lokale E02-Fensteranalyse."""
import argparse
import csv
import json
import os
import tempfile
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from statistics import median

OLD_NAV = '<a href="#e02-fenster">E02 · Zeitfenster</a>'
NAV = '<a href="#e02-fenster">SPY-365DTE · Zeitfenster</a>'
BEGIN = '<!-- e02f-beginn -->'
END = '<!-- e02f-ende -->'
YEARS = range(1, 11)
COLORS = ('#92384c', '#825320', '#24558b', '#106553')
LABELS = ('MAR &lt; 0', '0 bis 1', '&gt; 1 bis 2', '&gt; 2')


def month(i):
    return f'{2017+i//12}-{i%12+1:02}'


def date(s):
    return s[5:] + '/' + s[:4]


def de(x, digits=2):
    return f'{x:,.{digits}f}'.translate(str.maketrans(',.', '.,'))


@dataclass(frozen=True)
class Window:
    start: str
    ende: str
    jahre: int
    januar: int
    cagr_pct: Decimal
    dd_pct: Decimal
    mar: Decimal
    netto_usd: Decimal
    einstiege: int
    abschluesse: int
    offen: int
    blockiert: int
    altposition: int
    zusatztrades: int = 0
    methode: str = ''

    @property
    def label(self):
        return date(self.start) + ' – ' + date(self.ende)

    @property
    def band(self):
        return int(self.mar >= 0) + int(self.mar > 1) + int(self.mar > 2)

    def details(self):
        extra = ''
        if self.zusatztrades:
            typ = 'Zusatztrade' if self.zusatztrades == 1 else 'Zusatztrades'
            extra = f'{self.zusatztrades} {typ} gegenüber dem fortlaufenden Konto (in den Einstiegen enthalten).'
        return [self.label, de(self.mar, 3), de(self.cagr_pct, 3) + ' %',
                de(self.dd_pct, 3) + ' %', de(self.netto_usd) + ' USD', self.einstiege,
                self.abschluesse, self.offen, self.blockiert, 'ja' if self.altposition else 'nein', extra]


def load(path):
    windows = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        required = Window.__annotations__.keys() - {'zusatztrades', 'methode'}
        if not required <= set(header) or len(set(header)) != len(header):
            raise ValueError('Unvollständige oder doppelte Spalten')
        fields = {k: v for k, v in Window.__annotations__.items() if k in header}
        for line, row in enumerate(reader, 2):
            try:
                w = Window(**{k: kind(row[k]) for k, kind in fields.items()})
            except (TypeError, ValueError, ArithmeticError) as error:
                raise ValueError(f'Zeile {line} enthält ungültige Daten') from error
            key = w.jahre, w.start
            if (None in row or None in row.values() or key in windows or w.januar != int(w.start.endswith('-01'))
                    or not all(v.is_finite() for v in (w.mar, w.cagr_pct, w.dd_pct, w.netto_usd))
                    or w.dd_pct <= 0 or w.offen not in (0, 1) or w.altposition not in (0, 1)
                    or min(w.abschluesse, w.offen, w.blockiert) < 0
                    or not 0 <= w.zusatztrades <= w.einstiege
                    or w.einstiege != w.abschluesse + w.offen):
                raise ValueError(f'Zeile {line} ist doppelt oder unplausibel')
            windows[key] = w
    if len({w.methode for w in windows.values()}) > 1:
        raise ValueError('Unterschiedliche Fenstermethoden')
    groups = {}
    for y in YEARS:
        group = []
        for i in range(121 - 12*y):
            w = windows.pop((y, month(i)), None)
            if w is None or w.ende != month(i + 12*y - 1):
                raise ValueError(f'Fenster ab {month(i)} für {y} Jahr(e) fehlt oder endet falsch')
            group.append(w)
        groups[y] = group
    if windows:
        raise ValueError('Zusätzliche Fenster außerhalb des Untersuchungszeitraums')
    return groups


def button(w, index, extreme=''):
    label = f'{extreme} {w.label} · MAR {de(w.mar, 3)}'.strip()
    return (f'<button type="button" class="e02f-b{w.band}" data-e02f="{w.jahre},{index}" '
            f'aria-label="{label}" title="{label}">{de(w.mar, 3 if extreme else 2)}</button>')


def triangle(groups):
    years = range(2017, 2027)
    head = ''.join(f'<th scope="col">{year}</th>' for year in years)
    rows = []
    for i, start in enumerate(years):
        line = f'<tr><th scope="row">{start}</th>'
        if i:
            line += f'<td colspan="{i}" aria-hidden="true"></td>'
        for end in range(start, 2027):
            w = groups[end-start+1][i*12]
            line += f'<td>{button(w, i*12)}</td>'
        rows.append(line + '</tr>')
    return ('<table class="e02f-map" aria-label="MAR je Startjahr und Endjahr"><thead>'
            f'<tr><th>Von ↓ bis →</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>')


def distribution(groups):
    rows = []
    for y, group in groups.items():
        n = len(group)
        low = min(group, key=lambda w: w.mar)
        high = max(group, key=lambda w: w.mar)
        mid = median(w.mar for w in group)
        bands = [sum(w.band == i for w in group) for i in range(4)]
        bar = ''.join(f'<span class="e02f-b{i}" style="flex:{count}"></span>'
                      for i, count in enumerate(bands) if count)
        cells = ''
        for count in (sum(w.netto_usd < 0 for w in group), sum(bands[2:]), bands[3]):
            cells += f'<td>{de(100*count/n, 1)} % <small>({count})</small></td>'
        rows.append(f'<tr><th scope="row">{y} {"Jahr" if y == 1 else "Jahre"}</th><td>{n}</td>'
                    f'<td><div class="e02f-bar" aria-hidden="true">{bar}</div></td>'
                    f'<td>{de(mid, 3)}</td>{cells}'
                    f'<td>{button(low, group.index(low), "Minimum")}</td>'
                    f'<td>{button(high, group.index(high), "Maximum")}</td></tr>')
    return ('<table class="e02f-dist" aria-label="MAR aller Monatsstarts je Laufzeit">'
            '<thead><tr><th>Laufzeit</th><th>Anzahl</th><th>MAR-Verteilung</th><th>Median</th>'
            '<th>Verlust</th><th>MAR &gt; 1</th><th>MAR &gt; 2</th><th>Minimum</th><th>Maximum</th>'
            '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')


STYLE = """
#e02-fenster{font-variant-numeric:tabular-nums;scroll-margin-top:135px}
#e02-fenster h3{margin:18px 0 2px;font-size:16px}
#e02-fenster th{z-index:1}
#e02-fenster button{display:block;width:100%;padding:6px;border:0;border-radius:4px;
 color:#fff;font:inherit;font-weight:600;cursor:pointer;min-height:34px}
#e02-fenster button:hover,#e02-fenster button:focus-visible,#e02-fenster button[aria-pressed=true]{
 outline:2px solid #fff;outline-offset:-3px}
#e02-fenster .e02f-map td{padding:2px;border:0}
#e02-fenster .e02f-map th{text-align:center;border:0}
#e02-fenster .e02f-map button{min-width:52px}
#e02-fenster .e02f-dist td:nth-child(3){width:24%;min-width:140px}
#e02-fenster .e02f-dist th:nth-child(3){text-align:left}
#e02-fenster .e02f-dist small{display:inline-block;min-width:2.6em}
#e02-fenster .e02f-scroll{overflow:auto}
.e02f-bar,.e02f-key,.e02f-controls{display:flex;align-items:center}
.e02f-bar{border-radius:4px;overflow:hidden}
.e02f-bar span{height:16px}
.e02f-key,.e02f-controls{flex-wrap:wrap;gap:8px 14px;margin:12px 0}
.e02f-key span{font-size:13px;color:white;padding:2px 9px;border-radius:4px}
.e02f-main{display:grid;grid-template-columns: minmax(0, 2fr) minmax(320px, 1fr);gap:14px}
#e02f-panel{background:#0b1826;border-radius:10px;padding:12px;scroll-margin:150px 0 12px}
#e02f-panel h3{margin:0;color:#78dccb}
#e02f-panel dl{margin:0;display:grid;grid-template-columns:1fr 1fr;gap:10px}
#e02f-panel dt{font-size:13px;color:#b4c6d9}
#e02f-panel dd{margin:0;font-weight:600}
#e02f-panel select{font:inherit}
#e02f-v8:empty{display:none}
.e02f-controls label{font-size:13px;display:grid;gap:4px}
@media(max-width:1110px){
 .e02f-main{grid-template-columns:minmax(0,1fr)}
 #e02f-panel dl{grid-template-columns:repeat(auto-fit,minmax(125px,1fr))}
}
@media(max-width:720px){
 #e02-fenster,#e02f-panel{scroll-margin:8px 0}
 #e02-fenster .e02f-map button{min-width:48px;min-height:40px}
 #e02-fenster .e02f-dist button{min-height:40px}
 #e02f-panel select{font-size:16px}
 #e02f-panel{padding:9px}
}
""" + ''.join(f'.e02f-b{i}{{background:{color}}}' for i, color in enumerate(COLORS))


SCRIPT = """
(() => {
 const groups = __GROUPS__;
 const byId = id => document.getElementById('e02f-' + id);
 const section = document.getElementById('e02-fenster');
 const years = byId('years'), start = byId('start');
 function show(y, index, reveal) {
   years.value = String(y);
   start.innerHTML = groups[y].map((w,i) => '<option value="' + i + '">' + w[0].slice(0,7) + '</option>').join('');
   start.value = String(index);
   const detail = groups[y][index];
   byId('title').textContent = detail[0] + ' · MAR ' + detail[1];
   detail.slice(2).forEach((value,i) => byId('v' + i).textContent = value);
   for (const cell of section.querySelectorAll?.('button[data-e02f]') || []) {
     cell.setAttribute('aria-pressed', String(cell.dataset.e02f === y + ',' + index));
   }
   if (reveal) byId('panel').scrollIntoView({block:'nearest'});
 }
 section.onclick = event => {
   const key = event.target.dataset.e02f;
   if (key) show(...key.split(',').map(Number), true);
 };
 years.onchange = () => show(+years.value, Math.min(+start.value,groups[years.value].length - 1), false);
 start.onchange = () => show(+years.value, +start.value, false);
 show(10,0,false);
})();
"""


def section(groups):
    data = {y: [w.details() for w in group] for y, group in groups.items()}
    full = groups[10][0]
    keys = ''.join(f'<span class="e02f-b{i}">{name}</span>' for i, name in enumerate(LABELS))
    options = ''.join(f'<option value="{y}">{y} {"Jahr" if y==1 else "Jahre"}</option>' for y in YEARS)
    metrics = ('CAGR', 'Max. Drawdown', 'Netto', 'Einstiege', 'Abschlüsse', 'Am Ende offen',
               'Signale gesperrt', 'Altposition entfiel')
    details = full.details()
    fields = ''.join(f'<div><dt>{metric}</dt><dd id="e02f-v{i}">{value}</dd></div>'
                     for i, (metric, value) in enumerate(zip(metrics, details[2:-1], strict=True)))
    script = SCRIPT.replace('__GROUPS__', json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    stats = {y: f'{sum(w.mar > 2 for w in groups[y])} von {len(groups[y])}' for y in (1, 5)}
    if full.methode == 'E02-Signalneustart':
        method = ('Die Auswahl der Einstiege beginnt in jedem Fenster neu. '
                  'Grundlage sind die protokollierten Signale und die Tageswerte der OO-Trades.')
    elif full.methode == 'Fester Tradepfad':
        method = 'Fester Tradepfad. Die Trades wurden je Fenster nicht neu ausgewählt.'
    else:
        method = 'Eine Neuberechnung der Trades je Fenster ist nicht nachgewiesen.'
    extra = [w for group in groups.values() for w in group if w.zusatztrades]
    if extra:
        method += (f' In {len(extra)} von 550 Fenstern gibt es Zusatztrades gegenüber dem fortlaufenden Konto, '
                   f'darunter {sum(w.januar for w in extra)} mit Januarstart.')
    return f'''{BEGIN}<section id="e02-fenster"><style>{STYLE}</style>
<small>Lokale Rekonstruktion · Archivkennung E02 · SPY Long Call · 01.01.2017 – 30.12.2026</small>
<h2>SPY-365DTE · Wie oft liegt der MAR über 2?</h2>
<p>Bei einem Jahr Laufzeit liegt der MAR in <b>{stats[1]}</b> Fenstern über 2, bei fünf Jahren in <b>{stats[5]}</b> Fenstern.
Über die gesamten zehn Jahre beträgt der MAR <b>{de(full.mar,3)}</b>.</p>
<p>{method}</p>
<p>Jedes Fenster startet mit 100.000 USD ohne Position. Ein Einstieg kauft einen Kontrakt.
Unter 98.000 USD entfällt das Signal. Kosten sind enthalten. Die täglichen Depotwerte (NLV)
berücksichtigen offene Positionen auch am Fensterende. Der MAR teilt die jährliche Wachstumsrate (CAGR) durch den Betrag des maximalen Drawdowns.</p>
<h3>55 Kalenderfenster</h3>
<p>Zeile = Startjahr, Spalte = Endjahr. Wähle eine Zelle für die Details. Auf der Diagonale steht jeweils ein Kalenderjahr.</p>
<div class="e02f-key">{keys}</div>
<div class="e02f-main"><div class="e02f-scroll" tabindex="0" role="region" aria-label="Kalenderfenster">{triangle(groups)}</div>
<div id="e02f-panel">
<h3 id="e02f-title" aria-live="polite">{full.label} · MAR {de(full.mar,3)}</h3>
<div class="e02f-controls"><label>Laufzeit<select id="e02f-years">{options}</select></label>
<label>Startmonat<select id="e02f-start"></select></label></div>
<dl>{fields}</dl>
<p id="e02f-v8">{details[-1]}</p>
<p><small>Altpositionen aus der Zeit vor dem Start entfallen. „Signale gesperrt“ zählt wegen der Kapitalgrenze ausgelassene Einstiege.</small></p>
</div></div>
<h3>550 Fenster mit monatlich verschobenem Start</h3>
<p>Die 55 Januarstarts sind enthalten. Die Fenster überlappen sich und bilden keine unabhängigen Versuche.
Es gibt keine Zufallsauswahl. Der letzte verfügbare Handelstag ist der 30.12.2026.</p>
<p>Verlust bedeutet Netto unter null. In Klammern steht die Anzahl. Die Schwellen gelten vor Rundung.
Wähle Minimum oder Maximum für Details zum jeweils ersten passenden Fenster.</p>
<div class="e02f-key">{keys}</div>
<div class="e02f-scroll" tabindex="0" role="region" aria-label="Verteilung je Laufzeit">{distribution(groups)}</div>
<p><small>Die Hauptwerte oben stammen aus dem archivierten Gesamtlauf. Die lokal rekonstruierten
Fenster können davon abweichen. Für die einzelnen Fenster gab es keine separaten Option-Omega-Läufe.</small></p>
<script>{script}</script></section>{END}'''


def insert(page, groups):
    anchor = '<a href="#optionenrang">OO-Rangliste</a>'
    origin = '<section id="optionenrang">'
    if page.count(BEGIN) != page.count(END) or page.count(BEGIN) > 1:
        raise ValueError('Beschädigter Fensterabschnitt')
    if BEGIN in page:
        page = page[:page.index(BEGIN)] + page[page.index(END, page.index(BEGIN)) + len(END):]
    page = page.replace(NAV, '').replace(OLD_NAV, '')
    if (page.count(anchor) != 1 or page.count(origin) != 1 or 'id="e02-fenster"' in page
            or '<h2>E02 führt' not in page.split(origin, 1)[1].split('</section>', 1)[0]):
        raise ValueError('Kein eindeutiger OO-Bericht mit Spitzenreiter E02')
    page = page.replace(anchor, anchor + NAV)
    pos = page.index('</section>', page.index(origin)) + len('</section>')
    return page[:pos] + section(groups) + page[pos:]


def update(report, source):
    archiv = Path('bestand/archiv/ZehnJahre/SPXSwing/SPX-Report.html')
    original = Path(__file__).resolve().parents[1] / 'data' / archiv
    if (report.is_symlink() or report.resolve().parts[-len(archiv.parts):] == archiv.parts
            or (original.exists() and report.samefile(original))):
        raise ValueError('Bitte eine separate Berichtskopie verwenden')
    content = report.read_bytes()
    updated = insert(content.decode('utf-8'), load(source)).encode('utf-8')
    if updated != content:
        with tempfile.NamedTemporaryFile(dir=report.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(updated)
                f.close()
                tmp.chmod(report.stat().st_mode & 0o777)
                os.replace(tmp, report)
            finally:
                tmp.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, required=True)
    parser.add_argument('--bericht', type=Path, required=True)
    args = parser.parse_args()
    update(args.bericht, args.csv)
    print('SPY-365DTE · 55 Kalenderfenster und 550 Monatsstarts einschließlich Januar')
