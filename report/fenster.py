"""Zeitfenster für sequenzielle Ein-Kontrakt-Trades mit frischem Konto."""
import argparse
import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D
from pathlib import Path


def pruefe(ok, hinweis):
    if not ok:
        raise ValueError(hinweis)


@dataclass(frozen=True)
class Trade:
    einstieg: date
    ausstieg: date
    netto: D


@dataclass(frozen=True)
class Tag:
    datum: date
    pnl: D
    trade: Trade | None


@dataclass
class Lauf:
    tage: list[Tag]
    parameter: dict
    befund: dict
    fills: dict[date, dict]


def manifest(text):
    return {name: sha for sha, name in (z.split("  ", 1) for z in text.splitlines())}


def archiv(quelle, eingaben=None):
    hashes = manifest((quelle / "SHA256SUMS").read_text())

    def geprueft(name):
        daten = (quelle / name).read_bytes()
        sha = hashlib.sha256(daten).hexdigest()
        pruefe(sha == hashes.get(name), f"Prüfsumme {quelle / name}")
        if eingaben is not None and name.startswith("get_"):
            pruefe(sha == eingaben.get(f"../{quelle.name}/{name}"), f"E02Plan-Eingabe {name}")
        return daten

    return geprueft


def lauf(quelle, eingaben=None):
    """Prüft die Daten vor der Fensterbildung gegen den archivierten Gesamtlauf."""
    geprueft = archiv(quelle, eingaben)

    def lese(name):
        return json.loads(geprueft(name), parse_float=D)

    befund = lese("Befund.json")
    test = lese("get_saved_backtest.json")
    p = test["parameters"]
    start = D(p["startingFunds"])
    grenze = D(p["capitalPerContract"])
    # Die älteren Vergleichsläufe enthalten nur Endsaldo und Nettogewinn.
    startwert = befund["startUSD"] if eingaben is None else befund["endwertUSD"] - befund["nettoUSD"]
    pruefe(befund["id"] == test["id"] and start == startwert
           and start > 0 and 0 < grenze <= start and p["allocationPercentage"] == 100
           and not p["closeOpenTradesAtTestCompletion"] and not befund["offen"],
           "Parameter oder offene Restposition im Gesamtlauf nicht unterstützt")
    risiko = csv.DictReader(geprueft("Risiko.csv").decode("utf-8-sig").splitlines())

    def seiten():
        files = sorted(quelle.glob("get_trade_log_*.json"), key=lambda f: int(f.stem.split("_")[-1]))
        pruefe(files, "Trade-Log fehlt")
        for file in files:
            log = lese(file.name)
            for werte in log["trades"]:
                yield dict(zip(log["tradeColumns"], werte, strict=True))

    fills = {}
    trades = []
    konto = start
    for t, r in zip(seiten(), risiko, strict=True):
        a, b = date.fromisoformat(t["dateOpened"]), date.fromisoformat(t["dateClosed"])
        pruefe(a < b and (not trades or trades[-1].ausstieg < a)
               and (b-a).days == t["daysInTrade"] and t["numberOfContracts"] == 1
               and f"{a} {t['timeOpened']}" == r["einstieg"]
               and f"{b} {t['timeClosed']}" == r["schluss"], f"Tradezeiten {a}")
        kosten = t["openingFees"] + t["closingFees"]
        netto = t["premiumPerContract"] - t["averageClosingCostPerContract"] - kosten
        pruefe(konto == D(r["kontoUSD"]) and -t["premiumPerContract"] == D(r["debitUSD"])
               and kosten == D(r["gebuehrenUSD"]) and netto == t["profit"] == D(r["nettoUSD"])
               and konto + netto == t["fundsAtClose"], f"Tradesaldo {a}")
        trades.append(Trade(a, b, netto))
        fills[a] = t
        konto += netto
    pruefe(len(trades) == befund["zeitpaare"] and konto == befund["endwertUSD"]
           and befund["fehlend"] == befund["zusaetzlich"] == 0, "Tradebestand")

    tage = []
    beginnt = {t.einstieg: t for t in trades}
    aktiv = None
    nlv = realisiert = start
    for file in sorted(quelle.glob("get_equity_curve_*.json")):
        kurve = lese(file.name)
        for zeile in kurve["points"]:
            punkt = dict(zip(kurve["pointColumns"], zeile, strict=True))
            d = date.fromisoformat(punkt["date"])
            pnl = D(punkt["profitLoss"])
            pruefe((not tage or d > tage[-1].datum) and nlv == punkt["startingLiquidity"]
                   and nlv + pnl == punkt["netLiquidity"], f"Tagesfolge {d}")
            nlv += pnl
            if d in beginnt:
                pruefe(aktiv is None, f"Überlappung {d}")
                aktiv = beginnt[d]
            tage.append(Tag(d, pnl, aktiv))
            if aktiv and d == aktiv.ausstieg:
                realisiert += aktiv.netto
                aktiv = None
            pruefe(realisiert == punkt["realizedFunds"] and (aktiv or realisiert == nlv),
                   f"Realisierter Saldo {d}")
    daten = {tag.datum for tag in tage}
    pruefe(tage and len(tage) == befund["tage"] and nlv == realisiert == konto
           and all(t.einstieg in daten and t.ausstieg in daten for t in trades),
           "Tagesabdeckung")
    anfang, ende = str(tage[0].datum), str(tage[-1].datum)
    if eingaben is None:
        pruefe(anfang == befund["ersterTag"] and ende == befund["letzterTag"], "Randtage")
    pruefe(p["rangeStart"][:7] == anfang[:7] and p["rangeStart"].endswith("-01")
           and p["rangeEnd"][:7] == ende[:7] and p["rangeEnd"] >= ende,
           "Start am Monatsersten und belegte Randmonate erforderlich")
    return Lauf(tage, p, befund, fills)


def basis(daten):
    return daten.tage, D(daten.parameter["startingFunds"]), D(daten.parameter["capitalPerContract"])


def lade(quelle):
    """Einzelner Export für den Vergleich auf dem festen Tradepfad."""
    return basis(lauf(quelle))


def einstellungen(daten):
    # Die Obergrenze ist bei durchgehend höchstens einer Position wirkungslos.
    p = daten.parameter.copy()
    pruefe(p.pop("maxOpenTrades", 1) >= 1 and p["underlying"] == "SPY"
           and p["openingFees"] == p["closingFees"] == D("1.5")
           and p["entrySlippage"] == p["exitSlippage"] == D("0.1"),
           "E02-Parameter oder Kosten")
    for d, t in daten.fills.items():
        pruefe(t["timeOpened"] == t["timeClosed"] == "10:00:00"
               and t["reasonClosed"] == "Exited at Specified Time"
               and t["underlying"] == "SPY" and " C BTO " in t["legs"]
               and t["openingFees"] == t["closingFees"] == D("1.5"), f"E02-Fill {d}")
    return p


def e02_signale(quelle, original):
    """Filter auf alle archivierten Kandidaten anwenden, auch auf damals belegte Tage."""
    plan = archiv(quelle.parent / "E02Plan")
    eingaben = manifest(plan("Eingaben.sha256").decode())
    pruefe(hashlib.sha256(plan("E02.csv")).hexdigest() == original.befund["csvSHA256"],
           "E02-Signaldatei")
    parameter = einstellungen(original)
    kalender = [tag.datum for tag in original.tage]
    gestern = dict(zip(kalender[1:], kalender))
    kandidaten = {}
    for modell in ("CSV01", "CSV03"):
        daten = lauf(quelle.parent / modell, eingaben)
        pruefe(einstellungen(daten) == parameter and [t.datum for t in daten.tage] == kalender,
               f"E02-Parameter oder Handelstage {modell}")
        for tag in daten.tage:
            if tag.trade:
                d = tag.trade.einstieg
                if d == tag.datum:
                    kandidaten[d, modell] = (daten.fills[d], {})
                kandidaten[d, modell][1][tag.datum] = tag

    protokoll = csv.DictReader(plan("Entscheidungen.csv").decode("utf-8-sig").splitlines(),
                               delimiter=";")
    signale = {}
    pfad = {}
    belegt = None
    for (d, modell), r in zip(sorted(kandidaten), protokoll, strict=True):
        fill, tage = kandidaten[d, modell]
        pruefe(r["Einstieg"] == str(d) and r["Modell"] == modell
               and r["Schluss"] == str(gestern[d]), f"Protokoll {d}")
        adx, atr = D(r["ADX14_lokal"]), D(r["ATR5_zu_ATR50"])
        gueltig = adx > 25 if modell == "CSV03" else adx <= 25 and atr <= D("1.20")
        # Eine um 10 Uhr geschlossene Position blockiert noch den Einstieg um 10 Uhr.
        if belegt and d > belegt.ausstieg:
            belegt = None
        status = "Filter" if not gueltig else "Belegt" if belegt else "Auswahl"
        pruefe(r["Status"] == status and r["Belegt_seit"] == (str(belegt.einstieg) if belegt else ""),
               f"Belegungsregel {d}")
        if gueltig:
            pruefe(d not in signale, f"Doppelsignal {d}")
            signale[d] = tage
            if belegt is None:
                belegt = tage[d].trade
                # Der Kontostand hängt vom Vorlauf ab. Alle anderen Felder müssen gleich sein.
                pruefe(d in original.fills and
                       dict(fill, fundsAtClose=None) == dict(original.fills[d], fundsAtClose=None),
                       f"E02-Fillvergleich {d}")
                pfad.update(tage)
    pruefe(all(pfad.get(t.datum, Tag(t.datum, D(0), None)) == t for t in original.tage),
           "E02-Tagespfad weicht vom Gesamtlauf ab")
    return signale


def simuliere(tage, jahre, kapital, grenze, signale=None):
    von, bis = tage[0].datum, tage[-1].datum
    alt = tage[0].trade is not None and tage[0].trade.einstieg < von
    nlv = hoch = saldo = D(kapital)
    dd = D(0)
    offen = None
    einstiege = gewinn = verlust = null = blockiert = sperrtage = halten = 0
    minimum = None
    zusatztrades = 0
    for tag in tage:
        if offen is None and nlv < grenze:
            sperrtage += 1
        original = tag.trade
        if signale is not None:
            # Bei jedem Fensterstart ist die Position frei. Verkaufstage bleiben belegt.
            if offen is None and tag.datum not in signale:
                continue
            tag = signale[offen.einstieg if offen else tag.datum][tag.datum]
        t = tag.trade
        if t and t.einstieg == tag.datum:
            pruefe(nlv < 2 * grenze, f"Mehrere Kontrakte möglich am {tag.datum}")
            minimum = nlv if minimum is None else min(minimum, nlv)
            if nlv < grenze:
                blockiert += 1
            else:
                einstiege += 1
                zusatztrades += t != original
                offen = t
        if offen is None:
            continue
        pruefe(offen == t, f"Zuordnung {tag.datum}")
        nlv += tag.pnl
        hoch = max(hoch, nlv)
        dd = max(dd, (hoch - nlv) / hoch)
        if t.ausstieg == tag.datum:
            saldo += t.netto
            pruefe(saldo == nlv, f"Abschluss {tag.datum}")
            gewinn += t.netto > 0
            verlust += t.netto < 0
            null += t.netto == 0
            halten += (tag.datum - t.einstieg).days
            offen = None
    if offen:
        halten += (bis - offen.einstieg).days
    cagr = (nlv / kapital) ** (D(1) / jahre) - 1
    return dict(start=str(von)[:7], ende=str(bis)[:7], jahre=jahre, januar=int(von.month == 1),
                cagr_pct=f"{100*cagr:.12f}", dd_pct=f"{100*dd:.12f}",
                mar=f"{cagr/dd:.12f}" if dd else "", netto_usd=f"{nlv-kapital:.2f}",
                einstiege=einstiege, abschluesse=gewinn+verlust+null, offen=int(bool(offen)),
                blockiert=blockiert, altposition=int(alt), gewinner=gewinn, verlierer=verlust,
                neutral=null, realisiert_usd=f"{saldo-kapital:.2f}", offen_usd=f"{nlv-saldo:.2f}",
                haltetage=halten, haltetage_mittel=f"{halten/einstiege:.10f}" if einstiege else "",
                sperrtage=sperrtage, erster_tag=von, letzter_tag=bis, handelstage=len(tage),
                zusatztrades=zusatztrades,
                methode="E02-Signalneustart" if signale is not None else "Fester Tradepfad",
                min_konto_vor_signal_usd=f"{minimum:.2f}" if einstiege+blockiert else "")


def alle(tage, kapital, grenze, signale=None):
    erster = {}
    for i, tag in enumerate(tage):
        erster.setdefault(str(tag.datum)[:7], i)
    grenzen = list(erster.values()) + [len(tage)]
    monate = [d.datum.year * 12 + d.datum.month for d in (tage[0], tage[-1])]
    pruefe(len(erster) == monate[1] - monate[0] + 1 and len(erster) >= 12,
           "Mindestens zwölf fortlaufende Monate erforderlich")
    return [simuliere(tage[grenzen[i]:grenzen[i+12*n]], n, kapital, grenze, signale)
            for n in range(1, len(erster)//12 + 1) for i in range(len(grenzen)-12*n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quelle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    quelle = args.quelle.resolve()
    daten = lauf(quelle)
    signale = e02_signale(quelle, daten) if daten.befund.get("modell") == "E02" else None
    rows = alle(*basis(daten), signale)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "fenster.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
