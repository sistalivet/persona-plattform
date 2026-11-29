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


def test_adressen_der_tagesseiten():
    tag = dt.date(2026, 11, 29)
    assert kalenderblatt.adresse(tag) == "29-november"
    assert kalenderblatt.aus_adresse("29-november", 2026) == tag
    assert kalenderblatt.aus_adresse("1-maerz", 2026) == dt.date(2026, 3, 1)
    assert kalenderblatt.aus_adresse("29-februar", 2026) == dt.date(2028, 2, 29), "den 29. Februar gibt es nur im Schaltjahr"
    for falsch in ("", "31-februar", "0-mai", "29-nov", "november", "29-november-2026", "x-mai"):
        assert kalenderblatt.aus_adresse(falsch, 2026) is None, falsch
    alle = kalenderblatt.alle_tage()
    assert len(alle) == 366 and len({kalenderblatt.adresse(t) for t in alle}) == 366
    for t in alle:
        assert kalenderblatt.aus_adresse(kalenderblatt.adresse(t), 2028) == t


def test_auswahl_nimmt_die_gefragtesten_und_ordnet_nach_jahr():
    liste = [{"jahr": 1950, "name": "A"}, {"jahr": 1700, "name": "B"}, {"jahr": 1900, "name": "C"}, {"jahr": 1600, "name": "D"}]
    assert [k["name"] for k in kalenderblatt.auswahl(liste, 3)] == ["B", "C", "A"]
    assert kalenderblatt.auswahl(None, 4) == []


def test_tagesseite_des_kalenderblatts(client, html):
    r = client.get("/news/kalender/29-november", headers=html)
    assert r.status_code == 200
    assert "Kalenderblatt: 29. November" in r.text and 'class="spruch"' in r.text and 'class="witz"' in r.text
    assert "28. November" in r.text and "30. November" in r.text, "die Nachbartage sind verlinkt"
    assert 'window.__post="kalender"' in r.text and 'rel="canonical"' in r.text and "/kalender/29-november" in r.text
    assert client.get("/news/kalender", headers=html).status_code == 200
    assert client.get("/news/kalender/31-februar", headers=html).status_code == 404
    assert "/kalender/29-februar</loc>" in client.get("/news/sitemap.xml").text


def test_teilen_knoepfe_und_zaehler(P, client, html):
    r = client.get("/news/", headers=html)
    if P._blog_entries():
        assert r.text.count('class="teil"') >= 3, "Beitrag, Spruch und Witz lassen sich teilen"
        assert "utm_source" in r.text and "document.referrer" in r.text
    # Der Zähler nimmt nur bekannte Wege des Teilens an (eine abgelehnte Meldung schreibt nichts)
    assert client.post("/api/metrics/event", json={"kind": "share", "post": "kalender", "value": "brieftaube"}).status_code == 400
    assert client.post("/api/metrics/event", json={"kind": "view", "post": "gibt-es-nicht"}).status_code == 400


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
