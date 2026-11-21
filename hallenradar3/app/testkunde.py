"""Create a test Court Member on the server and print the invitation link.

    docker compose exec app python -m app.testkunde [E-Mail]

Default address: testkunde@<HALLENRADAR_DOMAIN>. The address only serves as login name; nothing is
mailed. The owner is the Court Buddy, and a demo court is added so the customer area is not empty.
Running it again prints a fresh link for the same account.
"""
import sys

from . import auth
from .config import Settings
from .db import Database, now


def main(argv: list[str]) -> int:
    settings = Settings()
    db = Database(settings.db_path)
    domain = settings.origin.split("//")[-1].split("/")[0].split(":")[0] or "example.test"
    email = (argv[1] if len(argv) > 1 else f"testkunde@{domain}").strip().lower()
    owner = db.one("SELECT id FROM users WHERE role='inhaber'")
    if not owner:
        print("Zuerst das Inhaberkonto anlegen.", file=sys.stderr)
        return 1
    user = db.one("SELECT id, role FROM users WHERE email=?", (email,))
    if user and user["role"] != "kunde":
        print(f"{email} ist bereits ein Team-Konto. Bitte eine andere Adresse angeben.", file=sys.stderr)
        return 1
    if not user:
        user_id = auth.create_user(db, email, "Testkunde", "kunde", regions="dach", language="de")
        with db.tx() as conn:
            conn.execute("INSERT INTO court_members (user_id, buddy_id, company, phone, address) VALUES (?,?,?,?,?)",
                         (user_id, owner["id"], "Testverein (nur zur Prüfung)", "", ""))
            conn.execute("INSERT INTO courts (member_id, name, location, details, created) VALUES (?,?,?,?,?)",
                         (user_id, "Testhalle", "Musterstadt", "Junckers Sportboden, nur zur Prüfung angelegt.", now()))
        print(f"Testkunde angelegt: {email}")
    else:
        user_id = user["id"]
        print(f"Testkunde existiert bereits: {email} – neuer Einladungslink:")
    print(f"{settings.origin.rstrip('/')}/#einladung={auth.create_invite(db, user_id)}")
    print("Link im privaten Browserfenster öffnen, Passwort festlegen, danach mit dieser E-Mail anmelden.")
    print("Löschen: als Inhaber unter COURT-MEMBER → Court Member.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
