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
5. Unter **Quellen** Google-Alerts-Feeds hinzufügen und eine erste Suche starten.
6. Kollegen registrieren sich selbst auf der Startseite. Du bekommst dann eine E-Mail vom Server
   (Postfach aus `SMTP_…` in der `.env`) und gibst die Person unter **Team** frei oder lehnst sie ab.
   Ohne Freigabe ist keine Anmeldung möglich. Unter **Team** legst du per Haken fest, wer einen
   Assistenten bekommt und wer **Court Buddy** ist. Kunden (Court Member) laden du und die Court
   Buddies unter **COURT-MEMBER → Court Member einladen** ein.
   Wer sein Passwort vergessen hat, fordert auf der Anmeldeseite einen Link an (Systemmail);
   alternativ erzeugst du unter **Team** einen **Passwort-Link** und schickst ihn über Outlook.

7. LinkedIn: Client-ID und Secret deiner bestehenden LinkedIn-App in die `.env` eintragen. Die
   Redirect-URL bleibt `https://sposearch.de/api/editorial/linkedin-callback`, in der App muss also
   nichts geändert werden. Danach verbindet jede Person unter **LinkedIn → Profil** ihr eigenes Konto.

Update: neue Dateien hochladen, dann `docker compose up -d --build`.

Sicherung: den Ordner `data/` regelmäßig außerhalb des Servers sichern (SQLite-Datenbank und
API-Schlüssel), z. B. nachts mit `sqlite3 data/hallenradar.sqlite3 ".backup /pfad/backup.sqlite3"`.

## Automatischer Ablauf

- Alle zwei Stunden: Google Alerts.
- Jede Nacht: Vergabeportale (TED, simap.ch, PNCP, SECOP II: Sporthallen und Lose für Parkett/Holzboden),
  danach sucht JSCAN Ansprechpartner für neue Projekte (`HALLENRADAR_CONTACTS_PER_NIGHT`), der Assistent
  prüft neue Projekte und fasst fällige nach. Wer ein Projekt ohne Ansprechpartner öffnet, startet die
  Kontaktsuche sofort.
- Wochenende ab Samstag 2 Uhr: Websuche über alle Regionen aus vier Blickwinkeln (Sport, Wohnungsbau,
  Gewerblich, Architekten und Wettbewerbe). Fortschritt wird gespeichert.
- Montag 7 Uhr: Mail an jede Person mit Radar-Zugang mit den neuen Projekten ihrer Regionen
  (Systemmail; abbestellbar unter **Mein Konto**).

## Kosten

Jede Claude-Anfrage wird protokolliert (**Einstellungen → KI-Kosten**, Schätzung nach Listenpreis
Claude Opus 5.5: 4 $ / 20 $ je Million Tokens ein/aus, Websuche 10 $ je 1.000 Suchen).
Eine Regionssuche nutzt bis zu 12 Websuchen, eine Projektprüfung bis zu 10. Über
`HALLENRADAR_SLOTS_PER_NIGHT` und `HALLENRADAR_AUTO_VERIFY` in der `.env` lässt sich steuern,
wie viel nachts automatisch läuft. Die Wochenendsuche umfasst 62 Regionen × 4 Blickwinkel =
248 Suchaufträge; über `HALLENRADAR_WEEKEND_MODES` lassen sich Blickwinkel weglassen. Die echten
Kosten stehen nach dem ersten Wochenende unter **KI-Kosten**. Übersetzungen der Projektdaten laufen über Claude Haiku 5.5
(0,10 $ / 0,50 $ je Million Tokens) und werden nur einmal je Text und Sprache erzeugt.

## Grundsätze

- Mails an Kontakte und Einladungen öffnen sich in Outlook bzw. dem Standard-Mailprogramm des
  Browsers; dort prüfst du Absender und Text und sendest selbst. Der Server verschickt nur die
  Systemmails zur Freigabe neuer Konten und zum Zurücksetzen von Passwörtern.
- Jede Person muss angemeldet sein; neue Konten gibt nur der Inhaber frei.
- Gespeichert werden nur Projekte und Personen, die eine tatsächlich abgerufene Webseite belegt.
- Kontaktdaten nur, wenn sie öffentlich in der Quelle stehen.
