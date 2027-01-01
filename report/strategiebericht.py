"""Erzeugt einen eigenständigen Markdown-Bericht aus der geprüften Fenstersimulation."""
import argparse
import csv
import hashlib
import io
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from statistics import median

if __package__:
    from . import robustheit as rb
else:
    import robustheit as rb


@dataclass(frozen=True, kw_only=True)
class Ergebnis(rb.Fenster):
    dd: Decimal
    netto: Decimal | None
    trades: int | None
    abschluesse: int | None

    @property
    def zeitraum(self):
        return f"{self.von:%d.%m.%Y} bis {self.bis:%d.%m.%Y}"


def ergebnis(row):
    w = rb.lese_zeile(row)
    netto = Decimal(row["netto_usd"]) if "netto_usd" in row else None
    if netto is not None and (not netto.is_finite() or (netto < 0) != (w.rendite < 0)
                              or (netto > 0) != (w.rendite > 0)):
        raise ValueError("Netto und CAGR widersprechen sich")
    if netto is not None and {"realisiert_usd", "offen_usd"} <= row.keys():
        if netto != Decimal(row["realisiert_usd"]) + Decimal(row["offen_usd"]):
            raise ValueError("Netto stimmt nicht mit realisiertem und offenem Ergebnis überein")
    trades = int(row["einstiege"]) if "einstiege" in row else None
    ende = int(row["abschluesse"]) if "abschluesse" in row else None
    if ((trades is not None and trades < w.offen) or (ende is not None and ende < 0)
            or (None not in (trades, ende) and trades != ende + w.offen)):
        raise ValueError("Trades, Abschlüsse und offene Positionen sind inkonsistent")
    return Ergebnis(**asdict(w), dd=Decimal(row["dd_pct"]), netto=netto, trades=trades, abschluesse=ende)


def lade(inhalt):
    # Prüfung, Statistik und Prüfsumme beziehen sich auf dieselben Eingabebytes.
    reader = csv.DictReader(io.StringIO(inhalt.decode("utf-8-sig"), newline=""), strict=True)
    kopf = reader.fieldnames or []
    if not set(rb.PFLICHT) <= set(kopf) or len(set(kopf)) != len(kopf):
        raise ValueError("Fehlende oder doppelte Spalten")
    fenster = {}
    anfang, ende = {}, {}
    for row in reader:
        try:
            if None in row or None in row.values():
                raise ValueError("Falsche Spaltenzahl")
            w = ergebnis(row)
            key = w.jahre, rb.monat(w.von)
            if key in fenster:
                raise ValueError("Doppeltes Fenster")
            if (anfang.setdefault(key[1], w.von) != w.von
                    or ende.setdefault(rb.monat(w.bis), w.bis) != w.bis):
                raise ValueError("Widersprüchliche Beobachtungstage im selben Monat")
            fenster[key] = w
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"CSV-Zeile {reader.line_num} – {exc}") from exc
    if not fenster:
        raise ValueError("Keine Fenster")
    if len({w.methode for w in fenster.values()}) != 1:
        raise ValueError("Unterschiedliche Fenstermethoden")
    monate = max(ende) - min(anfang) + 1
    erwartet = sum(max(0, monate - 12 * j + 1) for j in rb.LAUFZEITEN)
    raster = [fenster[k] for k in sorted(fenster) if k[0] in rb.LAUFZEITEN]
    if len(raster) != erwartet:
        raise ValueError(f"Unvollständiges Monatsraster ({len(raster)} von {erwartet})")
    gesamt = fenster.get((monate // 12, min(anfang))) if monate % 12 == 0 else None
    return raster, gesamt, {(w.jahre, w.von, w.bis) for w in fenster.values()}


def zahl(x, stellen=3):
    if x is None:
        return "–"
    if isinstance(x, int):
        return str(x)
    return f"{x:,.{stellen}f}".translate(str.maketrans(",.", ".,"))


def tabelle(kopf, zeilen):
    def zeile(werte):
        return "| " + " | ".join(map(str, werte)) + " |"

    return "\n".join([zeile(kopf), zeile([":---"] + ["---:"] * (len(kopf) - 1)),
                      *(zeile(row) for row in zeilen)])


def details(paare, genau=False):
    kopf = ["Zeitraum", "Netto USD", "CAGR %", "DD %", "MAR", "Trades", "Abschlüsse", "Offen", "Blockiert"]
    n = 6 if genau else 3
    return tabelle(kopf, ([label, zahl(w.netto, 2), zahl(w.rendite, n), zahl(w.dd, n),
                           zahl(w.mar, n), zahl(w.trades), zahl(w.abschluesse), w.offen, w.blockiert]
                          for label, w in paare))


def methode(fenster, kalender):
    modus = fenster[0].methode
    if modus == "E02-Signalneustart":
        text = ("**Signalneustart.** Lokale Rekonstruktion aus archivierten Signalen und Einzeltrades "
                "von Option Omega. Jedes Fenster beginnt ohne Altposition. Die Auswahl der Einstiege "
                "und die Belegung beginnen neu, die Indikatoren und Grundsignale stammen aus dem Archiv. "
                "Die Fenster sind keine separaten Option-Omega-Läufe.")
        extra = [w for w in fenster if w.zusatztrades]
        if extra:
            text += (f"\n\n**Korrektur gegenüber dem festen Tradepfad.** In {len(extra)} von "
                     f"{len(fenster)} Fenstern kommen zusätzliche Einstiege hinzu, darunter "
                     f"{sum(w.von.month == 1 for w in extra)} von {len(kalender)} Kalenderfenstern. "
                     "Sie sind bereits in den Trades enthalten.")
    elif modus == "Fester Tradepfad":
        text = ("**Fester Tradepfad.** Die Simulation prüft nur bereits exportierte Einstiege. "
                "Sie wählt die Trades beim Neustart nicht neu aus. Dadurch können zulässige Einstiege fehlen.")
    else:
        return ("**Externe Fenstersimulation.** Ein Signalneustart ist nicht nachgewiesen. "
                "Die CSV allein belegt weder Positionsregeln noch Kosten oder die Bewertung offener Trades.")
    return text + ("\n\nDie täglichen Depotwerte (NLV) enthalten die modellierten Kosten und den "
                   "letzten Tageswert offener Positionen. Intraday-Tiefs sind nicht erfasst. "
                   "Blockiert zählt wegen der Kapitalgrenze ausgelassene Einstiegssignale.")


def kernaussage(monat):
    jahr = monat[0]
    saetze = [f"Bei zwölf Monaten Laufzeit endeten {jahr['verlust_n']} von {jahr['fenster']} "
              "Monatsfenstern im Verlust."]
    if jahr["mar_definiert"]:
        saetze.append(f"Der MAR lag bei {jahr['mar_gt1_n']} von {jahr['mar_definiert']} "
                      f"definierten Werten über 1 und bei {jahr['mar_gt2_n']} über 2.")
    else:
        saetze.append("Für diese Laufzeit war kein MAR definiert.")
    ohne_verlust = [r["jahre"] for r in monat if r["fenster"] and not r["verlust_n"]]
    laengen = [r["jahre"] for r in monat if r["fenster"]]
    if ohne_verlust == laengen:
        saetze.append("Alle beobachteten Laufzeiten blieben ohne Verlustfenster.")
    elif ohne_verlust and ohne_verlust == laengen[-len(ohne_verlust):]:
        saetze.append(f"Ab {ohne_verlust[0]} Jahren trat im Monatsraster kein Verlust mehr auf.")
    elif ohne_verlust:
        saetze.append("Folgende Laufzeiten blieben ohne Verlustfenster (in Jahren) "
                      + ", ".join(map(str, ohne_verlust)) + ".")
    else:
        saetze.append("Jede beobachtete Laufzeit hatte mindestens ein Verlustfenster.")
    return " ".join(saetze)


def konzentration(jahr):
    if not jahr["bestes_jahr"]:
        return "Keine positiven Kalenderjahre für die Berechnung verfügbar."
    return (f"{jahr['bestes_jahr']} lieferte {zahl(jahr['anteil_positive_jahresrenditen_pct'], 1)} % "
            "der Summe aller positiven Einzeljahresrenditen. Die übrigen Jahre zusammen ergaben "
            f"einschließlich Verlusten {zahl(jahr['summe_ohne_bestes_jahr_pp'])} Prozentpunkte. "
            "Diese Summe ist keine fortlaufende Kontorendite.")


def matrix(kalender):
    werte = {(w.von.year, w.bis.year): zahl(w.mar) for w in kalender}
    jahre = sorted({w.von.year for w in kalender})
    if not jahre:
        return "Kein vollständiges Kalenderfenster verfügbar."
    return tabelle(["Start ↓ Ende →", *jahre],
                   ([a, *(werte.get((a, b), "") for b in jahre)] for a in jahre))


def verteilung(daten):
    def zeile(r):
        minimum = zahl(r["mar_min"])
        if r["min_von"]:
            minimum += f" ({r['min_von']:%d.%m.%Y} bis {r['min_bis']:%d.%m.%Y})"
        return [r["jahre"], r["fenster"], r["mar_undefiniert"], minimum, zahl(r["mar_median"]),
                zahl(r["mar_max"]), zahl(r["verlust_pct"], 1), zahl(r["mar_gt1_pct"], 1),
                zahl(r["mar_gt2_pct"], 1), r["offen_trades"], r["blockierte_eintritte"]]

    return tabelle(["Jahre", "N", "MAR undef.", "MAR min (Zeitraum)", "Median", "Max",
                    "Verlust %", "MAR > 1 (%)", "MAR > 2 (%)", "Offen", "Blockiert"],
                   map(zeile, daten))


def titel(name):
    if not re.fullmatch(r"[\w][\w .()+/-]*", name) or name != name.strip():
        raise ValueError("Ungültiger Strategiename")
    return f"# Strategiebericht · {name}"


def vergleichstabelle(paare):
    def zeile(label, gruppe):
        gueltig = [(a.mar, b.mar) for a, b in gruppe if None not in (a.mar, b.mar)]
        besser = sum(a > b for a, b in gueltig)
        gleich = sum(a == b for a, b in gueltig)

        def paar(funktion, werte):
            return " / ".join(zahl(funktion(spalte)) for spalte in zip(*werte)) if werte else "–"

        return [label, len(gruppe), besser, gleich, len(gueltig) - besser - gleich,
                len(gruppe) - len(gueltig), paar(median, gueltig), paar(min, gueltig),
                paar(max, [(a.dd, b.dd) for a, b in gruppe])]

    zeilen = [zeile(j, gruppe) for j in rb.LAUFZEITEN
              if (gruppe := [(a, b) for a, b in paare if a.jahre == j])]
    zeilen.append(zeile("Alle Fenster", paare))
    return tabelle(["Jahre", "N", "Besser", "Gleich", "Schlechter", "Ohne Paar",
                    "Median MAR", "Min MAR", "Max DD %"], zeilen)


def robustheitsvergleich(statistiken):
    def sprung(r):
        if r["mar_sprung_max"] is None:
            return "–"
        return f"{zahl(r['mar_sprung_max'])} ({r['sprung_von']:%m.%Y} → {r['sprung_zu']:%m.%Y})"

    def zeile(a, b):
        def paar(feld):
            return f"{zahl(a[feld], 1)} / {zahl(b[feld], 1)}"

        return [a["raster"], a["jahre"], a["fenster"], paar("mar_definiert"),
                paar("verlust_pct"), paar("mar_gt1_pct"), paar("mar_gt2_pct"),
                f"{sprung(a)} / {sprung(b)}"]

    return tabelle(["Raster", "Jahre", "N", "MAR definiert", "Verlust %", "MAR > 1 (%)",
                    "MAR > 2 (%)", "Max. Δ MAR (Starts)"],
                   (zeile(a, b) for a, b in statistiken if a["fenster"]))


def gemischter_befund(paare, statistiken):
    # Nur gegenläufige Änderungen kennzeichnen. Keine Gewichtung oder automatische Freigabe.
    richtungen = set()

    def pruefe(neu, alt):
        if None not in (neu, alt) and neu != alt:
            richtungen.add(neu > alt)

    for neu, alt in paare:
        pruefe(neu.mar, alt.mar)
        pruefe(alt.dd, neu.dd)
    for neu, alt in statistiken:
        for feld in ("mar_gt1_pct", "mar_gt2_pct", "summe_ohne_bestes_jahr_pp"):
            pruefe(neu[feld], alt[feld])
        for feld in ("verlust_pct", "mar_sprung_max", "anteil_positive_jahresrenditen_pct"):
            pruefe(alt[feld], neu[feld])
    return len(richtungen) == 2


def vergleich(fenster, gesamt, schluessel, referenz, referenz_name, daten):
    if referenz is None and referenz_name is None:
        return "**Erste Version als Referenz.** Kein Versionsvergleich."
    if referenz is None or not referenz_name:
        raise ValueError("--referenz und --referenz-name gemeinsam angeben")
    titel(referenz_name)
    alt, alt_gesamt, alt_schluessel = lade(referenz)
    if schluessel != alt_schluessel:
        raise ValueError("Vergleich abgelehnt. Fenster oder Beobachtungstage weichen ab.")
    # Beide Listen sind nach Laufzeit und Startmonat sortiert und haben identische Schlüssel.
    paare = list(zip(fenster, alt, strict=True))
    januar = [(a, b) for a, b in paare if a.von.month == 1]
    statistiken = list(zip(daten, rb.auswerten(alt), strict=True))
    jahr, alt_jahr = statistiken[0]  # Januarstarts mit einem Jahr Laufzeit
    text = [f"## Vergleich mit {referenz_name}"]
    if fenster[0].methode != alt[0].methode:
        text.append("**Abweichende Methoden.** Unterschiede können durch die Fenstersimulation entstehen.")
    if gesamt:
        urteil = "nicht vergleichbar"
        if None not in (gesamt.mar, alt_gesamt.mar):
            urteil = ("besser" if gesamt.mar > alt_gesamt.mar else
                      "schlechter" if gesamt.mar < alt_gesamt.mar else "gleich")
        text += [f"Der MAR im Gesamtzeitraum ist **{urteil}**.",
                 details([("Aktuell", gesamt), ("Referenz", alt_gesamt)], genau=True)]
    nachteile = [(a.mar - b.mar, a) for a, b in paare
                 if None not in (a.mar, b.mar) and a.mar < b.mar]
    rueckgang = [(a.dd - b.dd, a) for a, b in paare if a.dd > b.dd]
    befund = [f"Fenster mit niedrigerem MAR · {len(nachteile)}. Fenster mit höherem DD · {len(rueckgang)}."]
    if nachteile:
        delta, w = min(nachteile, key=lambda x: x[0])
        befund.append(f"Größter MAR-Rückgang um {zahl(-delta, 6)} im Zeitraum {w.zeitraum}.")
    if rueckgang:
        delta, w = max(rueckgang, key=lambda x: x[0])
        befund.append(f"Größter DD-Anstieg um {zahl(delta, 6)} Prozentpunkte im Zeitraum {w.zeitraum}.")
    text += [" ".join(befund),
             "Besser, gleich und schlechter beziehen sich auf den ungerundeten MAR der CSV. "
             "Wertepaare zeigen aktuell / Referenz. Median und Minimum nutzen nur beidseitig "
             "definierte MAR-Werte, der maximale DD alle Fenster. Die Zeile „Alle Fenster“ "
             "fasst überlappende Starts zusammen und gewichtet häufigere kurze Laufzeiten stärker."]
    if januar:
        text += ["### Vergleich der Kalenderfenster", vergleichstabelle(januar)]
    text += ["### Vergleich aller Monatsstarts einschließlich Januar", vergleichstabelle(paare),
             "### Verlustanteil, MAR-Schwellen und Startabhängigkeit",
             "Aktuell / Referenz. Der Verlustanteil zählt negative CAGR unter allen N Fenstern. "
             "Für MAR > 1 und MAR > 2 zählen je Version nur ihre definierten MAR-Werte. "
             "Δ ist der größte absolute MAR-Unterschied direkt benachbarter Starts im jeweiligen "
             "Raster. Undefinierte Werte werden nicht übersprungen.",
             robustheitsvergleich(statistiken),
             "### Gewinnkonzentration der Einzeljahre",
             "**Aktuell.** " + konzentration(jahr), "**Referenz.** " + konzentration(alt_jahr),
             "### Bewertung"]
    if gemischter_befund(paare, statistiken):
        text.append("**Gemischter Befund.** Das Urteil bleibt offen. Bisherige Referenz beibehalten.")
    else:
        text.append("Bei Gleichstand, Rückschritt oder unvollständigem Vergleich die bisherige "
                    "Referenz beibehalten.")
    text += ["Ein höherer Gesamt-MAR allein entscheidet den Vergleich nicht. Startkapital, "
             "Positionsgrößen, Kosten, Kurse und Signalregeln beider Versionen manuell abgleichen. "
             "Übereinstimmende Fenster belegen keine einheitlichen Testbedingungen.",
             f"Referenz · SHA-256 `{hashlib.sha256(referenz).hexdigest()}`"]
    return "\n\n".join(text)


def bericht(inhalt, name, referenz=None, referenz_name=None):
    fenster, gesamt, schluessel = lade(inhalt)
    kalender = [w for w in fenster if w.von.month == 1]
    jahre = [w for w in kalender if w.jahre == 1]
    daten = rb.auswerten(fenster)
    januar = [r for r in daten if r["raster"] == "Januar"]
    monat = [r for r in daten if r["raster"] == "Monat"]
    von, bis = min(w.von for w in fenster), max(w.bis for w in fenster)
    tief = min((w for w in fenster if w.mar is not None), key=lambda w: w.mar, default=None)
    extrem = {}
    for label, w in [("Niedrigster MAR", tief), ("Niedrigste CAGR", min(fenster, key=lambda w: w.rendite)),
                     ("Größter DD", max(fenster, key=lambda w: w.dd))]:
        if w is not None:
            extrem.setdefault(w, []).append(label)
    schwach = [(f"{' / '.join(labels)} · {w.zeitraum}", w) for w, labels in extrem.items()]
    return "\n\n".join([
        titel(name),
        f"**Datenstand {bis:%d.%m.%Y}** · Das Monatsraster reicht von {von:%m/%Y} bis {bis:%m/%Y}. "
        f"Die Randmonate zählen nur ab {von:%d.%m.%Y} bzw. bis {bis:%d.%m.%Y}.",
        "## Gesamtzeitraum",
        details([(gesamt.zeitraum, gesamt)], genau=True) if gesamt else
        "Kein einzelnes Fenster deckt den Gesamtzeitraum ab. Eine Gesamtbilanz ist nicht verfügbar.",
        "**Kernaussage.** " + kernaussage(monat),
        f"Die {len(fenster)} monatlich gestarteten Fenster enthalten bereits die {len(kalender)} "
        "Kalenderfenster. Sie überlappen sich. Die Häufigkeiten beschreiben die Vergangenheit "
        "und liefern keine unabhängigen Versuche oder Prognosen.",
        vergleich(fenster, gesamt, schluessel, referenz, referenz_name, daten),
        "## Schwächste Perioden im Monatsraster", details(schwach),
        "## Einzeljahre und Gewinnkonzentration", konzentration(januar[0]),
        details([(w.von.year, w) for w in sorted(jahre, key=lambda w: (w.mar is None, -(w.mar or 0)))])
        if jahre else "Keine Einzeljahre verfügbar.",
        f"## Jahresmatrix · MAR für {len(kalender)} Kalenderfenster",
        "Zeile und Spalte geben erstes und letztes Kalenderjahr an. Die Diagonale zeigt Einzeljahre.",
        matrix(kalender),
        "## Verteilung nach Laufzeit",
        "N zählt alle Fenster. Verlust bedeutet negative Nettorendite (CAGR < 0). "
        "Minimum, Median, Maximum und Schwellenanteile verwenden nur definierte MAR-Werte. "
        "Die Grenzen gelten vor Rundung. Bei Gleichstand steht das erste Minimum. "
        "Offen und Blockiert zählen Ereignisse über die Fenster, mit möglichen Wiederholungen.",
        "### Kalenderjahre mit Januarstart", verteilung(januar),
        "### Monatlich rollierend einschließlich Januar", verteilung(monat),
        "## Quelle und Methode", methode(fenster, kalender),
        "CAGR ist die annualisierte Rendite, DD der maximale Rückgang vom bisherigen Hoch als "
        "positiver Betrag. MAR = CAGR / DD. Bei DD = 0 ist der MAR undefiniert. "
        "Trades zählen Einstiege, Offen die am Fensterende offenen Trades und Blockiert "
        "die ausgelassenen Einstiege. Ein Strich kennzeichnet fehlende oder undefinierte Werte.",
        f"Quelle · Fenster-CSV · SHA-256 `{hashlib.sha256(inhalt).hexdigest()}`",
    ]) + "\n"


def ausgabe(csv_datei, name, ziel, referenz=None, referenz_name=None):
    if ziel.is_symlink() or (ziel.exists() and (not ziel.is_file() or ziel.samefile(csv_datei)
                                               or (referenz and ziel.samefile(referenz)))):
        raise ValueError("Ziel muss eine eigene reguläre Datei sein")
    if ziel.exists() and not ziel.read_bytes().startswith((titel(name) + "\n\n").encode()):
        raise ValueError("Zieldatei gehört nicht zum Strategiebericht")
    text = bericht(csv_datei.read_bytes(), name, referenz.read_bytes() if referenz else None, referenz_name)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=ziel.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text.encode("utf-8"))
            f.close()
            os.replace(tmp, ziel)
        finally:
            tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--referenz", type=Path, help="Fenster-CSV des bisherigen Stands")
    parser.add_argument("--referenz-name", help="Name der bisherigen Version")
    args = parser.parse_args()
    try:
        ausgabe(args.csv, args.name, args.output, args.referenz, args.referenz_name)
    except (OSError, ValueError, csv.Error, ArithmeticError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
