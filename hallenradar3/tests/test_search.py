from conftest import search_result, text

from app.search import alerts, engine


def project(title, city, urls, relevance=80):
    return {"title": title, "segment": "sport", "kind": "neubau", "city": city, "region": "", "client_org": "Stadt", "architect": "",
            "stage": "planung", "size": "", "budget": "", "timeline": "", "summary": "Neue Halle.",
            "relevance": relevance, "source_urls": urls}


def test_only_projects_backed_by_retrieved_pages_are_stored(app, owner, fake):
    state = app.state.hr
    fake.messages.created = [([search_result("https://www.stadt-a.de/halle/", "https://presse.de/b"),
                               text("Zwei Projekte gefunden.")], "end_turn")]
    fake.messages.parsed = [{"projects": [
        project("Neubau Dreifeldhalle Gymnasium A", "Stadt A", ["https://stadt-a.de/halle"]),
        project("Erfundene Halle", "Nirgendwo", ["https://erfunden.example/x"]),
    ]}]
    result = engine.run_slot(state.db, state.ai, "DE", "Bayern")
    assert result == {"label": "Deutschland – Bayern · Sport", "found": 1, "created": 1, "error": ""}
    rows = owner.get("/api/projects").json()
    assert [r["title"] for r in rows] == ["Neubau Dreifeldhalle Gymnasium A"]
    detail = owner.get(f"/api/projects/{rows[0]['id']}").json()
    assert detail["sources"][0]["url"] == "https://www.stadt-a.de/halle/"
    assert detail["region"] == "Bayern"
    # the research call carried the server tools and refusal fallbacks
    kind, call = fake.messages.calls[0]
    assert kind == "create" and call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    assert {t["name"] for t in call["tools"]} == {"web_search", "web_fetch"}


def test_duplicates_merge_and_pause_turn_continues(app, owner, fake):
    state = app.state.hr
    fake.messages.created = [([search_result("https://a.de/1"), text("Teil 1")], "pause_turn"),
                             ([search_result("https://b.de/2"), text("Teil 2")], "end_turn")]
    fake.messages.parsed = [{"projects": [project("Neubau Dreifeldhalle Gymnasium A", "Stadt A", ["https://a.de/1"])]}]
    engine.run_slot(state.db, state.ai, "DE", "Bayern")
    assert [c[0] for c in fake.messages.calls] == ["create", "create", "parse"]
    assert "Teil 1\nTeil 2" in fake.messages.calls[2][1]["messages"][0]["content"]

    fake.messages.created = [([search_result("https://c.de/3"), text("Update")], "end_turn")]
    fake.messages.parsed = [{"projects": [project("Dreifeldhalle Gymnasium A Neubau", "Stadt A", ["https://c.de/3"], 90)]}]
    result = engine.run_slot(state.db, state.ai, "DE", "Bayern")
    assert result["created"] == 0 and result["found"] == 1
    rows = owner.get("/api/projects").json()
    assert len(rows) == 1 and rows[0]["sources"] == 2 and rows[0]["relevance"] == 90


def test_refusal_is_recorded_as_run_error(app, owner, fake):
    state = app.state.hr
    fake.messages.created = [([], "refusal")]
    result = engine.run_slot(state.db, state.ai, "BR", "Sul")
    assert "abgelehnt" in result["error"]
    runs = owner.get("/api/runs").json()["runs"]
    assert runs[0]["error"] and runs[0]["finished"]


def test_slots_rotate_by_last_run(app):
    db = app.state.hr.db
    first = engine.next_slots(db, 2)
    with db.tx() as conn:
        conn.execute("UPDATE search_plan SET last_run=1 WHERE country=? AND region=? AND mode=?",
                     (first[0]["country"], first[0]["region"], first[0]["mode"]))
    assert engine.next_slots(db, 1)[0] != first[0]
    assert all(s["country"] == "CR" for s in engine.next_slots(db, 3, ["CR"]))


def test_google_alert_links_and_judging(app, owner, fake):
    assert alerts.real_link("https://www.google.com/url?rct=j&sa=t&url=https://ort.de/halle&ct=ga") == "https://ort.de/halle"
    state = app.state.hr
    with state.db.tx() as conn:
        feed = conn.execute("INSERT INTO alert_feeds (url, label) VALUES ('https://www.google.com/alerts/feeds/1/2', 'Test')").lastrowid
        conn.execute("INSERT INTO alert_items (feed_id, guid, title, url) VALUES (?, 'g1', 'Neue Sporthalle in Lima', 'https://lima.pe/x')", (feed,))
        conn.execute("INSERT INTO alert_items (feed_id, guid, title, url) VALUES (?, 'g2', 'Vereinsfest', 'https://verein.de/y')", (feed,))
    fields = {k: v for k, v in project("Coliseo Lima Norte", "Lima", []).items() if k != "source_urls"}
    fake.messages.parsed = [{"items": [{"index": 0, "relevant": True, "country": "PE", "project": fields},
                                       {"index": 1, "relevant": False, "country": "", "project": None}]}]
    assert alerts.judge_pending(state.db, state.ai) == {"relevant": 1, "created": 1}
    states = {r["guid"]: r["state"] for r in state.db.all("SELECT guid, state FROM alert_items")}
    assert states == {"g1": "übernommen", "g2": "irrelevant"}
    assert owner.get("/api/projects?country=PE").json()[0]["title"] == "Coliseo Lima Norte"


def test_usage_is_logged(app, owner, fake):
    fake.messages.created = [([search_result("https://a.de/1"), text("x")], "end_turn")]
    fake.messages.parsed = [{"projects": []}]
    engine.run_slot(app.state.hr.db, app.state.hr.ai, "AT", engine.next_slots(app.state.hr.db, 1, ["AT"])[0]["region"])
    usage = owner.get("/api/usage").json()
    assert {u["purpose"] for u in usage} == {"suche", "suche-extraktion"}
    assert sum(u["searches"] for u in usage) == 2 and all(u["usd"] > 0 for u in usage)
