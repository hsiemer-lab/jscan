"""LinkedIn OAuth (OpenID Connect + Share on LinkedIn) and publishing.

Each account connects its own personal LinkedIn profile. Scheduled posts are
published by the background scheduler with the stored token.
"""
import json
import logging
import secrets
import time
from urllib.parse import quote, urlencode, urlsplit

import httpx

from ..config import Settings
from ..db import Database, now

log = logging.getLogger(__name__)
API = "https://api.linkedin.com"
AUTHORIZE = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"
CALLBACK_PATH = "/api/editorial/linkedin-callback"  # same path as before: the LinkedIn app needs no change
AVATAR_HOSTS = ("media.licdn.com", "media.licdn-ei.com")
UPLOAD_HOSTS = ("www.linkedin.com", "dms.licdn.com")


class LinkedInError(Exception):
    pass


class ReconnectNeeded(LinkedInError):
    pass


def configured(settings: Settings) -> bool:
    return bool(settings.linkedin_client_id and settings.linkedin_client_secret)


def redirect_uri(settings: Settings) -> str:
    return settings.origin.rstrip("/") + CALLBACK_PATH


def connection(db: Database, user_id: int) -> dict:
    row = db.one("SELECT data FROM linkedin_connections WHERE user_id=?", (user_id,))
    return json.loads(row["data"]) if row else {}


def status(db: Database, user_id: int, settings: Settings) -> dict:
    value = connection(db, user_id)
    t = time.time() + 60
    return {"configured": configured(settings), "name": value.get("name", ""),
            "connected": bool(value),
            "ready": configured(settings) and (value.get("expires", 0) > t or value.get("refresh_expires", 0) > t)}


def start(db: Database, user_id: int, settings: Settings) -> str:
    if not configured(settings):
        raise LinkedInError("LinkedIn ist auf dem Server noch nicht eingerichtet (LINKEDIN_CLIENT_ID/SECRET).")
    state = secrets.token_urlsafe(32)
    with db.tx() as conn:
        conn.execute("DELETE FROM linkedin_states WHERE expires<=? OR user_id=?", (now(), user_id))
        conn.execute("INSERT INTO linkedin_states VALUES (?,?,?)", (state, user_id, now() + 600))
    return AUTHORIZE + "?" + urlencode({
        "response_type": "code", "client_id": settings.linkedin_client_id, "redirect_uri": redirect_uri(settings),
        "scope": "openid profile w_member_social", "state": state})


def _http(settings: Settings) -> httpx.Client:
    return httpx.Client(timeout=35, follow_redirects=False, headers={"User-Agent": "Hallenradar/3"})


def _token(client: httpx.Client, settings: Settings, **fields) -> dict:
    r = client.post(TOKEN, data={"client_id": settings.linkedin_client_id,
                                 "client_secret": settings.linkedin_client_secret, **fields})
    if r.status_code in (400, 401):
        raise ReconnectNeeded("LinkedIn hat die Freigabe nicht akzeptiert.")
    r.raise_for_status()
    return r.json()


def _with_token(current: dict, response: dict) -> dict:
    value = {**current, "token": response["access_token"], "expires": time.time() + int(response["expires_in"])}
    if response.get("refresh_token") and response.get("refresh_token_expires_in"):
        value.update(refresh=response["refresh_token"],
                     refresh_expires=time.time() + int(response["refresh_token_expires_in"]))
    return value


def _profile(client: httpx.Client, token: str) -> dict:
    r = client.get(API + "/v2/userinfo", headers={"Authorization": "Bearer " + token})
    if r.status_code in (401, 403):
        raise ReconnectNeeded("LinkedIn-Freigabe abgelaufen.")
    r.raise_for_status()
    data = r.json()
    if not isinstance(data.get("sub"), str):
        raise LinkedInError("LinkedIn hat kein Profil geliefert.")
    return {"sub": data["sub"], **{k: data[k] for k in ("name", "picture", "locale") if isinstance(data.get(k), str)}}


def _avatar(client: httpx.Client, picture: str):
    try:
        parts = urlsplit(picture or "")
        if parts.scheme != "https" or parts.hostname not in AVATAR_HOSTS or parts.username or parts.port not in (None, 443):
            return None
        r = client.get(picture, timeout=6)
        mime = r.headers.get("content-type", "").split(";")[0]
        if r.status_code == 200 and mime in ("image/jpeg", "image/png", "image/webp") and 0 < len(r.content) <= 2_000_000:
            return mime, r.content
    except (httpx.HTTPError, ValueError):
        pass
    return None


def _save(db: Database, user_id: int, value: dict, photo=None):
    with db.tx() as conn:
        old = conn.execute("SELECT data FROM linkedin_connections WHERE user_id=?", (user_id,)).fetchone()
        if old and json.loads(old["data"]).get("sub") != value.get("sub"):
            conn.execute("DELETE FROM linkedin_avatars WHERE user_id=?", (user_id,))
        conn.execute("INSERT INTO linkedin_connections VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data",
                     (user_id, json.dumps(value)))
        if photo:
            conn.execute("INSERT INTO linkedin_avatars VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET mime=excluded.mime, content=excluded.content",
                         (user_id, *photo))


def finish(db: Database, settings: Settings, state: str, code: str, client: httpx.Client | None = None) -> bool:
    """OAuth callback. The single-use state identifies the account (works without the session cookie)."""
    if not configured(settings) or not state or not code:
        return False
    with db.tx() as conn:
        row = conn.execute("SELECT user_id FROM linkedin_states WHERE state=? AND expires>?", (state, now())).fetchone()
        conn.execute("DELETE FROM linkedin_states WHERE state=?", (state,))
    if not row:
        return False
    try:
        with client or _http(settings) as http:
            tokens = _token(http, settings, grant_type="authorization_code", code=code, redirect_uri=redirect_uri(settings))
            profile = _profile(http, tokens["access_token"])
            photo = _avatar(http, profile.get("picture", ""))
    except (httpx.HTTPError, LinkedInError, KeyError, ValueError):
        log.warning("LinkedIn authorization failed", exc_info=True)
        return False
    _save(db, row["user_id"], _with_token(profile, tokens), photo)
    return True


def fresh_credentials(db: Database, user_id: int, settings: Settings, http: httpx.Client) -> dict:
    current = connection(db, user_id)
    if not current:
        raise ReconnectNeeded("Kein LinkedIn-Profil verbunden.")
    if current.get("expires", 0) > time.time() + 60:
        return current
    if current.get("refresh_expires", 0) <= time.time() + 60:
        raise ReconnectNeeded("Die LinkedIn-Freigabe ist abgelaufen. Bitte neu verbinden.")
    updated = _with_token(current, _token(http, settings, grant_type="refresh_token", refresh_token=current["refresh"]))
    _save(db, user_id, updated)
    return updated


def refresh_profile(db: Database, user_id: int, settings: Settings, client: httpx.Client | None = None) -> dict:
    with client or _http(settings) as http:
        credentials = fresh_credentials(db, user_id, settings, http)
        profile = _profile(http, credentials["token"])
        if profile["sub"] != credentials["sub"]:
            raise ReconnectNeeded("Es ist ein anderes LinkedIn-Profil angemeldet.")
        photo = _avatar(http, profile.get("picture", ""))
    _save(db, user_id, {**credentials, "picture": "", "locale": "", **profile}, photo)
    return {k: profile.get(k, "") for k in ("name", "locale")}


def disconnect(db: Database, user_id: int):
    with db.tx() as conn:
        conn.execute("DELETE FROM linkedin_states WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM linkedin_avatars WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM linkedin_connections WHERE user_id=?", (user_id,))


def publish(settings: Settings, http: httpx.Client, credentials: dict, text: str, media: list[dict], before_post) -> str:
    """Upload media, create the post and return its public URL."""
    headers = {"Authorization": "Bearer " + credentials["token"], "Linkedin-Version": settings.linkedin_api_version,
               "X-Restli-Protocol-Version": "2.0.0"}
    author = "urn:li:person:" + credentials["sub"]
    if len(media) > 20 or (len(media) > 1 and any(not m["mime"].startswith("image/") for m in media)):
        raise LinkedInError("Ungültige Medienkombination.")
    uploaded = []
    for item in media:
        kind = "image" if item["mime"].startswith("image/") else "video" if item["mime"] == "video/mp4" else "document"
        endpoint = f"{API}/rest/{kind}s"
        info = {"owner": author}
        if kind == "video":
            info.update(fileSizeBytes=len(item["content"]), uploadCaptions=False, uploadThumbnail=False)
        r = http.post(endpoint + "?action=initializeUpload", headers=headers, json={"initializeUploadRequest": info})
        r.raise_for_status()
        upload = r.json()["value"]
        parts = upload["uploadInstructions"] if kind == "video" else [{"uploadUrl": upload["uploadUrl"]}]
        etags = []
        for part in parts:
            target = urlsplit(part["uploadUrl"])
            if target.scheme != "https" or target.hostname not in UPLOAD_HOSTS:
                raise LinkedInError("Unerwartetes Upload-Ziel.")
            chunk = item["content"][part["firstByte"]:part["lastByte"] + 1] if kind == "video" else item["content"]
            put_headers = {"Content-Type": "application/octet-stream"}
            if target.hostname == "www.linkedin.com" and kind != "video":
                put_headers["Authorization"] = headers["Authorization"]
            p = http.put(part["uploadUrl"], content=chunk, headers=put_headers)
            p.raise_for_status()
            if kind == "video":
                etags.append(p.headers["etag"].strip('"'))
        if kind == "video":
            f = http.post(endpoint + "?action=finalizeUpload", headers=headers, json={"finalizeUploadRequest": {
                "video": upload["video"], "uploadToken": upload.get("uploadToken", ""), "uploadedPartIds": etags}})
            f.raise_for_status()
        entry = {"id": upload[kind]}
        if kind in ("document", "video"):
            entry["title"] = item["name"]
        uploaded.append(entry)
    post = {"author": author, "commentary": text, "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
    if len(uploaded) > 1:
        post["content"] = {"multiImage": {"images": uploaded}}
    elif uploaded:
        post["content"] = {"media": uploaded[0]}
    before_post()
    r = http.post(API + "/rest/posts", headers=headers, json=post)
    r.raise_for_status()
    post_id = r.headers.get("x-restli-id")
    if not post_id:
        raise LinkedInError("LinkedIn hat die Veröffentlichung nicht bestätigt.")
    return "https://www.linkedin.com/feed/update/" + quote(post_id, safe=":")
