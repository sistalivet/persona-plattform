"""Kalenderblatt der Startseite (28.11.2026, Wunsch Max): Spruch des Tages, Geburts- und Todestage, Witz des Tages.

Spruch des Tages: aus `sprueche.json` neben dieser Datei. Jeder Spruch ist ein wörtliches Zitat mit Fundstelle,
übernommen aus dem Abschnitt „Zitate mit Quellenangaben" von de.wikiquote.org, nur gemeinfreie Autoren.
Hier wird nichts erzeugt und nichts umformuliert: Welcher Spruch an welchem Tag steht, ergibt sich aus dem Datum.

Geburts- und Todestage: aus der deutschen Wikipedia (Schnittstelle „An diesem Tag"). Ausgewählt werden die
Personen, deren Artikel in den letzten 30 Tagen am häufigsten gelesen wurden. Namen, Jahre und Beschreibungen
stammen unverändert von dort. Das Ergebnis liegt je Kalendertag in `data/kalenderblatt/MM-TT.json` (je zwölf
Einträge, die gefragtesten zuerst): Die Startseite zeigt je vier, die Tagesseite (/kalender/29-november) alle.
Die Seite wartet nie auf Wikipedia: Fehlt die Datei, holt ein Hintergrundfaden sie, und bis dahin
erscheint die Liste nicht. Der folgende Tag wird vorab geholt, alte Dateien werden nach 200 Tagen erneuert.

Von Hand:  python kalenderblatt.py [JJJJ-MM-TT]   holt den Tag und zeigt ihn.
           python kalenderblatt.py --alle         holt alle 366 Tage, die noch fehlen (langsam, rund eine Stunde).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HIER = Path(__file__).resolve().parent
ANZAHL = 4                      # Einträge je Liste auf der Startseite
ABLAGE = 12                     # so viele je Liste werden abgelegt und stehen auf der Tagesseite
ZU_PRUEFEN = 400                # so viele Einträge je Liste gehen höchstens in die Auswahl
ERNEUERN_NACH_TAGEN = 200       # danach holt ein Aufruf den Tag im Hintergrund neu (das Leserinteresse wandert)
UA = {"User-Agent": "Kalenderblatt/1.0 (taegliches Kalenderblatt einer Nachrichtenseite)"}
# Eine Liste zum Tag soll niemanden ehren, der für Verbrechen bekannt ist. Geprüft wird die Beschreibung.
NICHT = ("nsdap", "nationalsozialis", "kriegsverbrecher", "ss-", "sa-", "gestapo", "kz-", "mörder", "attentäter",
         "terrorist", "diktator", "straftäter", "verbrecher", "pornodarsteller", "amokläufer", "kriminell")
_MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
           "November", "Dezember"]

_LOCK = threading.Lock()
_laeuft: set[str] = set()
_gescheitert: dict[str, float] = {}
_sprueche: list[dict] | None = None


def heute() -> dt.date:
    return dt.datetime.now(ZoneInfo("Europe/Berlin")).date()


def tag_text(tag: dt.date) -> str:
    return f"{tag.day}. {_MONATE[tag.month - 1]}"


# Tagesseiten (29.11.2026): jede hat eine feste Adresse ohne Jahr, zum Beispiel „29-november"
_ADRESSE = ["januar", "februar", "maerz", "april", "mai", "juni", "juli", "august", "september", "oktober",
            "november", "dezember"]


def adresse(tag: dt.date) -> str:
    return f"{tag.day}-{_ADRESSE[tag.month - 1]}"


def aus_adresse(text: str, jahr: int | None = None) -> dt.date | None:
    """„29-november" wird zum Datum im laufenden Jahr. Den 29. Februar gibt es nur im Schaltjahr: Dann gilt das nächste."""
    teile = (text or "").lower().split("-", 1)
    if len(teile) != 2 or not teile[0].isdigit() or teile[1] not in _ADRESSE:
        return None
    jahr = jahr or heute().year
    for j in range(jahr, jahr + 8):
        try:
            return dt.date(j, _ADRESSE.index(teile[1]) + 1, int(teile[0]))
        except ValueError:
            if not (teile[1] == "februar" and teile[0] == "29"):
                return None
    return None


def alle_tage(jahr: int = 2028) -> list[dt.date]:
    """Alle 366 Tage eines Schaltjahrs, für die Sitemap und das Vorabholen."""
    erster = dt.date(jahr, 1, 1)
    return [erster + dt.timedelta(days=i) for i in range(366)]


# ------------------------------ Spruch des Tages ------------------------------

def sprueche() -> list[dict]:
    """Alle Sprüche in fester, gemischter Reihenfolge (nach Prüfsumme des Textes, damit die Autoren wechseln)."""
    global _sprueche
    if _sprueche is None:
        try:
            roh = json.loads((HIER / "sprueche.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            roh = []
        gut = [s for s in roh if s.get("text") and s.get("autor") and s.get("quelle")]
        _sprueche = sorted(gut, key=lambda s: hashlib.md5(s["text"].encode("utf-8")).hexdigest())
    return _sprueche


def spruch(tag: dt.date | None = None) -> dict | None:
    alle = sprueche()
    if not alle:
        return None
    return alle[(tag or heute()).toordinal() % len(alle)]


# ------------------------------ Witz des Tages ------------------------------

_witze: list[dict] | None = None


def witze() -> list[dict]:
    """Alle Witze aus `witze.json` in fester, gemischter Reihenfolge: je ein `text` und meist eine `pointe`.
    Überlieferte Scherzfragen und Kalauer ohne Urheber, bewusst harmlos: nichts über Gruppen von Menschen."""
    global _witze
    if _witze is None:
        try:
            roh = json.loads((HIER / "witze.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            roh = []
        gut = [w for w in roh if w.get("text")]
        _witze = sorted(gut, key=lambda w: hashlib.md5(w["text"].encode("utf-8")).hexdigest())
    return _witze


def witz(tag: dt.date | None = None) -> dict | None:
    alle = witze()
    if not alle:
        return None
    return alle[(tag or heute()).toordinal() % len(alle)]


# ------------------------------ Geburts- und Todestage ------------------------------

def _hol(url: str) -> dict:
    for versuch in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code != 429 or versuch == 3:
                raise
            time.sleep(15 * (versuch + 1))
    return {}


def _aufrufe(titel: list[str]) -> dict[str, int]:
    """Aufrufe der Artikel in den letzten 30 Tagen (de.wikipedia), je 50 Titel in einer Anfrage."""
    aus: dict[str, int] = {}
    for i in range(0, len(titel), 50):
        teil = titel[i:i + 50]
        weiter: dict = {}
        for _ in range(4):
            q = {"action": "query", "prop": "pageviews", "pvipdays": "30", "format": "json", "redirects": "1",
                 "titles": "|".join(teil), **weiter}
            d = _hol("https://de.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q))
            um = {x["to"]: x["from"] for x in d.get("query", {}).get("redirects", [])}
            um.update({x["to"]: um.get(x["from"], x["from"]) for x in d.get("query", {}).get("normalized", [])})
            for p in d.get("query", {}).get("pages", {}).values():
                n = sum(v or 0 for v in (p.get("pageviews") or {}).values())
                name = um.get(p.get("title", ""), p.get("title", ""))
                aus[name] = aus.get(name, 0) + n
            weiter = d.get("continue") or {}
            if not weiter:
                break
        time.sleep(1)
    return aus


def _liste(art: str, tag: dt.date) -> list[dict]:
    d = _hol(f"https://api.wikimedia.org/feed/v1/wikipedia/de/onthisday/{art}/{tag.month:02d}/{tag.day:02d}")
    kandidaten = []
    for e in d.get(art, []):
        seiten = e.get("pages") or []
        text = (e.get("text") or "").strip()
        if not seiten or not isinstance(e.get("year"), int) or ", " not in text or e["year"] > tag.year:
            continue
        s = seiten[0]
        beschreibung = (text.split(", ", 1)[1] + " " + (s.get("description") or "")).lower()
        if s.get("type") != "standard" or any(w in beschreibung for w in NICHT):
            continue
        url = ((s.get("content_urls") or {}).get("desktop") or {}).get("page", "")
        titel = (s.get("titles") or {}).get("normalized") or (s.get("title") or "").replace("_", " ")
        if url.startswith("https://de.wikipedia.org/wiki/") and titel:
            name, rolle = text.split(", ", 1)
            kandidaten.append({"jahr": e["year"], "name": name.strip(), "rolle": rolle.strip().rstrip("."),
                               "url": url, "titel": titel})
    kandidaten = kandidaten[:ZU_PRUEFEN]
    zahl = _aufrufe([k["titel"] for k in kandidaten])
    for k in kandidaten:
        k["aufrufe"] = zahl.get(k["titel"], 0)
        # Reine Aufrufzahlen bevorzugen die Unterhaltung von heute. Je Jahrhundert Abstand zählt ein Artikel
        # deshalb einmal mehr: Wer nach 200 Jahren noch gelesen wird, steht vor dem Star der Woche.
        k["gewicht"] = round(k["aufrufe"] * (1 + max(0, tag.year - k["jahr"]) / 100))
    return sorted(kandidaten, key=lambda k: -k["gewicht"])[:ABLAGE]      # die gefragtesten zuerst


def auswahl(liste: list, anzahl: int) -> list:
    """Die ersten `anzahl` Einträge (nach Leserinteresse), in der Reihenfolge der Jahre."""
    return sorted((liste or [])[:anzahl], key=lambda k: k.get("jahr", 0))


def _datei(ordner: Path, tag: dt.date) -> Path:
    """Je Kalendertag eine Datei ohne Jahr: Der 29. November ist jedes Jahr derselbe Tag."""
    return Path(ordner) / f"{tag.month:02d}-{tag.day:02d}.json"


def holen(tag: dt.date, ordner: Path) -> dict:
    """Holt beide Listen von Wikipedia und legt sie ab. Wirft bei Netzfehlern."""
    blatt = {"tag": tag.isoformat(), "geboren": _liste("births", tag), "gestorben": _liste("deaths", tag),
             "seite": "https://de.wikipedia.org/wiki/" + urllib.parse.quote(f"{tag.day}._{_MONATE[tag.month - 1]}"),
             "geholt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if not blatt["geboren"] and not blatt["gestorben"]:
        raise ValueError("keine Einträge")
    Path(ordner).mkdir(parents=True, exist_ok=True)
    ziel = _datei(ordner, tag)
    vorlaeufig = ziel.with_suffix(".tmp")
    vorlaeufig.write_text(json.dumps(blatt, ensure_ascii=False, indent=1), encoding="utf-8")
    vorlaeufig.replace(ziel)
    return blatt


def _im_hintergrund(tag: dt.date, ordner: Path) -> None:
    kennung = f"{tag.month:02d}-{tag.day:02d}"
    with _LOCK:
        # Immer nur ein Abruf zugleich: Klappert ein Suchroboter alle Tagesseiten ab, soll Wikipedia nichts davon merken.
        if _laeuft or time.time() - _gescheitert.get(kennung, 0) < 900:
            return
        _laeuft.add(kennung)

    def _los():
        try:
            holen(tag, ordner)
        except Exception:                       # Netz, Format, Platte: die Seite kommt ohne die Liste aus
            with _LOCK:
                _gescheitert[kennung] = time.time()
        finally:
            with _LOCK:
                _laeuft.discard(kennung)

    threading.Thread(target=_los, daemon=True, name=f"kalenderblatt-{kennung}").start()


def gedenktage(ordner: Path, tag: dt.date | None = None, nachladen: bool = True) -> dict | None:
    """Die abgelegten Listen des Tages (je bis zu zwölf, die gefragtesten zuerst) oder None. Stößt bei Bedarf
    das Holen an, holt den Folgetag vor und erneuert alte Dateien im Hintergrund."""
    tag = tag or heute()
    blatt = None
    for ziel in (_datei(ordner, tag), Path(ordner) / f"{tag.isoformat()}.json"):     # die zweite Form: Dateien vom 28.11.2026
        try:
            blatt = json.loads(ziel.read_text(encoding="utf-8"))
            break
        except (OSError, ValueError):
            continue
    if blatt is None:
        if nachladen:
            _im_hintergrund(tag, Path(ordner))
        return None
    if not nachladen:
        return blatt
    try:
        alt = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(blatt["geholt"])).days > ERNEUERN_NACH_TAGEN
    except (KeyError, ValueError, TypeError):
        alt = False
    if alt or not _datei(ordner, tag).exists():
        _im_hintergrund(tag, Path(ordner))
    elif tag == heute() and not _datei(ordner, tag + dt.timedelta(days=1)).exists():
        _im_hintergrund(tag + dt.timedelta(days=1), Path(ordner))
    return blatt


def alle_holen(ordner: Path, pause: float = 3.0) -> None:
    """Alle 366 Tage einmal holen, langsam (rund neun Abrufe je Tag). Für die Tagesseiten, damit keine leer ist."""
    for tag in alle_tage():
        if _datei(ordner, tag).exists():
            continue
        try:
            holen(dt.date(heute().year, tag.month, tag.day) if not (tag.month == 2 and tag.day == 29) else tag, ordner)
            print(f"{tag.month:02d}-{tag.day:02d} geholt", flush=True)
        except Exception as e:                  # ein Tag darf fehlen, der nächste Aufruf der Seite holt ihn nach
            print(f"{tag.month:02d}-{tag.day:02d} gescheitert: {type(e).__name__}", flush=True)
        time.sleep(pause)


if __name__ == "__main__":
    if "--alle" in sys.argv:
        alle_holen(HIER / "data" / "kalenderblatt")
        sys.exit(0)
    t = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else heute()
    b = holen(t, HIER / "data" / "kalenderblatt")
    s = spruch(t)
    zeilen = [f"Spruch: {s['text']} ({s['autor']}, {s['quelle']})" if s else "Spruch: keiner"]
    w = witz(t)
    zeilen.append(f"Witz: {w['text']} {w.get('pointe', '')}" if w else "Witz: keiner")
    for art in ("geboren", "gestorben"):
        zeilen += [f"{art} {k['jahr']}: {k['name']}, {k['rolle']} [{k['aufrufe']}]" for k in b[art]]
    sys.stdout.buffer.write(("\n".join(zeilen) + "\n").encode("utf-8"))
