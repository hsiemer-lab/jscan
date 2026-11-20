"""Queue and deliver project and CRM reminders independently of browser sessions."""
from datetime import datetime
from email.message import EmailMessage
import json
import logging
import smtplib
from time import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from hallenradar_sharepoint import latest_projects
from web.auth import Accounts, WORKSPACES
from web import notifications


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS radar_mail_cursor (
        workspace TEXT PRIMARY KEY, sequence INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS radar_reminders (
        workspace TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, event TEXT NOT NULL, projects TEXT NOT NULL,
        next_attempt INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
        sent INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (workspace, user_id, kind, event))""")


def current_followups(records, admin):
    owners = {identifier: lead.get("ownerId", admin) for identifier, lead in latest_projects(records, "lead").items()}
    latest = {}
    for sequence, activity in records.values():
        identifier = activity.get("projectId")
        if activity["type"] != "activity" or identifier not in owners or activity["kind"] == "note":
            continue
        order = (activity.get("recorded", ""), sequence)
        if identifier not in latest or order > latest[identifier][0]:
            latest[identifier] = order, activity
    today = datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()
    return {identifier: (owners[identifier], activity["eventId"])
            for identifier, (_, activity) in latest.items()
            if activity["kind"] in {"sent", "rescheduled"} and activity["detail"] <= today}


def collect(store, cloud_factory):
    with store.connect() as db:
        initialize(db)
        users = {row["id"]: Accounts.workspaces(row) for row in db.execute("SELECT * FROM users WHERE status='approved'")}
        admin = next((row[0] for row in db.execute("SELECT id FROM users WHERE role='admin'")), None)
    for workspace in WORKSPACES:
        records = cloud_factory(workspace).records()
        followups = current_followups(records, admin)
        first_seen = {}
        for seq, item in records.values():
            if item["type"] == "radar":
                identifier = item["projectId"]
                first_seen[identifier] = min(first_seen.get(identifier, seq), seq)
        highest = max(first_seen.values(), default=0)
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("SELECT sequence FROM radar_mail_cursor WHERE workspace=?", (workspace,)).fetchone()
            if not cursor or highest > cursor[0]:
                if cursor:
                    projects = sorted(identifier for identifier, first in first_seen.items() if first > cursor[0])
                    db.executemany("""INSERT OR IGNORE INTO radar_reminders
                        (workspace,user_id,kind,event,projects) VALUES (?,?,'radar',?,?)""",
                        ((workspace, owner, str(highest), json.dumps(projects)) for owner, access in users.items()
                         if workspace in access))
                db.execute("""INSERT INTO radar_mail_cursor VALUES (?,?) ON CONFLICT(workspace)
                              DO UPDATE SET sequence=excluded.sequence""", (workspace, highest))
            db.executemany("""INSERT OR IGNORE INTO radar_reminders
                (workspace,user_id,kind,event,projects) VALUES (?,?,'followup',?,?)""",
                ((workspace, owner, event, json.dumps([identifier])) for identifier, (owner, event) in followups.items()
                 if workspace in users.get(owner, ())))


def message(row, projects, env):
    def text(key):
        return notifications.translations()[key].get(row["language"], key)
    followup = row["kind"] == "followup"
    workspace = "DACH" if row["workspace"] == "dach" else text("EMEA & Afrika")
    msg = EmailMessage()
    msg["From"] = env.get("SMTP_FROM") or env["SMTP_USER"]
    msg["To"] = row["email"]
    subject = "Zeit zum Nachfassen in JSCAN" if followup else "Neue Projekte in JSCAN"
    msg["Subject"] = f"{text(subject)} · {workspace}"
    intro = ("bei diesem Projekt steht deine Wiedervorlage an. Schau kurz in den Verlauf und nimm den Kontakt wieder auf, sobald es für dich passt."
             if followup else
             "in deinem Bereich gibt es neue Projekte. Schau rein und übernimm die Vorhaben, bei denen du als Nächstes aktiv werden möchtest.")
    action = "Mein CRM öffnen" if followup else "Radar öffnen"
    url = env["HALLENRADAR_WEB_ORIGIN"].rstrip("/") + "/?" + urlencode({
        "workspace": row["workspace"], "view": "crm" if followup else "radar", "lang": row["language"],
    })
    titles = "\n".join("- " + title for title in projects[:10])
    if len(projects) > 10:
        titles += "\n" + text("Weitere Projekte findest du im Radar.")
    msg.set_content(text("Hallo {name},").format(name=row["name"]) + "\n\n" + text(intro) +
                    f"\n\n{titles}\n\n{text(action)}\n{url}\n\n{text('Viele Grüße')}\nJSCAN")
    return msg


def deliver(store, cloud_factory, env):
    with store.connect() as db:
        rows = db.execute("""SELECT r.*,u.name,u.email,u.language,u.status,u.role,u.workspaces
            FROM radar_reminders r JOIN users u ON u.id=r.user_id
            WHERE r.sent=0 AND r.next_attempt<=? ORDER BY r.next_attempt LIMIT 60""", (int(time()),)).fetchall()
        admin = next((row[0] for row in db.execute("SELECT id FROM users WHERE role='admin'")), None)
    snapshots = {}
    for row in rows:
        workspace = row["workspace"]
        where = (workspace, row["user_id"], row["kind"], row["event"])
        if workspace not in snapshots:
            records = cloud_factory(workspace).records()
            snapshots[workspace] = (latest_projects(records, "radar"), latest_projects(records, "lead"),
                                    current_followups(records, admin))
        radar, leads, followups = snapshots[workspace]
        identifiers = json.loads(row["projects"])
        entries = radar if row["kind"] == "radar" else {**leads, **radar}
        titles = [entries[identifier]["project"].get("titel") or identifier for identifier in identifiers
                  if identifier in entries and (row["kind"] == "radar" or
                      followups.get(identifier) == (row["user_id"], row["event"]))]
        try:
            if titles and row["status"] == "approved" and workspace in Accounts.workspaces(row):
                notifications.send(message(row, titles, env), env)
        except (OSError, smtplib.SMTPException, ValueError) as error:
            logging.getLogger(__name__).warning("JSCAN reminder delivery failed (%s)", type(error).__name__)
            delay = min(3600, 60 * 2 ** min(row["attempts"], 6))
            with store.connect() as db:
                db.execute("""UPDATE radar_reminders SET attempts=attempts+1,next_attempt=?
                              WHERE workspace=? AND user_id=? AND kind=? AND event=?""", (int(time()) + delay, *where))
        else:
            with store.connect() as db:
                db.execute("""UPDATE radar_reminders SET sent=1 WHERE workspace=? AND user_id=? AND kind=? AND event=?""", where)
