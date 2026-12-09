from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

HEADERS = {"x-hallenradar": "1"}


def usage(searches=0):
    return NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0,
              server_tool_use=NS(web_search_requests=searches, web_fetch_requests=0))


def text(value, citations=()):
    return NS(type="text", text=value, citations=[NS(url=u, title="") for u in citations])


def search_result(*urls):
    return NS(type="web_search_tool_result", content=[NS(url=u, title=f"Seite {i}") for i, u in enumerate(urls)])


class FakeMessages:
    """Queues of canned responses for create() (research) and parse() (extraction)."""

    def __init__(self):
        self.created, self.parsed, self.calls = [], [], []

    def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        content, stop = self.created.pop(0)
        return NS(content=content, stop_reason=stop, usage=usage(2), model=kwargs["model"])

    def parse(self, **kwargs):
        self.calls.append(("parse", kwargs))
        value = self.parsed.pop(0)
        return NS(content=[], stop_reason="end_turn", usage=usage(), model=kwargs["model"],
                  parsed_output=kwargs["output_format"].model_validate(value))


@pytest.fixture(autouse=True)
def no_web(monkeypatch):
    """Tests never go online: reading contact pages finds nothing unless a test serves pages itself."""
    from app.search import contactpages
    monkeypatch.setattr(contactpages, "fetch", lambda url: None)


@pytest.fixture
def fake():
    messages = FakeMessages()
    return NS(beta=NS(messages=messages), messages=messages)


@pytest.fixture
def app(tmp_path, fake):
    # translation runs in background threads; tests that want it switch it on themselves
    settings = Settings(data_dir=tmp_path, scheduler=False, origin="https://test.example", translate=False, auto_contacts=False, auto_sort=False,
                        seed_alerts=False)
    return create_app(settings, ai_client=fake)


@pytest.fixture
def client(app):
    with TestClient(app, headers=HEADERS) as c:
        yield c


@pytest.fixture
def owner(client):
    r = client.post("/api/setup", json={"email": "chef@example.test", "name": "Chef", "password": "ein-langes-passwort", "code": client.app.state.hr.setup_code or ""})
    assert r.status_code == 200, r.text
    return client


def invite_and_login(app, owner_client, role, email, regions=("dach",), assistant=False, linkedin=False):
    if role == "kunde":  # Court Members are invited in the COURT-MEMBER area
        link = owner_client.post("/api/court/members", json={"email": email, "name": role.title(), "company": "Verein"}).json()["link"]
    else:
        link = owner_client.post("/api/users", json={"email": email, "name": role.title(), "role": role,
                                                     "regions": list(regions), "assistant": assistant,
                                                     "linkedin": linkedin}).json()["link"]
    token = link.split("#einladung=")[1]
    other = TestClient(app, headers=HEADERS)
    assert other.post("/api/invite/accept", json={"token": token, "password": "noch-ein-langes-pw"}).status_code == 200
    assert other.post("/api/login", json={"email": email, "password": "noch-ein-langes-pw"}).status_code == 200
    return other
