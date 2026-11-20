"""Personal editorial plan: posts, attachments and scheduled publishing."""
from io import BytesIO
import logging
import time
import uuid

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from ..config import Settings
from ..db import Database, now
from . import client as linkedin

log = logging.getLogger(__name__)
STAGES = ("idee", "schreiben", "eingeplant", "archiv")
MAX_TEXT = 3000
MEDIA_LIMIT = 25 * 1024 * 1024
LOCKED = ("sending", "unknown", "published")

try:  # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener(thumbnails=False)
except ImportError:
    pass


class PostError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _own(db: Database, post_id: int, user_id: int) -> dict:
    post = db.one("SELECT * FROM posts WHERE id=? AND owner=?", (post_id, user_id))
    if not post:
        raise PostError(404, "Beitrag nicht gefunden.")
    return post


def media_list(db: Database, post_id: int) -> list[dict]:
    rows = db.all("SELECT id, name, mime FROM post_media WHERE post_id=? ORDER BY seq", (post_id,))
    for r in rows:
        r["url"] = f"/api/linkedin/posts/{post_id}/media/{r['id']}"
        r["preview"] = r["url"] + "?vorschau=1" if r["mime"].startswith("image/") else ""
    return rows


def list_posts(db: Database, user_id: int) -> list[dict]:
    posts = db.all("SELECT * FROM posts WHERE owner=? ORDER BY COALESCE(scheduled_at, updated) DESC", (user_id,))
    for p in posts:
        p["media"] = media_list(db, p["id"])
    return posts


def save(db: Database, settings: Settings, user_id: int, body: dict, post_id: int | None = None) -> int:
    title = str(body.get("title", "")).strip()[:200]
    text = str(body.get("text", ""))[:12000]
    stage = body.get("stage", "idee")
    scheduled_at = body.get("scheduled_at")
    if not title:
        raise PostError(400, "Bitte einen Titel angeben.")
    if stage not in STAGES or stage == "archiv":
        raise PostError(400, "Ungültiger Status.")
    publish_as = None
    if stage == "eingeplant":
        if type(scheduled_at) is not int or scheduled_at <= time.time():
            raise PostError(400, "Bitte einen Veröffentlichungstermin in der Zukunft wählen.")
        _check_publishable(db, settings, user_id, text)
        publish_as = linkedin.connection(db, user_id)["sub"]
    else:
        scheduled_at = None
    ts = now()
    with db.tx() as conn:
        if post_id is not None:
            post = _own(db, post_id, user_id)
            if post["publish_status"] in LOCKED:
                raise PostError(409, "Dieser Beitrag ist schon bei LinkedIn – bitte dort prüfen.")
            conn.execute("UPDATE posts SET title=?, text=?, stage=?, scheduled_at=?, publish_as=?, publish_status='', updated=? WHERE id=?",
                         (title, text, stage, scheduled_at, publish_as, ts, post_id))
            return post_id
        return conn.execute(
            "INSERT INTO posts (owner, title, text, stage, scheduled_at, publish_as, created, updated) VALUES (?,?,?,?,?,?,?,?)",
            (user_id, title, text, stage, scheduled_at, publish_as, ts, ts)).lastrowid


def _check_publishable(db, settings, user_id, text):
    if not linkedin.status(db, user_id, settings)["ready"]:
        raise PostError(400, "Bitte zuerst unter Profil das LinkedIn-Konto verbinden.")
    if not text.strip():
        raise PostError(400, "Der Beitrag hat noch keinen Text.")
    if len(text) > MAX_TEXT:
        raise PostError(400, f"LinkedIn erlaubt höchstens {MAX_TEXT:,} Zeichen.".replace(",", "."))


def publish_now(db: Database, settings: Settings, user_id: int, post_id: int):
    post = _own(db, post_id, user_id)
    if post["publish_status"] in LOCKED:
        raise PostError(409, "Dieser Beitrag ist schon bei LinkedIn – bitte dort prüfen.")
    _check_publishable(db, settings, user_id, post["text"])
    with db.tx() as conn:
        conn.execute("UPDATE posts SET stage='eingeplant', scheduled_at=?, publish_as=?, publish_status='', updated=? WHERE id=?",
                     (now(), linkedin.connection(db, user_id)["sub"], now(), post_id))


def delete(db: Database, user_id: int, post_id: int):
    post = _own(db, post_id, user_id)
    if post["publish_status"] == "sending":
        raise PostError(409, "Der Beitrag wird gerade veröffentlicht.")
    with db.tx() as conn:
        conn.execute("DELETE FROM posts WHERE id=?", (post_id,))


# --- media -----------------------------------------------------------------
def prepare_image(raw: bytes) -> tuple[bytes, bytes]:
    """JPEG ≤ 4096 px and ≤ 5 MB plus a 360 px preview."""
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.format not in {"JPEG", "MPO", "PNG", "WEBP", "GIF", "HEIF", "HEIC", "AVIF"}:
                raise ValueError("format")
            if source.width * source.height > 50_000_000:
                raise PostError(400, "Das Bild hat mehr als 50 Megapixel. Bitte vorher verkleinern.")
            source.seek(0)
            if source.format in {"JPEG", "MPO"}:
                source.draft("RGB", (4096, 4096))
            source.thumbnail((4096, 4096))
            normalized = ImageOps.exif_transpose(source).convert("RGBA")
        image = Image.new("RGB", normalized.size, "white")
        image.paste(normalized, mask=normalized.getchannel("A"))
        for size, quality in (((4096, 4096), 88), ((4096, 4096), 78), ((2048, 2048), 80)):
            image.thumbnail(size)
            out = BytesIO()
            image.save(out, "JPEG", quality=quality, optimize=True)
            if len(out.getvalue()) <= 5_000_000:
                break
        else:
            raise ValueError("size")
        image.thumbnail((360, 360))
        thumb = BytesIO()
        image.save(thumb, "JPEG", quality=75, optimize=True)
        return out.getvalue(), thumb.getvalue()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise PostError(400, "Das Bild konnte nicht verarbeitet werden. Bitte als JPG oder PNG speichern und erneut versuchen.") from None


def clean_name(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in name if c.isprintable())[:160] or "anhang"


def _pause_if_scheduled(conn, post):
    # Changing media on a scheduled post pauses it until a new schedule is saved.
    if post["stage"] == "eingeplant":
        conn.execute("UPDATE posts SET stage='schreiben', scheduled_at=NULL, publish_as=NULL, publish_status='' WHERE id=?",
                     (post["id"],))


def add_media(db: Database, user_id: int, post_id: int, raw: bytes, mime: str, name: str) -> str:
    post = _own(db, post_id, user_id)
    if post["publish_status"] in LOCKED:
        raise PostError(409, "Dieser Beitrag ist schon bei LinkedIn – bitte dort prüfen.")
    if not raw or len(raw) > MEDIA_LIMIT:
        raise PostError(413, "Die Datei ist leer oder größer als 25 MB.")
    existing = media_list(db, post_id)
    name = clean_name(name)
    thumb = None
    if mime in ("video/mp4", "application/pdf"):
        if existing:
            raise PostError(400, "Video oder PDF nur allein, nicht zusammen mit anderen Dateien.")
        if not (raw[4:8] == b"ftyp" if mime == "video/mp4" else raw.startswith(b"%PDF-")):
            raise PostError(400, "Die Datei passt nicht zum Dateityp.")
    else:
        if len(existing) >= 20:
            raise PostError(400, "Höchstens 20 Bilder pro Beitrag.")
        if any(not m["mime"].startswith("image/") for m in existing):
            raise PostError(400, "Bilder lassen sich nicht mit Video oder PDF kombinieren.")
        raw, thumb = prepare_image(raw)
        mime = "image/jpeg"
        name = name.rsplit(".", 1)[0] + ".jpg"
    media_id = uuid.uuid4().hex
    with db.tx() as conn:
        seq = conn.execute("SELECT COALESCE(MAX(seq),0)+1 FROM post_media WHERE post_id=?", (post_id,)).fetchone()[0]
        conn.execute("INSERT INTO post_media VALUES (?,?,?,?,?,?,?)", (media_id, post_id, seq, name, mime, raw, thumb))
        _pause_if_scheduled(conn, post)
    return media_id


def get_media(db: Database, user_id: int, post_id: int, media_id: str, preview: bool):
    _own(db, post_id, user_id)
    row = db.one("SELECT * FROM post_media WHERE id=? AND post_id=?", (media_id, post_id))
    if not row:
        raise PostError(404, "Datei nicht gefunden.")
    if preview and row["thumbnail"]:
        return row["thumbnail"], "image/jpeg", row["name"]
    return row["content"], row["mime"], row["name"]


def remove_media(db: Database, user_id: int, post_id: int, media_id: str):
    post = _own(db, post_id, user_id)
    if post["publish_status"] in LOCKED:
        raise PostError(409, "Dieser Beitrag ist schon bei LinkedIn – bitte dort prüfen.")
    with db.tx() as conn:
        conn.execute("DELETE FROM post_media WHERE id=? AND post_id=?", (media_id, post_id))
        _pause_if_scheduled(conn, post)


# --- scheduled publishing ----------------------------------------------------
def recover_interrupted(db: Database):
    """A post left in 'sending' after a restart may or may not be on LinkedIn."""
    with db.tx() as conn:
        conn.execute("UPDATE posts SET publish_status='unknown' WHERE publish_status='sending'")


def due(db: Database) -> list[dict]:
    return db.all("SELECT p.* FROM posts p JOIN users u ON u.id=p.owner WHERE p.stage='eingeplant' "
                  "AND p.scheduled_at<=? AND p.publish_status='' AND u.active=1 ORDER BY p.scheduled_at LIMIT 20", (now(),))


def process(db: Database, settings: Settings, post: dict, http: httpx.Client | None = None):
    def mark(**fields):
        with db.tx() as conn:
            sets = ", ".join(f"{k}=?" for k in fields)
            conn.execute(f"UPDATE posts SET {sets}, updated=? WHERE id=?", (*fields.values(), now(), post["id"]))

    with db.tx() as conn:  # claim the post; a parallel run sees it is no longer pending
        claimed = conn.execute("UPDATE posts SET publish_status='sending' WHERE id=? AND publish_status='' AND stage='eingeplant' "
                               "AND updated=?", (post["id"], post["updated"])).rowcount
    if not claimed:
        return
    sent = False
    try:
        with http or httpx.Client(timeout=60, follow_redirects=False) as client:
            credentials = linkedin.fresh_credentials(db, post["owner"], settings, client)
            if credentials["sub"] != post["publish_as"]:
                raise linkedin.ReconnectNeeded("Anderes LinkedIn-Profil verbunden.")
            media = db.all("SELECT name, mime, content FROM post_media WHERE post_id=? ORDER BY seq", (post["id"],))

            def before_post():
                nonlocal sent
                user = db.one("SELECT active FROM users WHERE id=?", (post["owner"],))
                if not user or not user["active"] or linkedin.connection(db, post["owner"]).get("sub") != credentials["sub"]:
                    raise linkedin.ReconnectNeeded("Zugang entzogen.")
                sent = True

            url = linkedin.publish(settings, client, credentials, post["text"], media, before_post)
    except linkedin.ReconnectNeeded:
        mark(publish_status="reconnect")
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        mark(publish_status="reconnect" if code in (401, 403) else "unknown" if sent else "failed")
    except (httpx.HTTPError, linkedin.LinkedInError, KeyError, ValueError):
        log.warning("LinkedIn publishing failed", exc_info=True)
        mark(publish_status="unknown" if sent else "failed")
    else:
        mark(stage="archiv", publish_status="published", published_at=now(), post_url=url)
