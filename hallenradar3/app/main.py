"""HTTP API and static UI."""
from contextlib import asynccontextmanager
from datetime import date
import json
import hmac
import logging
from pathlib import Path
import secrets
import sys
import threading

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth
from .ai import AI, AIError
from .assistant import pipeline
from .config import Settings
from .db import Database, now
from .regions import COUNTRIES, GROUPS, REGIONS, countries_for, parse_regions, region_name
from . import court, notify, translate
from .scheduler import Scheduler
from .search import alerts, engine, learning, portals, review
from .search.scope import SEGMENTS
from .search.sources import DIRECTORY, GENERAL, MODES
from . import digest, invitations

log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent.parent / "static"
COOKIE = "hr_session"
STATUSES = ["neu", "geprüft", "strategie", "kontaktiert", "termin", "nachfassen", "gewonnen", "verloren", "verworfen"]
# Opus 5.5 list prices in USD; web search per request. Shown as an estimate only.
PRICE = {"input": 4 / 1e6, "output": 20 / 1e6, "cache_read": 0.20 / 1e6, "search": 10 / 1000}
PRICE_HAIKU = {"input": 0.10 / 1e6, "output": 0.50 / 1e6, "cache_read": 0.01 / 1e6, "search": 10 / 1000}


class State:
    def __init__(self, settings: Settings, ai_client=None):
        self.settings = settings
        self.db = Database(settings.db_path)
        self.ai = AI(self.db, settings.model, settings.data_dir / ".anthropic-key", client=ai_client)
        self.ai.judge_model = settings.judge_model  # alerts and portal hits are judged by the small model
        self.ai.contact_model = settings.contact_model  # web research for contacts
        if settings.seed_alerts:  # ready-made local-language alerts for new regions (once per region)
            alerts.seed_defaults(self.db)
        self.jobs: dict[str, str] = {}
        self.jobs_lock = threading.Lock()
        self.translate_failed: dict[str, int] = {}
        self.contact_failed: dict[int, int] = {}
        self.search_stop = threading.Event()  # "Anhalten" for a running web search
        self.setup_failures = 0
        self.setup_code = self._setup_code()

    def _setup_code(self) -> str | None:
        """One-time code for creating the owner account, so a stranger cannot claim a fresh server first.

        Stored in data/.setup-code and printed to the server log; removed once the owner exists."""
        path = self.settings.data_dir / ".setup-code"
        if self.db.one("SELECT 1 AS x FROM users WHERE role='inhaber'"):
            path.unlink(missing_ok=True)
            return None
        if path.exists():
            code = path.read_text().strip()
        else:
            code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
            path.write_text(code + "\n")
            path.chmod(0o600)
        print(f"JSCAN Einrichtungscode für das Inhaberkonto: {code}", file=sys.stderr, flush=True)
        return code

    def background(self, key: str, fn, *args):
        with self.jobs_lock:
            if self.jobs.get(key) == "läuft":
                raise HTTPException(409, "Diese Aufgabe läuft bereits.")
            self.jobs[key] = "läuft"

        def work():
            try:
                fn(*args)
                status = "fertig"
            except (AIError, ValueError) as e:
                status = f"Fehler: {e}"
            except Exception:
                log.exception("background job %s failed", key)
                status = "Fehler: interner Fehler"
            with self.jobs_lock:
                self.jobs[key] = status

        threading.Thread(target=work, daemon=True).start()


def create_app(settings: Settings | None = None, ai_client=None) -> FastAPI:
    settings = settings or Settings()
    state = State(settings, ai_client)
    engine.ensure_slots(state.db)
    removed = engine.drop_removed_countries(state.db)  # e.g. Puerto Rico, taken out of the search on 2026-11-26
    if removed:
        log.warning("removed %s projects from countries no longer searched", removed)
    scheduler = Scheduler(state)

    @asynccontextmanager
    async def lifespan(_app):
        if settings.scheduler:
            scheduler.start()
        yield
        await scheduler.stop()

    app = FastAPI(title="JSCAN", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.hr = state
    db = state.db

    @app.exception_handler(auth.AuthError)
    async def auth_error(_request, exc: auth.AuthError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.exception_handler(AIError)
    async def ai_error(_request, exc: AIError):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # CSRF: state-changing API calls must come from our own script.
        if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD") \
                and request.headers.get("x-hallenradar") != "1":
            return JSONResponse({"detail": "Ungültige Anfrage."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:;style-src 'self' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; frame-ancestors 'none'")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        elif request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"  # revalidate, so updates show up right away
        return response

    # --- dependencies ---------------------------------------------------
    def current(request: Request) -> dict:
        user = auth.session_user(db, request.cookies.get(COOKIE))
        if not user:
            raise HTTPException(401, "Bitte anmelden.")
        return user

    def radar_user(user=Depends(current)):
        if user["role"] not in ("inhaber", "kollege"):
            raise HTTPException(403, "Kein Zugriff auf die Projektsuche.")
        return user

    def owner(user=Depends(current)):
        if user["role"] != "inhaber":
            raise HTTPException(403, "Nur für den Inhaber.")
        return user

    def user_countries(user) -> list[str]:
        return list(COUNTRIES) if user["role"] == "inhaber" else countries_for(parse_regions(user["regions"]))

    def has_assistant(user) -> bool:
        return user["role"] == "inhaber" or (user["role"] == "kollege" and bool(user["assistant"]))

    def can_linkedin(user) -> bool:
        """The LinkedIn area: the owner, and colleagues the owner unlocked under Team."""
        return user["role"] == "inhaber" or (user["role"] == "kollege" and bool(user.get("linkedin")))

    def linkedin_user(user=Depends(current)):
        if not can_linkedin(user):
            raise HTTPException(403, "Der LinkedIn-Bereich ist für dich nicht freigeschaltet. Das entscheidet der Inhaber unter Team.")
        return user

    def can_manage_alerts(user) -> bool:
        return user["role"] == "inhaber" or (user["role"] == "kollege" and bool(user.get("alerts_admin")))

    def alerts_editor(user=Depends(current)):
        if not can_manage_alerts(user):
            raise HTTPException(403, "Alerts verwaltet der Inhaber oder wer dafür freigeschaltet ist.")
        return user

    def assistant_user(user=Depends(current)):
        if not has_assistant(user):
            raise HTTPException(403, "Für dein Konto ist kein Assistent freigeschaltet.")
        return user

    def visible_project(project_id: int, user) -> dict:
        project = project_or_404(project_id)
        if project["country"] not in user_countries(user):
            raise HTTPException(404, "Projekt nicht gefunden.")
        return project

    def can_work(user, project) -> bool:
        """The owner works every project; a colleague with assistant only the ones assigned to them."""
        return user["role"] == "inhaber" or (has_assistant(user) and project["assigned_to"] == user["id"])

    def in_crm(user, project) -> bool:
        return project["assigned_to"] == user["id"]

    def can_edit(user, project) -> bool:
        """Status, mails and contacts: whoever has the project in their CRM, the owner, or the assistant user."""
        return user["role"] == "inhaber" or in_crm(user, project) or can_work(user, project)

    def busy_elsewhere(user, project) -> str:
        """Name of the colleague who has the project in their CRM, if it is someone else (owner may override)."""
        if not project["assigned_to"] or in_crm(user, project) or user["role"] == "inhaber":
            return ""
        row = db.one("SELECT name FROM users WHERE id=?", (project["assigned_to"],))
        return row["name"] if row else ""

    def take_into_crm(user, project_id: int):
        with db.tx() as conn:
            taken = conn.execute("UPDATE projects SET assigned_to=?, updated=? WHERE id=? AND (assigned_to IS NULL OR assigned_to=? OR ?)",
                                 (user["id"], now(), project_id, user["id"], user["role"] == "inhaber")).rowcount
            if not taken:
                raise HTTPException(409, "Dieses Projekt bearbeitet bereits jemand anderes.")
            conn.execute("INSERT INTO notes (project_id, user_id, text, created) VALUES (?,?,?,?)",
                         (project_id, user["id"], f"{user['name']}: ins CRM aufgenommen.", now()))

    def start_contact_search(project_id: int, lang: str = "de") -> bool:
        if not state.ai.configured() or now() - state.contact_failed.get(project_id, 0) < 900:
            return False
        def work():
            try:
                pipeline.find_contacts(db, state.ai, project_id)
            except AIError:
                state.contact_failed[project_id] = now()
                raise
        try:
            state.background(f"kontakte-{project_id}", work)
        except HTTPException:
            pass  # already running
        return True

    def workable_project(project_id: int, user) -> dict:
        project = visible_project(project_id, user)
        if not can_work(user, project):
            raise HTTPException(403, "Übernimm das Projekt zuerst, um mit dem Assistenten daran zu arbeiten.")
        return project

    def start_translation(lang: str, missing: list[str]) -> bool:
        """Translate missing texts in the background; True while the page should check back."""
        if not missing or not settings.translate or not state.ai.configured():
            return False
        key = "übersetzung-" + lang + "-" + translate._key("\n".join(missing))[:12]
        if now() - state.translate_failed.get(key, 0) < 900:  # failed recently: show the original for now
            return False
        def work():
            try:
                translate.translate(state.ai, db, settings.translate_model, missing, lang)
            except AIError:
                state.translate_failed[key] = now()
                raise
        try:
            state.background(key, work)
        except HTTPException:
            pass  # already running
        return True

    def localize_titles(user, rows: list[dict], field: str = "title") -> bool:
        lang = user.get("language") or "de"
        texts = [r[field] for r in rows if translate._worth(r.get(field))]
        cache = translate.lookup(db, texts, lang)
        for r in rows:
            r[field] = cache.get(r.get(field), r.get(field))
        return start_translation(lang, sorted({t for t in texts if t not in cache}))

    def set_cookie(response: Response, token: str):
        response.set_cookie(COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True,
                            secure=settings.secure_cookies, samesite="strict")

    def project_or_404(project_id: int) -> dict:
        project = db.one("SELECT * FROM projects WHERE id=?", (project_id,))
        if not project:
            raise HTTPException(404, "Projekt nicht gefunden.")
        return project

    # --- session --------------------------------------------------------
    class Login(BaseModel):
        email: str
        password: str
        area: str = ""  # "jscan" (team, upper block) or "court" (Court Members, lower block); empty = any

    class Setup(BaseModel):
        email: str
        name: str
        password: str
        code: str = ""

    class Accept(BaseModel):
        token: str
        password: str

    @app.get("/api/me")
    def me(request: Request):
        user = auth.session_user(db, request.cookies.get(COOKIE))
        setup = db.one("SELECT 1 AS x FROM users WHERE role='inhaber'") is None
        flags = {}
        if user:
            user = {**user, "regions": parse_regions(user["regions"]), "assistant": has_assistant(user),
                    "court_buddy": user["role"] == "inhaber" or bool(user["court_buddy"]),
                    "alerts_admin": can_manage_alerts(user), "linkedin": can_linkedin(user)}
            flags["avatar"] = can_linkedin(user) and bool(db.one("SELECT 1 AS x FROM linkedin_avatars WHERE user_id=?", (user["id"],)))
            flags["ai"] = state.ai.configured()
        if user and user["role"] == "inhaber":
            flags.update(mail=notify.configured(settings), court_mail=notify.court_mailbox(settings),
                         main_mail=settings.smtp_from if notify.configured(settings) else "",
                         pending=db.one("SELECT COUNT(*) AS n FROM users WHERE approved=0")["n"])
        return {"user": user, "setup_needed": setup, **flags}

    @app.post("/api/setup")
    def setup(body: Setup, request: Request, response: Response):
        if db.one("SELECT 1 AS x FROM users WHERE role='inhaber'"):
            raise HTTPException(409, "Die Einrichtung ist bereits abgeschlossen.")
        if state.setup_failures >= 20:
            raise HTTPException(429, "Zu viele Versuche. Bitte den Server neu starten.")
        given = "".join(body.code.split()).upper().replace("-", "")
        if not state.setup_code or not hmac.compare_digest(given, state.setup_code.replace("-", "")):
            state.setup_failures += 1
            raise HTTPException(403, "Der Einrichtungscode stimmt nicht. Er steht im Server-Log.")
        auth.create_user(db, body.email, body.name, "inhaber", body.password)
        (settings.data_dir / ".setup-code").unlink(missing_ok=True)
        state.setup_code = None
        set_cookie(response, auth.login(db, body.email, body.password, request.client.host if request.client else ""))
        return {"ok": True}

    @app.post("/api/login")
    def login(body: Login, request: Request, response: Response):
        token = auth.login(db, body.email, body.password, request.client.host if request.client else "")
        user = auth.session_user(db, token)
        # Each area has its own sign-in block; a correct password in the wrong block gets a pointer, not a session.
        if body.area == "court" and user["role"] != "kunde":
            auth.logout(db, token)
            raise HTTPException(400, "Dies ist die Anmeldung für Court Member. Das Team meldet sich oben bei JSCAN an.")
        if body.area == "jscan" and user["role"] == "kunde":
            auth.logout(db, token)
            raise HTTPException(400, "Court Member melden sich unten im Bereich COURT-MEMBER an.")
        set_cookie(response, token)
        return {"ok": True}

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        token = request.cookies.get(COOKIE)
        if token:
            auth.logout(db, token)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    class Register(BaseModel):
        name: str
        email: str
        password: str
        region: str = ""
        language: str = "de"

    @app.post("/api/register")
    def register(body: Register, request: Request):
        if db.one("SELECT 1 AS x FROM users WHERE role='inhaber'") is None:
            raise HTTPException(409, "JSCAN ist noch nicht eingerichtet.")
        user_id = auth.register(db, body.email, body.name, body.password, request.client.host if request.client else "",
                                body.region, body.language)
        if user_id:
            owner_row = db.one("SELECT language FROM users WHERE role='inhaber'")
            subject, text = notify.approval_request(owner_row["language"] if owner_row else "de",
                                                    " ".join(body.name.split())[:120], body.email.strip().lower()[:200],
                                                    region_name(body.region, owner_row["language"] if owner_row else "de"),
                                                    settings.origin.rstrip("/") + "/#team")
            notify.enqueue(db, notify.owner_address(db, settings), subject, text)
            state.background(f"mail-{user_id}", notify.deliver, db, settings)
        return {"ok": True, "message": "Danke! Deine Registrierung ist eingegangen. Du bekommst eine E-Mail, sobald dein Zugang freigegeben ist."}

    class Forgot(BaseModel):
        email: str

    @app.post("/api/password/forgot")
    def forgot(body: Forgot, request: Request):
        found = auth.request_reset(db, body.email, request.client.host if request.client else "")
        if found:
            user, token = found
            subject, text = notify.reset(user["language"], user["name"], f"{settings.origin.rstrip('/')}/#passwort={token}")
            if user["role"] == "kunde":  # Court Members hear from the Court Buddy mailbox, under the COURT-MEMBER name
                subject, text = (x.replace("JSCAN-Konto", "COURT-MEMBER-Konto").replace("JSCAN", "Junckers COURT-MEMBER")
                                 for x in (subject, text))
            reset_link = f"{settings.origin.rstrip('/')}/#passwort={token}"
            notify.enqueue(db, user["email"], subject, text, account=notify.COURT if user["role"] == "kunde" else "",
                           html=invitations.styled(subject, text, reset_link, user["language"], court=user["role"] == "kunde"))
            try:
                state.background(f"mail-reset-{user['id']}", notify.deliver, db, settings)
            except HTTPException:
                pass  # a delivery run is already going; the scheduler retries the outbox anyway
        return {"ok": True, "message": "Wenn es zu dieser Adresse ein Konto gibt, kommt gleich eine E-Mail mit einem Link zum Zurücksetzen. Der Link gilt eine Stunde."}

    class PasswordChange(BaseModel):
        current: str
        new: str

    @app.put("/api/me/password")
    def change_password(body: PasswordChange, user=Depends(current)):
        auth.change_password(db, user["id"], body.current, body.new)
        return {"ok": True}

    @app.post("/api/invite/accept")
    def accept(body: Accept):
        auth.accept_invite(db, body.token, body.password)
        return {"ok": True}

    # --- radar (owner + colleagues) ---------------------------------------
    @app.get("/api/regions")
    def regions(user=Depends(radar_user)):
        mine = user_countries(user)
        groups = {name: codes for name, codes in REGIONS.values() if set(codes) & set(mine)}
        return {"countries": {c: v[0] for c, v in COUNTRIES.items() if c in mine}, "groups": groups, "statuses": STATUSES,
                "segments": SEGMENTS}

    PAGE = 500

    def project_filter(user, q: str, country: str, group: str, status: str, min_relevance: int, segment: str):
        """WHERE clause shared by the list and its counts, so the tiles always match the selection."""
        mine = user_countries(user)
        sql = "p.relevance>=? AND p.country IN (%s)" % ",".join("?" * len(mine))
        params: list = [min_relevance, *mine]
        if country:
            sql += " AND p.country=?"
            params.append(country)
        elif group in GROUPS:
            sql += " AND p.country IN (%s)" % ",".join("?" * len(GROUPS[group]))
            params += GROUPS[group]
        if segment in SEGMENTS:
            sql += " AND p.segment=?"
            params.append(segment)
        if status:
            sql += " AND p.status=?"
            params.append(status)
        else:  # lost and discarded projects only show up when someone filters for that status
            sql += " AND p.status NOT IN ('verworfen','verloren')"
        if q.strip():
            like = f"%{q.strip()}%"
            sql += " AND (p.title LIKE ? OR p.city LIKE ? OR p.client_org LIKE ? OR p.architect LIKE ? OR p.summary LIKE ?)"
            params += [like] * 5
        return sql, params

    @app.get("/api/projects/stats")
    def project_stats(q: str = "", country: str = "", group: str = "", status: str = "", min_relevance: int = 0,
                      segment: str = "", user=Depends(radar_user)):
        """Counts for the whole selection (the list itself is loaded in pages)."""
        where, params = project_filter(user, q, country, group, status, min_relevance, segment)
        row = db.one("SELECT COUNT(*) AS total, SUM(p.first_seen > ?) AS new7, SUM(p.assigned_to = ?) AS mine "
                     f"FROM projects p WHERE {where}", [now() - 7 * 86400, user["id"], *params])
        return {"total": row["total"], "new7": row["new7"] or 0, "mine": row["mine"] or 0}

    @app.get("/api/projects")
    def projects(q: str = "", country: str = "", group: str = "", status: str = "", min_relevance: int = 0,
                 segment: str = "", offset: int = 0, original: bool = False, user=Depends(radar_user)):
        where, params = project_filter(user, q, country, group, status, min_relevance, segment)
        sql = ("SELECT p.id, p.title, p.segment, p.kind, p.country, p.region, p.city, p.stage, p.relevance, p.status, "
               "p.followup_at, p.first_seen, p.last_seen, p.assigned_to, COALESCE(a.name, '') AS assignee, "
               "(SELECT COUNT(*) FROM sources s WHERE s.project_id=p.id) AS sources, "
               "(SELECT COUNT(*) FROM contacts c WHERE c.project_id=p.id) AS contacts "
               f"FROM projects p LEFT JOIN users a ON a.id=p.assigned_to WHERE {where}")
        rows = db.all(sql + " ORDER BY p.last_seen DESC, p.relevance DESC LIMIT ? OFFSET ?", [*params, PAGE, max(0, offset)])
        if original:
            return rows
        lang = user.get("language") or "de"
        missing, _ = translate.localize(db, lang, projects=rows)
        if start_translation(lang, missing):
            waiting = set(missing)
            for r in rows:
                r["translating"] = r["title"] in waiting
        return rows

    @app.get("/api/projects/{project_id}")
    def project(project_id: int, original: bool = False, user=Depends(radar_user)):
        data = visible_project(project_id, user)
        assignee = db.one("SELECT name FROM users WHERE id=?", (data["assigned_to"],)) if data["assigned_to"] else None
        data["assignee"] = assignee["name"] if assignee else ""
        data["can_work"] = can_work(user, data)
        data["in_crm"] = in_crm(user, data)
        data["can_claim"] = not data["assigned_to"]
        data["can_edit"] = can_edit(user, data)
        data["busy_with"] = busy_elsewhere(user, data)
        data["contacts"] = db.all("SELECT * FROM contacts WHERE project_id=? ORDER BY is_primary DESC, id", (project_id,))
        key = f"kontakte-{project_id}"
        if settings.auto_contacts and not data["contacts"] and not data["contacts_checked"] and state.jobs.get(key) != "läuft":
            start_contact_search(project_id)  # every project gets a contact suggestion
        data["contacts_job"] = state.jobs.get(key, "")
        data["sources"] = db.all("SELECT url, title, via, seen FROM sources WHERE project_id=? ORDER BY seen DESC", (project_id,))
        data["notes"] = db.all("SELECT n.id, n.text, n.created, COALESCE(u.name, 'Assistent') AS author FROM notes n "
                               "LEFT JOIN users u ON u.id=n.user_id WHERE n.project_id=? ORDER BY n.created DESC", (project_id,))
        if data["can_work"]:
            dossier = db.one("SELECT data, updated FROM dossiers WHERE project_id=?", (project_id,))
            data["dossier"] = {**json.loads(dossier["data"]), "updated": dossier["updated"]} if dossier else None
            data["drafts"] = db.all("SELECT * FROM drafts WHERE project_id=? ORDER BY created DESC", (project_id,))
            data["job"] = state.jobs.get(f"projekt-{project_id}", "")
        else:
            data.pop("handoff_note", None)
            data["drafts"] = db.all("SELECT * FROM drafts WHERE project_id=? AND user_id=? ORDER BY created DESC", (project_id, user["id"]))
        if not original:
            lang = user.get("language") or "de"
            missing, dossier = translate.localize(db, lang, projects=[data], dossier=data.get("dossier"),
                                                  notes=data["notes"], contacts=data["contacts"])
            if data.get("dossier"):
                data["dossier"] = dossier
            data["translating"] = start_translation(lang, missing)
            if data.get("review_note"):
                data["translating"] = localize_titles(user, [data], "review_note") or data["translating"]
        return data

    class NewProject(BaseModel):
        title: str
        country: str
        segment: str = "sport"
        city: str = ""
        url: str = ""
        summary: str = ""

    @app.post("/api/projects")
    def add_project(body: NewProject, user=Depends(radar_user)):
        from .search.merge import upsert
        if body.country not in user_countries(user) or not body.title.strip() or body.segment not in SEGMENTS:
            raise HTTPException(400, "Titel, Bereich und Land sind Pflicht.")
        urls = [body.url.strip()] if body.url.strip().startswith(("https://", "http://")) else []
        project_id, created = upsert(db, body.country, {"title": body.title, "city": body.city, "summary": body.summary,
                                                        "segment": body.segment, "relevance": 50}, urls, "manuell")
        if project_id is None:
            raise HTTPException(409, "Dieses Projekt wurde als uninteressant entfernt. Der Inhaber kann es unter Quellen wieder zulassen.")
        return {"id": project_id, "created": created}

    class SegmentChange(BaseModel):
        segment: str

    @app.post("/api/projects/{project_id}/segment")
    def change_segment(project_id: int, body: SegmentChange, user=Depends(radar_user)):
        project = visible_project(project_id, user)
        if body.segment not in SEGMENTS:
            raise HTTPException(400, "Unbekannter Bereich.")
        if busy_elsewhere(user, project):
            raise HTTPException(403, "Das Projekt liegt im CRM einer anderen Person.")
        with db.tx() as conn:
            conn.execute("UPDATE projects SET segment=?, updated=? WHERE id=?", (body.segment, now(), project_id))
        return {"ok": True}

    class Note(BaseModel):
        text: str

    @app.post("/api/projects/{project_id}/notes")
    def add_note(project_id: int, body: Note, user=Depends(radar_user)):
        visible_project(project_id, user)
        if not body.text.strip():
            raise HTTPException(400, "Die Notiz ist leer.")
        with db.tx() as conn:
            conn.execute("INSERT INTO notes (project_id, user_id, text, created) VALUES (?,?,?,?)",
                         (project_id, user["id"], body.text.strip()[:5000], now()))
        return {"ok": True}

    # --- CRM: one person per project, so nobody contacts the same people twice ---
    @app.post("/api/projects/{project_id}/claim")
    def claim(project_id: int, user=Depends(radar_user)):
        visible_project(project_id, user)
        take_into_crm(user, project_id)
        return {"ok": True}

    @app.post("/api/projects/{project_id}/release")
    def release(project_id: int, user=Depends(radar_user)):
        project = visible_project(project_id, user)
        if not (in_crm(user, project) or user["role"] == "inhaber"):
            raise HTTPException(403, "Das Projekt liegt nicht in deinem CRM.")
        with db.tx() as conn:
            conn.execute("UPDATE projects SET assigned_to=NULL, updated=? WHERE id=?", (now(), project_id))
            conn.execute("INSERT INTO notes (project_id, user_id, text, created) VALUES (?,?,?,?)",
                         (project_id, user["id"], f"{user['name']}: aus dem CRM genommen, wieder frei im Radar.", now()))
        return {"ok": True}

    @app.get("/api/crm")
    def crm(user=Depends(radar_user)):
        rows = db.all(
            "SELECT p.id, p.title, p.segment, p.country, p.city, p.stage, p.status, p.relevance, p.followup_at, p.updated, "
            "c.name AS contact_name, c.role AS contact_role, c.organisation AS contact_org, c.email AS contact_email, "
            "(SELECT COUNT(*) FROM drafts d WHERE d.project_id=p.id AND d.status='entwurf') AS open_drafts, "
            "(SELECT MAX(d.sent) FROM drafts d WHERE d.project_id=p.id AND d.status='gesendet') AS last_sent "
            "FROM projects p LEFT JOIN contacts c ON c.id=(SELECT id FROM contacts WHERE project_id=p.id ORDER BY is_primary DESC, id LIMIT 1) "
            "WHERE p.assigned_to=? AND p.status NOT IN ('verloren','verworfen') "
            "ORDER BY COALESCE(p.followup_at, '9999'), p.updated DESC", (user["id"],))
        pending = localize_titles(user, rows)
        lang = user.get("language") or "de"
        cache = translate.lookup(db, [r["contact_role"] for r in rows if translate._worth(r["contact_role"])], lang)
        for r in rows:
            r["contact_role"] = cache.get(r["contact_role"], r["contact_role"])
        return {"projects": rows, "translating": pending}

    class Removal(BaseModel):
        reason: str = ""

    @app.post("/api/projects/{project_id}/uninteressant")
    def uninteresting(project_id: int, body: Removal | None = None, user=Depends(radar_user)):
        project = visible_project(project_id, user)
        other = busy_elsewhere(user, project)
        if other:
            raise HTTPException(409, f"{other} arbeitet an diesem Projekt. Bitte dort abstimmen.")
        from .search.merge import block
        block(db, project_id, user["id"], body.reason if body else "")
        return {"ok": True}

    # --- stock review: existing projects against the Junckers scope ------------------
    @app.get("/api/review")
    def review_status(user=Depends(owner)):
        rows = review.doubtful(db)
        pending = localize_titles(user, rows) | localize_titles(user, rows, "review_note")
        return {"pending": review.pending(db), "doubtful": rows, "job": state.jobs.get("bestandspruefung", ""),
                "translating": pending}

    @app.post("/api/review/run")
    def review_run(_=Depends(owner)):
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        if not review.pending(db):
            raise HTTPException(400, "Alle Projekte sind bereits geprüft.")
        state.background("bestandspruefung", review.run, db, state.ai, settings.review_model)
        return {"started": True}

    @app.post("/api/review/{project_id}/keep")
    def review_keep(project_id: int, _=Depends(owner)):
        project_or_404(project_id)
        review.keep(db, project_id)
        return {"ok": True}

    # --- learning: rules from the team's decisions, applied to every future search ----
    @app.get("/api/learning")
    def learning_state(user=Depends(owner)):
        data = learning.signals(db)
        current = learning.state(db)
        lang = user.get("language") or "de"
        if lang != "de" and current["rules"]:
            # rules are learned in German; shown translated, struck by their original text
            rules = current["rules"]
            texts = [*rules["prefer"], *rules["avoid"], *rules["channel_notes"], rules.get("summary", "")]
            cache = translate.lookup(db, [t for t in texts if t], lang)
            rules["display"] = {t: cache[t] for t in texts if t in cache}
            start_translation(lang, sorted({t for t in texts if t and t not in cache and translate._worth(t)}))
        return {**current, "signals": {"good": len(data["good"]), "bad": len(data["bad"])},
                "min_signals": learning.MIN_SIGNALS, "channels": learning.channel_stats(db),
                "alerts": learning.alert_stats(db), "job": state.jobs.get("lernen", "")}

    @app.post("/api/learning/run")
    def learning_run(_=Depends(owner)):
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        data = learning.signals(db)
        if len(data["good"]) + len(data["bad"]) < learning.MIN_SIGNALS:
            raise HTTPException(400, f"Noch zu wenig Entscheidungen zum Lernen (mindestens {learning.MIN_SIGNALS}).")
        state.background("lernen", learning.run, db, state.ai)
        return {"started": True}

    class Rule(BaseModel):
        kind: str
        text: str

    @app.post("/api/learning/rule")
    def learning_add(body: Rule, _=Depends(owner)):
        try:
            learning.add_rule(db, body.kind, body.text)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True}

    @app.post("/api/learning/strike")
    def learning_strike(body: Rule, _=Depends(owner)):
        learning.strike(db, body.kind, body.text)
        return {"ok": True}

    @app.get("/api/blocked")
    def blocked(_=Depends(owner)):
        return db.all("SELECT b.id, b.country, b.title, b.city, b.reason, b.created, COALESCE(u.name, '') AS by_name "
                      "FROM blocked_projects b LEFT JOIN users u ON u.id=b.user_id ORDER BY b.created DESC LIMIT 300")

    @app.delete("/api/blocked/{block_id}")
    def unblock(block_id: int, _=Depends(owner)):
        with db.tx() as conn:
            conn.execute("DELETE FROM blocked_projects WHERE id=?", (block_id,))
        return {"ok": True}

    # --- contacts: the key of the app is reaching the right person ---------
    @app.post("/api/projects/{project_id}/contacts/search")
    def search_contacts(project_id: int, user=Depends(radar_user)):
        visible_project(project_id, user)
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        state.contact_failed.pop(project_id, None)
        state.background(f"kontakte-{project_id}", pipeline.find_contacts, db, state.ai, project_id)
        return {"started": True}

    class NewContact(BaseModel):
        name: str = ""
        role: str = ""
        organisation: str = ""
        email: str = ""
        phone: str = ""

    @app.post("/api/projects/{project_id}/contacts")
    def add_contact(project_id: int, body: NewContact, user=Depends(radar_user)):
        visible_project(project_id, user)
        values = {k: v.strip()[:300] for k, v in body.model_dump().items()}
        if not (values["name"] or values["role"] or values["organisation"]):
            raise HTTPException(400, "Bitte mindestens Name, Funktion oder Organisation angeben.")
        if values["email"] and "@" not in values["email"]:
            raise HTTPException(400, "Die E-Mail-Adresse ist ungültig.")
        with db.tx() as conn:
            first = not conn.execute("SELECT 1 FROM contacts WHERE project_id=?", (project_id,)).fetchone()
            cid = conn.execute(
                "INSERT INTO contacts (project_id, name, role, organisation, email, phone, why, is_primary) VALUES (?,?,?,?,?,?,?,?)",
                (project_id, *values.values(), f"Eingetragen von {user['name']}", int(first))).lastrowid
        return {"id": cid}

    @app.post("/api/projects/{project_id}/contacts/{contact_id}/primary")
    def primary_contact(project_id: int, contact_id: int, user=Depends(radar_user)):
        project = visible_project(project_id, user)
        if not can_edit(user, project) and project["assigned_to"]:
            raise HTTPException(403, "Nur wer das Projekt im CRM hat, legt den Erstkontakt fest.")
        with db.tx() as conn:
            if not conn.execute("SELECT 1 FROM contacts WHERE id=? AND project_id=?", (contact_id, project_id)).fetchone():
                raise HTTPException(404, "Ansprechpartner nicht gefunden.")
            conn.execute("UPDATE contacts SET is_primary=(id=?) WHERE project_id=?", (contact_id, project_id))
        return {"ok": True}

    @app.delete("/api/projects/{project_id}/contacts/{contact_id}")
    def delete_contact(project_id: int, contact_id: int, user=Depends(radar_user)):
        project = visible_project(project_id, user)
        if busy_elsewhere(user, project):
            raise HTTPException(403, "Das Projekt liegt im CRM einer anderen Person.")
        with db.tx() as conn:
            conn.execute("DELETE FROM contacts WHERE id=? AND project_id=?", (contact_id, project_id))
        return {"ok": True}

    @app.post("/api/projects/{project_id}/contacts/{contact_id}/mail")
    def first_mail(project_id: int, contact_id: int, user=Depends(radar_user)):
        """An individual first e-mail to this contact; the project goes into the writer's CRM."""
        project = visible_project(project_id, user)
        other = busy_elsewhere(user, project)
        if other:
            raise HTTPException(409, f"{other} hat das Projekt im CRM und kümmert sich um den Kontakt.")
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        if not project["assigned_to"]:
            take_into_crm(user, project_id)
        draft_id = pipeline.write_first_contact(db, state.ai, project_id, contact_id, user)
        if draft_id is None:
            raise HTTPException(404, "Projekt nicht gefunden.")
        return db.one("SELECT * FROM drafts WHERE id=?", (draft_id,))

    class Assign(BaseModel):
        user_id: int | None = None

    @app.post("/api/projects/{project_id}/assign")
    def assign(project_id: int, body: Assign, _=Depends(owner)):
        project = project_or_404(project_id)
        if body.user_id is not None:
            target = db.one("SELECT * FROM users WHERE id=? AND active=1 AND approved=1 AND role IN ('inhaber','kollege')",
                            (body.user_id,))
            if not target or project["country"] not in user_countries(target):
                raise HTTPException(400, "Diese Person arbeitet nicht in dieser Region.")
        with db.tx() as conn:
            conn.execute("UPDATE projects SET assigned_to=?, updated=? WHERE id=?", (body.user_id, now(), project_id))
        return {"ok": True}

    # --- project workflow ------------------------------------------------
    class StatusChange(BaseModel):
        status: str

    @app.post("/api/projects/{project_id}/status")
    def change_status(project_id: int, body: StatusChange, user=Depends(radar_user)):
        if not can_edit(user, visible_project(project_id, user)):
            raise HTTPException(403, "Nimm das Projekt zuerst in dein CRM.")
        if body.status not in STATUSES:
            raise HTTPException(400, "Unbekannter Status.")
        with db.tx() as conn:
            conn.execute("UPDATE projects SET status=?, updated=? WHERE id=?", (body.status, now(), project_id))
        return {"ok": True}

    class Handoff(BaseModel):
        action: str  # "termin" or "zurueck"
        date: str = ""
        note: str = ""

    @app.post("/api/projects/{project_id}/handoff")
    def handoff(project_id: int, body: Handoff, user=Depends(assistant_user)):
        workable_project(project_id, user)
        ts = now()
        with db.tx() as conn:
            if body.action == "termin":
                conn.execute("UPDATE projects SET status='termin', followup_at=NULL, updated=? WHERE id=?", (ts, project_id))
                text = f"Termin vereinbart – Projekt liegt bei {user['name']}."
            elif body.action == "zurueck":
                try:
                    due = date.fromisoformat(body.date)
                except ValueError:
                    raise HTTPException(400, "Bitte ein Datum für das Nachfassen wählen.") from None
                conn.execute("UPDATE projects SET status='nachfassen', followup_at=?, handoff_note=?, updated=? WHERE id=?",
                             (due.isoformat(), body.note.strip()[:5000], ts, project_id))
                text = f"Zurück an den Assistenten, nachfassen ab {due.strftime('%d.%m.%Y')}."
            else:
                raise HTTPException(400, "Unbekannte Aktion.")
            if body.note.strip():
                text += "\n" + body.note.strip()[:5000]
            conn.execute("INSERT INTO notes (project_id, user_id, text, created) VALUES (?,?,?,?)",
                         (project_id, user["id"], text, ts))
        return {"ok": True}

    @app.post("/api/projects/{project_id}/assistant/{task}")
    def assistant_task(project_id: int, task: str, user=Depends(assistant_user)):
        workable_project(project_id, user)
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        fn = {"pruefen": pipeline.verify_and_plan, "nachfassen": pipeline.follow_up}.get(task)
        if not fn:
            raise HTTPException(404, "Unbekannte Aufgabe.")
        state.background(f"projekt-{project_id}", fn, db, state.ai, project_id)
        return {"started": True}

    @app.get("/api/assistant/inbox")
    def inbox(user=Depends(assistant_user)):
        # Mine: assigned to me; the owner also works everything nobody has taken.
        is_owner = user["role"] == "inhaber"
        mine = "(p.assigned_to=? OR (p.assigned_to IS NULL AND ?))"
        args = (user["id"], is_owner)
        countries = user_countries(user)
        region = "p.country IN (%s)" % ",".join("?" * len(countries))
        result = {
            "drafts": db.all("SELECT d.*, p.title AS project_title FROM drafts d JOIN projects p ON p.id=d.project_id "
                             f"WHERE d.status='entwurf' AND {mine} ORDER BY d.suggested_date, d.created", args),
            "appointments": db.all(f"SELECT id, title, country, city, updated FROM projects p WHERE status='termin' AND {mine} "
                                   "ORDER BY updated DESC", args),
            "followups": db.all(f"SELECT id, title, country, city, followup_at FROM projects p WHERE status='nachfassen' AND {mine} "
                                "ORDER BY followup_at", args),
            "unchecked": db.all(f"SELECT id, title, country, city, relevance FROM projects p WHERE status='neu' AND {mine} "
                                "AND NOT EXISTS (SELECT 1 FROM dossiers d WHERE d.project_id=p.id) "
                                "ORDER BY relevance DESC LIMIT 20", args),
            "open": [] if is_owner else db.all(
                f"SELECT id, title, country, city, relevance FROM projects p WHERE assigned_to IS NULL AND {region} "
                "AND status NOT IN ('verworfen','gewonnen','verloren') ORDER BY relevance DESC, last_seen DESC LIMIT 20", countries),
        }
        pending = localize_titles(user, result["drafts"], "project_title")
        for name in ("appointments", "followups", "unchecked", "open"):
            pending = localize_titles(user, result[name]) or pending
        result["translating"] = pending
        return result

    class DraftEdit(BaseModel):
        recipient: str | None = None
        subject: str | None = None
        body: str | None = None

    def draft_or_404(draft_id: int, user) -> dict:
        draft = db.one("SELECT * FROM drafts WHERE id=?", (draft_id,))
        if not draft:
            raise HTTPException(404, "Entwurf nicht gefunden.")
        project = visible_project(draft["project_id"], user)
        if not (can_work(user, project) or draft["user_id"] == user["id"]):
            raise HTTPException(403, "Dieser Entwurf gehört jemand anderem.")
        return draft

    @app.patch("/api/drafts/{draft_id}")
    def edit_draft(draft_id: int, body: DraftEdit, user=Depends(radar_user)):
        draft = draft_or_404(draft_id, user)
        if draft["status"] != "entwurf":
            raise HTTPException(400, "Nur offene Entwürfe können bearbeitet werden.")
        changes = {k: v.strip() if k != "body" else v for k, v in body.model_dump().items() if v is not None}
        if changes:
            with db.tx() as conn:
                conn.execute(f"UPDATE drafts SET {', '.join(f'{k}=?' for k in changes)} WHERE id=?",
                             (*changes.values(), draft_id))
        return {"ok": True}

    def finish_draft(draft: dict, status: str, user: dict, note: str):
        ts = now()
        with db.tx() as conn:
            conn.execute("UPDATE drafts SET status=?, sent=? WHERE id=?", (status, ts if status == "gesendet" else None, draft["id"]))
            if status == "gesendet":
                conn.execute("UPDATE projects SET status='kontaktiert', updated=? WHERE id=? AND status IN ('neu','geprüft','strategie')",
                             (ts, draft["project_id"]))
            conn.execute("INSERT INTO notes (project_id, user_id, text, created) VALUES (?,?,?,?)",
                         (draft["project_id"], user["id"], note, ts))

    # E-mails are opened in the user's own mail app (Outlook) from the browser; the server never sends them.
    @app.post("/api/drafts/{draft_id}/{action}")
    def close_draft(draft_id: int, action: str, user=Depends(radar_user)):
        draft = draft_or_404(draft_id, user)
        if draft["status"] != "entwurf":
            raise HTTPException(400, "Der Entwurf ist bereits abgeschlossen.")
        if action == "erledigt":
            finish_draft(draft, "gesendet", user, f"{draft['channel'].capitalize()} erledigt: {draft['subject'] or draft['recipient']}")
        elif action == "verwerfen":
            with db.tx() as conn:
                conn.execute("UPDATE drafts SET status='verworfen' WHERE id=?", (draft_id,))
        else:
            raise HTTPException(404, "Unbekannte Aktion.")
        return {"ok": True}

    # --- sources: search runs and Google Alerts ---------------------------
    class SearchRequest(BaseModel):
        countries: list[str] = []
        slots: int = 3
        modes: list[str] = []

    @app.post("/api/search/run")
    def run_search(body: SearchRequest, _=Depends(owner)):
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        countries = [c for c in body.countries if c in COUNTRIES]
        modes = [m for m in body.modes if m in MODES] or list(MODES)
        chosen = engine.next_slots(db, max(1, min(body.slots, 30)), countries or None, modes)

        def work():
            state.search_stop.clear()
            for slot in chosen:
                if state.search_stop.is_set():
                    break
                engine.run_slot(db, state.ai, slot["country"], slot["region"], slot["mode"])

        state.background("suche", work)
        return {"started": [f"{s['country']} {s['region']} ({MODES[s['mode']]['label']})".replace("  ", " ") for s in chosen]}

    def search_estimate() -> dict:
        """Size of a complete search and its cost estimate from earlier runs (list prices)."""
        slots = db.one("SELECT COUNT(*) AS n FROM search_plan WHERE mode IN (%s)" % ",".join("?" * len(settings.sweep_modes)),
                       list(settings.sweep_modes))["n"] or len(list(engine.slots())) * len(settings.sweep_modes)
        cost = db.one("SELECT SUM(input_tokens) AS i, SUM(output_tokens) AS o, SUM(cache_read_tokens) AS c, SUM(web_searches) AS s "
                      "FROM usage WHERE purpose IN ('suche','suche-extraktion')")
        runs_done = db.one("SELECT COUNT(*) AS n FROM runs WHERE kind='suche' AND finished IS NOT NULL AND error=''")["n"]
        usd = None
        if runs_done and cost["i"]:
            total = (cost["i"] * PRICE["input"] + cost["o"] * PRICE["output"] + (cost["c"] or 0) * PRICE["cache_read"]
                     + (cost["s"] or 0) * PRICE["search"])
            usd = round(total / runs_done * slots, 0)
        return {"slots": slots, "usd": usd, "per_run_searches": 12, "runs_done": runs_done}

    @app.post("/api/search/sweep")
    def run_sweep(_=Depends(owner)):
        """The complete web search over all regions and angles – only when the owner starts it."""
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        if state.jobs.get("suche") == "läuft":
            raise HTTPException(409, "Es läuft bereits eine Suche.")
        start = now()

        def work():
            state.search_stop.clear()
            seen = set()
            while not state.search_stop.is_set():
                batch = engine.next_slots(db, 1, modes=list(settings.sweep_modes), before=start)
                if not batch:
                    break
                slot = batch[0]
                key = (slot["country"], slot["region"], slot["mode"])
                if key in seen:
                    break
                seen.add(key)
                result = engine.run_slot(db, state.ai, slot["country"], slot["region"], slot["mode"])
                if result["error"]:
                    if "Limit" in result["error"] or "Schlüssel" in result["error"]:
                        raise AIError(result["error"])  # out of credit: stop, the job shows the reason
                    engine.mark_done(db, slot)

        state.background("suche-komplett", work)
        return {"started": True, **search_estimate()}

    @app.post("/api/search/stop")
    def stop_search(_=Depends(owner)):
        state.search_stop.set()
        return {"ok": True}

    @app.post("/api/portals/run")
    def run_portals(_=Depends(owner)):
        state.background("portale", portals.run, db, state.ai)
        return {"started": True}

    @app.post("/api/digest/send")
    def send_digest(_=Depends(owner)):
        """Monday mail right away (covers the time since the last one)."""
        queued = digest.send(db, state.ai, settings)
        if queued:
            try:
                state.background("mail-digest", notify.deliver, db, settings)
            except HTTPException:
                pass
        return {"queued": queued}

    @app.post("/api/digest/preview")
    def preview_digest(user=Depends(owner)):
        """The owner's own Monday mail, right now, marked as preview; the weekly window does not move."""
        digest.send(db, state.ai, settings, preview_for=user["id"])
        try:
            state.background("mail-digest-preview", notify.deliver, db, settings)
        except HTTPException:
            pass
        return {"to": user["email"]}

    class WeeklyMail(BaseModel):
        weekly_mail: bool | None = None
        segments: list[str] | None = None

    @app.put("/api/me/weekly-mail")
    def weekly_mail(body: WeeklyMail, user=Depends(current)):
        with db.tx() as conn:
            if body.weekly_mail is not None:
                conn.execute("UPDATE users SET weekly_mail=? WHERE id=?", (int(body.weekly_mail), user["id"]))
            if body.segments is not None:
                chosen = [s for s in SEGMENTS if s in body.segments]
                if not chosen:
                    raise HTTPException(400, "Bitte mindestens einen Bereich wählen.")
                conn.execute("UPDATE users SET mail_segments=? WHERE id=?",
                             ("" if len(chosen) == len(SEGMENTS) else ",".join(chosen), user["id"]))
        return {"ok": True}

    @app.post("/api/alerts/run")
    def run_alerts(_=Depends(alerts_editor)):
        state.background("alerts", alerts.run, db, state.ai)
        return {"started": True}

    def localized_directory(user) -> dict:
        general = {m: list(v) for m, v in GENERAL.items()}
        countries = {c: {m: list(v) for m, v in modes.items()} for c, modes in DIRECTORY.items()}
        lang = user.get("language") or "de"
        if lang == "de":
            return {"general": general, "countries": countries}
        lists = list(general.values()) + [v for modes in countries.values() for v in modes.values()]
        texts = sorted({t for l in lists for t in l})
        cache = translate.lookup(db, texts, lang)
        for l in lists:
            l[:] = [cache.get(t, t) for t in l]
        start_translation(lang, [t for t in texts if t not in cache and translate._worth(t)])
        return {"general": general, "countries": countries}

    @app.get("/api/runs")
    def runs(user=Depends(radar_user)):
        return {"runs": db.all("SELECT * FROM runs ORDER BY id DESC LIMIT 60"),
                "jobs": {k: v for k, v in state.jobs.items() if k in ("suche", "suche-komplett", "alerts", "portale", "alerts-sortieren")},
                "estimate": search_estimate(),
                "coverage": db.all("SELECT country, region, mode, last_run FROM search_plan WHERE mode IN (%s) "
                                   "ORDER BY country, region, mode" % ",".join("?" * len(settings.sweep_modes)),
                                   list(settings.sweep_modes)),
                "portals": portals.status(db),
                "modes": {k: v["label"] for k, v in MODES.items()},
                "sweep_modes": list(settings.sweep_modes), "search_day": settings.search_day, "search_hour": settings.search_hour,
                "digest": {"hour": settings.digest_hour, "min_relevance": settings.digest_min_relevance,
                           "last_sent": digest.last_sent(db)},
                "directory": localized_directory(user)}

    class Feed(BaseModel):
        url: str
        label: str

    @app.get("/api/feeds")
    def feeds(user=Depends(radar_user)):
        mine = list(REGIONS) if user["role"] == "inhaber" else parse_regions(user["regions"])
        rows = db.all("SELECT f.*, COALESCE(u.name, '') AS created_by_name, "
                      "(SELECT COUNT(*) FROM alert_items i WHERE i.feed_id=f.id) AS items, "
                      "(SELECT COUNT(*) FROM alert_items i WHERE i.feed_id=f.id AND i.state='übernommen') AS taken "
                      "FROM alert_feeds f LEFT JOIN users u ON u.id=f.created_by WHERE f.region IN (%s) "
                      "ORDER BY f.region, f.label, f.market" % ",".join("?" * len(mine)), mine)
        return rows

    def sort_alerts_later():
        """Claude sorts new alerts into segment and topic in the background (keyword guess until then)."""
        if state.ai.configured() and settings.auto_sort:
            try:
                state.background("alerts-sortieren", alerts.classify, db, state.ai, settings.review_model)
            except HTTPException:
                pass

    @app.post("/api/feeds/sort")
    def sort_feeds(_=Depends(alerts_editor)):
        if not state.ai.configured():
            raise HTTPException(400, "Bitte zuerst den Anthropic-API-Schlüssel hinterlegen.")
        with db.tx() as conn:
            conn.execute("UPDATE alert_feeds SET topic=''")
        sort_alerts_later()
        return {"started": True}

    @app.post("/api/feeds")
    def add_feed(body: Feed, _=Depends(alerts_editor)):
        try:
            url = alerts.validate_feed_url(body.url)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        with db.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO alert_feeds (url, label) VALUES (?,?)", (url, body.label.strip() or url[:60]))
        return {"ok": True}

    class FeedLines(BaseModel):
        lines: str
        market: str = "alle"  # one country, or every country of the region
        region: str = "dach"

    @app.post("/api/feeds/bulk")
    def add_feeds(body: FeedLines, user=Depends(alerts_editor)):
        try:
            if user["role"] != "inhaber" and body.region not in parse_regions(user["regions"]):
                raise HTTPException(403, "Alarme legst du für deine eigene Region an.")
            result = alerts.add_many(db, body.lines, body.market, user["id"], body.region)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if result["added"]:
            try:  # new alerts are fetched right away, not only in the evening
                state.background("alerts", alerts.run, db, state.ai)
            except HTTPException:
                pass
        return result

    @app.post("/api/feeds/{feed_id}/test")
    def test_feed(feed_id: int, _=Depends(alerts_editor)):
        """Fetch one alert now and say how many reports it delivers (judging follows in the evening run)."""
        feed = db.one("SELECT * FROM alert_feeds WHERE id=?", (feed_id,))
        if not feed:
            raise HTTPException(404, "Alarm nicht gefunden.")
        import httpx
        with httpx.Client(headers={"User-Agent": "Hallenradar/3 feed reader"}) as client:
            added = alerts.poll_feed(db, feed, client)
        row = db.one("SELECT last_error, (SELECT COUNT(*) FROM alert_items i WHERE i.feed_id=f.id) AS items "
                     "FROM alert_feeds f WHERE f.id=?", (feed_id,))
        return {"new": added, "items": row["items"], "error": row["last_error"]}

    class FeedChange(BaseModel):
        active: bool | None = None
        region: str | None = None

    @app.patch("/api/feeds/{feed_id}")
    def change_feed(feed_id: int, body: FeedChange, _=Depends(alerts_editor)):
        if body.region is not None and body.region not in REGIONS:
            raise HTTPException(400, "Unbekannte Region.")
        with db.tx() as conn:
            if body.active is not None:
                conn.execute("UPDATE alert_feeds SET active=? WHERE id=?", (int(body.active), feed_id))
            if body.region is not None:
                conn.execute("UPDATE alert_feeds SET region=? WHERE id=?", (body.region, feed_id))
        return {"ok": True}

    @app.delete("/api/feeds/{feed_id}")
    def delete_feed(feed_id: int, _=Depends(alerts_editor)):
        with db.tx() as conn:
            conn.execute("DELETE FROM alert_feeds WHERE id=?", (feed_id,))
        return {"ok": True}

    # --- owner: team, profile, key, costs --------------------------------
    class NewUser(BaseModel):
        email: str
        name: str
        role: str
        regions: list[str] = []
        assistant: bool = False
        court_buddy: bool = False
        alerts_admin: bool = False
        linkedin: bool = False
        language: str = "de"

    @app.get("/api/users")
    def users(_=Depends(owner)):
        return auth.list_users(db)

    @app.post("/api/users")
    def add_user(body: NewUser, user=Depends(owner)):
        if body.role != "kollege":  # Court Members are invited in the COURT-MEMBER area with their Court Buddy
            raise HTTPException(400, "Hier werden Kollegen eingeladen. Court Member lädst du unter COURT-MEMBER ein.")
        user_id = auth.create_user(db, body.email, body.name, body.role, regions=body.regions, language=body.language)
        if body.assistant or body.court_buddy or body.alerts_admin or body.linkedin:
            auth.update_user(db, user_id, assistant=body.assistant, court_buddy=body.court_buddy, alerts_admin=body.alerts_admin,
                             linkedin=body.linkedin)
        return deliver_now(invitations.send_team(db, settings, user_id, user))

    def deliver_now(result: dict) -> dict:
        """Invitations go out right away; the outbox retries if the mail server hiccups."""
        if result["sent"]:
            try:
                state.background(f"mail-invite-{result['to']}", notify.deliver, db, settings)
            except HTTPException:
                pass
        return result

    @app.post("/api/users/{user_id}/invite")
    def reinvite(user_id: int, reset: bool = False, me_=Depends(owner)):
        user = db.one("SELECT role FROM users WHERE id=?", (user_id,))
        if not user or user["role"] == "inhaber":
            raise HTTPException(404, "Konto nicht gefunden.")
        # new invitation, or (reset) a link to set a new password for 24 hours – mailed as a premium mail
        if user["role"] == "kunde":
            return deliver_now(invitations.send_court(db, settings, user_id, me_, reset))
        return deliver_now(invitations.send_team(db, settings, user_id, me_, reset))

    class Active(BaseModel):
        active: bool

    class UserChange(BaseModel):
        regions: list[str] | None = None
        assistant: bool | None = None
        language: str | None = None
        court_buddy: bool | None = None
        alerts_admin: bool | None = None
        linkedin: bool | None = None

    @app.patch("/api/users/{user_id}")
    def change_user(user_id: int, body: UserChange, _=Depends(owner)):
        auth.update_user(db, user_id, body.regions, body.assistant, body.language, body.court_buddy, body.alerts_admin, body.linkedin)
        return {"ok": True}

    @app.post("/api/users/{user_id}/approve")
    def approve_user(user_id: int, body: UserChange | None = None, _=Depends(owner)):
        if body:
            auth.update_user(db, user_id, body.regions, body.assistant, None, body.court_buddy, body.alerts_admin, body.linkedin)
        user = auth.approve(db, user_id)
        if not user["approved"]:
            subject, text = notify.approved(user["language"], user["name"], settings.origin.rstrip("/"))
            notify.enqueue(db, user["email"], subject, text,
                           html=invitations.styled(subject, text, settings.origin.rstrip("/"), user["language"]))
            state.background(f"mail-{user_id}", notify.deliver, db, settings)
        return {"ok": True}

    class Language(BaseModel):
        language: str

    @app.put("/api/me/language")
    def my_language(body: Language, user=Depends(current)):
        auth.update_user(db, user["id"], language=body.language)
        return {"ok": True}

    @app.post("/api/users/{user_id}/reject")
    def reject_user(user_id: int, _=Depends(owner)):
        auth.reject(db, user_id)
        return {"ok": True}

    class Confirm(BaseModel):
        name: str

    @app.delete("/api/users/{user_id}")
    def delete_user(user_id: int, body: Confirm, _=Depends(owner)):
        """Remove a colleague for good; their CRM projects go back to the radar."""
        auth.delete_user(db, user_id, body.name)
        return {"ok": True}

    @app.post("/api/users/{user_id}/active")
    def activate(user_id: int, body: Active, _=Depends(owner)):
        auth.set_active(db, user_id, body.active)
        return {"ok": True}

    @app.get("/api/profile")
    def profile(user=Depends(radar_user)):
        return pipeline.get_profile(db, user["id"])

    @app.put("/api/profile")
    def save_profile(body: dict, user=Depends(radar_user)):
        pipeline.save_profile(db, user["id"], body)
        return {"ok": True}

    class Key(BaseModel):
        key: str

    @app.put("/api/ai-key")
    def save_key(body: Key, _=Depends(owner)):
        state.ai.save_key(body.key)
        return {"ok": True}

    @app.get("/api/usage")
    def usage(_=Depends(owner)):
        rows = db.all(
            "SELECT strftime('%Y-%m', ts, 'unixepoch') AS month, purpose, SUM(input_tokens) AS input, "
            "SUM(output_tokens) AS output, SUM(cache_read_tokens) AS cache_read, SUM(web_searches) AS searches, "
            "COUNT(*) AS requests, model LIKE 'claude-haiku%' AS small FROM usage "
            "GROUP BY month, purpose, small ORDER BY month DESC, purpose")
        for r in rows:
            price = PRICE_HAIKU if r.pop("small") else PRICE
            r["usd"] = round(r["input"] * price["input"] + r["output"] * price["output"]
                             + r["cache_read"] * price["cache_read"] + r["searches"] * price["search"], 2)
        return rows

    # --- LinkedIn and editorial (owner + colleagues, per account) -------------
    from fastapi.responses import RedirectResponse
    from urllib.parse import quote as urlquote
    from .linkedin import client as li, editorial, posts
    from .linkedin.fetch import FetchError

    @app.exception_handler(editorial.EditorialError)
    async def editorial_error(_request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.exception_handler(posts.PostError)
    async def post_error(_request, exc):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.exception_handler(li.LinkedInError)
    async def linkedin_error(_request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(FetchError)
    async def fetch_error(_request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    def need_ai():
        if not state.ai.configured():
            raise HTTPException(503, "Für die KI-Funktion fehlt der Anthropic-API-Schlüssel (Einstellungen).")

    @app.get("/api/linkedin")
    def linkedin_data(user=Depends(linkedin_user)):
        uid = user["id"]
        return {
            "linkedin": li.status(db, uid, settings),
            "brand": editorial.get_brand(db, uid),
            "photos": [r["id"] for r in db.all("SELECT id FROM brand_photos WHERE user_id=? ORDER BY rowid", (uid,))],
            "posts": posts.list_posts(db, uid),
            "knowledge": editorial.list_knowledge(db, user),
            "keywords": (db.one("SELECT keywords FROM engagement WHERE user_id=?", (uid,)) or {}).get("keywords", ""),
            "languages": editorial.LANGUAGES,
            "ai": state.ai.configured(),
            "avatar": bool(db.one("SELECT 1 AS x FROM linkedin_avatars WHERE user_id=?", (uid,))),
        }

    @app.post("/api/linkedin/connect")
    def linkedin_connect(user=Depends(linkedin_user)):
        return {"url": li.start(db, user["id"], settings)}

    @app.get(li.CALLBACK_PATH)
    def linkedin_callback(request: Request):
        ok = li.finish(db, settings, request.query_params.get("state", ""), request.query_params.get("code", ""))
        return RedirectResponse("/#linkedin/profil?verbindung=" + ("ok" if ok else "fehler"), status_code=303)

    @app.post("/api/linkedin/disconnect")
    def linkedin_disconnect(user=Depends(linkedin_user)):
        li.disconnect(db, user["id"])
        return {"ok": True}

    @app.post("/api/linkedin/refresh-profile")
    def linkedin_refresh(user=Depends(linkedin_user)):
        try:
            return li.refresh_profile(db, user["id"], settings)
        except li.ReconnectNeeded as e:
            raise HTTPException(400, str(e)) from None
        except Exception:
            raise HTTPException(502, "LinkedIn-Profildaten konnten nicht geladen werden. Bitte neu verbinden.") from None

    @app.get("/api/linkedin/avatar")
    def linkedin_avatar(user=Depends(linkedin_user)):
        row = db.one("SELECT mime, content FROM linkedin_avatars WHERE user_id=?", (user["id"],))
        if not row:
            raise HTTPException(404, "Kein Profilbild.")
        return Response(row["content"], media_type=row["mime"], headers={"Cache-Control": "private, max-age=3600"})

    @app.put("/api/linkedin/brand")
    def linkedin_brand(body: dict, user=Depends(linkedin_user)):
        return editorial.save_brand(db, user["id"], body)

    async def read_body(request: Request, limit: int) -> bytes:
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > limit:
            raise HTTPException(413, "Die Datei ist zu groß.")
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > limit:
                raise HTTPException(413, "Die Datei ist zu groß.")
        return bytes(data)

    @app.post("/api/linkedin/photos")
    async def add_brand_photo(request: Request, user=Depends(linkedin_user)):
        mime = request.headers.get("content-type", "").split(";")[0]
        raw = await read_body(request, 5 * 1024 * 1024)
        signatures = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
        if mime not in signatures or not raw.startswith(signatures[mime]):
            raise HTTPException(400, "Bitte ein JPG oder PNG bis 5 MB wählen.")
        import uuid
        with db.tx() as conn:
            if conn.execute("SELECT COUNT(*) FROM brand_photos WHERE user_id=?", (user["id"],)).fetchone()[0] >= 6:
                raise HTTPException(400, "Höchstens sechs Referenzbilder.")
            photo_id = uuid.uuid4().hex
            conn.execute("INSERT INTO brand_photos VALUES (?,?,?,?)", (photo_id, user["id"], mime, raw))
        return {"id": photo_id}

    @app.get("/api/linkedin/photos/{photo_id}")
    def brand_photo(photo_id: str, user=Depends(linkedin_user)):
        row = db.one("SELECT mime, content FROM brand_photos WHERE id=? AND user_id=?", (photo_id, user["id"]))
        if not row:
            raise HTTPException(404, "Bild nicht gefunden.")
        return Response(row["content"], media_type=row["mime"], headers={"Cache-Control": "private, no-store"})

    @app.delete("/api/linkedin/photos/{photo_id}")
    def delete_brand_photo(photo_id: str, user=Depends(linkedin_user)):
        with db.tx() as conn:
            conn.execute("DELETE FROM brand_photos WHERE id=? AND user_id=?", (photo_id, user["id"]))
        return {"ok": True}

    # posts
    @app.post("/api/linkedin/posts")
    def create_post(body: dict, user=Depends(linkedin_user)):
        return {"id": posts.save(db, settings, user["id"], body)}

    @app.put("/api/linkedin/posts/{post_id}")
    def update_post(post_id: int, body: dict, user=Depends(linkedin_user)):
        return {"id": posts.save(db, settings, user["id"], body, post_id)}

    @app.delete("/api/linkedin/posts/{post_id}")
    def delete_post(post_id: int, user=Depends(linkedin_user)):
        posts.delete(db, user["id"], post_id)
        return {"ok": True}

    @app.post("/api/linkedin/posts/{post_id}/publish-now")
    def publish_now(post_id: int, user=Depends(linkedin_user)):
        posts.publish_now(db, settings, user["id"], post_id)
        state.background("linkedin-publish", publish_due)
        return {"queued": True}

    @app.post("/api/linkedin/posts/{post_id}/media")
    async def upload_media(post_id: int, request: Request, user=Depends(linkedin_user)):
        from urllib.parse import unquote
        raw = await read_body(request, posts.MEDIA_LIMIT)
        mime = request.headers.get("content-type", "").split(";")[0]
        name = unquote(request.headers.get("x-file-name", ""))
        return {"id": posts.add_media(db, user["id"], post_id, raw, mime, name)}

    @app.get("/api/linkedin/posts/{post_id}/media/{media_id}")
    def get_media(post_id: int, media_id: str, vorschau: int = 0, user=Depends(linkedin_user)):
        content, mime, name = posts.get_media(db, user["id"], post_id, media_id, bool(vorschau))
        disposition = "inline" if mime.startswith("image/") else "attachment"
        return Response(content, media_type=mime, headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{urlquote(name, safe='')}",
            "Cache-Control": "private, no-store"})

    @app.delete("/api/linkedin/posts/{post_id}/media/{media_id}")
    def delete_media(post_id: int, media_id: str, user=Depends(linkedin_user)):
        posts.remove_media(db, user["id"], post_id, media_id)
        return {"ok": True}

    # knowledge (shared)
    @app.post("/api/linkedin/knowledge")
    def add_knowledge(body: dict, user=Depends(linkedin_user)):
        return {"id": editorial.save_knowledge(db, user, body)}

    @app.put("/api/linkedin/knowledge/{item_id}")
    def edit_knowledge(item_id: int, body: dict, user=Depends(linkedin_user)):
        return {"id": editorial.save_knowledge(db, user, body, item_id)}

    @app.delete("/api/linkedin/knowledge/{item_id}")
    def remove_knowledge(item_id: int, user=Depends(linkedin_user)):
        editorial.delete_knowledge(db, user, item_id)
        return {"ok": True}

    class Keywords(BaseModel):
        keywords: str

    @app.put("/api/linkedin/keywords")
    def save_keywords(body: Keywords, user=Depends(linkedin_user)):
        with db.tx() as conn:
            conn.execute("INSERT INTO engagement VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET keywords=excluded.keywords",
                         (user["id"], body.keywords.strip()[:500]))
        return {"ok": True}

    # Claude helpers
    class AIRequest(BaseModel):
        text: str = ""
        knowledge_id: int | None = None
        language: str = ""
        project_id: int | None = None
        source: str = ""

    @app.post("/api/linkedin/ai/{action}")
    def linkedin_ai(action: str, body: AIRequest, user=Depends(linkedin_user)):
        need_ai()
        if action == "redaktion":
            return editorial.compose(db, state.ai, user, body.text[:12000], body.knowledge_id)
        if action == "frage":
            return editorial.ask(db, state.ai, user, body.text[:4000], body.language)
        if action == "profilcheck":
            return editorial.profile_check(db, state.ai, user, body.text[:6000])
        if action == "aktion":
            return editorial.engagement(db, state.ai, user, body.text[:8000])
        if action == "kontakt" and body.project_id:
            project = visible_project(body.project_id, user)
            return editorial.project_outreach(db, state.ai, user, body.project_id, include_contacts=can_work(user, project))
        if action == "wissen-import":
            return editorial.knowledge_import(db, state.ai, user, body.source[:1000], body.language)
        raise HTTPException(404, "Unbekannte Funktion.")

    def publish_due():
        for post in posts.due(db):
            posts.process(db, settings, post)

    def periodic():
        publish_due()
        notify.deliver(db, settings)  # retries of system mails

    state.publish_due = periodic
    posts.recover_interrupted(db)

    # --- COURT-MEMBER -------------------------------------------------------
    def localize_fields(user, pairs) -> bool:
        """Show user-written texts (court descriptions, requests) in the reader's language."""
        lang = user.get("language") or "de"
        texts = [obj[key] for obj, key in pairs if translate._worth(obj.get(key))]
        cache = translate.lookup(db, texts, lang)
        for obj, key in pairs:
            if obj.get(key) in cache:
                obj[key] = cache[obj[key]]
        return start_translation(lang, sorted({t for t in texts if t not in cache}))

    court.mount(app, db, settings, state, current, owner, read_body, localize_fields)

    # --- static UI --------------------------------------------------------
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app
