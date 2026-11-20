"""WebAuthn as a second factor for account sign-in."""
import json
from hmac import compare_digest
from time import time
from urllib.parse import urlsplit

from web.auth import AuthError, hash_token, password_hash

FAILED = "Der Passkey konnte nicht bestätigt werden."


def options(store, token, origin, registering, password=""):
    from webauthn import generate_authentication_options, generate_registration_options, options_to_json
    from webauthn.helpers.structs import AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement, UserVerificationRequirement

    stage = "full" if registering else "challenge"
    user = store.user(token, stage)
    if not user:
        raise AuthError(401, "Bitte melde dich erneut an.")
    if registering and (len(password) > 128 or not compare_digest(
        password_hash(password, user["salt"]), user["password"]
    )):
        raise AuthError(401, "Das Passwort stimmt nicht.")
    rp_id = urlsplit(origin).hostname
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        current = store.lookup(db, token, stage)
        if not current or not compare_digest(current["password"], user["password"]):
            raise AuthError(401, "Bitte melde dich erneut an.")
        keys = [PublicKeyCredentialDescriptor(id=row["id"]) for row in db.execute(
            "SELECT id FROM passkeys WHERE user_id=?", (user["id"],))]
        if registering:
            if len(keys) >= 10:
                raise AuthError(400, "Es sind bereits zehn Passkeys eingerichtet.")
            result = generate_registration_options(
                rp_id=rp_id, rp_name="Sposearch", user_id=user["id"].to_bytes(8, "big"),
                user_name=user["email"], user_display_name=user["name"], exclude_credentials=keys,
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.REQUIRED,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
        else:
            if not keys:
                raise AuthError(400, FAILED)
            result = generate_authentication_options(
                rp_id=rp_id, allow_credentials=keys, user_verification=UserVerificationRequirement.REQUIRED,
            )
        db.execute("""INSERT INTO passkey_challenges VALUES (?,?,?,?)
                      ON CONFLICT(session) DO UPDATE SET purpose=excluded.purpose,
                      challenge=excluded.challenge, expires=excluded.expires""",
                   (hash_token(token), stage, result.challenge, int(time()) + 120))
    return json.loads(options_to_json(result))


def finish(store, token, origin, registering, credential):
    from webauthn import base64url_to_bytes, verify_authentication_response, verify_registration_response
    from webauthn.helpers.exceptions import WebAuthnException

    if not isinstance(credential, dict) or not isinstance(credential.get("id"), str):
        raise AuthError(400, FAILED)
    stage = "full" if registering else "challenge"
    rp_id = urlsplit(origin).hostname
    session = hash_token(token)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        user = store.lookup(db, token, stage)
        challenge = db.execute("""DELETE FROM passkey_challenges WHERE session=? AND purpose=?
                                  AND expires>? RETURNING challenge""", (session, stage, int(time()))).fetchone()
    if not user or not challenge:
        raise AuthError(401, FAILED)

    verification = dict(credential=credential, expected_challenge=challenge["challenge"],
                        expected_origin=origin, expected_rp_id=rp_id, require_user_verification=True)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not store.lookup(db, token, stage):
            raise AuthError(401, FAILED)
        try:
            if registering:
                verified = verify_registration_response(**verification)
                cursor = db.execute("INSERT OR IGNORE INTO passkeys VALUES (?,?,?,?)",
                                    (verified.credential_id, user["id"], verified.credential_public_key, verified.sign_count))
                if not cursor.rowcount:
                    raise AuthError(400, FAILED)
                db.execute("DELETE FROM sessions WHERE user_id=? AND token<>?", (user["id"], session))
                return {"codes": store.recovery_codes(db, user["id"])}, None
            key = db.execute("SELECT * FROM passkeys WHERE id=? AND user_id=?",
                             (base64url_to_bytes(credential["id"]), user["id"])).fetchone()
            if not key:
                raise AuthError(401, FAILED)
            verified = verify_authentication_response(
                **verification, credential_public_key=key["public_key"], credential_current_sign_count=key["sign_count"],
            )
            db.execute("UPDATE passkeys SET sign_count=? WHERE id=?", (verified.new_sign_count, key["id"]))
        except (WebAuthnException, ValueError, TypeError, KeyError):
            raise AuthError(401, FAILED) from None
        db.execute("DELETE FROM sessions WHERE token=?", (session,))
        return {"verified": True}, store.new_session(db, user["id"], "full")
