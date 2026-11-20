from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from conftest import HEADERS, invite_and_login


def png() -> bytes:
    out = BytesIO()
    Image.new("RGB", (40, 30), "red").save(out, "PNG")
    return out.getvalue()


def accept(app, link, email, password="kunden-passwort-1"):
    c = TestClient(app, headers=HEADERS)
    assert c.post("/api/invite/accept", json={"token": link.split("#einladung=")[1], "password": password}).status_code == 200
    assert c.post("/api/login", json={"email": email, "password": password}).status_code == 200
    return c


def setup_buddy(app, owner):
    buddy = invite_and_login(app, owner, "kollege", "buddy@example.test")
    buddy_id = buddy.get("/api/me").json()["user"]["id"]
    assert buddy.get("/api/court").json() == {"view": "keiner"}
    assert buddy.post("/api/court/members", json={"name": "X", "email": "x@example.test"}).status_code == 403
    owner.patch(f"/api/users/{buddy_id}", json={"court_buddy": True})
    assert buddy.get("/api/me").json()["user"]["court_buddy"] is True
    return buddy, buddy_id


def test_buddy_manages_customer_courts_and_files(app, owner):
    buddy, buddy_id = setup_buddy(app, owner)
    r = buddy.post("/api/court/members", json={"name": "TV Musterstadt", "email": "tv@example.test",
                                              "company": "TV Musterstadt e.V.", "language": "da", "buddy_id": 999})
    member_id, link = r.json()["id"], r.json()["link"]
    customer = accept(app, link, "tv@example.test")
    court_id = buddy.post(f"/api/court/members/{member_id}/courts", json={"name": "Halle 1", "location": "Musterstadt"}).json()["id"]

    assert buddy.put(f"/api/court/courts/{court_id}/photo", content=png()).status_code == 200
    up = buddy.post(f"/api/court/courts/{court_id}/files", content=b"%PDF-1.4 test", headers={"x-file-name": "Pflege%20Anleitung.pdf"})
    file_id = up.json()["id"]
    assert buddy.post(f"/api/court/courts/{court_id}/files", content=b"MZ", headers={"x-file-name": "tool.exe"}).status_code == 400
    assert buddy.post(f"/api/court/courts/{court_id}/files", content=b"no pdf", headers={"x-file-name": "x.pdf"}).status_code == 400

    view = customer.get("/api/court").json()
    assert view["view"] == "kunde" and view["member"]["buddy_name"] == "Kollege"
    court = view["courts"][0]
    assert court["name"] == "Halle 1" and court["photo"] and court["files"][0]["name"] == "Pflege Anleitung.pdf"
    photo = customer.get(court["photo"])
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"
    download = customer.get(f"/api/court/files/{file_id}")
    assert download.content == b"%PDF-1.4 test" and download.headers["content-disposition"].startswith("attachment")
    # customers cannot change anything, and nobody else sees the court
    assert customer.post(f"/api/court/courts/{court_id}/files", content=b"%PDF-", headers={"x-file-name": "a.pdf"}).status_code == 403
    other = accept(app, owner.post("/api/court/members", json={"name": "Andere", "email": "a@example.test", "buddy_id": buddy_id}).json()["link"],
                   "a@example.test")
    assert other.get(f"/api/court/files/{file_id}").status_code == 404
    assert other.get(court["photo"]).status_code == 404
    plain = invite_and_login(app, owner, "kollege", "plain@example.test")
    assert plain.get(f"/api/court/files/{file_id}").status_code == 403

    staff = buddy.get("/api/court").json()
    assert [m["name"] for m in staff["members"]] == ["Andere", "TV Musterstadt"]
    assert buddy.delete(f"/api/court/files/{file_id}").status_code == 200
    # only the owner deletes customers, and only with the exact name
    assert buddy.post(f"/api/court/members/{member_id}/delete", json={"confirmation": "TV Musterstadt"}).status_code == 403
    assert owner.post(f"/api/court/members/{member_id}/delete", json={"confirmation": "TV"}).status_code == 400
    assert owner.post(f"/api/court/members/{member_id}/delete", json={"confirmation": "TV Musterstadt"}).status_code == 200
    assert customer.get("/api/court").status_code == 401


def test_jshop_estimate():
    from app.court import estimate
    area = estimate({"product": "hp800-sport", "variant": "Matt", "pack": "4.95", "mode": "area", "area": "100", "coats": "2"})
    assert area["quantity"] == 5 and area["litres_max"] == 20
    lines = estimate({"product": "hp-sport-linemarking-11", "variant": "Nordic", "pack": "4.6", "mode": "lines", "length": "120", "width": "5"})
    assert lines["quantity"] == 1 and lines["litres_min"] == 1
    manual = estimate({"product": "sport-cleaner-21", "variant": "Standard", "pack": "5", "mode": "manual", "quantity": "3"})
    assert manual["summary"] == "SPORT CLEANER · Standard · 3 × 5 L = 15 L"
    import pytest
    from fastapi import HTTPException
    for bad in ({"product": "hp800-sport", "variant": "Matt", "pack": "3", "mode": "manual", "quantity": "1"},
                {"product": "wb-primer-11", "variant": "Clear", "pack": "5", "mode": "area", "area": "10", "coats": "2"},
                {"product": "nope"}):
        with pytest.raises(HTTPException):
            estimate(bad)


def test_requests_reach_the_buddy(app, owner):
    buddy, buddy_id = setup_buddy(app, owner)
    r = buddy.post("/api/court/members", json={"name": "SV Nord", "email": "sv@example.test", "company": "SV Nord"})
    member_id = r.json()["id"]
    customer = accept(app, r.json()["link"], "sv@example.test")
    court_id = buddy.post(f"/api/court/members/{member_id}/courts", json={"name": "Nordhalle"}).json()["id"]

    assert customer.post("/api/court/requests", json={"kind": "service", "message": ""}).status_code == 400
    assert customer.post("/api/court/requests", json={"kind": "bestellung", "selections": []}).status_code == 400
    assert customer.post("/api/court/requests", json={"kind": "service", "court_id": court_id,
                                                      "message": "Linien lösen sich"}).status_code == 200
    order = {"kind": "bestellung", "court_id": court_id, "message": "bis März",
             "selections": [{"product": "sport-cleaner-21", "variant": "Standard", "pack": "5", "mode": "manual", "quantity": "2"}]}
    assert customer.post("/api/court/requests", json=order).status_code == 200
    assert buddy.post("/api/court/requests", json=order).status_code == 403

    mails = app.state.hr.db.all("SELECT recipient, subject, body FROM outbox ORDER BY id")
    assert [m["recipient"] for m in mails] == ["buddy@example.test"] * 2
    assert "Serviceanfrage" in mails[0]["subject"] and "Linien lösen sich" in mails[0]["body"]
    assert "SPORT CLEANER · Standard · 2 × 5 L = 10 L" in mails[1]["body"]

    requests = buddy.get("/api/court").json()["requests"]
    assert {r["kind"] for r in requests} == {"service", "bestellung"} and requests[0]["court_name"] == "Nordhalle"
    assert buddy.post(f"/api/court/requests/{requests[0]['id']}/status", json={"done": True}).status_code == 200
    assert [r["status"] for r in customer.get("/api/court").json()["requests"]] == ["offen", "erledigt"]

    # without the Court Buddy role the colleague loses access; the owner takes over
    owner.patch(f"/api/users/{buddy_id}", json={"court_buddy": False})
    assert buddy.get("/api/court").json() == {"view": "keiner"}
    member = owner.get("/api/court").json()["members"][0]
    assert member["buddy_id"] is None
    customer.post("/api/court/requests", json={"kind": "service", "message": "Hallo?"})
    assert app.state.hr.db.all("SELECT recipient FROM outbox ORDER BY id DESC LIMIT 1")[0]["recipient"] == "chef@example.test"


def test_team_cannot_invite_customers_without_buddy(owner):
    r = owner.post("/api/users", json={"email": "k@example.test", "name": "K", "role": "kunde", "regions": ["dach"]})
    assert r.status_code == 400
