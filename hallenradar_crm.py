"""Local CRM persistence for the Hallenradar project list."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4, uuid5


DB_NAME = "crm.sqlite3"
DEFAULT_FOLLOWUP_DAYS = 7
EVENT_NAMESPACE = UUID("831d9322-b65a-44dc-830d-b04032e4b578")
ACTIVITY_STATUS = {"sent": "waiting", "rescheduled": "waiting", "replied": "replied", "closed": "closed"}


def read_projects(path, app):
    try:
        state = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    projects = state.get("projects") if isinstance(state, dict) else None
    if not isinstance(projects, dict):
        raise ValueError("bestand.json: projects")
    result = {}
    for identity, original in projects.items():
        if not isinstance(original, dict):
            raise ValueError(f"bestand.json: {identity}")
        project = app.project_details(identity, original)
        identifier = project["projekt_id"] or app.project_id(identity)
        result[identifier] = {**project, "projekt_id": identifier}
    return result


def followup_status(due, status, today):
    if due and due <= today.isoformat():
        return "overdue" if due < today.isoformat() else "due"
    return status


class CRM:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The database contains contact information and private notes.
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS leads (
                    id TEXT PRIMARY KEY, project TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new', due TEXT
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS activities (
                    id INTEGER PRIMARY KEY, lead_id TEXT NOT NULL REFERENCES leads(id),
                    recorded TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(activities)")}
            if "event_id" not in columns:
                db.execute("ALTER TABLE activities ADD COLUMN event_id TEXT")
                for row in db.execute("SELECT * FROM activities").fetchall():
                    stable = json.dumps([row[key] for key in ("id", "lead_id", "recorded", "kind", "detail")])
                    db.execute("UPDATE activities SET event_id = ? WHERE id = ?", (str(uuid5(EVENT_NAMESPACE, stable)), row["id"]))
            if "sync_sequence" not in columns:
                db.execute("ALTER TABLE activities ADD COLUMN sync_sequence INTEGER")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS activity_event ON activities(event_id)")
            db.execute("CREATE TABLE IF NOT EXISTS sharepoint_versions (id TEXT PRIMARY KEY, sync_key TEXT NOT NULL)")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def import_projects(self, projects):
        records = [(identifier, json.dumps(project, ensure_ascii=False)) for identifier, project in projects.items()]
        with self.connect() as db:
            db.executemany("""
                INSERT INTO leads (id, project) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET project = excluded.project
                WHERE leads.project != excluded.project
            """, records)

    def refresh_projects(self, projects):
        with self.connect() as db:
            db.executemany("UPDATE leads SET project = ? WHERE id = ? AND project != ?", (
                (snapshot, identifier, snapshot)
                for identifier, project in projects.items()
                for snapshot in (json.dumps(project, ensure_ascii=False),)
            ))

    def leads(self):
        with self.connect() as db:
            return {
                row["id"]: (json.loads(row["project"]), row["status"], row["due"])
                for row in db.execute("SELECT * FROM leads")
            }

    def due_counts(self, today):
        with self.connect() as db:
            overdue, due = db.execute(
                "SELECT COUNT(CASE WHEN due < ? THEN 1 END), COUNT(CASE WHEN due = ? THEN 1 END) FROM leads",
                (today.isoformat(), today.isoformat()),
            ).fetchone()
        return due, overdue

    def history(self, identifier):
        with self.connect() as db:
            return db.execute(
                """SELECT recorded, kind, detail FROM activities WHERE lead_id = ?
                ORDER BY julianday(recorded) DESC, sync_sequence IS NULL DESC, sync_sequence DESC, id DESC""",
                (identifier,),
            ).fetchall()

    def record(self, identifier, kind, *, detail="", due=None, now=None):
        now = now or datetime.now().astimezone()
        if kind == "sent" and due is None:
            due = now.date() + timedelta(days=DEFAULT_FOLLOWUP_DAYS)
        if kind in {"sent", "rescheduled"} and (due is None or due < now.date()):
            raise ValueError("Follow-up date must be today or later")
        if kind in {"sent", "rescheduled"}:
            detail = due.isoformat()
        with self.connect() as db:
            if kind != "note":
                db.execute(
                    "UPDATE leads SET status = ?, due = ? WHERE id = ?",
                    (ACTIVITY_STATUS[kind], due.isoformat() if due else None, identifier),
                )
            db.execute(
                "INSERT INTO activities (lead_id, recorded, kind, detail, event_id) VALUES (?, ?, ?, ?, ?)",
                (identifier, now.astimezone(timezone.utc).isoformat(timespec="milliseconds"), kind, detail, str(uuid4())),
            )

    def sync_activities(self):
        with self.connect() as db:
            return [{
                "type": "activity", "projectId": row["lead_id"], "eventId": row["event_id"],
                "recorded": row["recorded"], "kind": row["kind"], "detail": row["detail"],
            } for row in db.execute("SELECT * FROM activities")]

    def merge_sync_activities(self, activities):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for sequence, event in activities:
                if event["kind"] not in {*ACTIVITY_STATUS, "note"}:
                    raise ValueError("Unbekannter CRM-Aktivitätstyp.")
                db.execute("""
                    INSERT INTO activities (lead_id, recorded, kind, detail, event_id, sync_sequence)
                    VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(event_id) DO UPDATE SET sync_sequence = excluded.sync_sequence
                """, (event["projectId"], event["recorded"], event["kind"], event["detail"], event["eventId"], sequence))
            # Notes are additive. The newest status event determines the current reminder.
            for row in db.execute("""
                SELECT lead_id, kind, detail FROM (
                    SELECT lead_id, kind, detail, ROW_NUMBER() OVER (
                        PARTITION BY lead_id ORDER BY julianday(recorded) DESC,
                        sync_sequence IS NULL DESC, sync_sequence DESC, id DESC
                    ) AS position FROM activities WHERE kind <> 'note'
                ) WHERE position = 1
            """).fetchall():
                kind = row["kind"]
                due = row["detail"] if kind in {"sent", "rescheduled"} else None
                db.execute("UPDATE leads SET status = ?, due = ? WHERE id = ?",
                           (ACTIVITY_STATUS[kind], due, row["lead_id"]))

    def last_sync_key(self, identifier):
        with self.connect() as db:
            row = db.execute("SELECT sync_key FROM sharepoint_versions WHERE id = ?", (identifier,)).fetchone()
        return row["sync_key"] if row else None

    def save_sync_keys(self, versions):
        with self.connect() as db:
            db.executemany("INSERT OR REPLACE INTO sharepoint_versions VALUES (?, ?)", versions.items())
