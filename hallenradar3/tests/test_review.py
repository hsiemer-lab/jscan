"""Stock review: existing projects are checked against the Junckers scope; the owner decides."""
from conftest import invite_and_login

from app.search import review
from app.search.merge import upsert


def old_projects(db):
    ids = [upsert(db, "DE", {"title": t, "city": c, "segment": "sport", "relevance": 60}, [u], "websuche")[0]
           for t, c, u in [("Dreifeldhalle Ulm", "Ulm", "https://u.de/1"), ("Sanierung Freibad Mitte", "Essen", "https://e.de/1"),
                           ("Wohnquartier Hafen", "Kiel", "https://k.de/1")]]
    with db.tx() as conn:  # as if found before the scope change
        conn.execute("UPDATE projects SET reviewed=0")
    return ids


def test_review_sets_segments_and_lists_doubtful_projects(app, owner, fake):
    db = app.state.hr.db
    halle, bad, wohnen = old_projects(db)
    assert owner.get("/api/review").json()["pending"] == 3
    fake.messages.parsed = [{"items": [
        {"id": halle, "segment": "sport", "verdict": "passt", "reason": ""},
        {"id": bad, "segment": "sport", "verdict": "zweifel", "reason": "Freibad, kein Holzboden"},
        {"id": wohnen, "segment": "wohnungsbau", "verdict": "passt", "reason": ""}]}]
    assert review.run(db, app.state.hr.ai, "claude-haiku-5-5") == {"checked": 3, "doubtful": 1, "changed": 1}
    call = fake.messages.calls[-1][1]
    assert call["model"] == "claude-haiku-5-5" and "Kunstrasen" in call["system"] and "Sanierung Freibad Mitte" in call["messages"][0]["content"]
    status = owner.get("/api/review").json()
    assert status["pending"] == 0 and [p["title"] for p in status["doubtful"]] == ["Sanierung Freibad Mitte"]
    assert status["doubtful"][0]["review_note"] == "Freibad, kein Holzboden"
    assert owner.get(f"/api/projects/{wohnen}").json()["segment"] == "wohnungsbau"
    assert owner.post("/api/review/run").status_code == 400  # nothing left to check

    # the owner decides: keep, or remove for good
    assert owner.post(f"/api/review/{bad}/keep").status_code == 200
    assert owner.get("/api/review").json()["doubtful"] == []


def test_unanswered_projects_stay_pending_and_new_finds_count_as_reviewed(app, owner, fake):
    db = app.state.hr.db
    halle, bad, wohnen = old_projects(db)
    fake.messages.parsed = [{"items": [{"id": halle, "segment": "sport", "verdict": "passt", "reason": ""}]}]
    assert review.run(db, app.state.hr.ai, "claude-haiku-5-5")["checked"] == 1
    assert review.pending(db) == 2
    upsert(db, "CH", {"title": "Hotel Bellevue Umbau", "segment": "gewerblich", "relevance": 70}, ["https://b.ch/1"], "websuche")
    assert review.pending(db) == 2


def test_review_is_for_the_owner_only(app, owner):
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    assert colleague.get("/api/review").status_code == 403
    assert colleague.post("/api/review/run").status_code == 403
