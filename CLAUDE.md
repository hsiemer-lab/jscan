# JSCAN (Hallenradar 3) – Stand und Entscheidungen

Diese Datei hält fest, was in früheren Sitzungen entschieden wurde, damit Claude auf jedem Rechner
denselben Stand kennt. Bei neuen Entscheidungen hier ergänzen.

## Projekt

- Aktiv entwickelt wird nur `hallenradar3/` (FastAPI, SQLite, Claude). Das alte System (`web/`,
  `hallenradar*.py`, `iphone/`, `windows-installer/`) ist nur noch Referenz und wird nicht geändert.
- Live: https://sposearch.de auf dem VPS (`/opt/jscan`, Docker Compose mit Caddy). Das alte System
  liegt gestoppt in `/opt/sposearch`.
- Aufbau und Phasen: `hallenradar3/BAUPLAN.md`, Betrieb: `hallenradar3/README.md`,
  Erstinstallation: `hallenradar3/UMSTELLUNG.md`.
- Tests: `pytest` in `hallenradar3/` (Python 3.12, `requirements.txt` plus `pytest`).
- Sprache der Oberfläche: alle Texte in Deutsch, Englisch und Dänisch (`static/i18n.js`); Projektdaten
  übersetzt Claude Haiku in die Sprache des Lesers.

## Fachliche Entscheidungen

- **Junckers-Abgrenzung** (`app/search/scope.py`): Massivholzböden; jedes Projekt ist Sport,
  Wohnungsbau oder Gewerblich.
- **Regionen:** DACH, „Zentralamerika, Karibik & Südamerika“, Saudi-Arabien und Nigeria (seit 09.12.2026).
  Puerto Rico ist ausgenommen. Saudi-Arabien und Nigeria haben kaum offene Vergabeportale: Dort setzt JSCAN
  auf Google News (Saudi-Arabien auf Arabisch und Englisch, Markt `SA` und `SA-en`; Nigeria `NG`) und auf
  einen Hinweis für die Websuche (`SEARCH_NOTES` in `app/search/sources.py`). Fertige Alerts in Landessprache
  legt JSCAN beim Start einmal pro Region an (`DEFAULT_ALERTS` in `app/search/alerts.py`).
  Jede Person registriert sich für eine Region und sieht nur deren Projekte.
- **Rollen:** Inhaber, Kollege, Kunde (Court Member). Per Haken unter Team: Assistent, Court Buddy,
  LinkedIn, „Alerts verwalten“ (sieht Websuche, startet sie nicht).
- **Freigaben LinkedIn und COURT-MEMBER (seit 09.12.2026):** Nur der Inhaber schaltet sie frei. Ohne
  Freigabe erscheinen die Bereiche gar nicht im Menü, und der Server lehnt ihre Abrufe ab.
- **Ansprechpartner** sind das Wichtigste: Jedes Projekt bekommt einen belegten Kontaktvorschlag;
  die Kontaktsuche geht bis zur Website des Architekturbüros (Team, Kontakt, Impressum).
  Nur öffentlich belegte Kontaktdaten, nichts raten.
- **Kontaktsuche (seit 09.12.2026):** Websuche mit `HALLENRADAR_CONTACT_MODEL` (Sonnet), Auswertung mit
  Haiku. Die Website des Planungsbüros (Impressum, Kontakt, Team) liest JSCAN selbst ohne KI
  (`app/search/contactpages.py`, Cache pro Domain 120 Tage in `offices`). Jede E-Mail und Telefonnummer
  wird auf ihrer Quellseite geprüft; steht sie dort nicht, wird sie verworfen (`contacts.confirmed`).
- **Keine Werbung:** Junckers schreibt nur persönliche Mails von Mensch zu Mensch. Erstkontakt ist eine
  benannte Person mit eigener Adresse vor info@; Anrede steht in `contacts.salutation`.
- **Mein CRM:** ein Projekt gehört genau einer Person. „Uninteressant“ löscht ein Projekt für alle
  und sperrt es für künftige Suchen. Verlorene und verworfene Projekte sind nur über den
  Status-Filter sichtbar.
- **Alerts:** nur nach Region getrennt; Suchbegriffe über Google News oder Google-Alerts-RSS-Feeds.
- **Lernen:** Claude leitet freitags Regeln aus den Entscheidungen des Teams ab; der Inhaber kann sie
  streichen oder ergänzen.

## E-Mails

- Mails an Projektkontakte (Erstkontakt, Nachfassen) öffnen sich in Outlook (mailto). Der Server
  verschickt sie nie.
- Der Server verschickt nur Systemmails, gestaltet als Premium-HTML: Freigaben, Passwort-Links,
  Einladungen und die Projektmail. Team-Mails gehen über `siemer@sposearch.de` (`SMTP_*`),
  COURT-MEMBER-Mails über `courtbuddy@sposearch.de` (`COURT_SMTP_*`).
- Projektmail: jeden Morgen um 7 Uhr, wenn es neue Projekte gibt; montags auch nur mit
  Nachfass-Terminen.

## Kosten und Zeitplan

- Websuche über alle Regionen **nur auf Knopfdruck** (Quellen → Komplette Suche starten, mit
  Bestätigung und Kostenschätzung). Kein Automatik-Lauf.
- Abendlauf um 20 Uhr (Europe/Berlin): Alerts, Vergabeportale (TED, simap, PNCP, SECOP),
  Kontaktsuche für höchstens 5 neue Projekte, fälliges Nachfassen.
- Alerts und Portal-Meldungen bewertet Claude Haiku. Keine automatischen Projektprüfungen
  (`HALLENRADAR_AUTO_VERIFY=0`).

## Arbeitsweise mit dem Inhaber

- Hochladen: Doppelklick auf `JSCAN hochladen.command` (sichert, lädt hoch, baut neu, prüft).
- Uploads und Serverbefehle führt der Inhaber selbst aus, Schritt für Schritt. Claude gibt die
  Befehle vor und greift nie selbst auf den Server zu.
  - Upload vom Mac: `rsync -av --exclude .venv --exclude data --exclude demo-data --exclude __pycache__ --exclude .pytest_cache --exclude .env hallenradar3/ root@<server>:/opt/jscan/`
  - Auf dem Server, vorher sichern: `cd /opt/jscan && docker compose stop app && cp -a data /root/jscan-data-$(date +%F-%H%M)`
  - Neu bauen und starten: `docker compose up -d --build`
- Server-Anmeldung nur per SSH-Schlüssel, Passwort-Login ist abgeschaltet, fail2ban läuft.
- Niemals Passwörter, API-Schlüssel oder Secrets in den Chat schreiben lassen oder in Dateien
  übernehmen. Sie stehen nur in `/opt/jscan/.env` auf dem Server.
- Committen nur, wenn der Inhaber es sagt. Das Repo hat (noch) keinen Remote.
- Der Projektordner liegt in „Dokumente“ und wird über iCloud synchronisiert. Deshalb nicht auf
  zwei Macs gleichzeitig arbeiten.
