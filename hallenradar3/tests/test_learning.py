"""JSCAN learns from the team's decisions and applies the rules to every future search."""
from conftest import invite_and_login, search_result, text

from app.search import engine, learning, portals
from app.search.merge import upsert


def decisions(app, owner):
    db = app.state.hr.db
    for i, city in enumerate(["Ulm", "Kiel", "Trier"]):
        pid, _ = upsert(db, "DE", {"title": f"Dreifeldhalle {i}", "city": city, "segment": "sport", "relevance": 80},
                        [f"https://g.de/{i}"], "ted")
        owner.post(f"/api/projects/{pid}/claim")
    for i, city in enumerate(["Aachen", "Bonn", "Celle"]):
        pid, _ = upsert(db, "DE", {"title": f"Vereinsfest Turnhalle {i}", "city": city, "segment": "sport", "relevance": 40},
                        [f"https://b.de/{i}"], "google-alert")
        owner.post(f"/api/projects/{pid}/uninteressant", json={"reason": "nur Vereinsfest, kein Bau"})


def lessons():
    return {"prefer": ["Neubauten von Dreifeldhallen in der Planungsphase"], "avoid": ["Vereinsfeste ohne Bauvorhaben"],
            "search_terms": [{"segment": "sport", "language": "de", "term": "Dreifeldhalle Planung"},
                             {"segment": "gewerblich", "language": "de", "term": "Hotel Parkett"}],
            "channel_notes": ["Alerts liefern viele Vereinsnachrichten"], "summary": "Das Team sucht Hallenneubauten."}


def test_learning_turns_decisions_into_rules_the_search_uses(app, owner, fake):
    db = app.state.hr.db
    assert owner.post("/api/learning/run").status_code == 400  # nothing to learn from yet
    decisions(app, owner)
    state = owner.get("/api/learning").json()
    assert state["signals"] == {"good": 3, "bad": 3} and state["rules"] is None
    channels = {c["channel"]: c for c in state["channels"]}
    assert channels["google-alert"]["removed"] == 3 and channels["google-alert"]["noise"] == 100
    assert channels["ted"]["worked"] == 3 and channels["ted"]["noise"] == 0

    fake.messages.parsed = [lessons()]
    rules = learning.run(db, app.state.hr.ai)
    sent = fake.messages.calls[-1][1]["messages"][0]["content"]
    assert "nur Vereinsfest, kein Bau" in sent and "Dreifeldhalle 0" in sent
    assert rules["prefer"] and owner.get("/api/learning").json()["rules"]["summary"] == "Das Team sucht Hallenneubauten."
    assert not learning.due(db)  # nothing new since

    # the rules reach the web search (per segment) and the judging prompts
    fake.messages.created = [([search_result("https://x.de/1"), text("nichts")], "end_turn")]
    fake.messages.parsed = [{"projects": []}]
    engine.run_slot(db, app.state.hr.ai, "DE", "Bayern", "sport")
    prompt = fake.messages.calls[-2][1]["messages"][0]["content"]
    assert "Vermeiden: Vereinsfeste ohne Bauvorhaben" in prompt and "Dreifeldhalle Planung" in prompt and "Hotel Parkett" not in prompt
    assert "Bevorzugen: Neubauten" in learning.rules_text(db)

    # the owner adds own rules and strikes learned ones; struck ones are not learned again
    assert owner.post("/api/learning/rule", json={"kind": "prefer", "text": "Hotels ab 100 Zimmern"}).status_code == 200
    assert owner.post("/api/learning/rule", json={"kind": "prefer", "text": "x"}).status_code == 400
    owner.post("/api/learning/strike", json={"kind": "avoid", "text": "Vereinsfeste ohne Bauvorhaben"})
    owner.post("/api/learning/strike", json={"kind": "search_terms", "text": "Dreifeldhalle Planung"})
    text_now = learning.rules_text(db)
    assert "Hotels ab 100 Zimmern" in text_now and "Vereinsfeste" not in text_now and "Dreifeldhalle Planung" not in text_now
    fake.messages.parsed = [lessons()]
    learning.run(db, app.state.hr.ai)
    assert "Vereinsfeste" not in learning.rules_text(db) and "Dreifeldhalle Planung" not in learning.rules_text(db)
    assert "Vereinsfeste ohne Bauvorhaben" in fake.messages.calls[-1][1]["messages"][0]["content"]  # told what was struck
    owner.post("/api/learning/strike", json={"kind": "prefer", "text": "Hotels ab 100 Zimmern"})
    assert "Hotels ab 100" not in learning.rules_text(db)


def test_learned_rules_reach_portal_judging_and_learning_is_owner_only(app, owner, fake):
    learning.add_rule(app.state.hr.db, "avoid", "Reine Planungsleistungen für Außenanlagen")
    assert "Reine Planungsleistungen" in learning.rules_text(app.state.hr.db)
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    assert colleague.get("/api/learning").status_code == 403
    assert colleague.post("/api/learning/rule", json={"kind": "avoid", "text": "irgendwas langes"}).status_code == 403
    import inspect
    assert "learning.rules_text" in inspect.getsource(portals.judge_pending)
