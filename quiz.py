#!/usr/bin/env python3
"""Wochenquiz von Persona AI News (29.11.2026, Wunsch Max): zehn Fragen zu den Beiträgen der Woche, jeden Samstag.

Max: „Fragen zur Aktualität, also zu den Beiträgen, wären viel besser. Es genügt dann auch ein Quiz pro Woche,
also zB am Samstag." Das tägliche Quiz aus dem Kalenderblatt, das hier einen Tag lang stand, ist damit ersetzt.

Die Fragen schreibt ein Modell aus den veröffentlichten Beiträgen der letzten sieben Tage. Weil das Modell sich
irren kann, kommt keine Frage ungeprüft auf die Seite:
  1. Mechanische Prüfung: Die Frage gehört zu einem echten Beitrag, der Beleg steht wörtlich in dessen Text, die
     richtige Antwort steht wörtlich im Text, keine falsche Antwort steht im Text, vier verschiedene Antworten.
  2. Gegenprobe: Ein zweiter Aufruf bekommt nur den Beitragstext, die Frage und die Antworten in anderer
     Reihenfolge und muss von sich aus auf dieselbe Antwort kommen. Sonst fällt die Frage weg.
Auf der Seite steht als Erklärung kein neu geschriebener Satz, sondern der wörtliche Beleg aus dem Beitrag.

  python quiz.py                   Quiz zu den sieben Tagen bis gestern erzeugen und ablegen (data/quiz/JJJJ-wWW.json)
  python quiz.py --tag 2026-11-27  für die sieben Tage, die an diesem Tag enden
  python quiz.py --senden          danach eine Meldung mit dem Link in die Telegram-Gruppe der Redaktion
  python quiz.py --zeigen          nur ausgeben, nichts ablegen
"""

from __future__ import annotations

import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
ORDNER = HIER / "data" / "quiz"
ANZAHL = 10                      # Fragen im fertigen Quiz
ANGEFRAGT = 16                   # so viele schreibt das Modell, damit nach den Prüfungen genug übrig sind
MINDESTENS = 6                   # mit weniger geprüften Fragen erscheint kein Quiz
MODELL = "claude-opus-5-5"
MODELL_GEGENPROBE = "claude-sonnet-5-5"
_MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]

AUFTRAG = """Du schreibst das Wochenquiz einer Nachrichtenseite. Unter <beitraege> stehen die Meldungen der letzten sieben Tage, jede mit Kennung, Datum, Ressort, Titel und Text.

Schreib {n} Quizfragen. Jede Frage gehört zu genau einem Beitrag und fragt nach einer Tatsache, die in dessen Text steht.

Was eine gute Frage ausmacht:
- Sie fragt nach etwas, das man aus den Nachrichten der Woche behalten haben kann: wer, wo, wie viel, was wurde entschieden, was ist neu. Keine Nebensachen, keine Fangfragen, keine Fragen nach dem Wortlaut.
- Sie ist für sich allein verständlich, ohne den Beitrag vor Augen. Nenn den Zusammenhang in der Frage, aber nicht die Antwort.
- Die richtige Antwort ist kurz (ein Name, ein Ort, eine Zahl mit Einheit, ein Begriff, höchstens sechs Wörter) und steht genau so, Zeichen für Zeichen, im Text des Beitrags.
- Bei Zahlen ist die Antwort der genaue Wert aus dem Text, ohne „mehr als", „über", „mindestens", „knapp" oder „fast" davor. Sonst wären mehrere Antworten zugleich richtig.
- Die drei falschen Antworten sind von derselben Art und glaubwürdig, aber eindeutig falsch. Keine von ihnen kommt im Text des Beitrags vor. Kein „alle genannten", kein Scherz.
- `beleg` ist der Satz oder Halbsatz aus dem Beitrag, der die richtige Antwort trägt, wörtlich kopiert, höchstens 40 Wörter.
- Verteile die Fragen über die Ressorts und die Tage. Höchstens eine Frage je Beitrag.
- Nichts über Opferzahlen, Unglücke und Verbrechen als Ratespiel: Wähle dafür andere Beiträge.

`richtig` ist die Stelle der richtigen Antwort in `antworten` (0 bis 3). Schreib Deutsch mit ß, ohne Gedankenstriche."""

SCHEMA = {"type": "object", "properties": {"fragen": {"type": "array", "items": {
    "type": "object",
    "properties": {"beitrag": {"type": "string"}, "frage": {"type": "string"},
                   "antworten": {"type": "array", "items": {"type": "string"}}, "richtig": {"type": "integer"},
                   "beleg": {"type": "string"}},
    "required": ["beitrag", "frage", "antworten", "richtig", "beleg"], "additionalProperties": False}}},
    "required": ["fragen"], "additionalProperties": False}

GEGENPROBE = """Du prüfst Quizfragen. Zu jeder Frage bekommst du den Text eines Beitrags und vier Antworten. Entscheide allein aus dem Text, welche Antwort richtig ist. Gib je Frage die Nummer der Frage und die Stelle der richtigen Antwort (0 bis 3) zurück. Lässt sich die Frage aus dem Text nicht eindeutig beantworten, oder sind zwei Antworten vertretbar, gib -1 zurück. Rate nicht."""

SCHEMA_GEGENPROBE = {"type": "object", "properties": {"urteile": {"type": "array", "items": {
    "type": "object", "properties": {"nr": {"type": "integer"}, "antwort": {"type": "integer"}},
    "required": ["nr", "antwort"], "additionalProperties": False}}}, "required": ["urteile"], "additionalProperties": False}


# ------------------------------ Ablage und Anzeige (ohne Modell) ------------------------------

def kennung(tag: dt.date) -> str:
    """Adresse eines Quiz: Jahr und Kalenderwoche des Tages, an dem die Quizwoche endet, zum Beispiel 2026-w48."""
    jahr, woche, _ = tag.isocalendar()
    return f"{jahr}-w{woche:02d}"


def zeitraum_text(von: str, bis: str) -> str:
    a, b = dt.date.fromisoformat(von), dt.date.fromisoformat(bis)
    if a.month == b.month:
        return f"{a.day}. bis {b.day}. {_MONATE[b.month - 1]}"
    return f"{a.day}. {_MONATE[a.month - 1]} bis {b.day}. {_MONATE[b.month - 1]}"


def laden(wochen_kennung: str) -> dict | None:
    if not re.fullmatch(r"\d{4}-w\d{2}", wochen_kennung or ""):
        return None
    try:
        return json.loads((ORDNER / f"{wochen_kennung}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def alle() -> list[str]:
    """Die Kennungen aller abgelegten Quiz, das neueste zuerst."""
    return sorted((f.stem for f in ORDNER.glob("[0-9][0-9][0-9][0-9]-w[0-9][0-9].json")), reverse=True)


def neuestes() -> dict | None:
    for k in alle():
        q = laden(k)
        if q and q.get("fragen"):
            return q
    return None


# ------------------------------ Prüfungen (ohne Modell) ------------------------------

def glatt(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def ohne_strich(s: str) -> str:
    return re.sub(r"\s*[–—]\s*", ", ", str(s or "")).strip()


# „mehr als 80" und „mehr als 100" wären beide richtig: Solche Antworten fallen weg (erster Lauf, 29.11.2026).
_UNSCHARF = re.compile(r"(mehr als|über|weniger als|unter|mindestens|höchstens|bis zu|knapp|fast|gut)\s+\d", re.I)


def mechanisch_pruefen(fragen: list[dict], beitraege: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Behält nur Fragen, die sich am Text ihres Beitrags festmachen lassen. Gibt die guten und die Gründe der verworfenen."""
    gut, gruende, benutzt = [], [], set()
    for f in fragen:
        b = beitraege.get(str(f.get("beitrag", "")).strip())
        antworten = [ohne_strich(a) for a in f.get("antworten") or []]
        frage = ohne_strich(f.get("frage"))
        grund = ""
        if not b:
            grund = "Beitrag unbekannt"
        elif b["id"] in benutzt:
            grund = "zweite Frage zum selben Beitrag"
        elif len(antworten) != 4 or len({glatt(a) for a in antworten}) != 4 or not all(antworten):
            grund = "nicht vier verschiedene Antworten"
        elif any(_UNSCHARF.match(a) for a in antworten):
            grund = "Antworten mit „mehr als“ oder „über“ überschneiden sich"
        elif not isinstance(f.get("richtig"), int) or not 0 <= f["richtig"] < 4:
            grund = "Stelle der richtigen Antwort fehlt"
        elif not 20 <= len(frage) <= 220 or not frage.endswith("?"):
            grund = "Frage zu kurz, zu lang oder ohne Fragezeichen"
        else:
            text = glatt(b["titel"] + " " + b["text"])
            richtig = antworten[f["richtig"]]
            if glatt(f.get("beleg")) not in text or len(str(f.get("beleg", "")).split()) < 4:
                grund = "Beleg steht nicht wörtlich im Beitrag"
            elif glatt(richtig) not in text:
                grund = "richtige Antwort steht nicht wörtlich im Beitrag"
            elif glatt(richtig) in glatt(frage):
                grund = "die Frage verrät die Antwort"
            elif any(glatt(a) in text for i, a in enumerate(antworten) if i != f["richtig"]):
                grund = "eine falsche Antwort kommt im Beitrag vor"
        if grund:
            gruende.append(f"{grund}: {frage[:70]}")
            continue
        benutzt.add(b["id"])
        gut.append({"frage": frage, "antworten": antworten, "richtig": f["richtig"], "beleg": str(f["beleg"]).strip(),
                    "beitrag": {"id": b["id"], "titel": b["titel"], "tag": b["tag"], "ressort": b["ressort"]}})
    return gut, gruende


def auswaehlen(fragen: list[dict], anzahl: int = ANZAHL) -> list[dict]:
    """Höchstens `anzahl` Fragen, über Ressorts und Tage verteilt, in der Reihenfolge der Woche."""
    rest, gewaehlt, je_ressort, je_tag = list(fragen), [], {}, {}
    while rest and len(gewaehlt) < anzahl:
        rest.sort(key=lambda f: (je_ressort.get(f["beitrag"]["ressort"], 0) + je_tag.get(f["beitrag"]["tag"], 0)))
        f = rest.pop(0)
        gewaehlt.append(f)
        je_ressort[f["beitrag"]["ressort"]] = je_ressort.get(f["beitrag"]["ressort"], 0) + 1
        je_tag[f["beitrag"]["tag"]] = je_tag.get(f["beitrag"]["tag"], 0) + 1
    return sorted(gewaehlt, key=lambda f: f["beitrag"]["tag"])


# ------------------------------ Erzeugen (mit Modell) ------------------------------

def beitraege_der_woche(bis: dt.date) -> dict[str, dict]:
    """Die öffentlichen Beiträge der deutschen Ausgabe aus den sieben Tagen bis einschliesslich `bis`."""
    import platform_app as P
    von = bis - dt.timedelta(days=6)
    aus = {}
    for e in P._blog_entries("de"):
        tag = P._tag_berlin(e.get("published_at", ""))
        text = str(e.get("text") or e.get("skript") or "").strip()
        if von.isoformat() <= tag <= bis.isoformat() and len(text) > 150:
            aus[e["id"]] = {"id": e["id"], "titel": str(e.get("titel", "")).strip(), "text": text, "tag": tag,
                            "ressort": str(e.get("ressort", "")).strip()}
    return aus


def _json(client, modell: str, system: str, inhalt: str, schema: dict, tokens: int) -> dict:
    with client.messages.stream(model=modell, max_tokens=tokens, system=system,
                                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                                messages=[{"role": "user", "content": inhalt}]) as strom:
        r = strom.get_final_message()
    if r.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Antwort unbrauchbar: {r.stop_reason}")
    roh = "".join(b.text for b in r.content if b.type == "text")
    return json.loads(roh[roh.find("{"): roh.rfind("}") + 1])


def gegenprobe(client, fragen: list[dict], beitraege: dict[str, dict], saat: str) -> list[dict]:
    """Zweiter, unabhängiger Aufruf: Wer nur den Text kennt, muss auf dieselbe Antwort kommen."""
    z = random.Random(saat)
    bloecke, ordnung = [], []
    for nr, f in enumerate(fragen):
        reihenfolge = list(range(4))
        z.shuffle(reihenfolge)                     # andere Reihenfolge als beim Schreiben, damit nichts abgeschrieben wird
        ordnung.append(reihenfolge)
        b = beitraege[f["beitrag"]["id"]]
        antworten = "\n".join(f"{i}: {f['antworten'][j]}" for i, j in enumerate(reihenfolge))
        bloecke.append(f"<frage nr=\"{nr}\">\n<text>{b['titel']}\n{b['text']}</text>\n{f['frage']}\n{antworten}\n</frage>")
    urteile = {u["nr"]: u["antwort"] for u in _json(client, MODELL_GEGENPROBE, GEGENPROBE, "\n\n".join(bloecke),
                                                   SCHEMA_GEGENPROBE, 4000).get("urteile", [])}
    return [f for nr, f in enumerate(fragen)
            if 0 <= urteile.get(nr, -1) < 4 and ordnung[nr][urteile[nr]] == f["richtig"]]


def erzeugen(bis: dt.date) -> dict:
    import anthropic
    if str(HIER.parent / "Avatar Twin") not in sys.path:       # dort liegt der Schlüssel-Leser der Plattform (wie konstruktiv.py)
        sys.path.insert(0, str(HIER.parent / "Avatar Twin"))
    from script_engine import _read_key
    beitraege = beitraege_der_woche(bis)
    if len(beitraege) < 15:
        raise SystemExit(f"Nur {len(beitraege)} Beiträge in der Woche, kein Quiz.")
    client = anthropic.Anthropic(api_key=_read_key(), timeout=600.0, max_retries=2)
    stoff = "\n\n".join(f'<beitrag kennung="{b["id"]}" datum="{b["tag"]}" ressort="{b["ressort"]}">\n{b["titel"]}\n{b["text"]}\n</beitrag>'
                        for b in sorted(beitraege.values(), key=lambda b: b["tag"]))
    roh = _json(client, MODELL, AUFTRAG.format(n=ANGEFRAGT), "<beitraege>\n" + stoff + "\n</beitraege>", SCHEMA, 12000).get("fragen", [])
    geprueft, gruende = mechanisch_pruefen(roh, beitraege)
    bestaetigt = gegenprobe(client, geprueft, beitraege, kennung(bis)) if geprueft else []
    gruende += [f"Gegenprobe nicht bestanden: {f['frage'][:70]}" for f in geprueft if f not in bestaetigt]
    fragen = auswaehlen(bestaetigt)
    z = random.Random("antworten-" + kennung(bis))
    for f in fragen:                               # die richtige Antwort steht nicht immer an derselben Stelle
        richtig = f["antworten"][f["richtig"]]
        z.shuffle(f["antworten"])
        f["richtig"] = f["antworten"].index(richtig)
    return {"kennung": kennung(bis), "von": (bis - dt.timedelta(days=6)).isoformat(), "bis": bis.isoformat(),
            "erstellt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "modell": MODELL,
            "beitraege": len(beitraege), "geschrieben": len(roh), "verworfen": gruende, "fragen": fragen}


def main() -> None:
    import kalenderblatt
    from zugriffe_bericht import SEITE
    # Ohne Angabe endet die Quizwoche gestern: Der Lauf am Samstagmorgen fragt nach Samstag bis Freitag, sieben volle Tage.
    bis = (dt.date.fromisoformat(sys.argv[sys.argv.index("--tag") + 1]) if "--tag" in sys.argv
           else kalenderblatt.heute() - dt.timedelta(days=1))
    q = erzeugen(bis)
    zeilen = [f"Wochenquiz {q['kennung']} ({zeitraum_text(q['von'], q['bis'])}): {len(q['fragen'])} Fragen aus {q['beitraege']} Beiträgen, "
              f"{q['geschrieben']} geschrieben, {len(q['verworfen'])} verworfen"]
    for f in q["fragen"]:
        zeilen += [f"- {f['frage']}", "    " + " / ".join(("[" + a + "]" if i == f["richtig"] else a) for i, a in enumerate(f["antworten"]))]
    zeilen += ["verworfen:"] + ["    " + g for g in q["verworfen"]]
    sys.stdout.buffer.write(("\n".join(zeilen) + "\n").encode("utf-8"))
    if "--zeigen" in sys.argv:
        return
    if len(q["fragen"]) < MINDESTENS:
        raise SystemExit(f"Nur {len(q['fragen'])} geprüfte Fragen, das Quiz erscheint nicht.")
    ORDNER.mkdir(parents=True, exist_ok=True)
    ziel = ORDNER / f"{q['kennung']}.json"
    ziel.with_suffix(".tmp").write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    ziel.with_suffix(".tmp").replace(ziel)
    if "--senden" in sys.argv:
        from zugriffe_bericht import senden
        senden(f"🧩 <b>Wochenquiz ist online</b>: {len(q['fragen'])} Fragen zu den Nachrichten vom {zeitraum_text(q['von'], q['bis'])}\n"
               f"{SEITE}/quiz/{q['kennung']}")


if __name__ == "__main__":
    main()
