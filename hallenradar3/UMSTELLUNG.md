# Umstellung auf JSCAN (sposearch.de)

JSCAN ersetzt das bisherige Hallenradar auf dem VPS. Alte Daten werden nicht übernommen. Sie werden
vorher aber vollständig gesichert.

Platzhalter in den Befehlen:

- `SERVER`: deine Anmeldung am VPS, z. B. `root@203.0.113.10`.
- Bist du nicht als `root` angemeldet, setze `sudo` vor die Befehle auf dem Server.

Der DNS-Eintrag von `sposearch.de` zeigt schon auf den VPS. Daran ändert sich nichts.

## Vorher erledigen

- [ ] Claude-API-Schlüssel anlegen (console.anthropic.com → API Keys) und ein Ausgabenlimit
      setzen (Limits).
- [ ] Den Schlüssel im Passwortmanager speichern, nicht per Chat oder Mail weitergeben.

Systemmails gehen wie bisher über das bestehende Postfach `siemer@sposearch.de`. Dessen Passwort
steht schon in der alten `.env` und wird in Schritt 3 übernommen.

## 1. Altes System sichern und stoppen

Auf dem Server (`ssh SERVER`):

```bash
cd /opt/sposearch
docker compose --project-directory . -f web/selfhost/compose.yaml down
tar czf /root/sposearch-alt-$(date +%F).tar.gz -C /opt sposearch
ls -lh /root/sposearch-alt-*.tar.gz
```

Ab jetzt ist sposearch.de offline, bis JSCAN läuft. Plane dafür etwa 15 Minuten ein.

Die Sicherung enthält die alte Datenbank und die alte `.env` mit Passwörtern. Lade sie auf den Mac
und bewahre sie sicher auf. Auf dem Mac im Terminal:

```bash
scp 'SERVER:/root/sposearch-alt-*.tar.gz' ~/Documents/
```

Den Ordner `/opt/sposearch` lässt du vorerst gestoppt stehen. Löschen erst, wenn JSCAN ein paar
Wochen sauber läuft.

## 2. JSCAN auf den Server kopieren

Einmalig auf dem Server, falls `rsync` dort fehlt (Rocky/Alma/RHEL):

```bash
dnf install -y rsync
```

Dann auf dem Mac:

```bash
rsync -av --exclude .venv --exclude data --exclude demo-data --exclude __pycache__ --exclude .pytest_cache --exclude .env /Users/harm/Documents/ChatGPT/Hallenradar/hallenradar3/ SERVER:/opt/jscan/
```

## 3. Einstellungen anlegen

Auf dem Server:

```bash
cd /opt/jscan
umask 077
cp env.example .env
install -d -m 0700 -o 10001 -g 10001 data
nano .env
```

In `nano` diese Zeilen ausfüllen, dann mit `Strg+O`, `Enter` und `Strg+X` speichern:

| Zeile | Wert |
|---|---|
| `ANTHROPIC_API_KEY=` | dein Claude-Schlüssel |
| `SMTP_USER=` | `siemer@sposearch.de` |
| `SMTP_PASSWORD=''` | Wert von `SMTP_PASSWORD` aus der alten `.env`, zwischen die einfachen Anführungszeichen |
| `SMTP_FROM=` | `siemer@sposearch.de` |
| `LINKEDIN_CLIENT_ID=` / `LINKEDIN_CLIENT_SECRET=''` | Werte aus der alten `.env` |

Die Werte des alten Systems zeigt dieser Befehl an. Er gibt Passwörter im Klartext aus, also nicht
abfotografieren oder weiterschicken:

```bash
grep -E '^(SMTP_PASSWORD|LINKEDIN_)' /opt/sposearch/.env
```

Alles andere kann so bleiben.

## 4. Starten

```bash
docker compose up -d --build
docker compose ps
docker compose logs app | grep Einrichtungscode
```

Der letzte Befehl zeigt den Einrichtungscode, z. B. `3F9A-07C2-B1D4`. Nur mit diesem Code lässt
sich das Inhaberkonto anlegen, damit kein Fremder es sich vorher holt.

## 5. Inhaberkonto anlegen

`https://sposearch.de` öffnen, Name, E-Mail, ein neues Passwort (mindestens 12 Zeichen) und den
Einrichtungscode eintragen. Danach ist der Code verbraucht.

## 6. Prüfen

- [ ] **Einstellungen:** Claude ist verbunden, Mailversand eingerichtet.
- [ ] **Quellen → Vergabeportale:** „Jetzt abrufen“ läuft ohne Fehler durch.
- [ ] **Registrierung:** Testkonto in einem privaten Browserfenster registrieren. Die Freigabe-Mail
      muss bei dir ankommen.
- [ ] **Quellen:** eine Websuche für eine Region starten und danach die **KI-Kosten** ansehen.
- [ ] **LinkedIn → Profil:** Konto verbinden.

## Wenn etwas hakt

```bash
cd /opt/jscan
docker compose logs --tail 100 app
```

Zurück zum alten System:

```bash
cd /opt/jscan && docker compose down
cd /opt/sposearch && docker compose --project-directory . -f web/selfhost/compose.yaml up -d
```

## Später: Update einspielen

Auf dem Mac den `rsync`-Befehl aus Schritt 2 wiederholen, dann auf dem Server:

```bash
cd /opt/jscan
docker compose up -d --build
```
