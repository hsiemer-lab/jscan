"""LinkedIn authorization and publishing for the personal editorial planner."""
import json
import re
from io import BytesIO
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError
from datetime import datetime, timezone
from secrets import token_urlsafe
from time import time
from urllib.parse import urlencode, urlsplit, quote
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError

from web.auth import AuthError

API = "https://api.linkedin.com"
TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"
MEDIA_LIMIT = 25 * 1024 * 1024


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS linkedin_connection (
        owner INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        data TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS linkedin_avatar (
        owner INTEGER PRIMARY KEY REFERENCES linkedin_connection(owner) ON DELETE CASCADE,
        mime TEXT NOT NULL, content BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS linkedin_state (
        state TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        expires INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS editorial_media (
        draft TEXT PRIMARY KEY REFERENCES editorial(id) ON DELETE CASCADE,
        name TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS editorial_attachments (
        seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
        draft TEXT NOT NULL REFERENCES editorial(id) ON DELETE CASCADE,
        name TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL, thumbnail BLOB)""")
    db.execute("CREATE INDEX IF NOT EXISTS editorial_attachment_draft ON editorial_attachments(draft)")


def configured(env):
    return all(env.get(key) for key in ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "HALLENRADAR_WEB_ORIGIN"))


def redirect_uri(env):
    return env["HALLENRADAR_WEB_ORIGIN"].rstrip("/") + "/api/editorial/linkedin-callback"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def call(url, *, token="", data=None, method=None, headers=None):
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = "Bearer " + token
    if isinstance(data, dict):
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    with build_opener(NoRedirect).open(Request(url, data=data, headers=headers, method=method), timeout=35) as response:
        raw = response.read()
        return raw, response.headers


def token_request(env, **fields):
    raw, _ = call(TOKEN, data=urlencode({
        "client_id": env["LINKEDIN_CLIENT_ID"], "client_secret": env["LINKEDIN_CLIENT_SECRET"], **fields,
    }).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    return json.loads(raw)


def connection(db, owner):
    row = db.execute("SELECT data FROM linkedin_connection WHERE owner=?", (owner,)).fetchone()
    return json.loads(row["data"]) if row else {}


def connection_status(db, owner, env):
    value = connection(db, owner)
    return {"configured": configured(env), "name": value.get("name", ""),
            "ready": configured(env) and (value.get("expires", 0) > time() + 60 or
                                         value.get("refresh_expires", 0) > time() + 60)}


def profile_data(profile):
    return {key: profile[key] for key in ("name", "picture", "locale")
            if isinstance(profile.get(key), str)}


def profile_preview(store, owner, env):
    with store.connect() as db:
        current = connection(db, owner)
    if not current:
        raise AuthError(400, "Verbinde zuerst dein LinkedIn-Profil.")
    updated = current
    try:
        if current["expires"] <= time() + 60 and current.get("refresh_expires", 0) > time() + 60:
            updated = updated_token(current, token_request(env, grant_type="refresh_token", refresh_token=current["refresh"]))
        raw, _ = call(API + "/v2/userinfo", token=updated["token"])
        profile = json.loads(raw)
        if profile["sub"] != current["sub"]:
            raise ValueError
    except (OSError, ValueError, KeyError):
        raise AuthError(502, "LinkedIn-Profildaten konnten nicht geladen werden. Verbinde dein Profil erneut.") from None
    photo = download_avatar(profile.get("picture", ""))
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if connection(db, owner) != current:
            raise AuthError(409, "Die LinkedIn-Verbindung wurde geändert.")
        save_connection(db, owner, {**updated, **dict.fromkeys(("picture", "locale"), ""), **profile_data(profile)})
        if photo:
            save_avatar(db, owner, photo)
        has_photo = has_avatar(db, owner)
    return {**profile_data(profile), "hasPhoto": has_photo,
            "unavailableFields": ["position", "company", "headline", "about"]}


def avatar_url(db, owner):
    return valid_avatar_url(connection(db, owner).get("picture", ""))


def valid_avatar_url(picture):
    if not isinstance(picture, str):
        return ""
    try:
        parsed = urlsplit(picture)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            return ""
        host = parsed.hostname or ""
        if host in ("media.licdn.com", "media.licdn-ei.com"):
            return picture
    except ValueError:
        pass
    return ""


def download_avatar(picture):
    url = valid_avatar_url(picture)
    if url:
        try:
            with build_opener(NoRedirect).open(Request(url), timeout=5) as response:
                mime = response.headers.get_content_type()
                if mime in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
                    content = response.read(2 * 1024 * 1024 + 1)
                    if 0 < len(content) <= 2 * 1024 * 1024:
                        return mime, content
        except OSError:
            pass
    return None


def save_avatar(db, owner, photo):
    db.execute("INSERT INTO linkedin_avatar VALUES (?,?,?) ON CONFLICT(owner) DO UPDATE SET mime=excluded.mime,content=excluded.content",
               (owner, *photo))


def has_avatar(db, owner):
    return bool(db.execute("SELECT 1 FROM linkedin_avatar WHERE owner=?", (owner,)).fetchone() or connection(db, owner))


def avatar(store, owner, env=None):
    with store.connect() as db:
        initialize(db)
        cached = db.execute("SELECT mime,content FROM linkedin_avatar WHERE owner=?", (owner,)).fetchone()
        if cached:
            return cached["content"], cached["mime"], []
        current = connection(db, owner)
    photo = download_avatar(current.get("picture", ""))
    if photo:
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if connection(db, owner) == current:
                save_avatar(db, owner, photo)
                return photo[1], photo[0], []
    if current and env and configured(env):
        try:
            store.limit([("linkedin-avatar:" + str(owner), 2)], duration=600)
            profile_preview(store, owner, env)
            with store.connect() as db:
                cached = db.execute("SELECT mime,content FROM linkedin_avatar WHERE owner=?", (owner,)).fetchone()
                if cached:
                    return cached["content"], cached["mime"], []
        except AuthError:
            pass
    raise AuthError(404, "Eintrag nicht gefunden.")


def connect(store, owner, env):
    if not configured(env):
        raise AuthError(503, "LinkedIn ist noch nicht eingerichtet.")
    state = token_urlsafe(32)
    with store.connect() as db:
        initialize(db)
        db.execute("DELETE FROM linkedin_state WHERE expires<=? OR owner=?", (time(), owner))
        db.execute("INSERT INTO linkedin_state VALUES (?,?,?)", (state, owner, time() + 600))
    return "https://www.linkedin.com/oauth/v2/authorization?" + urlencode({
        "response_type": "code", "client_id": env["LINKEDIN_CLIENT_ID"], "redirect_uri": redirect_uri(env),
        "scope": "openid profile w_member_social", "state": state,
    })


def sync_account_name(db, owner):
    """Use the connected LinkedIn name across all account-backed app views."""
    name = connection(db, owner).get("name", "")
    if isinstance(name, str) and name.strip():
        name = name.strip()[:120]
        db.execute("UPDATE users SET name=? WHERE id=? AND name<>?", (name, owner, name))
        return name
    return ""


def save_connection(db, owner, value):
    db.execute("INSERT INTO linkedin_connection VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET data=excluded.data",
               (owner, json.dumps(value)))
    sync_account_name(db, owner)


def authorize(store, owner, env, query):
    if not configured(env):
        return False
    state, code = (query.get(key, [""])[0] for key in ("state", "code"))
    with store.connect() as db:
        initialize(db)
        claimed = db.execute("DELETE FROM linkedin_state WHERE state=? AND owner=? AND expires>?",
                             (state, owner, time())).rowcount
    if not claimed or not code:
        return False
    try:
        value = token_request(env, grant_type="authorization_code", code=code, redirect_uri=redirect_uri(env))
        raw, _ = call(API + "/v2/userinfo", token=value["access_token"])
        profile = json.loads(raw)
        credentials = updated_token({"sub": profile["sub"], **profile_data(profile)}, value)
    except (OSError, ValueError, KeyError):
        return False
    photo = download_avatar(credentials.get("picture", ""))
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if connection(db, owner).get("sub") != credentials["sub"]:
            db.execute("DELETE FROM linkedin_avatar WHERE owner=?", (owner,))
        save_connection(db, owner, credentials)
        if photo:
            save_avatar(db, owner, photo)
    return True


def updated_token(current, response):
    value = {**current, "token": response["access_token"], "expires": time() + int(response["expires_in"])}
    if response.get("refresh_token") and response.get("refresh_token_expires_in"):
        value.update(refresh=response["refresh_token"], refresh_expires=time() + int(response["refresh_token_expires_in"]))
    return value


def publish(env, credentials, draft, attachment, before_post):
    token = credentials["token"]
    headers = {"Linkedin-Version": env.get("LINKEDIN_API_VERSION", "202609"),
               "X-Restli-Protocol-Version": "2.0.0"}
    author = "urn:li:person:" + credentials["sub"]
    post = {"author": author, "commentary": draft["text"], "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
    attachments = attachment if isinstance(attachment, list) else [attachment] if attachment else []
    if len(attachments) > 20 or len(attachments) > 1 and any(not item["mime"].startswith("image/") for item in attachments):
        raise ValueError("Invalid media combination")
    uploaded = []
    for attachment in attachments:
        mime, content, name = attachment["mime"], attachment["content"], attachment["name"]
        if mime.startswith("image/") and dict(attachment).get("id") == "legacy":
            content, _ = prepare_image(content)
            mime = "image/jpeg"
        kind = "image" if mime.startswith("image/") else "video" if mime == "video/mp4" else "document"
        endpoint = API + "/rest/" + kind + "s"
        info = {"owner": author}
        if kind == "video":
            info.update(fileSizeBytes=len(content), uploadCaptions=False, uploadThumbnail=False)
        raw, _ = call(endpoint + "?action=initializeUpload", token=token, headers=headers,
                      data={"initializeUploadRequest": info})
        upload = json.loads(raw)["value"]
        parts = upload["uploadInstructions"] if kind == "video" else [{"uploadUrl": upload["uploadUrl"]}]
        etags = []
        for part in parts:
            url = urlsplit(part["uploadUrl"])
            if url.scheme != "https" or url.hostname not in ("www.linkedin.com", "dms.licdn.com"):
                raise ValueError("Unexpected media destination")
            chunk = content[part["firstByte"]:part["lastByte"] + 1] if kind == "video" else content
            _, result = call(part["uploadUrl"], token=token if url.hostname == "www.linkedin.com" and kind != "video" else "",
                             data=chunk, method="PUT", headers={"Content-Type": "application/octet-stream"})
            if kind == "video":
                etags.append(result["ETag"].strip('"'))
        if kind == "video":
            call(endpoint + "?action=finalizeUpload", token=token, headers=headers, data={
                "finalizeUploadRequest": {"video": upload["video"], "uploadToken": upload["uploadToken"],
                                          "uploadedPartIds": etags}})
        media = {"id": upload[kind]}
        if kind in ("document", "video"):
            media["title"] = name
        uploaded.append(media)
    if len(uploaded) > 1:
        post["content"] = {"multiImage": {"images": uploaded}}
    elif uploaded:
        post["content"] = {"media": uploaded[0]}
    before_post()
    _, result = call(API + "/rest/posts", token=token, headers=headers, data=post)
    post_id = result.get("x-restli-id")
    if not post_id:
        raise ValueError("Missing confirmation from LinkedIn")
    return "https://www.linkedin.com/feed/update/" + quote(post_id, safe=":")


def process_due(store, env):
    if not configured(env):
        return []
    with store.connect() as db:
        initialize(db)
        rows = db.execute("""SELECT e.id,e.owner,e.data,u.workspaces,u.role FROM editorial e
                                 JOIN users u ON u.id=e.owner WHERE e.kind='draft' AND u.status='approved'
                                 AND json_extract(e.data,'$.stage')='scheduled'
                                 AND json_extract(e.data,'$.scheduled_at')<=?
                                 AND COALESCE(json_extract(e.data,'$.publish_status'),'')=''
                                 ORDER BY json_extract(e.data,'$.scheduled_at') LIMIT 20""", (int(time()),)).fetchall()
    return [dict(row) for row in rows if row["workspaces"] or row["role"] == "admin"]


def process_post(store, env, row):
    identifier, owner = row["id"], row["owner"]
    draft = json.loads(row["data"])

    def update(**fields):
        draft.update(fields)
        with store.connect() as db:
            db.execute("UPDATE editorial SET data=? WHERE id=?",
                       (json.dumps(draft, ensure_ascii=False), identifier))

    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        credentials = connection(db, owner)
        if not credentials or credentials["sub"] != draft.get("publish_as"):
            db.execute("UPDATE editorial SET data=json_set(data,'$.publish_status','reconnect') WHERE id=? AND data=?", (identifier, row["data"]))
            return
        current = db.execute("SELECT data FROM editorial WHERE id=?", (identifier,)).fetchone()
        if not current or current[0] != row["data"]:
            return
        draft["publish_status"] = "sending"
        db.execute("UPDATE editorial SET data=? WHERE id=?", (json.dumps(draft, ensure_ascii=False), identifier))
        attachment = attachments_for(db, identifier, content=True)
    sent = False

    def before_post():
        nonlocal sent
        with store.connect() as db:
            current = connection(db, owner)
            user = db.execute("SELECT status,role,workspaces FROM users WHERE id=?", (owner,)).fetchone()
        if current.get("sub") != credentials["sub"] or not user or user["status"] != "approved" or (
            not user["workspaces"] and user["role"] != "admin"
        ):
            raise ValueError("Authorization removed")
        sent = True

    try:
        if credentials["expires"] <= time() + 60:
            if credentials.get("refresh_expires", 0) <= time() + 60:
                update(publish_status="reconnect")
                return
            refreshed = token_request(env, grant_type="refresh_token", refresh_token=credentials["refresh"])
            with store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if connection(db, owner) != credentials:
                    raise ValueError("Authorization changed")
                credentials = updated_token(credentials, refreshed)
                save_connection(db, owner, credentials)
        url = publish(env, credentials, draft, attachment, before_post)
    except HTTPError as error:
        update(publish_status="reconnect" if error.code in (401, 403) else
               "unknown" if sent and error.code >= 500 else "failed")
    except (OSError, ValueError, KeyError, AuthError):
        update(publish_status="unknown" if sent else "failed")
    else:
        update(stage="archive", publish_status="published", published_at=datetime.now(timezone.utc).isoformat(),
               post_url=url)


def attachments_for(db, draft, *, content=False):
    fields = "name,mime,content" if content else "name,mime"
    legacy = db.execute(f"SELECT {fields} FROM editorial_media WHERE draft=?", (draft,)).fetchone()
    result = [{"id": "legacy", **dict(legacy)}] if legacy else []
    result.extend(dict(row) for row in db.execute(f"SELECT id,{fields} FROM editorial_attachments WHERE draft=? ORDER BY seq", (draft,)))
    for item in result:
        item["url"] = "/api/editorial/media/" + draft + "/" + item["id"]
        item["preview"] = item["url"] + "?thumbnail=1" if item["mime"].startswith("image/") else ""
    return result


def prepare_image(raw):
    # HEIF support is installed by Docker; JPEG/MPO is also detected by content.
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener(thumbnails=False)
    except ImportError:
        pass
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.format not in {"JPEG", "MPO", "PNG", "WEBP", "GIF", "HEIF", "HEIC", "AVIF"}:
                raise ValueError("format")
            if source.width * source.height > 50_000_000:
                raise AuthError(400, "Das Bild hat mehr als 50 Megapixel. Bitte vorher verkleinern.")
            source.seek(0)
            if source.format in {"JPEG", "MPO"}:
                source.draft("RGB", (4096, 4096))
            source.thumbnail((4096, 4096))
            normalized = ImageOps.exif_transpose(source).convert("RGBA")
            image = Image.new("RGB", normalized.size, "white")
            image.paste(normalized, mask=normalized.getchannel("A"))
            for quality in (88, 80, 70):
                output = BytesIO(); image.save(output, "JPEG", quality=quality, optimize=True)
                if len(output.getvalue()) <= 5_000_000:
                    break
            else:
                image.thumbnail((2048, 2048))
                output = BytesIO(); image.save(output, "JPEG", quality=80, optimize=True)
            if len(output.getvalue()) > 5_000_000:
                raise ValueError("size")
            image.thumbnail((360, 360))
            thumb = BytesIO(); image.save(thumb, "JPEG", quality=75, optimize=True)
            return output.getvalue(), thumb.getvalue()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise AuthError(400, "Das Bild konnte nicht verarbeitet werden. Bitte als JPG oder PNG exportieren und erneut versuchen.") from None


def media(store, owner, identifier, method, request):
    draft_id, _, asset_id = identifier.partition("/")
    if asset_id and not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", asset_id):
        raise AuthError(400, "Ungültige Eingabe.")
    with store.connect() as db:
        initialize(db)
        if method != "GET":
            db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT data FROM editorial WHERE id=? AND owner=? AND kind='draft'", (draft_id, owner)).fetchone()
        if not row:
            raise AuthError(404, "Eintrag nicht gefunden.")
        draft = json.loads(row["data"])
        items = attachments_for(db, draft_id)
        if method == "GET":
            chosen = next((item for item in items if item["id"] == asset_id), None) if asset_id else next(iter(items), None)
            if not chosen:
                raise AuthError(404, "Eintrag nicht gefunden.")
            if chosen["id"] == "legacy":
                item = db.execute("SELECT *,NULL AS thumbnail FROM editorial_media WHERE draft=?", (draft_id,)).fetchone()
            else:
                item = db.execute("SELECT * FROM editorial_attachments WHERE draft=? AND id=?", (draft_id, chosen["id"])).fetchone()
            content, mime = item["content"], item["mime"]
            if mime.startswith("image/") and "thumbnail=1" in request.get("QUERY_STRING", ""):
                content = item["thumbnail"] or prepare_image(content)[1]
                mime = "image/jpeg"
            disposition = "inline" if mime.startswith("image/") else "attachment"
            return content, mime, [("Content-Disposition", disposition + "; filename*=UTF-8''" + quote(item["name"], safe="")), ("Cache-Control", "private, no-store")]
        if draft.get("publish_status") in ("sending", "unknown", "published"):
            raise AuthError(409, "Bitte prüfe diesen Beitrag zuerst auf LinkedIn.")
        if method == "DELETE":
            if not asset_id or asset_id == "legacy":
                db.execute("DELETE FROM editorial_media WHERE draft=?", (draft_id,))
            if asset_id:
                db.execute("DELETE FROM editorial_attachments WHERE draft=? AND id=?", (draft_id, asset_id))
            else:
                db.execute("DELETE FROM editorial_attachments WHERE draft=?", (draft_id,))
        elif method == "PUT":
            from web.courts import read_upload
            asset_id = asset_id or uuid4().hex
            if asset_id == "legacy":
                raise AuthError(400, "Ungültige Eingabe.")
            existing = db.execute("SELECT draft FROM editorial_attachments WHERE id=?", (asset_id,)).fetchone()
            if existing:
                if existing["draft"] != draft_id:
                    raise AuthError(409, "Ungültige Eingabe.")
                return {"saved": True, "id": asset_id}
            raw = read_upload(request, MEDIA_LIMIT)
            mime = request.get("CONTENT_TYPE", "").split(";", 1)[0]
            name = parse_name(request.get("HTTP_X_FILE_NAME", ""))
            thumb = None
            if mime in {"video/mp4", "application/pdf"}:
                if items:
                    raise AuthError(400, "Bilder können nicht mit Video oder PDF kombiniert werden.")
                if not (raw[4:8] == b"ftyp" if mime == "video/mp4" else raw.startswith(b"%PDF-")):
                    raise AuthError(400, "Die Datei konnte nicht als ausgewählter Medientyp gelesen werden.")
            else:
                if len(items) >= 20:
                    raise AuthError(400, "Maximal 20 Bilder pro Beitrag.")
                if any(not item["mime"].startswith("image/") for item in items):
                    raise AuthError(400, "Bilder können nicht mit Video oder PDF kombiniert werden.")
                raw, thumb = prepare_image(raw)
                mime = "image/jpeg"
                name = name.rsplit(".", 1)[0] + ".jpg"
            db.execute("INSERT INTO editorial_attachments(id,draft,name,mime,content,thumbnail) VALUES (?,?,?,?,?,?)", (asset_id, draft_id, name, mime, raw, thumb))
        else:
            raise AuthError(403, "Dafür fehlt die Berechtigung.")
        # Editing media on a scheduled post pauses it until the user saves a new schedule.
        if draft.get("stage") == "scheduled":
            draft["stage"] = "writing"
            for key in ("scheduled_at", "publish_as", "immediate_requested", "publish_status"):
                draft.pop(key, None)
            db.execute("UPDATE editorial SET data=? WHERE id=?", (json.dumps(draft, ensure_ascii=False), draft_id))
    return {"saved": True, "id": asset_id}


def parse_name(header):
    from urllib.parse import unquote
    name = unquote(header).replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(char for char in name if char.isprintable())[:160] or "attachment"
