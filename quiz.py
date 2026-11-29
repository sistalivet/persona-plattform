"""Tagesquiz der Startseite (29.11.2026, Wunsch Max): sechs Fragen je Kalendertag, eigene Seite unter /quiz.

Die Fragen werden nicht geschrieben, sondern aus dem gebaut, was das Kalenderblatt schon geprüft bereithält:
  - Geburts- und Todestage aus der Wikipedia (`data/kalenderblatt/MM-TT.json`): wer an diesem Tag geboren oder
    gestorben ist, und in welchem Jahr
  - die belegten Zitate aus `sprueche.json`: von wem ein Satz stammt
Kein Modell ist beteiligt, es kann also nichts erfunden sein. Welche Fragen ein Tag bekommt, ergibt sich fest aus
dem Datum: Dieselbe Adresse zeigt immer dasselbe Quiz. Die falschen Antworten stammen aus anderen Tagen (Personen)
oder von anderen Autoren, bei Jahreszahlen liegen sie in der Nähe des richtigen Jahres.

Jede Frage: {"art", "frage", "zitat"?, "antworten": [vier Texte], "richtig": Stelle, "erklaerung", "link"?}
"""

from __future__ import annotations

import datetime as dt
import json
import random
import time
from pathlib import Path

import kalenderblatt

ANZAHL = 6
_personen: dict = {"zeit": 0.0, "ordner": None, "daten": {}}


def _tage(ordner: Path) -> dict[str, dict]:
    """Alle abgelegten Kalendertage, eine Stunde im Speicher gehalten."""
    if _personen["ordner"] == str(ordner) and time.time() - _personen["zeit"] < 3600 and _personen["daten"]:
        return _personen["daten"]
    daten = {}
    for f in sorted(Path(ordner).glob("[0-9][0-9]-[0-9][0-9].json")):
        try:
            daten[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    _personen.update(zeit=time.time(), ordner=str(ordner), daten=daten)
    return daten


def _mischen(z: random.Random, richtig: str, falsch: list[str]) -> tuple[list[str], int]:
    antworten = [richtig] + falsch[:3]
    z.shuffle(antworten)
    return antworten, antworten.index(richtig)


def _jahre(z: random.Random, jahr: int, heute_jahr: int) -> list[str]:
    """Drei falsche Jahre in der Nähe: nah genug, dass man wissen muss, weit genug, dass es nicht Haarspalterei ist."""
    spanne = 12 if heute_jahr - jahr < 120 else 40 if heute_jahr - jahr < 600 else 120
    falsch: set[int] = set()
    while len(falsch) < 3:
        k = jahr + z.choice([-1, 1]) * z.randint(max(3, spanne // 4), spanne)
        if 0 < k <= heute_jahr and k != jahr:
            falsch.add(k)
    return [str(k) for k in falsch]


def _wer(z: random.Random, art: str, tag: dt.date, blatt: dict, andere: list[dict], schon: set[str]) -> dict | None:
    """„Wer wurde am … geboren?" Richtig ist einer der vier gefragtesten des Tages, falsch sind drei von anderen Tagen."""
    eigene = [k for k in (blatt.get(art) or [])[:4] if k["name"] not in schon]
    namen_heute = {k["name"] for k in blatt.get(art) or []}
    fremde = [k for k in andere if k["name"] not in namen_heute]
    if not eigene or len({k["name"] for k in fremde}) < 3:
        return None
    richtig = z.choice(eigene)
    schon.add(richtig["name"])
    falsch = []
    for k in z.sample(fremde, len(fremde)):
        if k["name"] not in falsch and k["name"] != richtig["name"]:
            falsch.append(k["name"])
        if len(falsch) == 3:
            break
    antworten, stelle = _mischen(z, richtig["name"], falsch)
    datum = kalenderblatt.tag_text(tag)
    wort = "geboren" if art == "geboren" else "gestorben"
    frage = f"Wer wurde an einem {datum} geboren?" if art == "geboren" else f"Wer ist an einem {datum} gestorben?"
    return {"art": f"wer_{art}", "frage": frage, "antworten": antworten, "richtig": stelle,
            "erklaerung": f"{richtig['name']}, {richtig['rolle']}, {wort} am {datum} {richtig['jahr']}.", "link": richtig.get("url", "")}


def _wann(z: random.Random, art: str, tag: dt.date, blatt: dict, schon: set[str]) -> dict | None:
    """„In welchem Jahr wurde … geboren?" """
    eigene = [k for k in (blatt.get(art) or [])[:6] if k["name"] not in schon]
    if not eigene:
        return None
    k = z.choice(eigene)
    schon.add(k["name"])
    antworten, stelle = _mischen(z, str(k["jahr"]), _jahre(z, int(k["jahr"]), tag.year))
    datum = kalenderblatt.tag_text(tag)
    if art == "geboren":
        frage, satz = f"In welchem Jahr wurde {k['name']} geboren?", f"geboren am {datum} {k['jahr']}"
    else:
        frage, satz = f"In welchem Jahr ist {k['name']} gestorben?", f"gestorben am {datum} {k['jahr']}"
    return {"art": f"jahr_{art}", "frage": frage, "zusatz": k["rolle"], "antworten": antworten, "richtig": stelle,
            "erklaerung": f"{k['name']}, {k['rolle']}, {satz}.", "link": k.get("url", "")}


def _zitat(z: random.Random, ausser: set[str]) -> dict | None:
    """„Von wem stammt dieser Satz?" Vier Autoren aus dem Vorrat der belegten Sprüche."""
    alle = kalenderblatt.sprueche()
    autoren = sorted({s["autor"] for s in alle})
    if len(alle) <= len(ausser) or len(autoren) < 4:
        return None
    # Aus dem ganzen Vorrat ziehen und nur bei einem Treffer auf einen ausgeschlossenen Satz neu ziehen: So bleibt
    # das Quiz eines Kalendertags von Jahr zu Jahr dasselbe, obwohl der Spruch des Tages mit dem Jahr wechselt.
    s = z.choice(alle)
    while s["text"] in ausser:
        s = z.choice(alle)
    ausser.add(s["text"])
    antworten, stelle = _mischen(z, s["autor"], z.sample([a for a in autoren if a != s["autor"]], 3))
    return {"art": "zitat", "frage": "Von wem stammt dieser Satz?", "zitat": s["text"].replace(" // ", " / "),
            "antworten": antworten, "richtig": stelle, "erklaerung": f"{s['autor']}: {s['quelle']}."}


def tagesquiz(ordner: Path, tag: dt.date | None = None) -> list[dict]:
    """Die Fragen des Tages. Fehlt die Liste des Tages noch, besteht das Quiz nur aus Zitaten."""
    tag = tag or kalenderblatt.heute()
    kennung = f"{tag.month:02d}-{tag.day:02d}"
    z = random.Random(f"tagesquiz-{kennung}")
    tage = _tage(ordner)
    blatt = tage.get(kennung) or {}
    andere_geb = [k for t, b in sorted(tage.items()) if t != kennung for k in (b.get("geboren") or [])[:4]]
    andere_gest = [k for t, b in sorted(tage.items()) if t != kennung for k in (b.get("gestorben") or [])[:4]]
    schon: set[str] = set()
    heute_spruch = kalenderblatt.spruch(tag)
    ausser = {heute_spruch["text"]} if heute_spruch else set()        # der Spruch des Tages steht mit Autor oben auf der Seite
    fragen = [_wer(z, "geboren", tag, blatt, andere_geb, schon), _wann(z, "geboren", tag, blatt, schon), _zitat(z, ausser),
              _wer(z, "gestorben", tag, blatt, andere_gest, schon), _wann(z, "gestorben", tag, blatt, schon), _zitat(z, ausser)]
    fragen = [f for f in fragen if f]
    while len(fragen) < ANZAHL:                                        # ohne Personen: mit Zitaten auffüllen
        f = _zitat(z, ausser)
        if not f:
            break
        fragen.append(f)
    return fragen[:ANZAHL]
