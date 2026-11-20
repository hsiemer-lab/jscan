"""Hallenradar WSGI application for Azure App Service or a local demo."""
import base64
from hashlib import sha256
from time import monotonic, time
from contextlib import closing, contextmanager
from hmac import compare_digest
from io import BytesIO
from datetime import date, datetime
from http import HTTPStatus
import json
import logging
from os import environ
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs
from uuid import UUID, uuid4

import hallenradar as radar
from hallenradar_sharepoint import SharePoint, latest_projects, project_record, record_key, validate_config, is_dismissed
from web.auth import DEFAULT_LANGUAGE, IDLE_SECONDS, LANGUAGES, WORKSPACES, Accounts, AuthError, hash_token, password_hash, read_cookie, session_cookie
from web import courts, editorial, linkedin_publish, notifications, passkeys, reminders

STATIC = Path(__file__).with_name("static")
ASSETS = {
    "/court.webmanifest": ("court.webmanifest", "application/manifest+json"),
    **{f"/junckers-jj-{size}.png": (f"junckers-jj-{size}.png", "image/png") for size in (180, 192, 512)},
    "/court.html": ("court.html", "text/html; charset=utf-8"),
    "/court.js": ("court.js", "text/javascript; charset=utf-8"),
    **{product["image"]: (product["image"].lstrip("/"), "image/jpeg") for product in courts.CATALOG.values()},
    "/linkedin.html": ("linkedin.html", "text/html; charset=utf-8"),
    "/linkedin.js": ("linkedin.js", "text/javascript; charset=utf-8"),
    "/": ("index.html", "text/html; charset=utf-8"),
    "/translations.json": ("translations.json", "application/json; charset=utf-8"),
    "/hilfe.html": ("hilfe.html", "text/html; charset=utf-8"),
    "/help.html": ("help.html", "text/html; charset=utf-8"),
    "/hjaelp.html": ("hjaelp.html", "text/html; charset=utf-8"),
    "/report-crm.js": ("report-crm.js", "text/javascript; charset=utf-8"),
    "/drafts.js": ("drafts.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/experience.css": ("experience.css", "text/css; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/logo.png": ("logo.png", "image/png"),
    "/icon.png": ("icon.png", "image/png"),
}
ACTIVITIES = {"sent", "rescheduled", "replied", "closed", "note"}
MAX_BODY = 128_000
SEARCH_GROUPS = {
    "dach": {"DACH": list(radar.COUNTRIES)},
    "southamerica": {"Südamerika": "AR BO BR CL CO EC GY PY PE SR UY VE GF".split()},
    "emea": {
        "Europa": "AL AD BE BA BG HR CY CZ DK EE FI FR GB GR HU IS IE IT XK LV LI LT LU MT MD MC ME NL MK NO PL PT RO SM RS SK SI ES SE UA VA BY RU".split(),
        "Nahost": "AM AZ BH GE IL IQ IR JO KW LB OM PS QA SA SY TR AE YE".split(),
        "Nordafrika": "DZ EG LY MA SD TN".split(),
        "Westafrika": "BJ BF CV CI GM GH GN GW LR ML MR NE NG SN SL TG".split(),
        "Ostafrika": "BI KM DJ ER ET KE MG MU RW SC SO SS TZ UG".split(),
        "Zentralafrika": "AO CM CF TD CG CD GQ GA ST".split(),
        "Südliches Afrika": "BW SZ LS MW MZ NA ZA ZM ZW".split(),
    },
}


class Problem(Exception):
    def __init__(self, status, message):
        self.status = HTTPStatus(status)
        self.message = message


class DemoList:
    def __init__(self):
        self.lock = Lock()
        self.rows = {}
        for city, name in (
            ("Musterstadt", "Neubau einer Dreifeldsporthalle"),
            ("Beispielhausen", "Sanierung der Berufsschul-Sporthalle"),
            ("Testingen", "Erweiterung der Mehrzweckhalle"),
        ):
            identity = f"DE|{city}|{name}"
            identifier = radar.project_id(identity)
            record = project_record(identity, identifier, {
                "titel": name, "ort": city, "land": "DE", "phase": "planung",
                "projekt_id": identifier, "zuletzt_geprueft": "2026-11-12",
                "boden": "Auswahl offen", "naechster_schritt": "Planungsstand erfragen",
            }, radar=True)
            self.add(record_key(record), record)

    def records(self):
        with self.lock:
            return dict(self.rows)

    def add(self, key, record):
        with self.lock:
            self.rows.setdefault(key, (len(self.rows) + 1, record))


class LocalList:
    """Persist the shared radar and CRM records on the web server."""

    def __init__(self, path, transaction=None, workspace="dach"):
        self.path = Path(path)
        self.workspace = workspace
        self.table = {"dach": "records", "emea": "records_emea", "southamerica": "records_southamerica"}[workspace]
        self.transaction = transaction

    @contextmanager
    def connect(self):
        if self.transaction is not None:
            yield self.transaction
        else:
            with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
                yield db

    @contextmanager
    def write_transaction(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            yield LocalList(self.path, db, self.workspace)

    def crm_users(self):
        with self.connect() as db:
            users = db.execute("SELECT id, email, role FROM users").fetchall()
        admin = next((user_id for user_id, _, role in users if role == "admin"), None)
        return {user_id: email_initials(email) for user_id, email, _ in users}, admin

    def initialize(self, db):
        db.execute(f"""CREATE TABLE IF NOT EXISTS {self.table} (
            seq INTEGER PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL
        )""")

    def records(self):
        with self.connect() as db:
            self.initialize(db)
            return {
                key: (seq, json.loads(payload))
                for seq, key, payload in db.execute(f"SELECT seq, key, payload FROM {self.table} ORDER BY seq")
            }

    def add(self, key, record):
        self.add_many(((key, record),))

    def add_many(self, entries):
        with self.connect() as db:
            self.initialize(db)
            db.executemany(
                f"INSERT INTO {self.table} (key, payload) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                ((key, json.dumps(record, ensure_ascii=False)) for key, record in entries),
            )


    def remove_many(self, keys):
        with self.connect() as db:
            db.executemany(f"DELETE FROM {self.table} WHERE key=?", ((key,) for key in keys))


def email_initials(email):
    return email.split("@", 1)[0][:3].upper()


def project_owner(lead, admin):
    return lead.get("ownerId", admin)


def owner_code(lead, users, admin):
    return users.get(project_owner(lead, admin), lead.get("ownerCode", ""))


def state_from(records):
    projects = latest_projects(records, "radar")
    runs = [(seq, item) for seq, item in records.values() if item.get("type") == "research"]
    latest = max(runs, key=lambda row: row[0])[1] if runs else {}
    lands = {item["identity"]: item["project"].get("land") for item in projects.values()}
    changes, errors, covered = {}, [], set()
    for _, run in sorted(runs, key=lambda row: row[0], reverse=True):
        countries = set(run.get("countries", []))
        if not countries:
            if run is latest:
                changes.update(run.get("changes", {}))
                errors.extend(run.get("errors", []))
            break
        new_countries = countries - covered
        if new_countries:
            changes.update({identity: change for identity, change in run.get("changes", {}).items()
                            if lands.get(identity) in new_countries})
            errors.extend(run.get("errors", []))
            covered.update(countries)
    return {
        "projects": {
            item["identity"]: radar.project_details(item["identity"], item["project"])
            for item in projects.values()
        },
        "date": latest.get("date") or max(
            (item["project"].get("zuletzt_geprueft") or "" for item in projects.values()), default=""
        ),
        "changes": changes,
        "errors": errors,
    }


def add_once(cloud, key, record):
    try:
        cloud.add(key, record)
    except (HTTPError, URLError, TimeoutError):
        if key not in cloud.records():
            raise


class HallenradarWeb:
    def __init__(self, *, demo=False, env=None):
        self.demo = DemoList() if demo else None
        self.env = environ if env is None else env
        self.lock = Lock()
        self.jobs = {workspace: {} for workspace in WORKSPACES}
        self.search_results = {}
        self.translation_active = set()
        self.translation_retry = {}
        if not demo and self.env.get("HALLENRADAR_AUTH") == "accounts" and linkedin_publish.configured(self.env):
            Thread(target=self.publish_scheduled, daemon=True).start()
        self.mail_worker = None
        self.mail_wake = Event()
        if not demo and self.env.get("HALLENRADAR_AUTH") == "accounts" and (notifications.configured(self.env) or notifications.configured(notifications.court_env(self.env))):
            self.mail_worker = Thread(target=self.start_mail_worker, daemon=True)
            self.mail_worker.start()

    def start_mail_worker(self):
        self.deliver_mail(self.accounts())

    def publish_scheduled(self):
        store = self.accounts()
        with store.connect() as db:
            editorial.initialize(db)
            db.execute("""UPDATE editorial SET data=json_set(data,'$.publish_status','unknown')
                          WHERE kind='draft' AND json_extract(data,'$.publish_status')='sending'""")
        interval = Event()
        while True:
            try:
                for row in linkedin_publish.process_due(store, self.env):
                    linkedin_publish.process_post(store, self.env, row)
            except Exception:
                logging.getLogger(__name__).exception("LinkedIn publication queue failed")
            interval.wait(15)

    def key_path(self):
        return Path(self.env["HALLENRADAR_DB"]).with_name(".openai-key")

    def research_key(self):
        if self.env.get("HALLENRADAR_AUTH") == "accounts" and self.env.get("HALLENRADAR_DB"):
            try:
                return self.key_path().read_text(encoding="utf-8").strip()
            except FileNotFoundError:
                pass
        return self.env.get("OPENAI_API_KEY", "").strip()

    def wake_mail(self, store):
        if not (notifications.configured(self.env) or notifications.configured(notifications.court_env(self.env))):
            return
        with self.lock:
            if self.mail_worker is None or not self.mail_worker.is_alive():
                self.mail_worker = Thread(target=self.deliver_mail, args=(store,), daemon=True)
                self.mail_worker.start()
        self.mail_wake.set()

    def deliver_mail(self, store):
        def cloud(workspace):
            return LocalList(store.path, workspace=workspace)

        while True:
            self.mail_wake.clear()
            try:
                mail_env = {**self.env, "OPENAI_API_KEY": self.research_key()}
                notifications.deliver(store, mail_env)
                courts.deliver(store, mail_env)
                reminders.collect(store, cloud)
                if notifications.configured(mail_env):
                    reminders.deliver(store, cloud, mail_env)
            except sqlite3.Error:
                logging.getLogger(__name__).exception("Sposearch mail queue database error")
            self.mail_wake.wait(60)

    def authorize(self, request, user=None, workspace="dach"):
        if self.demo is not None:
            return self.demo
        if self.env.get("HALLENRADAR_AUTH") == "accounts":
            if not user:
                raise Problem(401, "Bitte am JSCAN anmelden.")
            if workspace not in Accounts.workspaces(user):
                raise Problem(403, "Für diese Umgebung fehlt die Freigabe. Bitte wende dich an Harm.")
            return LocalList(self.env["HALLENRADAR_DB"], workspace=workspace)
        if self.env.get("HALLENRADAR_AUTH") == "private-proxy":
            if not request.get("HTTP_X_HALLENRADAR_USER"):
                raise Problem(401, "Bitte am JSCAN anmelden.")
            path = self.env.get("HALLENRADAR_DB")
            if not path:
                raise Problem(503, "Der Datenpfad des Webservers fehlt.")
            return LocalList(path)
        if self.env.get("HALLENRADAR_AUTH") != "azure-easyauth":
            raise Problem(503, "Die Anmeldung für den Webserver ist noch nicht eingerichtet.")
        raw = request.get("HTTP_X_MS_CLIENT_PRINCIPAL", "")
        token = request.get("HTTP_X_MS_TOKEN_AAD_ACCESS_TOKEN", "")
        try:
            claims = json.loads(base64.b64decode(raw, validate=True))["claims"]
            tenant = next(c["val"] for c in claims if c["typ"] in {
                "tid", "http://schemas.microsoft.com/identity/claims/tenantid",
            })
            if not token or UUID(tenant) != UUID(self.env["HALLENRADAR_TENANT_ID"]):
                raise ValueError
        except (ValueError, KeyError, TypeError, StopIteration):
            raise Problem(401, "Bitte mit dem Junckers-Konto anmelden.") from None
        config = validate_config({
            "tenantId": tenant,
            "clientId": self.env["HALLENRADAR_CLIENT_ID"],
            "siteId": self.env["HALLENRADAR_SITE_ID"],
            "listId": self.env["HALLENRADAR_LIST_ID"],
        })
        return SharePoint(config, token)

    def accounts(self):
        path = self.env.get("HALLENRADAR_DB")
        if not path:
            raise Problem(503, "Der Datenpfad des Webservers fehlt.")
        return Accounts(path)

    @staticmethod
    def cookie(request):
        return read_cookie(request.get("HTTP_COOKIE", ""))

    def auth_route(self, request, path, method):
        store = self.accounts()
        token = self.cookie(request)
        user = store.user(token)
        if method == "GET" and path == "/api/auth/members" and user and user["role"] == "admin":
            return {"members": store.list_members(), "mailConfigured": notifications.configured(self.env)}
        if method == "GET" and path == "/api/auth/research-key" and user and user["role"] == "admin":
            return {"configured": bool(self.research_key())}
        if method == "GET" and path == "/api/auth/totp/qr":
            uri = store.qr_uri(token)
            import qrcode
            from qrcode.image.svg import SvgPathImage

            image = BytesIO()
            qrcode.make(uri, image_factory=SvgPathImage).save(image)
            return image.getvalue(), "image/svg+xml", []
        if method != "POST":
            raise Problem(403, "Dafür fehlt die Berechtigung.")
        body = self.body(request)
        # The packaged Caddy proxy overwrites X-Forwarded-For from external requests.
        ip = (request.get("HTTP_X_FORWARDED_FOR") or request.get("REMOTE_ADDR", "")).rsplit(",", 1)[-1].strip()[:80]

        def field(name):
            value = body.get(name, "")
            if not isinstance(value, str):
                raise Problem(400, "Ungültige Eingabe.")
            return value

        def reply(payload, cookie):
            return json.dumps(payload).encode(), "application/json; charset=utf-8", [("Set-Cookie", cookie)]

        if path == "/api/auth/workspaces" and user and user["role"] == "admin":
            store.set_workspaces(body.get("id"), body.get("workspaces"))
            return {"saved": True}
        if path in {"/api/auth/passkey/register-options", "/api/auth/passkey/register",
                    "/api/auth/passkey/verify-options", "/api/auth/passkey/verify"}:
            registering = "/register" in path
            actor = user if registering else store.user(token, "challenge")
            if not actor:
                raise Problem(401, "Bitte melde dich erneut an.")
            store.limit([("passkey:" + str(actor["id"]), 24)])
            origin = self.env["HALLENRADAR_WEB_ORIGIN"]
            if path.endswith("-options"):
                return passkeys.options(store, token, origin, registering, field("password"))
            payload, cookie = passkeys.finish(store, token, origin, registering, body.get("credential"))
            return reply(payload, cookie) if cookie else payload
        if path == "/api/auth/register":
            store.limit([("register:" + ip, 8)], duration=3600)
            store.register(field("name"), field("email"), field("password"), language=field("language") or DEFAULT_LANGUAGE, workspace=field("workspace") or "dach")
            self.wake_mail(store)
            return {"registered": True}
        if path == "/api/auth/login":
            email = field("email").strip().lower()
            store.limit([("login-ip:" + ip, 40), ("login:" + hash_token(email), 10)])
            stage, cookie = store.login(email, field("password"), token, workspace=field("workspace") or "dach", portal=field("portal") or "jscan")
            return reply({"challenge": stage == "challenge"}, cookie)
        if path == "/api/auth/verify":
            challenge = store.user(token, "challenge")
            if not challenge:
                raise Problem(401, "Bitte melde dich erneut an.")
            store.limit([("verify-ip:" + ip, 50), ("verify:" + str(challenge["id"]), 10)])
            return reply({"verified": True}, store.verify(token, field("code").strip()))
        if path == "/api/auth/logout":
            store.logout(token)
            return reply({"signedOut": True}, session_cookie())
        if path == "/api/auth/password/request":
            if not notifications.configured(self.env):
                raise Problem(503, "Die Passwort-Mail ist derzeit nicht eingerichtet. Bitte wende dich an Harm.")
            email = field("email").strip().lower()
            store.limit([("reset-ip:" + ip, 12), ("reset-email:" + hash_token(email), 3)], duration=1800)
            store.request_password_reset(email=email)
            self.wake_mail(store)
            return {"requested": True}
        if path == "/api/auth/password/reset":
            store.limit([("reset-confirm:" + ip, 20)])
            store.reset_password(field("token"), field("password"))
            return reply({"reset": True}, session_cookie())
        if not user:
            raise Problem(401, "Bitte melde dich an.")
        if path == "/api/auth/activity":
            return reply({"idleSeconds": store.touch(token)}, session_cookie(token, IDLE_SECONDS))
        if path == "/api/auth/language":
            store.set_language(user["id"], field("language"))
            return {"updated": True}
        if path == "/api/auth/totp/start":
            store.limit([("enroll:" + str(user["id"]), 8)])
            return {"secret": store.enrollment(token, field("password"))}
        if path == "/api/auth/totp/confirm":
            store.limit([("confirm:" + str(user["id"]), 10)])
            return {"codes": store.confirm(token, field("code").strip())}
        if path == "/api/auth/members" and user["role"] == "admin":
            store.update_member(body.get("id"), field("status"), pending_only=body.get("pendingOnly") is True)
            self.wake_mail(store)
            return {"updated": True}
        if path == "/api/auth/members/delete" and user["role"] == "admin":
            store.delete_member(body.get("id"))
            return {"deleted": True}
        if path == "/api/auth/members/password" and user["role"] == "admin":
            identifier = body.get("id")
            if type(identifier) is not int:
                raise Problem(400, "Ungültiges Benutzerkonto.")
            if not notifications.configured(self.env):
                raise Problem(503, "Für Passwort-Mails fehlt die SMTP-Einrichtung.")
            store.limit([("reset-admin:" + str(user["id"]), 20), ("reset-member:" + str(identifier), 3)], duration=1800)
            store.request_password_reset(identifier=identifier)
            self.wake_mail(store)
            return {"requested": True}
        if path == "/api/auth/research-key" and user["role"] == "admin":
            store.limit([("research-key:" + str(user["id"]), 8)])
            password = field("password")
            if len(password) > 128 or not compare_digest(password_hash(password, user["salt"]), user["password"]):
                raise Problem(401, "Das Admin-Passwort stimmt nicht.")
            key = field("apiKey").strip()
            if not key.startswith("sk-") or not 20 <= len(key) <= 512 or not key.isascii() or any(
                char.isspace() or not char.isprintable() for char in key
            ):
                raise Problem(400, "Bitte einen gültig formatierten OpenAI-API-Schlüssel eingeben.")
            radar.write_file(self.key_path(), key + "\n")
            return {"configured": True}
        raise Problem(403, "Dafür fehlt die Berechtigung.")

    def body(self, request):
        origin = self.env.get("HALLENRADAR_WEB_ORIGIN")
        if self.demo is None and (not origin or request.get("HTTP_ORIGIN") != origin):
            raise Problem(403, "Die Anfrage muss aus der JSCAN-Web-App kommen.")
        if request.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
            raise Problem(415, "JSON-Anfrage erwartet.")
        length = int(request.get("CONTENT_LENGTH") or 0)
        if length <= 0 or length > MAX_BODY:
            raise Problem(400, "Ungültige Anfragegröße.")
        result = json.loads(request["wsgi.input"].read(length))
        if not isinstance(result, dict):
            raise Problem(400, "JSON-Objekt erwartet.")
        return result

    def save_record(self, cloud, body, user=None):
        if user is not None:
            with cloud.write_transaction() as transaction:
                return self.save_record_to(transaction, body, user)
        return self.save_record_to(cloud, body, None)

    def save_record_to(self, cloud, body, user):
        users, admin = cloud.crm_users() if user is not None else ({}, None)
        if user is not None and user["id"] not in users:
            raise Problem(401, "Bitte melde dich erneut an.")

        def require_owner(lead):
            if user is not None and project_owner(lead, admin) != user["id"]:
                raise Problem(403, "Dieses CRM-Projekt wird von einem anderen Konto bearbeitet.")

        if body.get("type") == "dismissed":
            identifier = body.get("projectId")
            records = cloud.records()
            if not isinstance(identifier, str):
                raise Problem(400, "Projekt-ID fehlt oder ist ungültig.")
            project = latest_projects(records, "radar").get(identifier)
            if not project:
                raise Problem(404, "Ein Projekt fehlt im Radar.")
            lead = latest_projects(records, "lead").get(identifier)
            if lead and user is not None and user["role"] != "admin":
                require_owner(lead)
            record = {**project, "type": "dismissed", "recorded": datetime.now(radar.ZoneInfo("UTC")).isoformat()}
            add_once(cloud, record_key(record), record)
            return
        if body.get("type") in {"lead", "lead-batch"}:
            identifiers = [body.get("projectId")] if body["type"] == "lead" else body.get("projectIds")
            if not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 50 or any(
                not isinstance(identifier, str) or not identifier or len(identifier) > 200
                for identifier in identifiers
            ):
                raise Problem(400, "Wähle ein bis 50 gültige Projekte aus.")
            records = cloud.records()
            projects = latest_projects(records, "radar")
            leads = latest_projects(records, "lead")
            if any(identifier not in projects for identifier in identifiers):
                raise Problem(404, "Ein Projekt fehlt im Radar.")
            for identifier in identifiers:
                if identifier in leads:
                    require_owner(leads[identifier])
            for identifier in dict.fromkeys(identifiers):
                if identifier not in leads:
                    selected = projects[identifier]
                    record = project_record(selected["identity"], identifier, selected["project"], radar=False)
                    if user is not None:
                        record.update(ownerId=user["id"], ownerCode=users[user["id"]])
                    add_once(cloud, record_key(record), record)
            return
        identifier = body.get("projectId")
        if not isinstance(identifier, str) or not identifier or len(identifier) > 200:
            raise Problem(400, "Projekt-ID fehlt oder ist ungültig.")
        records = cloud.records()
        leads = latest_projects(records, "lead")
        if body.get("type") == "activity":
            if identifier not in leads:
                raise Problem(404, "Projekt fehlt im CRM.")
            require_owner(leads[identifier])
            kind = body.get("kind")
            detail = body.get("detail", "")
            if kind not in ACTIVITIES or not isinstance(detail, str) or len(detail) > 20_000:
                raise Problem(400, "Ungültige CRM-Aktivität.")
            if kind in {"sent", "rescheduled"}:
                if date.fromisoformat(detail) < datetime.now(radar.ZoneInfo("Europe/Berlin")).date():
                    raise Problem(400, "Die Wiedervorlage muss heute oder später liegen.")
            elif kind == "note" and not detail.strip():
                raise Problem(400, "Die Notiz ist leer.")
            record = {
                "type": "activity", "projectId": identifier,
                "eventId": str(UUID(body["eventId"])),
                "recorded": datetime.now(radar.ZoneInfo("UTC")).isoformat(timespec="milliseconds"),
                "kind": kind, "detail": detail,
            }
        else:
            raise Problem(400, "Unbekannter Eintragstyp.")
        key = record_key(record)
        if key not in records:
            add_once(cloud, key, record)

    def reset_crm(self, cloud, body, user):
        if user is None or user["role"] != "admin":
            raise Problem(403, "Dafür fehlt die Berechtigung.")
        scope = body.get("scope")
        identifier = body.get("projectId")
        if scope != "all" and (scope != "project" or not isinstance(identifier, str) or not identifier):
            raise Problem(400, "Ungültige Eingabe.")
        with cloud.write_transaction() as transaction:
            records = transaction.records()
            leads = latest_projects(records, "lead")
            if scope == "project" and identifier not in leads:
                raise Problem(404, "Projekt fehlt im CRM.")
            projects = latest_projects(records, "radar")
            targets = set(leads) if scope == "all" else {identifier}
            for project_id in targets - projects.keys():
                lead = leads[project_id]
                identity = lead["identity"] or "crm:" + project_id
                radar_record = project_record(identity, project_id, lead["project"], radar=True)
                transaction.add(record_key(radar_record), radar_record)
            transaction.remove_many(
                key for key, (_, record) in records.items()
                if record.get("type") in {"lead", "activity"} and record.get("projectId") in targets
            )
            return len(targets)

    @staticmethod
    def visible_records(cloud, records, user):
        users, admin = cloud.crm_users()
        leads = latest_projects(records, "lead")
        visible = {identifier for identifier, lead in leads.items()
                   if user["role"] == "admin" or project_owner(lead, admin) == user["id"]}
        result = {}
        for key, (sequence, record) in records.items():
            kind = record.get("type")
            identifier = record.get("projectId")
            if kind == "radar" and is_dismissed(records, identifier, record.get("identity"), record["project"]):
                continue
            if kind == "activity" and identifier not in visible:
                continue
            if kind == "lead":
                lead = leads[identifier]
                if record_key(record) != record_key(lead):
                    continue
                code = owner_code(lead, users, admin)
                if identifier in visible:
                    public = {field: value for field, value in lead.items() if field != "ownerId"}
                    record = {**public, "ownerCode": code, "editable": project_owner(lead, admin) == user["id"]}
                else:
                    key = "assignment:" + identifier
                    record = {"type": "assignment", "projectId": identifier, "ownerCode": code}
            result[key] = (sequence, record)
        return result

    def start_research(self, cloud, body, workspace="dach"):
        key = self.research_key()
        if not key or self.demo is not None:
            raise Problem(503, "Online-Recherche ist erst mit dem serverseitigen API-Schlüssel verfügbar.")
        countries = body.get("countries", [])
        allowed = {code for group in SEARCH_GROUPS[workspace].values() for code in group}
        if not isinstance(countries, list) or not countries or any(
            not isinstance(code, str) or code not in allowed for code in countries
        ):
            raise Problem(400, "Wähle mindestens ein gültiges Suchgebiet.")
        mode = "deep"  # Also upgrade requests from older cached clients.
        # The worker holds a short-lived delegated token only for this run.
        initial = cloud.records()
        countries = list(dict.fromkeys(countries))
        job_id = uuid4().hex
        with self.lock:
            running = self.jobs[workspace]
            occupied = {code for job in running.values() for code in job["countries"]}
            if occupied.intersection(countries):
                raise Problem(409, "Mindestens eines der ausgewählten Länder wird bereits durchsucht.")
            running[job_id] = {"countries": countries, "message": "Recherche wird vorbereitet …"}
        try:
            Thread(target=self.research, args=(cloud, initial, countries, key, mode, workspace, job_id), daemon=True).start()
        except RuntimeError:
            with self.lock:
                self.jobs[workspace].pop(job_id, None)
            raise

    def research(self, cloud, initial, countries, key, mode, workspace, job_id):
        def progress(area):
            with self.lock:
                self.jobs[workspace][job_id]["message"] = f"Recherche läuft · {area}"

        try:
            original = state_from(initial)
            with TemporaryDirectory(prefix="hallenradar-web-") as tmp:
                folder = Path(tmp)
                source = folder / "bestand.json"
                radar.write_file(source, json.dumps(original, ensure_ascii=False))
                complete = radar.run(
                    folder, countries, key, self.env.get("HALLENRADAR_MODELL", "gpt-6-astra"),
                    broad=True, progress=progress,
                )
                state = json.loads(source.read_bytes())
            current = cloud.records()
            current_projects = latest_projects(current, "radar")
            original_projects = latest_projects(initial, "radar")
            for identity, project in state["projects"].items():
                if original["projects"].get(identity) == project:
                    continue
                identifier = project.get("projekt_id") or radar.project_id(identity)
                if current_projects.get(identifier) != original_projects.get(identifier):
                    # Another writer published a new revision while research was running.
                    continue
                if is_dismissed(cloud.records(), identifier, identity, project):
                    continue
                record = project_record(identity, identifier, project, radar=True)
                version = record_key(record)
                if version not in current:
                    add_once(cloud, version, record)
                    before = original_projects.get(identifier, {}).get("project", {})
                    changed = {field: {"before": before.get(field, ""), "after": value}
                               for field, value in project.items()
                               if field not in {"zuletzt_geprueft", "projekt_id"} and before.get(field, "") != value}
                    if before and changed:
                        event = {"type": "project-update", "projectId": identifier,
                                 "recorded": datetime.now(radar.ZoneInfo("UTC")).isoformat(), "changes": changed}
                        add_once(cloud, record_key(event), event)
            summary = {"type": "research", "date": state["date"], "countries": countries,
                       "changes": {identity: change for identity, change in state["changes"].items()
                                   if state["projects"].get(identity, {}).get("land") in countries},
                       "errors": state["errors"]}
            add_once(cloud, f"research:{uuid4()}", summary)
            self.mail_wake.set()
            result = {"state": "done", "message": "Recherche abgeschlossen." if complete else "Recherche teilweise abgeschlossen. Details stehen im Bericht."}
        except Exception:
            logging.getLogger(__name__).exception("Hallenradar research worker failed")
            result = {"state": "error", "message": "Die Recherche konnte nicht vollständig gespeichert werden. Bitte erneut versuchen."}
        with self.lock:
            self.jobs[workspace].pop(job_id, None)
            self.search_results[workspace] = {**result, "id": job_id}

    def localized_records(self, records, language):
        if self.env.get("HALLENRADAR_AUTH") != "accounts":
            return records, ""
        path = self.key_path().with_name(f"content-v2-{language}.json")
        try:
            cache = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            cache = {}
        missing = {}

        def translate(field, value):
            if not isinstance(value, str) or not value.strip():
                return value
            identifier = sha256(f"{field}\0{value}".encode()).hexdigest()
            if identifier not in cache:
                missing[identifier] = {"id": identifier, "field": field, "text": value}
            return cache.get(identifier, value)

        selected = {record_key(item) for kind in ("radar", "lead") for item in latest_projects(records, kind).values()}
        localized = {}
        for key, (seq, item) in records.items():
            if record_key(item) in selected:
                item = {**item, "project": {field: translate(field, value) if field in radar.TRANSLATED_FIELDS else value
                                            for field, value in item["project"].items()}}
            elif item["type"] == "activity" and item["kind"] == "note":
                item = {**item, "detail": translate("note", item["detail"])}
            elif item["type"] == "research" and item.get("errors"):
                item = {**item, "errors": [translate("diagnostic", value) for value in item.get("errors", [])]}
            localized[key] = (seq, item)
        if not missing:
            return localized, ""
        key = self.research_key()
        if not key:
            return localized, "unavailable"
        with self.lock:
            if language in self.translation_active:
                return localized, "pending"
            if monotonic() < self.translation_retry.get(language, 0):
                return localized, "unavailable"
            self.translation_active.add(language)
            try:
                Thread(target=self.translate_content, args=(path, language, key, list(missing.values())),
                       daemon=True).start()
            except RuntimeError:
                self.translation_active.discard(language)
                return localized, "unavailable"
        return localized, "pending"

    def translate_content(self, path, language, key, entries):
        try:
            try:
                cache = json.loads(path.read_text(encoding="utf-8"))
            except (FileNotFoundError, ValueError):
                cache = {}
            batch, size = [], 0
            model = self.env.get("HALLENRADAR_MODELL", "gpt-6-astra")
            for entry in entries:
                if entry["id"] in cache:
                    continue
                length = len(entry["text"])
                if batch and (len(batch) >= 32 or size + length > 10_000):
                    cache.update(radar.translate_batch(batch, language, key, model))
                    radar.write_file(path, json.dumps(cache, ensure_ascii=False))
                    batch, size = [], 0
                batch.append(entry)
                size += length
            if batch:
                cache.update(radar.translate_batch(batch, language, key, model))
                radar.write_file(path, json.dumps(cache, ensure_ascii=False))
        except Exception as error:
            logging.getLogger(__name__).warning("Sposearch translation failed (%s)", type(error).__name__)
            with self.lock:
                self.translation_retry[language] = monotonic() + 60
        finally:
            with self.lock:
                self.translation_active.discard(language)

    @staticmethod
    def requested_language(request, user=None):
        preferred = user["language"] if user is not None else DEFAULT_LANGUAGE
        language = parse_qs(request.get("QUERY_STRING", "")).get("lang", [preferred])[0]
        return language if language in LANGUAGES else preferred

    def export(self, cloud, path, language=DEFAULT_LANGUAGE, user=None):
        records = cloud.records()
        leads = latest_projects(records, "lead")
        public_records = {key: value for key, value in records.items()
                          if value[1].get("type") in {"radar", "research", "dismissed"}}
        public_records, translation = self.localized_records(public_records, language)
        state = state_from(public_records)
        for project_id, record in latest_projects(records, "radar").items():
            state["projects"][record["identity"]]["projekt_id"] = project_id
        with TemporaryDirectory(prefix="hallenradar-export-") as tmp:
            folder = Path(tmp)
            if path.endswith(".xlsx"):
                target = folder / "Junckers-JSCAN.xlsx"
                radar.export_excel(target, state, language, localized_countries=True)
                return target.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", [
                    ("Content-Disposition", 'attachment; filename="Junckers-JSCAN.xlsx"'),
                ]
            owners = dict.fromkeys(leads, "")
            if user is not None:
                users, admin = cloud.crm_users()
                owners = {identifier: owner_code(lead, users, admin)
                          for identifier, lead in leads.items()}
            radar.render(folder, state, language, web_drafts=True, web_leads=owners, workspace=getattr(cloud, "workspace", "dach"),
                         groups=SEARCH_GROUPS[getattr(cloud, "workspace", "dach")], translation=translation)
            return radar.report_path(folder, language).read_bytes(), "text/html; charset=utf-8", []

    def route(self, request):
        method = request["REQUEST_METHOD"]
        path = request["PATH_INFO"]
        if method == "GET" and path in ASSETS:
            # Azure Easy Auth protects the whole production site at the gateway.
            asset, mime = ASSETS[path]
            if path == "/" and parse_qs(request.get("QUERY_STRING", "")).get("portal") == ["court"]:
                content = (STATIC / asset).read_text().replace('<title>JSCAN</title>', '<title>COURT MEMBER</title>')
                content = content.replace('name="apple-mobile-web-app-title" content="JSCAN"', 'name="apple-mobile-web-app-title" content="COURT MEMBER"')
                content = content.replace('href="/manifest.webmanifest"', 'href="/court.webmanifest"')
                return content.encode(), mime, []
            return (STATIC / asset).read_bytes(), mime, []
        if method == "GET" and path == "/api/session":
            if self.env.get("HALLENRADAR_AUTH") == "accounts":
                store = self.accounts()
                token = self.cookie(request)
                user = store.user(token)
                if not user:
                    challenge = store.user(token, "challenge")
                    return {"loginRequired": True, "challenge": bool(challenge),
                            **({"language": challenge["language"], "passkey": store.has_passkey(challenge["id"]),
                                "totp": bool(challenge["totp_secret"])} if challenge else {})}
                self.wake_mail(store)
                with store.connect() as db:
                    courts.initialize(db)
                    court_manager = user["role"] == "admin" or bool(db.execute(
                        "SELECT 1 FROM court_buddies WHERE user_id=?", (user["id"],)).fetchone())
                    editorial.initialize(db)
                    writing_profile = editorial.has_writing_profile(db, user["id"])
                    avatar = linkedin_publish.has_avatar(db, user["id"])
                    linked_name = linkedin_publish.sync_account_name(db, user["id"])
                return {"demo": False, "research": bool(self.research_key()), "account": {
                    "name": linked_name or user["name"], "language": user["language"], "courtMember": user["role"] == "court", "courtManager": court_manager, "workspaces": store.workspaces(user), "admin": user["role"] == "admin", "totp": bool(user["totp_secret"]),
                    "passkey": store.has_passkey(user["id"]), "linkedinPhoto": avatar, "idleSeconds": min(IDLE_SECONDS, max(0, min(user["last_active"] + IDLE_SECONDS, user["session_expires"]) - int(time()))), "personalizedDrafts": writing_profile and bool(self.research_key()),
                }}
            self.authorize(request)
            return {"demo": self.demo is not None, "research": bool(self.env.get("OPENAI_API_KEY")) and self.demo is None}
        if self.env.get("HALLENRADAR_AUTH") == "accounts" and path.startswith("/api/auth/"):
            return self.auth_route(request, path, method)
        user = None
        if self.demo is None and self.env.get("HALLENRADAR_AUTH") == "accounts":
            user = self.accounts().user(self.cookie(request))
        if path.startswith("/api/courts/"):
            if not user:
                raise Problem(401, "Bitte melde dich an.")
            action = path.rsplit("/", 1)[1]
            store = self.accounts()
            if method == "PUT" and (not self.env.get("HALLENRADAR_WEB_ORIGIN") or
                                    request.get("HTTP_ORIGIN") != self.env["HALLENRADAR_WEB_ORIGIN"]):
                raise Problem(403, "Dafür fehlt die Berechtigung.")
            if action in ("service", "order") and method == "POST":
                store.limit([("court-mail:" + str(user["id"]), 10)], duration=600)
            result = courts.route(store, user, method, action, self.body(request) if method == "POST" else {}, request,
                                  {**self.env, "OPENAI_API_KEY": self.research_key()})
            if isinstance(result, dict) and result.get("queued"):
                self.wake_mail(store)
            return result
        if path.startswith("/api/editorial/"):
            if not user or not Accounts.workspaces(user):
                raise Problem(403, "Dafür fehlt die Berechtigung.")
            store = self.accounts()
            action = path.removeprefix("/api/editorial/")
            if method == "GET" and action == "projects":
                projects = []
                for area in Accounts.workspaces(user):
                    cloud = LocalList(store.path, workspace=area)
                    rows = self.visible_records(cloud, cloud.records(), user)
                    assignments = {item["projectId"]: item for _, item in rows.values()
                                   if item["type"] in {"lead", "assignment"}}
                    for identifier, record in latest_projects(rows, "lead").items():
                        project = record["project"]
                        projects.append({"id": identifier, "workspace": area,
                                         "assigned": assignments.get(identifier, {}).get("ownerCode", ""),
                                         **{field: project.get(field, "") for field in
                                            ("titel", "ort", "land", "bauherr", "kontakt", "kontaktrolle",
                                             "email", "kontaktquelle", "projektquelle", "phase")}})
                return {"projects": projects}
            if method == "GET" and action == "linkedin-callback":
                success = linkedin_publish.authorize(store, user["id"], self.env, parse_qs(request.get("QUERY_STRING", "")))
                location = "/linkedin.html?connection=" + ("connected" if success else "failed")
                return b"", "text/plain", [("Location", location)]
            if method == "GET" and action == "linkedin-avatar":
                return linkedin_publish.avatar(store, user["id"], self.env)
            if method == "POST" and action == "linkedin-profile":
                self.body(request)
                store.limit([("linkedin-profile:" + str(user["id"]), 12)])
                return linkedin_publish.profile_preview(store, user["id"], self.env)
            if action == "brand-photo" or action.startswith("brand-photo/"):
                if method != "GET" and request.get("HTTP_ORIGIN") != self.env.get("HALLENRADAR_WEB_ORIGIN"):
                    raise Problem(403, "Die Anfrage muss aus der JSCAN-Web-App kommen.")
                return editorial.brand_photo(store, user["id"], method, action.partition("/")[2], request)
            if action.startswith("media/") and method in ("GET", "PUT", "DELETE"):
                if method != "GET" and request.get("HTTP_ORIGIN") != self.env.get("HALLENRADAR_WEB_ORIGIN"):
                    raise Problem(403, "Die Anfrage muss aus der JSCAN-Web-App kommen.")
                return linkedin_publish.media(store, user["id"], action.removeprefix("media/"), method, request)
            body = self.body(request) if method == "POST" else {}
            return editorial.workspace(store, user, method, action, body, self.research_key(),
                                       self.env.get("HALLENRADAR_MODELL", "gpt-6-astra"), self.env)
        workspace = parse_qs(request.get("QUERY_STRING", "")).get("workspace", ["dach"])[0]
        if workspace not in WORKSPACES:
            raise Problem(400, "Bitte wähle eine gültige Umgebung.")
        if user is None and workspace != "dach":
            raise Problem(403, "Dafür fehlt die Berechtigung.")
        cloud = self.authorize(request, user, workspace)
        if method == "GET" and path == "/api/search-options":
            return {"groups": SEARCH_GROUPS[workspace]}
        if method == "GET" and path == "/api/records":
            records = cloud.records()
            if user is not None:
                records = self.visible_records(cloud, records, user)
            records, translation = self.localized_records(records, self.requested_language(request, user))
            return {"translation": translation, "value": [
                {"id": str(sequence), "fields": {"Title": key, "Payload": json.dumps(record, ensure_ascii=False)}}
                for key, (sequence, record) in records.items()
            ]}
        if method == "POST" and path == "/api/crm/reset":
            return {"released": self.reset_crm(cloud, self.body(request), user)}
        if method == "POST" and path == "/api/records":
            self.save_record(cloud, self.body(request), user)
            return {"saved": True, **({"ownerCode": email_initials(user["email"])} if user is not None else {})}
        if method == "GET" and path == "/api/research":
            with self.lock:
                jobs = list(self.jobs[workspace].values())
                if jobs:
                    return {"state": "running", "jobs": jobs,
                            "countries": [country for job in jobs for country in job["countries"]]}
                return self.search_results.get(workspace, {"state": "idle"})
        if method == "POST" and path == "/api/research":
            self.start_research(cloud, self.body(request), workspace)
            return {"started": True}
        if method == "GET" and path in {"/bericht.html", "/projekte.xlsx"}:
            return self.export(cloud, path, self.requested_language(request, user), user)
        raise Problem(404, "Seite nicht gefunden.")

    def __call__(self, request, start_response):
        status = HTTPStatus.OK
        extra = []
        mime = "application/json; charset=utf-8"
        try:
            result = self.route(request)
            if isinstance(result, tuple):
                result, mime, extra = result
                if any(name == "Location" for name, _ in extra):
                    status = HTTPStatus.SEE_OTHER
        except Problem as error:
            status, result = error.status, {"error": error.message}
        except AuthError as error:
            status, result = HTTPStatus(error.status), {"error": str(error)}
        except HTTPError as error:
            status = HTTPStatus.FORBIDDEN if error.code in {401, 403} else HTTPStatus.BAD_GATEWAY
            result = {"error": "SharePoint-Zugriff fehlt." if status == HTTPStatus.FORBIDDEN else "SharePoint hat die Anfrage abgelehnt."}
        except (URLError, TimeoutError):
            status, result = HTTPStatus.BAD_GATEWAY, {"error": "SharePoint ist gerade nicht erreichbar."}
        except sqlite3.Error:
            logging.getLogger(__name__).exception("Hallenradar database operation failed")
            status, result = HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Der gemeinsame Datenbestand ist gerade nicht erreichbar."}
        except (KeyError, TypeError, ValueError):
            status, result = HTTPStatus.BAD_REQUEST, {"error": "Anfrage oder SharePoint-Konfiguration ungültig."}
        if not isinstance(result, bytes):
            result = json.dumps(result, ensure_ascii=False).encode()
        start_response(f"{status.value} {status.phrase}", [
            ("Content-Type", mime), ("Content-Length", str(len(result))), ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"),
            *extra,
        ])
        return [result]


application = HallenradarWeb()


if __name__ == "__main__":
    from argparse import ArgumentParser
    from wsgiref.simple_server import make_server

    parser = ArgumentParser(description="Startet die Hallenradar-Demo mit Beispieldaten auf diesem Rechner.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with make_server("127.0.0.1", args.port, HallenradarWeb(demo=True)) as server:
        print(f"http://127.0.0.1:{args.port}/", flush=True)
        server.serve_forever()
