#!/usr/bin/env python3
"""Der tägliche Beitrag für den öffentlichen WhatsApp-Kanal von Persona AI News (29.11.2026, Wunsch Max).

WhatsApp bietet für Kanäle keine offizielle Schnittstelle: Gepostet wird von Hand in der App. Dieses Werkzeug
nimmt Max deshalb die Arbeit bis auf das Einfügen ab. Es stellt aus dem Kalenderblatt (Spruch, Geburtstage) und
den Beiträgen des Tages einen fertigen Text zusammen, reiner Text ohne Auszeichnung, damit er sich kopieren lässt.
Der Link trägt `utm_source=whatsapp-kanal`, so zeigt der Zähler, was der Kanal bringt.

  python kanal_post.py              Text ausgeben, nichts senden
  python kanal_post.py --senden     Text als eigene Nachricht in die Telegram-Gruppe der Redaktion schicken

Erzeugt wird nichts Neues: Titel, Spruch und Namen stehen so schon auf der Seite.
"""
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request

import kalenderblatt
from zugriffe_bericht import HIER, KETTE_ENV, KETTE_TELEGRAM, SEITE, _env

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
KENNUNG = "whatsapp-kanal"
TITEL_HOECHSTENS = 3


def beitraege_des_tages(tag: dt.date) -> list[dict]:
    """Die öffentlichen Beiträge der deutschen Ausgabe von diesem Tag, die mit Video zuerst. Vor der ersten Ausgabe
    des Tages die des jüngsten Tages, der Beiträge hat."""
    import platform_app as P
    alle = P._blog_entries()
    if not alle:
        return []
    heute = [e for e in alle if P._tag_berlin(e.get("published_at", "")) == tag.isoformat()]
    if not heute:
        juengster = P._tag_berlin(alle[0].get("published_at", ""))
        heute = [e for e in alle if P._tag_berlin(e.get("published_at", "")) == juengster]
    return [e for e in heute if e.get("video")] + [e for e in heute if not e.get("video")]


def text(tag: dt.date | None = None) -> str:
    tag = tag or kalenderblatt.heute()
    zeilen = [f"Guten Morgen! Das Kalenderblatt für {WOCHENTAGE[tag.weekday()]}, {kalenderblatt.tag_text(tag)}:", ""]
    s = kalenderblatt.spruch(tag)
    if s:
        zeilen += [f"„{s['text'].replace(' // ', ' / ')}“", s["autor"], ""]
    titel = [str(e.get("titel", "")).strip() for e in beitraege_des_tages(tag)][:TITEL_HOECHSTENS]
    if titel:
        zeilen += ["Heute bei Persona AI News:"] + [f"• {t}" for t in titel if t] + [""]
    blatt = kalenderblatt.gedenktage(HIER / "data" / "kalenderblatt", tag, nachladen=False) or {}
    # Aus den sechs gefragtesten die drei ältesten: sonst stehen dort nur Namen aus dem Fernsehen von heute
    geboren = kalenderblatt.auswahl(blatt.get("geboren") or [], 6)[:3]
    if geboren:
        zeilen += ["Heute geboren: " + ", ".join(f"{k['name']} ({k['jahr']})" for k in geboren) + ".", ""]
    zeilen.append(f"Alles lesen: {SEITE}/?utm_source={KENNUNG}")
    return "\n".join(zeilen)


def senden(nachricht: str) -> None:
    tok = _env(KETTE_ENV).get("TELEGRAM_BOT_TOKEN", "")
    chat = json.loads(KETTE_TELEGRAM.read_text(encoding="utf-8")).get("chat_id") if KETTE_TELEGRAM.is_file() else None
    if not (tok and chat):
        raise SystemExit("Telegram-Token oder Gruppe fehlt (kette/.env, kette/data/telegram.json)")
    for teil in ("📲 Für den WhatsApp-Kanal: die nächste Nachricht kopieren und im Kanal einfügen.", nachricht):
        body = urllib.parse.urlencode({"chat_id": chat, "text": teil, "disable_web_page_preview": "true"}).encode()
        with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", body, timeout=30) as r:
            if r.status != 200:
                raise SystemExit(f"Telegram antwortete {r.status}")


if __name__ == "__main__":
    t = text()
    sys.stdout.buffer.write((t + "\n").encode("utf-8"))
    if "--senden" in sys.argv:
        senden(t)
