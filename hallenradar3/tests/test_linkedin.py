from io import BytesIO
import json
import time

import httpx
from PIL import Image
import pytest

from conftest import invite_and_login, text

from app.config import Settings
from app.linkedin import client as li, posts
from app.linkedin.fetch import FetchError, fetch_page


def connect(app, user_id=1, sub="abc", expires_in=3600):
    with app.state.hr.db.tx() as conn:
        conn.execute("INSERT OR REPLACE INTO linkedin_connections VALUES (?,?)",
                     (user_id, json.dumps({"sub": sub, "name": "Harm Test", "token": "tok", "expires": time.time() + expires_in})))


def linkedin_settings(app):
    return Settings(data_dir=app.state.hr.settings.data_dir, scheduler=False, origin="https://test.example",
                    linkedin_client_id="id", linkedin_client_secret="secret")


def png(size=(1200, 800)):
    out = BytesIO()
    Image.new("RGB", size, "red").save(out, "PNG")
    return out.getvalue()


def test_scheduling_needs_connection_and_future_date(app, owner):
    r = owner.post("/api/linkedin/posts", json={"title": "Idee", "text": "Hallo", "stage": "eingeplant", "scheduled_at": int(time.time()) + 3600})
    assert r.status_code == 400 and "verbinden" in r.json()["detail"]
    assert owner.post("/api/linkedin/posts", json={"title": "Idee", "stage": "idee"}).status_code == 200
    assert owner.post("/api/linkedin/posts", json={"title": "x", "stage": "archiv"}).status_code == 400


def test_media_upload_converts_images_and_pauses_schedule(app, owner):
    db = app.state.hr.db
    post_id = owner.post("/api/linkedin/posts", json={"title": "Mit Bild", "text": "Text", "stage": "schreiben"}).json()["id"]
    r = owner.post(f"/api/linkedin/posts/{post_id}/media", content=png(), headers={"content-type": "image/png", "x-file-name": "foto.png"})
    assert r.status_code == 200
    media = owner.get("/api/linkedin").json()["posts"][0]["media"]
    assert media[0]["name"] == "foto.jpg" and media[0]["mime"] == "image/jpeg"
    preview = owner.get(media[0]["preview"])
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/jpeg"
    pdf = owner.post(f"/api/linkedin/posts/{post_id}/media", content=b"%PDF-1.4 x", headers={"content-type": "application/pdf"})
    assert pdf.status_code == 400  # no PDF next to images
    # a scheduled post goes back to "in Arbeit" when its media changes
    with db.tx() as conn:
        conn.execute("UPDATE posts SET stage='eingeplant', scheduled_at=? WHERE id=?", (int(time.time()) + 999, post_id))
    owner.delete(f"/api/linkedin/posts/{post_id}/media/{media[0]['id']}")
    assert db.one("SELECT stage FROM posts WHERE id=?", (post_id,))["stage"] == "schreiben"


def test_due_post_is_published_with_image(app, owner):
    settings = linkedin_settings(app)
    db = app.state.hr.db
    connect(app)
    post_id = posts.save(db, settings, 1, {"title": "Live", "text": "Neuer Hallenboden!", "stage": "schreiben"})
    posts.add_media(db, 1, post_id, png(), "image/png", "a.png")
    posts.save(db, settings, 1, {"title": "Live", "text": "Neuer Hallenboden!", "stage": "eingeplant",
                                 "scheduled_at": int(time.time()) + 60}, post_id)
    with db.tx() as conn:
        conn.execute("UPDATE posts SET scheduled_at=? WHERE id=?", (int(time.time()) - 1, post_id))
    calls = []

    def handler(request: httpx.Request):
        calls.append((request.method, str(request.url)))
        if "initializeUpload" in str(request.url):
            return httpx.Response(200, json={"value": {"uploadUrl": "https://www.linkedin.com/dms-upload/1", "image": "urn:li:image:1"}})
        if request.method == "PUT":
            return httpx.Response(201)
        if request.url.path == "/rest/posts":
            body = json.loads(request.content)
            assert body["author"] == "urn:li:person:abc" and body["content"]["media"]["id"] == "urn:li:image:1"
            return httpx.Response(201, headers={"x-restli-id": "urn:li:share:42"})
        return httpx.Response(404)

    (post,) = posts.due(db)
    posts.process(db, settings, post, httpx.Client(transport=httpx.MockTransport(handler)))
    row = db.one("SELECT * FROM posts WHERE id=?", (post_id,))
    assert row["stage"] == "archiv" and row["publish_status"] == "published"
    assert row["post_url"] == "https://www.linkedin.com/feed/update/urn:li:share:42"
    assert [m for m, _ in calls] == ["POST", "PUT", "POST"]
    # published posts can no longer be edited
    assert owner.put(f"/api/linkedin/posts/{post_id}", json={"title": "x", "stage": "idee"}).status_code == 409


def test_server_error_after_sending_is_marked_unknown(app, owner):
    settings = linkedin_settings(app)
    db = app.state.hr.db
    connect(app)
    post_id = posts.save(db, settings, 1, {"title": "T", "text": "x", "stage": "eingeplant", "scheduled_at": int(time.time()) + 60})
    with db.tx() as conn:
        conn.execute("UPDATE posts SET scheduled_at=0 WHERE id=?", (post_id,))
    transport = httpx.MockTransport(lambda r: httpx.Response(502))
    posts.process(db, settings, posts.due(db)[0], httpx.Client(transport=transport))
    assert db.one("SELECT publish_status FROM posts WHERE id=?", (post_id,))["publish_status"] == "unknown"
    assert posts.due(db) == []


def test_oauth_state_is_single_use_and_saves_profile(app):
    settings = linkedin_settings(app)
    db = app.state.hr.db
    from app import auth
    auth.create_user(db, "a@example.test", "A", "inhaber", "ein-langes-passwort")
    url = li.start(db, 1, settings)
    state = httpx.URL(url).params["state"]
    assert httpx.URL(url).params["redirect_uri"] == "https://test.example/api/editorial/linkedin-callback"

    def handler(request):
        if request.url.path.endswith("/accessToken"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 5000})
        if request.url.path == "/v2/userinfo":
            return httpx.Response(200, json={"sub": "xyz", "name": "Harm"})
        return httpx.Response(404)

    assert li.finish(db, settings, state, "code", httpx.Client(transport=httpx.MockTransport(handler)))
    assert li.connection(db, 1)["sub"] == "xyz"
    assert not li.finish(db, settings, state, "code", httpx.Client(transport=httpx.MockTransport(handler)))


def test_knowledge_shared_but_only_author_or_owner_edits(app, owner, fake):
    colleague = invite_and_login(app, owner, "kollege", "k@example.test", linkedin=True)
    item = colleague.post("/api/linkedin/knowledge", json={"title": "HP800 Sport", "text": "Lack für Sportböden", "source": "https://junckers.example/hp800"}).json()["id"]
    assert owner.get("/api/linkedin").json()["knowledge"][0]["editable"] is True
    assert owner.put(f"/api/linkedin/knowledge/{item}", json={"title": "HP800", "text": "neu"}).status_code == 200
    own = owner.post("/api/linkedin/knowledge", json={"title": "Chefsache", "text": "x"}).json()["id"]
    assert colleague.delete(f"/api/linkedin/knowledge/{own}").status_code == 404
    assert colleague.post("/api/linkedin/knowledge", json={"title": "x", "text": "y", "source": "javascript:alert(1)"}).status_code == 400

    fake.messages.created = [([text("Neuer Beitrag über HP800")], "end_turn")]
    r = owner.post("/api/linkedin/ai/redaktion", json={"text": "Beitrag über HP800 Lack"})
    assert r.json()["text"] == "Neuer Beitrag über HP800" and r.json()["sources"][0]["title"] == "HP800"
    sent = fake.messages.calls[-1][1]["messages"][0]["content"]
    assert "HP800" in sent and "tools" not in fake.messages.calls[-1][1]


def test_customers_have_no_linkedin_area(app, owner):
    customer = invite_and_login(app, owner, "kunde", "c@example.test")
    assert customer.get("/api/linkedin").status_code == 403


def test_profile_check_uses_structured_output(owner, fake):
    owner.put("/api/linkedin/brand", json={"position": "Vertrieb", "background": "20 Jahre Sportböden", "writingLanguage": "de"})
    fake.messages.parsed = [{"headline": "Sportböden aus Holz", "about": "Ich helfe …", "checklist": "- Slogan konkreter"}]
    r = owner.post("/api/linkedin/ai/profilcheck", json={"text": "Alter Slogan"}).json()
    assert r["headline"] == "Sportböden aus Holz"
    assert owner.put("/api/linkedin/brand", json={"writingLanguage": "xx"}).status_code == 400


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8765/", "file:///etc/passwd", "http://169.254.169.254/latest"])
def test_knowledge_fetch_refuses_internal_targets(url):
    with pytest.raises(FetchError):
        fetch_page(url)


def test_linkedin_and_court_only_after_the_owner_unlocks_them(app, owner):
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    me = colleague.get("/api/me").json()["user"]
    assert me["linkedin"] is False and me["court_buddy"] is False  # the menu shows neither area
    assert colleague.get("/api/linkedin").status_code == 403
    assert colleague.post("/api/linkedin/knowledge", json={"title": "x", "text": "y"}).status_code == 403
    assert colleague.get("/api/court").json() == {"view": "keiner"}
    assert colleague.post("/api/court/members", json={"email": "c@example.test", "name": "C", "company": "V"}).status_code == 403

    uid = me["id"]
    assert colleague.patch(f"/api/users/{uid}", json={"linkedin": True}).status_code == 403  # only the owner unlocks
    assert owner.patch(f"/api/users/{uid}", json={"linkedin": True, "court_buddy": True}).status_code == 200
    me = colleague.get("/api/me").json()["user"]
    assert me["linkedin"] is True and me["court_buddy"] is True
    assert colleague.get("/api/linkedin").status_code == 200
    assert colleague.get("/api/court").json()["view"] == "buddy"

    assert owner.patch(f"/api/users/{uid}", json={"linkedin": False}).status_code == 200
    assert colleague.get("/api/linkedin").status_code == 403
    assert owner.get("/api/me").json()["user"]["linkedin"] is True  # the owner always has it
