# JSCAN (Hallenradar 3)

Projektsuche für Junckers-Holzböden in DACH, Zentralamerika/Karibik und Südamerika – jedes Projekt
gekennzeichnet als **Sport**, **Wohnungsbau** oder **Gewerblich** (Abgrenzung in `app/search/scope.py`) –, Google Alerts,
persönlicher KI-Assistent (Claude) für Prüfung, Strategie, Entwürfe und Nachfassen.
Aufbau und Ziele: [BAUPLAN.md](BAUPLAN.md).

## Lokal ausprobieren (Mac)

Voraussetzung: Python 3.12 (z. B. `brew install python@3.12`).

```bash
cd hallenradar3
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
HALLENRADAR_DATA=./demo-data .venv/bin/python scripts/demo_seed.py
HALLENRADAR_DATA=./demo-data HALLENRADAR_SCHEDULER=0 .venv/bin/uvicorn app.main:create_app --factory --port 8000
```

Dann <http://localhost:8000> öffnen. Die Demo-Anmeldung steht in `scripts/demo_seed.py`.
Ohne Demo-Daten (`demo_seed.py` weglassen) fragt die Seite beim ersten Aufruf nach dem Inhaberkonto.

Tests: `.venv/bin/python -m pytest tests`

## Auf dem VPS (sposearch.de)

Schritt für Schritt, inklusive Ablösung des alten Systems: [UMSTELLUNG.md](UMSTELLUNG.md).

1. DNS: A-Eintrag von `sposearch.de` auf die IPv4 des VPS; Ports 80 und 443 freigeben.
2. Ordner `hallenradar3` auf den Server kopieren, z. B. nach `/opt/hallenradar3`, dort:

   ```bash
   umask 077
   cp env.example .env        # dann .env bearbeiten
   sudo install -d -m 0700 -o 10001 -g 10001 data
   docker compose up -d --build
   ```

3. `https://sposearch.de` öffnen und das Inhaberkonto anlegen. Das erste Konto ist immer der Inhaber.
   Dafür ist der Einrichtungscode aus dem Server-Log nötig: `docker compose logs app | grep Einrichtungscode`.
4. Unter **Einstellungen** den Anthropic-API-Schlüssel (console.anthropic.com → API Keys) und
   das Absenderprofil eintragen.
5. Unter **Quellen** Google-Alerts-Feeds hinzufügen und eine erste Suche starten. Dort prüft die
   **Bestandsprüfung** vorhandene Projekte gegen die Junckers-Abgrenzung; zweifelhafte behältst
   oder entfernst du mit einem Klick.
6. Kollegen registrieren sich selbst auf der Startseite. Du bekommst dann eine E-Mail vom Server
   (Postfach aus `SMTP_…` in der `.env`) und gibst die Person unter **Team** frei oder lehnst sie ab.
   Ohne Freigabe ist keine Anmeldung möglich. Unter **Team** legst du per Haken fest, wer einen
   Assistenten bekommt und wer **Court Buddy** ist. Kunden (Court Member) laden du und die Court
   Buddies unter **COURT-MEMBER → Court Member einladen** ein.
   Wer sein Passwort vergessen hat, fordert auf der Anmeldeseite einen Link an (Systemmail);
   alternativ erzeugst du unter **Team** einen **Passwort-Link** und schickst ihn über Outlook.

7. COURT-MEMBER-Mails: Hinweise an den Court Buddy und Passwort-Links für Kunden kommen vom
   Court-Buddy-Postfach (`COURT_SMTP_…` in der `.env`, z. B. `courtbuddy@sposearch.de`). Ohne diese
   Angaben nutzt JSCAN das Hauptpostfach. Unter **Mein Konto** siehst du, welches Postfach was sendet.
8. LinkedIn: Client-ID und Secret deiner bestehenden LinkedIn-App in die `.env` eintragen. Die
   Redirect-URL bleibt `https://sposearch.de/api/editorial/linkedin-callback`, in der App muss also
   nichts geändert werden. Danach verbindet jede Person unter **LinkedIn → Profil** ihr eigenes Konto.

Update: neue Dateien hochladen, dann `docker compose up -d --build`.

Sicherung: den Ordner `data/` regelmäßig außerhalb des Servers sichern (SQLite-Datenbank und
API-Schlüssel), z. B. nachts mit `sqlite3 data/hallenradar.sqlite3 ".backup /pfad/backup.sqlite3"`.

## Automatischer Ablauf

Zeiten in `HALLENRADAR_TIMEZONE` (Standard Europe/Berlin):

- Kontaktsuche (beim Öffnen eines Projekts und abends für neue Projekte): gründlich über alle
  Beteiligten; ist ein Architekturbüro genannt, öffnet sie dessen Team-, Projekt-, Kontakt- und
  Impressumsseite. Fehlen danach noch E-Mail und Telefon, folgt eine zweite, gezielte Suche zum Büro.
- Jeden Abend um 20 Uhr (`HALLENRADAR_SEARCH_HOUR`): Alerts (Suchbegriffe über Google News und
  Google-Alerts-Feeds), Vergabeportale (TED, simap.ch, PNCP, SECOP II), Ansprechpartner für bis zu
  5 neue Projekte, fälliges Nachfassen des Assistenten; freitags lernt JSCAN aus den Entscheidungen
  des Teams. So sind die neuen Projekte am nächsten Morgen im System.
- Jeden Morgen um 7 Uhr, wenn es neue Projekte gibt: Projektmail an jede Person mit Radar-Zugang
  mit den neuen Projekten ihrer Regionen (gestaltet, nach Bereich gruppiert, mit Ansprechpartner);
  montags auch nur mit fälligen Nachfass-Terminen. Abbestellen unter **Mein Konto**.
- Websuche über alle Regionen: nur auf Knopfdruck unter **Quellen → Komplette Suche starten**
  (Bestätigung mit Kostenschätzung, jederzeit anhaltbar).
- Verlorene und verworfene Projekte blendet JSCAN aus; sie sind über den Status-Filter im Radar zu
  finden.

## Kosten

Jede Claude-Anfrage wird protokolliert (**Einstellungen → KI-Kosten**, Schätzung nach Listenpreis
Claude Opus 5.5: 4 $ / 20 $ je Million Tokens ein/aus, Websuche 10 $ je 1.000 Suchen).
Eine Regionssuche nutzt bis zu 12 Websuchen, eine Projektprüfung bis zu 10. Über
`HALLENRADAR_SLOTS_PER_NIGHT` und `HALLENRADAR_AUTO_VERIFY` in der `.env` lässt sich steuern,
wie viel nachts automatisch läuft. Die komplette Suche umfasst 62 Regionen × 4 Blickwinkel =
248 Suchaufträge; über `HALLENRADAR_SEARCH_MODES` lassen sich Blickwinkel weglassen. Die echten
Kosten stehen nach der ersten kompletten Suche unter **KI-Kosten**. Sparsam eingestellt: Alerts und
Portal-Meldungen bewertet Claude Haiku (`HALLENRADAR_JUDGE_MODEL`), nachts sucht JSCAN Ansprechpartner
für höchstens 5 Projekte (`HALLENRADAR_CONTACTS_PER_NIGHT`) und prüft keine Projekte automatisch
(`HALLENRADAR_AUTO_VERIFY=0`; „Prüfen“ im Projekt bleibt jederzeit möglich). Übersetzungen der Projektdaten laufen über Claude Haiku 5.5
(0,10 $ / 0,50 $ je Million Tokens) und werden nur einmal je Text und Sprache erzeugt.

## Grundsätze

- Mails an Kontakte und Einladungen öffnen sich in Outlook bzw. dem Standard-Mailprogramm des
  Browsers; dort prüfst du Absender und Text und sendest selbst. Der Server verschickt nur die
  Systemmails zur Freigabe neuer Konten und zum Zurücksetzen von Passwörtern.
- Jede Person muss angemeldet sein; neue Konten gibt nur der Inhaber frei.
- Gespeichert werden nur Projekte und Personen, die eine tatsächlich abgerufene Webseite belegt.
- Kontaktdaten nur, wenn sie öffentlich in der Quelle stehen.
