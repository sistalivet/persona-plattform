"""Wochenquiz: Prüfungen der Fragen gegen den Beitragstext und die Seiten. Ohne Netz und ohne Modell, mit Wegwerf-Daten."""

import datetime as dt
import json

import quiz

TEXT = ("Der Gemeinderat von Altenfeld hat am Dienstag den Bau einer neuen Brücke über die Lahn beschlossen. "
        "Die Kosten liegen bei 12 Millionen Euro, die Arbeiten sollen im März beginnen. Bürgermeisterin Hanna Vogt "
        "sprach von einem wichtigen Schritt für den Radverkehr.")
BEITRAEGE = {"b1": {"id": "b1", "titel": "Altenfeld baut eine neue Brücke", "text": TEXT, "tag": "2026-11-24", "ressort": "Regionales"},
             "b2": {"id": "b2", "titel": "Zweiter Beitrag", "text": "Die Messe in Neustadt zählte 4000 Besucher an drei Tagen.",
                    "tag": "2026-11-25", "ressort": "Wirtschaft"}}


def _frage(**anders):
    f = {"beitrag": "b1", "frage": "Wie viel soll die neue Brücke in Altenfeld kosten?",
         "antworten": ["8 Millionen Euro", "12 Millionen Euro", "20 Millionen Euro", "35 Millionen Euro"], "richtig": 1,
         "beleg": "Die Kosten liegen bei 12 Millionen Euro, die Arbeiten sollen im März beginnen."}
    return {**f, **anders}


def test_eine_saubere_frage_besteht():
    gut, gruende = quiz.mechanisch_pruefen([_frage()], BEITRAEGE)
    assert not gruende and len(gut) == 1
    assert gut[0]["beitrag"] == {"id": "b1", "titel": "Altenfeld baut eine neue Brücke", "tag": "2026-11-24", "ressort": "Regionales"}
    assert gut[0]["antworten"][gut[0]["richtig"]] == "12 Millionen Euro"


def test_fragen_ohne_halt_im_text_fallen_weg():
    faelle = {"Beitrag unbekannt": _frage(beitrag="gibt-es-nicht"),
              "Beleg steht nicht": _frage(beleg="Die Kosten liegen bei rund zwölf Millionen Euro."),
              "richtige Antwort steht nicht": _frage(richtig=0),
              "falsche Antwort kommt": _frage(frage="Wer sprach in Altenfeld von einem wichtigen Schritt?", richtig=0,
                                              antworten=["Hanna Vogt", "Gemeinderat", "Jonas Reber", "Mira Stoll"],
                                              beleg="Bürgermeisterin Hanna Vogt sprach von einem wichtigen Schritt für den Radverkehr."),
              "nicht vier verschiedene": _frage(antworten=["12 Millionen Euro", "12 millionen euro", "20 Millionen Euro", "35 Millionen Euro"]),
              "überschneiden sich": _frage(antworten=["mehr als 8 Millionen Euro", "12 Millionen Euro", "über 20 Millionen Euro", "35 Millionen Euro"]),
              "verrät die Antwort": _frage(frage="Kostet die Brücke in Altenfeld wirklich 12 Millionen Euro?"),
              "ohne Fragezeichen": _frage(frage="Nenne die Kosten der neuen Brücke in Altenfeld.")}
    for grund, f in faelle.items():
        gut, gruende = quiz.mechanisch_pruefen([f], BEITRAEGE)
        assert not gut and grund in gruende[0], (grund, gruende)
    gut, gruende = quiz.mechanisch_pruefen([_frage(), _frage(frage="Wann sollen die Arbeiten an der Brücke beginnen?")], BEITRAEGE)
    assert len(gut) == 1 and "zweite Frage" in gruende[0]


def test_gedankenstriche_werden_ersetzt():
    gut, _ = quiz.mechanisch_pruefen([_frage(frage="Die neue Brücke in Altenfeld – wie viel soll sie kosten?")], BEITRAEGE)
    assert gut and "–" not in gut[0]["frage"]


def test_auswahl_verteilt_ueber_ressorts_und_tage():
    fragen = [{"frage": f"F{i}", "beitrag": {"id": f"b{i}", "tag": f"2026-11-{21 + i % 3}", "ressort": "Politik" if i < 12 else f"R{i}"}}
              for i in range(16)]
    wahl = quiz.auswaehlen(fragen, 8)
    assert len(wahl) == 8 and [f["beitrag"]["tag"] for f in wahl] == sorted(f["beitrag"]["tag"] for f in wahl)
    assert sum(f["beitrag"]["ressort"] != "Politik" for f in wahl) == 4, "alle anderen Ressorts kommen vor"


def test_kennung_und_zeitraum():
    assert quiz.kennung(dt.date(2026, 11, 27)) == "2026-w48" and quiz.kennung(dt.date(2027, 1, 1)) == "2026-w53"
    assert quiz.zeitraum_text("2026-11-21", "2026-11-27") == "21. bis 27. November"
    assert quiz.zeitraum_text("2026-11-28", "2026-12-04") == "28. November bis 4. Dezember"


def _ablegen(ordner, kennung, von, bis):
    gut, _ = quiz.mechanisch_pruefen([_frage()], BEITRAEGE)
    ordner.mkdir(exist_ok=True)
    (ordner / f"{kennung}.json").write_text(json.dumps({"kennung": kennung, "von": von, "bis": bis, "fragen": gut}), encoding="utf-8")


def test_seiten_des_wochenquiz(client, html, tmp_path, monkeypatch):
    monkeypatch.setattr(quiz, "ORDNER", tmp_path / "quiz")
    leer = client.get("/news/quiz", headers=html)
    assert leer.status_code == 200 and "erscheint am Samstag" in leer.text and 'class="qfrage"' not in leer.text
    assert "/quiz</loc>" not in client.get("/news/sitemap.xml").text
    _ablegen(tmp_path / "quiz", "2026-w47", "2026-11-14", "2026-11-20")
    _ablegen(tmp_path / "quiz", "2026-w48", "2026-11-21", "2026-11-27")
    r = client.get("/news/quiz", headers=html)
    assert r.status_code == 200 and "Nachrichten vom 21. bis 27. November" in r.text
    assert r.text.count('class="qfrage"') == 1 and 'data-richtig="1"' in r.text and 'window.__post="quiz"' in r.text
    assert "Im Beitrag steht: „Die Kosten liegen bei 12 Millionen Euro" in r.text and "/quiz/2026-w47" in r.text
    alt = client.get("/news/quiz/2026-w47", headers=html)
    assert alt.status_code == 200 and "14. bis 20. November" in alt.text and "Quiz der Folgewoche" in alt.text
    assert client.get("/news/quiz/2026-w01", headers=html).status_code == 404
    assert client.get("/news/quiz/..%2Fgeheim", headers=html).status_code == 404
    um = client.get("/news/quiz/29-november", headers=html, follow_redirects=False)
    assert um.status_code == 301 and um.headers["location"].endswith("/quiz"), "die Adressen des Tagesquiz führen zum Wochenquiz"
    karte = client.get("/news/sitemap.xml").text
    assert "/quiz</loc>" in karte and "/quiz/2026-w48</loc>" in karte and "/quiz/29-februar</loc>" not in karte
    start = client.get("/news/", headers=html)
    assert "Wochenquiz · Nachrichten vom 21. bis 27. November" in start.text and "Tagesquiz" not in start.text
    assert client.post("/api/metrics/event", json={"kind": "quiz", "post": "quiz", "value": "viele"}).status_code == 400
