"""Tagesquiz: Fragen aus Kalenderblatt und Sprüchen. Ohne Netz, mit Wegwerf-Daten."""

import datetime as dt
import json

import kalenderblatt
import quiz

TAG = dt.date(2026, 11, 29)


def _tage_anlegen(ordner):
    """Vier Kalendertage mit je sechs erfundenen Personen, damit es falsche Antworten aus anderen Tagen gibt."""
    for nr, kennung in enumerate(("11-29", "11-30", "12-01", "12-02")):
        blatt = {art: [{"jahr": 1700 + 40 * i + nr, "name": f"{art[:3].title()} {kennung} Nr{i}", "rolle": f"Rolle {i}",
                        "url": f"https://de.wikipedia.org/wiki/P{nr}{i}"} for i in range(6)] for art in ("geboren", "gestorben")}
        (ordner / f"{kennung}.json").write_text(json.dumps(blatt), encoding="utf-8")


def test_sechs_fragen_mit_genau_einer_richtigen_antwort(tmp_path):
    _tage_anlegen(tmp_path)
    fragen = quiz.tagesquiz(tmp_path, TAG)
    assert len(fragen) == 6
    assert [f["art"] for f in fragen] == ["wer_geboren", "jahr_geboren", "zitat", "wer_gestorben", "jahr_gestorben", "zitat"]
    heute = json.loads((tmp_path / "11-29.json").read_text(encoding="utf-8"))
    for f in fragen:
        assert len(f["antworten"]) == 4 and len(set(f["antworten"])) == 4, f
        assert 0 <= f["richtig"] < 4 and f["erklaerung"], f
        assert "–" not in f["frage"] and "—" not in f["frage"]
        richtig = f["antworten"][f["richtig"]]
        falsch = [a for i, a in enumerate(f["antworten"]) if i != f["richtig"]]
        if f["art"].startswith("wer_"):
            namen = {k["name"] for k in heute[f["art"][4:]]}
            assert richtig in namen and not namen & set(falsch), "die falschen Antworten stammen von anderen Tagen"
        elif f["art"].startswith("jahr_"):
            person = next(k for k in heute[f["art"][5:]] if k["name"] in f["frage"])
            assert richtig == str(person["jahr"]) and all(int(a) <= TAG.year for a in falsch)
        else:
            spruch = next(s for s in kalenderblatt.sprueche() if s["text"].replace(" // ", " / ") == f["zitat"])
            assert richtig == spruch["autor"] and spruch["text"] != kalenderblatt.spruch(TAG)["text"]
    personen = [f["frage"] + f["antworten"][f["richtig"]] for f in fragen]
    assert len(set(personen)) == 6, "keine Person und kein Satz doppelt"


def test_dasselbe_datum_gibt_dasselbe_quiz(tmp_path):
    _tage_anlegen(tmp_path)
    assert quiz.tagesquiz(tmp_path, TAG) == quiz.tagesquiz(tmp_path, dt.date(2027, 11, 29))
    assert quiz.tagesquiz(tmp_path, TAG) != quiz.tagesquiz(tmp_path, dt.date(2026, 11, 30))


def test_ohne_kalenderdaten_bleiben_die_zitate(tmp_path):
    fragen = quiz.tagesquiz(tmp_path / "leer", TAG)
    assert len(fragen) == 6 and all(f["art"] == "zitat" for f in fragen)
    assert len({f["zitat"] for f in fragen}) == 6


def test_quizseite_und_zaehler(client, html):
    r = client.get("/news/quiz/29-november", headers=html)
    assert r.status_code == 200 and "Tagesquiz: 29. November" in r.text
    assert r.text.count('class="qfrage"') == 6 and 'window.__post="quiz"' in r.text and 'class="qende"' in r.text
    assert client.get("/news/quiz", headers=html).status_code == 200
    assert client.get("/news/quiz/31-februar", headers=html).status_code == 404
    assert "/quiz/29-februar</loc>" in client.get("/news/sitemap.xml").text
    assert client.post("/api/metrics/event", json={"kind": "quiz", "post": "quiz", "value": "viele"}).status_code == 400
