"""Exchange immutable Hallenradar records through a dedicated SharePoint list."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import base64
import json
import secrets
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID
import webbrowser

from hallenradar_crm import CRM, DB_NAME, read_projects

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPE = "https://graph.microsoft.com/Lists.SelectedOperations.Selected"
CONFIG_NAME = "sharepoint.json"


def validate_config(config):
    for field in ("tenantId", "clientId", "listId"):
        UUID(config[field])
    host, site, web = config["siteId"].split(",")
    if not host.lower().endswith(".sharepoint.com") or not all(
        character.isascii() and (character.isalnum() or character in ".-") for character in host
    ):
        raise ValueError("Ungültige SharePoint-Site-ID.")
    UUID(site)
    UUID(web)
    return config


def read_config(folder):
    return validate_config(json.loads((folder / CONFIG_NAME).read_text(encoding="utf-8")))


def request(url, *, token=None, form=None, data=None):
    headers = {"Accept": "application/json"}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(form).encode()
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data, ensure_ascii=False).encode()
    with urlopen(Request(url, data=body, headers=headers), timeout=25) as response:
        return json.load(response)


def sign_in(config):
    """Use Entra authorization code with PKCE and a temporary loopback callback."""
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    answer = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            location = urlsplit(self.path)
            values = parse_qs(location.query)
            if location.path != "/" or values.get("state") != [state]:
                self.send_error(400)
                return
            answer.update({key: items[0] for key, items in values.items()})
            body = "Anmeldung abgeschlossen. Du kannst zu Hallenradar zurückkehren.".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    authority = f"https://login.microsoftonline.com/{config['tenantId']}/oauth2/v2.0"
    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://localhost:{server.server_port}/"
        parameters = {
            "client_id": config["clientId"], "scope": SCOPE, "response_type": "code",
            "redirect_uri": redirect, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256",
        }
        if not webbrowser.open(f"{authority}/authorize?{urlencode(parameters)}"):
            raise RuntimeError("Der Anmeldebrowser konnte nicht geöffnet werden.")
        server.timeout = 1
        deadline = monotonic() + 180
        while not answer and monotonic() < deadline:
            server.handle_request()
    if not answer.get("code"):
        raise RuntimeError("Microsoft-Anmeldung abgebrochen oder abgelaufen.")
    result = request(authority + "/token", form={
        "client_id": config["clientId"], "grant_type": "authorization_code",
        "code": answer["code"], "redirect_uri": redirect, "code_verifier": verifier, "scope": SCOPE,
    })
    return result["access_token"], monotonic() + max(0, int(result.get("expires_in", 3600)) - 60)


class SharePoint:
    def __init__(self, config, token):
        self.token = token
        site = quote(config["siteId"], safe=",")
        listing = quote(config["listId"], safe="")
        self.items = f"{GRAPH}/sites/{site}/lists/{listing}/items"

    def records(self):
        url = self.items + "?" + urlencode({"$expand": "fields($select=Title,Payload)", "$top": 200})
        records = {}
        while url:
            if not url.startswith(GRAPH + "/"):
                raise ValueError("Unerwarteter Microsoft-Graph-Link.")
            page = request(url, token=self.token)
            for item in page["value"]:
                fields = item["fields"]
                record = json.loads(fields["Payload"])
                records[fields["Title"]] = (int(item["id"]), record)
            url = page.get("@odata.nextLink")
        return records

    def add(self, key, record):
        payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        if len(payload.encode("utf-16-le")) // 2 > 63_000:
            raise ValueError("Der SharePoint-Eintrag ist zu groß.")
        request(self.items, token=self.token, data={"fields": {"Title": key, "Payload": payload}})


def project_record(identity, identifier, project, *, radar):
    return {"type": "radar" if radar else "lead", "projectId": identifier,
            "identity": identity, "project": project}


def record_key(record):
    if record["type"] == "activity":
        return "activity:" + record["eventId"]
    if record["type"] == "lead":
        return "lead:" + record["projectId"]
    data = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return record["type"] + ":" + sha256(data.encode()).hexdigest()


def is_dismissed(records, identifier, identity, project):
    def signature(item):
        return tuple(" ".join(str(item.get(key, "")).casefold().split()) for key in ("land", "ort", "standort"))
    for _, record in records.values():
        if record.get("type") != "dismissed":
            continue
        if record.get("projectId") == identifier or record.get("identity") == identity:
            return True
        other = record.get("project", {})
        if all(signature(project)) and signature(project) == signature(other):
            return True
    return False


def latest_projects(records, kind):
    projects = {}
    for sequence, record in records.values():
        if record.get("type") != kind:
            continue
        identifier = record["projectId"]
        if kind == "radar" and is_dismissed(records, identifier, record.get("identity"), record["project"]):
            continue
        version = (record["project"].get("zuletzt_geprueft") or "", sequence)
        if identifier not in projects or version > projects[identifier][0]:
            projects[identifier] = (version, record)
    result = {identifier: record for identifier, (_, record) in projects.items()}
    if kind == "lead":
        radar_versions = {}
        for sequence, record in records.values():
            if record.get("type") == "radar":
                identifier = record["projectId"]
                version = (record["project"].get("zuletzt_geprueft") or "", sequence)
                if identifier not in radar_versions or version > radar_versions[identifier][0]:
                    radar_versions[identifier] = (version, record)
        for identifier, lead in list(result.items()):
            if identifier in radar_versions:
                result[identifier] = {**lead, "project": radar_versions[identifier][1]["project"]}
    return result


def sync(folder, app, cloud):
    store = CRM(folder / DB_NAME)
    source = folder / "bestand.json"
    remote = cloud.records()
    remote_radar = latest_projects(remote, "radar")
    remote_leads = latest_projects(remote, "lead")
    original = source.read_bytes() if source.exists() else None
    state = json.loads(original.decode("utf-8-sig")) if original is not None else {"projects": {}}
    radar_projects = read_projects(source, app)
    local_identities = {
        project.get("projekt_id") or app.project_id(identity): identity
        for identity, project in state["projects"].items()
    }
    local_records = []
    for identifier, project in radar_projects.items():
        previous = remote_radar.get(identifier)
        # A second device with the same research date adopts the existing cloud revision.
        # A fresh local research run on the same day can publish a changed snapshot.
        candidate = project_record(local_identities[identifier], identifier, project, radar=True)
        previous_date = (previous["project"].get("zuletzt_geprueft") or "") if previous else ""
        current_date = project.get("zuletzt_geprueft") or ""
        if not previous or current_date > previous_date or (
            current_date == previous_date and store.last_sync_key(identifier) == record_key(previous)
        ):
            local_records.append(candidate)
    for identifier, (project, _, _) in store.leads().items():
        if identifier not in remote_leads:
            local_records.append(project_record(local_identities.get(identifier, ""), identifier, project, radar=False))
    local_records.extend(store.sync_activities())
    for record in local_records:
        key = record_key(record)
        if key in remote:
            continue
        try:
            cloud.add(key, record)
        except (HTTPError, URLError, TimeoutError):
            # A duplicate can mean another device already published this immutable record.
            if key not in cloud.records():
                raise
    remote = cloud.records()
    radar = latest_projects(remote, "radar")
    leads = latest_projects(remote, "lead")
    cloud_projects = dict(state["projects"])
    for identifier, record in radar.items():
        identity = local_identities.get(identifier, record["identity"])
        cloud_projects[identity] = record["project"]
    if cloud_projects and cloud_projects != state["projects"]:
        current = source.read_bytes() if source.exists() else None
        if current != original:
            raise RuntimeError("Der lokale Radarbestand wurde während des Abgleichs geändert. Bitte erneut abgleichen.")
        state["projects"] = cloud_projects
        state.setdefault("date", max(
            (project.get("zuletzt_geprueft") or "" for project in cloud_projects.values()), default=""
        ))
        state.setdefault("changes", {})
        state.setdefault("errors", [])
        app.write_file(source, json.dumps(state, ensure_ascii=False, indent=2))
    store.import_projects({identifier: radar.get(identifier, record)["project"] for identifier, record in leads.items()})
    store.merge_sync_activities((sequence, record) for sequence, record in remote.values() if record["type"] == "activity")
    store.save_sync_keys({identifier: record_key(record) for identifier, record in radar.items()})
    return len(radar), len(leads)
