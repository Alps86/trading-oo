"""Vergleiche vollständige Zeitfenster eines einzelnen Tests, lokal und ohne Anmeldung."""
import argparse
import csv
import hashlib
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D, InvalidOperation
from pathlib import Path
from statistics import median

PFLICHT = "start ende jahre januar erster_tag letzter_tag cagr_pct dd_pct mar offen blockiert".split()
LAUFZEITEN = range(1, 11)


@dataclass(frozen=True)
class Fenster:
    von: date
    bis: date
    jahre: int
    rendite: D
    mar: D | None
    offen: int
    blockiert: int
    zusatztrades: int = 0
    methode: str = ""


def monat(tag):
    return tag.year * 12 + tag.month - 1


def lese_zeile(r):
    von, bis = date.fromisoformat(r["erster_tag"]), date.fromisoformat(r["letzter_tag"])
    jahre, offen, blockiert = (int(r[k]) for k in ("jahre", "offen", "blockiert"))
    zusatztrades = int(r.get("zusatztrades", 0))
    if zusatztrades < 0 or ("einstiege" in r and "zusatztrades" in r and zusatztrades > int(r["einstiege"])):
        raise ValueError("Unplausible Anzahl an Zusatztrades")
    if (r["start"] != von.isoformat()[:7] or r["ende"] != bis.isoformat()[:7]
            or r["januar"] != str(int(von.month == 1)) or jahre < 1
            or monat(bis) - monat(von) + 1 != 12 * jahre or min(offen, blockiert) < 0):
        raise ValueError("Unplausible Laufzeit, Datumsangabe oder Anzahl")
    cagr, dd = D(r["cagr_pct"]), D(r["dd_pct"])
    mar = D(r["mar"]) if r["mar"] else None
    if (not cagr.is_finite() or not dd.is_finite() or dd < 0
            or (dd == 0) != (mar is None) or (dd == 0 and cagr < 0)):
        raise ValueError("CAGR, Drawdown oder fehlendes MAR unplausibel")
    # Alle drei Kennzahlen können im Export auf zwölf Nachkommastellen gerundet sein.
    if mar is not None and (not mar.is_finite()
                            or abs(cagr - mar * dd) > D("5e-13") * (1 + abs(mar) + dd)):
        raise ValueError("MAR passt nicht zu CAGR und Drawdown")
    return Fenster(von, bis, jahre, cagr, mar, offen, blockiert, zusatztrades, r.get("methode", ""))


def lade(pfad):
    zeilen = {}
    with pfad.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        kopf = reader.fieldnames or []
        if not set(PFLICHT).issubset(kopf) or len(set(kopf)) != len(kopf):
            raise ValueError("Fehlende oder doppelte Spalten. Pflichtfelder sind " + ", ".join(PFLICHT))
        for r in reader:
            try:
                if None in r or None in r.values():
                    raise ValueError("Falsche Spaltenzahl")
                w = lese_zeile(r)
                key = (w.jahre, monat(w.von))
                if key in zeilen:
                    raise ValueError("Doppeltes Fenster")
                zeilen[key] = w
            except (ValueError, InvalidOperation) as exc:
                raise ValueError(f"CSV-Zeile {reader.line_num} – {exc}") from exc
    if not zeilen:
        raise ValueError("Keine Fenster")
    if len({w.methode for w in zeilen.values()}) > 1:
        raise ValueError("Unterschiedliche Fenstermethoden")
    monate = max(monat(w.bis) for w in zeilen.values()) - min(k[1] for k in zeilen) + 1
    erwartet = sum(max(0, monate - 12 * j + 1) for j in LAUFZEITEN)
    zeilen = {k: w for k, w in zeilen.items() if w.jahre in LAUFZEITEN}
    if len(zeilen) != erwartet:
        raise ValueError(f"Unvollständiges Monatsraster ({len(zeilen)} von {erwartet})")
    return [zeilen[k] for k in sorted(zeilen)]


def anteil(n, gesamt):
    return D(100) * n / gesamt if gesamt else None


def statistik(raster, jahre, gruppe):
    gueltig = [w for w in gruppe if w.mar is not None]
    werte = [w.mar for w in gueltig]
    tief = min(gueltig, key=lambda w: w.mar, default=None)
    verluste = sum(w.rendite < 0 for w in gruppe)
    gt1, gt2 = (sum(x > grenze for x in werte) for grenze in (1, 2))
    paare = [(abs(a.mar - b.mar), a.von, b.von) for a, b in zip(gruppe, gruppe[1:])
             if a.mar is not None and b.mar is not None]
    sprung, von, zu = max(paare, key=lambda p: p[0], default=(None, None, None))
    beste = quote = rest = None
    if raster == "Januar" and jahre == 1:
        gewinne = [w for w in gruppe if w.rendite > 0]
        if gewinne:
            top = max(gewinne, key=lambda w: w.rendite)
            beste = top.von.year
            quote = anteil(top.rendite, sum(w.rendite for w in gewinne))
            rest = sum(w.rendite for w in gruppe) - top.rendite
    return dict(
        raster=raster, jahre=jahre, fenster=len(gruppe), mar_definiert=len(werte),
        mar_undefiniert=len(gruppe)-len(werte), mar_median=median(werte) if werte else None,
        mar_min=tief.mar if tief else None, min_von=tief.von if tief else None,
        min_bis=tief.bis if tief else None, mar_max=max(werte, default=None),
        verlust_n=verluste, verlust_pct=anteil(verluste, len(gruppe)),
        mar_gt1_n=gt1, mar_gt1_pct=anteil(gt1, len(werte)),
        mar_gt2_n=gt2, mar_gt2_pct=anteil(gt2, len(werte)),
        offen_fenster=sum(w.offen > 0 for w in gruppe), offen_trades=sum(w.offen for w in gruppe),
        blockiert_fenster=sum(w.blockiert > 0 for w in gruppe),
        blockierte_eintritte=sum(w.blockiert for w in gruppe),
        mar_sprung_max=sprung, sprung_von=von, sprung_zu=zu,
        bestes_jahr=beste, anteil_positive_jahresrenditen_pct=quote, summe_ohne_bestes_jahr_pp=rest)


def auswerten(fenster):
    daten = []
    mit_zusatz = any(w.zusatztrades for w in fenster)
    for name in ("Januar", "Monat"):
        for j in LAUFZEITEN:
            gruppe = [w for w in fenster if w.jahre == j and (name == "Monat" or w.von.month == 1)]
            row = statistik(name, j, gruppe)
            if mit_zusatz:
                row.update(zusatz_fenster=sum(w.zusatztrades > 0 for w in gruppe),
                           zusatztrades=sum(w.zusatztrades for w in gruppe))
            daten.append(row)
    return daten


def zahl(x, stellen=3):
    return "–" if x is None else f"{x:.{stellen}f}".replace(".", ",")


def bericht(daten, fenster, oo, digest):
    text = ["# Robustheit nach Startzeitpunkt", "",
            f"Beobachtete Tage von {min(w.von for w in fenster)} bis {max(w.bis for w in fenster)}. "
            "Beide Raster enthalten Januar. Fenster überlappen und dürfen weder addiert noch "
            "als unabhängige Stichproben behandelt werden.", "",
            ("Lokale Rekonstruktion aus OO-Tages-NLV und exportierten Trades. "
             "Offene Positionen zählen zum letzten Tageswert. Intraday-Tiefs und abweichende "
             "Ausführungen bleiben unbekannt. Randmonate reichen nur bis zum Exportstand."
             if oo else "Externe Fenstersimulation. Kursdaten, Kosten, Positionsregeln, "
             "Vollständigkeit der Randmonate und Bewertung offener Positionen sind vom Ersteller zu prüfen."), ""]
    if fenster[0].methode == "E02-Signalneustart":
        text.append("Laut Fensterdatei beginnt die Signalauswahl für SPY-365DTE (E02) je Fenster neu. "
                    "Die Rekonstruktion verwendet protokollierte Signale und OO-Einzeltrades. "
                    "Die Hauptwerte des archivierten Gesamtlaufs bleiben unverändert.")
    elif fenster[0].methode == "Fester Tradepfad":
        text.append("Fester Tradepfad. Die Trades wurden je Fenster nicht neu ausgewählt. "
                    "Beim Neustart zusätzlich zulässige Einstiege fehlen gegebenenfalls.")
    else:
        text.append("Eine Neuberechnung der Trades je Fenster ist nicht nachgewiesen. "
                    "Bei Übernahme des bisherigen Handelsverlaufs können nach dem Neustart zulässige Einstiege fehlen.")
    extra = [w for w in fenster if w.zusatztrades]
    if extra:
        text.append(f"\nIn {len(extra)} von {len(fenster)} Fenstern gibt es Zusatztrades gegenüber dem "
                    f"fortlaufenden Konto, darunter {sum(w.von.month == 1 for w in extra)} mit Januarstart. "
                    "In `robustheit.csv` zählt `zusatz_fenster` betroffene Fenster und `zusatztrades` "
                    "die Eintritte einschließlich Wiederholungen in überlappenden Fenstern.")
    text.extend(["", "## Gewinnkonzentration", ""])
    k = daten[0]
    if k["bestes_jahr"]:
        text.append(f"{k['bestes_jahr']} liefert {zahl(k['anteil_positive_jahresrenditen_pct'], 1)} % "
                    "der Summe positiver Einzeljahresrenditen. Ohne dieses Jahr beträgt die Summe "
                    f"aller übrigen Jahresrenditen {zahl(k['summe_ohne_bestes_jahr_pp'])} Prozentpunkte. "
                    "Jedes Januarfenster startet neu. Die Summe misst keine durchgehende Kontorendite.")
    else:
        text.append("Kein positives Januar-Einzeljahr verfügbar.")
    text.extend(["", "## Ergebnisse", "",
                 "Verlustanteil bei CAGR < 0 über alle Fenster. MAR-Quoten beziehen sich auf "
                 "definierte Werte und verwenden strikte Grenzen. DD = 0 ergibt kein MAR. "
                 "Das Minimum zeigt erste und letzte Beobachtung. Δ ist der größte absolute "
                 "MAR-Unterschied benachbarter Starts im Raster. Strich bedeutet keine Beobachtung "
                 "oder kein definierter Wert. Offen und blockiert zählen betroffene Fenster.", ""])
    for name, titel in [("Januar", "Kalenderjahre"), ("Monat", "Monatsstarts einschließlich Januar")]:
        rows = [r for r in daten if r["raster"] == name]
        text.extend([f"### {titel} ({sum(r['fenster'] for r in rows)} Fenster)", "",
                     "| Jahre | N | MAR undef. | Median | MAR min (Zeitraum) | Max | Verlust % | "
                     "MAR > 1 (%) | MAR > 2 (%) | Offen | Blockiert | Δ |",
                     "|---:|---:|---:|---:|:---|---:|---:|---:|---:|---:|---:|---:|"])
        for r in rows:
            minimum = zahl(r["mar_min"])
            if r["min_von"]:
                minimum += f" ({r['min_von']} bis {r['min_bis']})"
            text.append(f"| {r['jahre']} | {r['fenster']} | {r['mar_undefiniert']} | "
                        f"{zahl(r['mar_median'])} | {minimum} | {zahl(r['mar_max'])} | "
                        f"{zahl(r['verlust_pct'], 1)} | {zahl(r['mar_gt1_pct'], 1)} | "
                        f"{zahl(r['mar_gt2_pct'], 1)} | {r['offen_fenster']} | "
                        f"{r['blockiert_fenster']} | {zahl(r['mar_sprung_max'])} |")
        text.append("")
    text.extend(["[robustheit.csv](robustheit.csv) enthält die Startdaten für Δ und die Zahl der offenen Trades und blockierten Eintritte.",
                 "", f"[fenster.csv](fenster.csv) · SHA256 `{digest}`", ""])
    return "\n".join(text)


def ausgabe(quelle, csv_datei, ziel):
    if ziel.exists() and (not ziel.is_dir() or any(ziel.iterdir())):
        raise ValueError("Ziel muss neu oder leer sein")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ziel.parent) as tmp:
        ordner = Path(tmp)
        pfad = ordner / "fenster.csv"
        if quelle is not None:
            subprocess.run([sys.executable, Path(__file__).with_name("fenster.py"),
                            "--quelle", quelle, "--output", ordner], check=True)
        else:
            shutil.copyfile(csv_datei, pfad)
        fenster = lade(pfad)
        daten = auswerten(fenster)
        with (ordner / "robustheit.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=daten[0], lineterminator="\n")
            writer.writeheader()
            for row in daten:
                writer.writerow({k: f"{v:.12f}" if isinstance(v, D) else v for k, v in row.items()})
        digest = hashlib.sha256(pfad.read_bytes()).hexdigest()
        (ordner / "Robustheit.md").write_text(bericht(daten, fenster, quelle is not None, digest),
                                              encoding="utf-8")
        ordner.rename(ziel)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    quelle = parser.add_mutually_exclusive_group(required=True)
    quelle.add_argument("--quelle", type=Path, help="OO-Export für fenster.py")
    quelle.add_argument("--csv", type=Path, help="Fertige Simulation im Format von fenster.csv")
    parser.add_argument("--output", type=Path, required=True, help="Neues oder leeres Zielverzeichnis")
    args = parser.parse_args()
    try:
        ausgabe(args.quelle, args.csv, args.output)
    except (OSError, ValueError, csv.Error, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
