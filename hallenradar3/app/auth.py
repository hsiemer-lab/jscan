"""Accounts, roles, sessions and invitations."""
import hashlib
import hmac
import re
import secrets

from .db import Database, now
from .regions import LANGUAGES, REGIONS, parse_regions

ROLES = ("inhaber", "kollege", "kunde")
SESSION_SECONDS = 14 * 24 * 3600
INVITE_SECONDS = 72 * 3600
RESET_SECONDS = 3600
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 12


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _check_password(password: str):
    if len(password) < MIN_PASSWORD:
        raise AuthError(400, f"Das Passwort braucht mindestens {MIN_PASSWORD} Zeichen.")


def _clean_regions(regions) -> str:
    values = regions if isinstance(regions, list) else str(regions or "").split(",")
    return ",".join(r for r in REGIONS if r in values)


def create_user(db: Database, email: str, name: str, role: str, password: str | None = None,
                regions="", language: str = "de") -> int:
    email = email.strip().lower()
    name = " ".join(name.split())[:120]  # one line: names also go into mail subjects
    if not EMAIL.match(email) or len(email) > 254:
        raise AuthError(400, "Bitte eine gültige E-Mail-Adresse angeben.")
    if not name:
        raise AuthError(400, "Bitte einen Namen angeben.")
    if role not in ROLES:
        raise AuthError(400, "Unbekannte Rolle.")
    if language not in LANGUAGES:
        raise AuthError(400, "Unbekannte Sprache.")
    region_list = ",".join(REGIONS) if role == "inhaber" else _clean_regions(regions)
    if not region_list:
        raise AuthError(400, "Bitte eine Region wählen.")
    salt = pw = None
    if password is not None:
        _check_password(password)
        salt = secrets.token_bytes(16)
        pw = _hash_password(password, salt)
    with db.tx() as conn:
        if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise AuthError(409, "Diese E-Mail-Adresse ist bereits vergeben.")
        if role == "inhaber" and conn.execute("SELECT 1 FROM users WHERE role='inhaber'").fetchone():
            raise AuthError(409, "Es gibt bereits einen Inhaber.")
        cur = conn.execute(
            "INSERT INTO users (email, name, role, salt, pw_hash, regions, assistant, language, created) VALUES (?,?,?,?,?,?,?,?,?)",
            (email, name, role, salt, pw, region_list, int(role == "inhaber"), language, now()))
        return cur.lastrowid


def register(db: Database, email: str, name: str, password: str, client: str, region: str = "", language: str = "de") -> int | None:
    """Self-registration as colleague; the account stays locked until the owner approves it.

    Returns the new user id, or None when the address is already known (the caller shows the
    same message either way, so registration does not reveal which addresses exist)."""
    _check_password(password)
    if region not in REGIONS:
        raise AuthError(400, "Bitte eine Region wählen.")
    if language not in LANGUAGES:
        raise AuthError(400, "Unbekannte Sprache.")
    bucket = f"register|{client}"
    with db.tx() as conn:
        limit = conn.execute("SELECT attempts, until FROM login_limits WHERE bucket=?", (bucket,)).fetchone()
        attempts = (limit["attempts"] if limit and limit["until"] > now() else 0) + 1
        if attempts > 5:
            raise AuthError(429, "Zu viele Registrierungen. Bitte später erneut versuchen.")
        conn.execute("INSERT OR REPLACE INTO login_limits VALUES (?,?,?)", (bucket, attempts, now() + 3600))
    if db.one("SELECT 1 AS x FROM users WHERE email=?", (email.strip().lower(),)):
        return None
    user_id = create_user(db, email, name, "kollege", password, region, language)
    with db.tx() as conn:
        conn.execute("UPDATE users SET approved=0 WHERE id=?", (user_id,))
    return user_id


def update_user(db: Database, user_id: int, regions=None, assistant=None, language=None, court_buddy=None, alerts_admin=None,
                linkedin=None):
    with db.tx() as conn:
        user = conn.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            raise AuthError(404, "Konto nicht gefunden.")
        if regions is not None and user["role"] != "inhaber":
            cleaned = _clean_regions(regions)
            if not cleaned:
                raise AuthError(400, "Bitte mindestens eine Region wählen.")
            conn.execute("UPDATE users SET regions=? WHERE id=?", (cleaned, user_id))
        if assistant is not None and user["role"] == "kollege":
            conn.execute("UPDATE users SET assistant=? WHERE id=?", (int(bool(assistant)), user_id))
        if court_buddy is not None and user["role"] == "kollege":
            conn.execute("UPDATE users SET court_buddy=? WHERE id=?", (int(bool(court_buddy)), user_id))
            if not court_buddy:  # their Court Members fall back to the owner until someone else takes them
                conn.execute("UPDATE court_members SET buddy_id=NULL WHERE buddy_id=?", (user_id,))
        if alerts_admin is not None and user["role"] == "kollege":
            conn.execute("UPDATE users SET alerts_admin=? WHERE id=?", (int(bool(alerts_admin)), user_id))
        if linkedin is not None and user["role"] == "kollege":
            conn.execute("UPDATE users SET linkedin=? WHERE id=?", (int(bool(linkedin)), user_id))
        if language is not None:
            if language not in LANGUAGES:
                raise AuthError(400, "Unbekannte Sprache.")
            conn.execute("UPDATE users SET language=? WHERE id=?", (language, user_id))


def approve(db: Database, user_id: int) -> dict:
    with db.tx() as conn:
        user = conn.execute("SELECT id, email, name, approved, language FROM users WHERE id=? AND role!='inhaber'", (user_id,)).fetchone()
        if not user:
            raise AuthError(404, "Konto nicht gefunden.")
        conn.execute("UPDATE users SET approved=1, active=1 WHERE id=?", (user_id,))
    return dict(user)


def reject(db: Database, user_id: int) -> dict:
    with db.tx() as conn:
        user = conn.execute("SELECT id, email, name FROM users WHERE id=? AND approved=0", (user_id,)).fetchone()
        if not user:
            raise AuthError(404, "Keine offene Registrierung gefunden.")
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    return dict(user)


def create_invite(db: Database, user_id: int, seconds: int = INVITE_SECONDS) -> str:
    """One-time link to set a password: invitation, owner's reset link or "forgot password" mail."""
    token = secrets.token_urlsafe(32)
    with db.tx() as conn:
        conn.execute("DELETE FROM invites WHERE user_id=?", (user_id,))
        conn.execute("INSERT INTO invites VALUES (?,?,?)", (_token_hash(token), user_id, now() + seconds))
    return token


def request_reset(db: Database, email: str, client: str) -> tuple[dict, str] | None:
    """Reset token for an active, approved account, or None. Callers answer the same either way,
    so the form does not reveal which addresses have an account."""
    email = (email or "").strip().lower()
    with db.tx() as conn:
        for bucket, limit_count in ((f"reset|{client}", 10), (f"reset|{email}", 3)):
            limit = conn.execute("SELECT attempts, until FROM login_limits WHERE bucket=?", (bucket,)).fetchone()
            attempts = (limit["attempts"] if limit and limit["until"] > now() else 0) + 1
            if attempts > limit_count:
                raise AuthError(429, "Zu viele Anfragen. Bitte später erneut versuchen.")
            conn.execute("INSERT OR REPLACE INTO login_limits VALUES (?,?,?)",
                         (bucket, attempts, limit["until"] if limit and limit["until"] > now() else now() + 3600))
    user = db.one("SELECT id, email, name, language, role FROM users WHERE email=? AND active=1 AND approved=1", (email,))
    if not user:
        return None
    return user, create_invite(db, user["id"], RESET_SECONDS)


def change_password(db: Database, user_id: int, current: str, new: str):
    _check_password(new)
    with db.tx() as conn:
        user = conn.execute("SELECT salt, pw_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if not user or not user["pw_hash"] or not hmac.compare_digest(_hash_password(current or "", user["salt"]), user["pw_hash"]):
            raise AuthError(400, "Das aktuelle Passwort stimmt nicht.")
        salt = secrets.token_bytes(16)
        conn.execute("UPDATE users SET salt=?, pw_hash=? WHERE id=?", (salt, _hash_password(new, salt), user_id))


def accept_invite(db: Database, token: str, password: str) -> int:
    _check_password(password)
    with db.tx() as conn:
        row = conn.execute("SELECT user_id, expires FROM invites WHERE token_hash=?", (_token_hash(token),)).fetchone()
        if not row or row["expires"] < now():
            raise AuthError(400, "Der Link ist ungültig oder abgelaufen.")
        salt = secrets.token_bytes(16)
        conn.execute("UPDATE users SET salt=?, pw_hash=?, active=1 WHERE id=?",
                     (salt, _hash_password(password, salt), row["user_id"]))
        conn.execute("DELETE FROM invites WHERE user_id=?", (row["user_id"],))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
        return row["user_id"]


def login(db: Database, email: str, password: str, client: str) -> str:
    email = (email or "").strip().lower()
    bucket = f"{client}|{email}"
    with db.tx() as conn:
        limit = conn.execute("SELECT attempts, until FROM login_limits WHERE bucket=?", (bucket,)).fetchone()
        if limit and limit["attempts"] >= 5 and limit["until"] > now():
            raise AuthError(429, "Zu viele Versuche. Bitte in 15 Minuten erneut versuchen.")
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        dummy_salt = b"0" * 16
        candidate = _hash_password(password or "", user["salt"] if user and user["salt"] else dummy_salt)
        ok = bool(user and user["pw_hash"] and user["active"] and hmac.compare_digest(candidate, user["pw_hash"]))
        if ok and not user["approved"]:
            raise AuthError(403, "Dein Konto wartet noch auf die Freigabe. Du bekommst eine E-Mail, sobald es freigegeben ist.")
        if not ok:
            attempts = (limit["attempts"] if limit and limit["until"] > now() else 0) + 1
            conn.execute("INSERT OR REPLACE INTO login_limits VALUES (?,?,?)", (bucket, attempts, now() + 900))
    if not ok:
        raise AuthError(401, "E-Mail-Adresse oder Passwort ist falsch.")
    token = secrets.token_urlsafe(32)
    with db.tx() as conn:
        conn.execute("DELETE FROM login_limits WHERE bucket=?", (bucket,))
        conn.execute("DELETE FROM sessions WHERE expires<?", (now(),))
        conn.execute("INSERT INTO sessions VALUES (?,?,?)", (_token_hash(token), user["id"], now() + SESSION_SECONDS))
    return token


def logout(db: Database, token: str):
    with db.tx() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))


def session_user(db: Database, token: str | None) -> dict | None:
    if not token:
        return None
    return db.one(
        "SELECT u.id, u.email, u.name, u.role, u.regions, u.assistant, u.language, u.court_buddy, u.weekly_mail, u.mail_segments, u.alerts_admin, u.linkedin FROM sessions s JOIN users u ON u.id=s.user_id "
        "WHERE s.token_hash=? AND s.expires>? AND u.active=1 AND u.approved=1", (_token_hash(token), now()))


def list_users(db: Database):
    return db.all(
        "SELECT u.id, u.email, u.name, u.role, u.active, u.approved, u.regions, u.assistant, u.court_buddy, u.alerts_admin, u.linkedin, u.language, u.created, (u.pw_hash IS NOT NULL) AS activated, "
        "EXISTS(SELECT 1 FROM invites i WHERE i.user_id=u.id AND i.expires>?) AS invite_open "
        "FROM users u ORDER BY u.approved, u.role, u.name", (now(),))


def delete_user(db: Database, user_id: int, confirm_name: str):
    """Delete a colleague (not the owner, not Court Members: those are handled in COURT-MEMBER)."""
    with db.tx() as conn:
        user = conn.execute("SELECT name, role FROM users WHERE id=?", (user_id,)).fetchone()
        if not user or user["role"] != "kollege":
            raise AuthError(404, "Konto nicht gefunden.")
        if confirm_name.strip() != user["name"]:
            raise AuthError(400, "Der Name stimmt nicht überein. Es wurde nichts gelöscht.")
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))  # projects, notes and drafts are kept (SET NULL)


def set_active(db: Database, user_id: int, active: bool):
    with db.tx() as conn:
        user = conn.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            raise AuthError(404, "Konto nicht gefunden.")
        if user["role"] == "inhaber":
            raise AuthError(400, "Das Inhaberkonto kann nicht gesperrt werden.")
        conn.execute("UPDATE users SET active=? WHERE id=?", (int(active), user_id))
        if not active:
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
