"""Kalenderblatt der Startseite: Spruch des Tages und Geburts- und Todestage. Ohne Netz, nichts wird geschrieben
ausser im Wegwerf-Ordner des Tests."""

import datetime as dt
import json

import kalenderblatt


def test_sprueche_sind_vollstaendig():
    alle = kalenderblatt.sprueche()
    assert len(alle) >= 120, "zu wenige Sprüche für einen täglichen Wechsel"
    for s in alle:
        assert 40 <= len(s["text"]) <= 180 and s["autor"] and len(s["quelle"]) >= 6, s
        assert "[[" not in s["text"] and "''" not in s["text"] and "<" not in s["text"], s
    assert len({s["text"] for s in alle}) == len(alle), "ein Spruch steht doppelt"


def test_spruch_wechselt_taeglich():
    tag = dt.date(2026, 11, 28)
    folge = [kalenderblatt.spruch(tag + dt.timedelta(days=i))["text"] for i in range(60)]
    assert len(set(folge)) == 60, "innerhalb von 60 Tagen wiederholt sich ein Spruch"
    assert kalenderblatt.spruch(tag) == kalenderblatt.spruch(tag)


def test_witze_sind_vollstaendig_und_wechseln():
    alle = kalenderblatt.witze()
    assert len(alle) >= 100, "zu wenige Witze für einen täglichen Wechsel"
    assert len({w["text"] + w.get("pointe", "") for w in alle}) == len(alle), "ein Witz steht doppelt"
    for w in alle:
        ganz = w["text"] + " " + w.get("pointe", "")
        assert 10 <= len(ganz) <= 320 and "<" not in ganz and "–" not in ganz and "—" not in ganz, w
    tag = dt.date(2026, 11, 28)
    folge = [kalenderblatt.witz(tag + dt.timedelta(days=i))["text"] for i in range(60)]
    assert len(set(folge)) == 60


def test_startseite_zeigt_den_witz(P, client, html):
    r = client.get("/news/", headers=html)
    if P._blog_entries():
        assert 'class="witz"' in r.text and "Witz des Tages" in r.text


def test_gedenktage_aus_der_ablage(tmp_path):
    tag = dt.date(2026, 11, 28)
    assert kalenderblatt.gedenktage(tmp_path, tag, nachladen=False) is None
    blatt = {"tag": tag.isoformat(), "seite": "https://de.wikipedia.org/wiki/28._November",
             "geboren": [{"jahr": 1881, "name": "Stefan Zweig", "rolle": "österreichischer Schriftsteller",
                          "url": "https://de.wikipedia.org/wiki/Stefan_Zweig"}], "gestorben": []}
    (tmp_path / f"{tag.isoformat()}.json").write_text(json.dumps(blatt, ensure_ascii=False), encoding="utf-8")
    assert kalenderblatt.gedenktage(tmp_path, tag, nachladen=False)["geboren"][0]["name"] == "Stefan Zweig"


def test_startseite_zeigt_den_spruch(P, client, html):
    r = client.get("/news/", headers=html)
    assert r.status_code == 200
    if not P._blog_entries():
        return
    assert 'class="spruch"' in r.text and "Spruch des Tages" in r.text
    s = kalenderblatt.spruch()
    assert s["autor"] in r.text


def test_gedenktage_auf_der_startseite(P, monkeypatch):
    """Die Liste erscheint mit Link zur Quelle; ohne abgelegte Liste bleibt die Stelle leer."""
    from persona import website
    blatt = {"seite": "https://de.wikipedia.org/wiki/28._November",
             "geboren": [{"jahr": 1881, "name": "Stefan Zweig", "rolle": "österreichischer <Schriftsteller>",
                          "url": "https://de.wikipedia.org/wiki/Stefan_Zweig"}],
             "gestorben": [{"jahr": 1939, "name": "James Naismith", "rolle": "kanadischer Arzt",
                            "url": "https://de.wikipedia.org/wiki/James_Naismith"}]}
    monkeypatch.setattr(kalenderblatt, "gedenktage", lambda *a, **k: blatt)
    h = website._gedenktage_html()
    assert "Stefan Zweig" in h and "Geboren am" in h and "Gestorben am" in h and "Wikipedia" in h
    assert "<Schriftsteller>" not in h, "Angaben von aussen müssen maskiert sein"
    monkeypatch.setattr(kalenderblatt, "gedenktage", lambda *a, **k: None)
    assert website._gedenktage_html() == ""
