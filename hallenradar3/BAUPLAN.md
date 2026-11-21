# Hallenradar 3 – Bauplan

Neufassung von Grund auf. Alte Daten werden nicht übernommen. Der alte Code im
übergeordneten Ordner bleibt unverändert als Nachschlagewerk liegen.

## Ziel

1. **Projektsuche (alle Nutzer):** findet laufend neue Projekte für Junckers-Holzböden (Sport, Wohnungsbau, Gewerblich)
   (Neubau, Sanierung, Wettbewerb, Ausschreibung) in
   - DACH: Deutschland, Österreich, Schweiz
   - Zentralamerika inkl. spanischsprachiger Karibik (Kuba, Dominikanische Republik, Puerto Rico)
   - Südamerika (alle Länder inkl. Guyana, Suriname, Französisch-Guayana)
2. **Google Alerts (alle Nutzer):** Alerts als RSS-Feed eintragen; neue Meldungen
   werden von Claude bewertet und als Projekt übernommen oder einem bestehenden
   Projekt als Quelle zugeordnet.
3. **Persönlicher Assistent (nur Inhaber):** prüft Projekte, analysiert sie,
   ermittelt öffentlich genannte Entscheider, entwickelt eine Kontaktstrategie,
   schreibt Entwürfe. E-Mails öffnen sich in Outlook bzw. dem Mailprogramm des
   Browsers, der Inhaber sendet sie dort selbst. Ab einem Termin liegt
   das Projekt beim Inhaber; mit „Zurück an den Assistenten am …“ übernimmt der
   Assistent wieder und legt zum Datum einen Nachfass-Entwurf vor.
4. **Court-Member-Bereich (Kollegen und Kunden):** Phase 2, siehe unten.

## Rollen, Regionen, Sprachen

| Rolle     | Projektsuche        | Notizen | Assistent                  | Court-Member    | Team verwalten |
|-----------|---------------------|---------|----------------------------|-----------------|----------------|
| `inhaber` | alle Regionen       | ja      | ja, alle Projekte          | alles           | ja             |
| `kollege` | nur eigene Region(en) | ja    | nur wenn der Inhaber ihn freischaltet, für übernommene Projekte | als Court Buddy | nein |
| `kunde`   | nein                | nein    | nein                       | eigene Courts   | nein           |

- Regionen: **DACH** (DE, AT, CH) und **Zentralamerika, Karibik & Südamerika** als eine Region.
  Bei der Registrierung wählt jeder eine Region; der Inhaber kann sie bei der Freigabe und später ändern.
- Kollegen mit Assistent übernehmen Projekte ihrer Region („Projekt übernehmen“); der Inhaber kann
  Projekte zuweisen. Dossier, Entwürfe und Nachfassen sieht nur der Bearbeiter und der Inhaber.
  Jeder mit Assistent hat ein eigenes Absenderprofil; der Assistent schreibt Analyse und Strategie
  in dessen Sprache.
- Alle Seiten auf Deutsch, Englisch und Dänisch (Auswahl in der Kopfzeile, gespeichert je Konto);
  Systemmails in der Sprache des Empfängers. Projektdaten (Titel, Beschreibung, Dossier, Notizen)
  übersetzt Claude Haiku 5.5 im Hintergrund in die Sprache des Lesers; jede Übersetzung wird
  gespeichert, das Original bleibt per „Originaltext anzeigen“ erreichbar. Entwürfe bleiben in
  der Sprache des Empfängers.
- Passwort vergessen: Link per Systemmail (1 Stunde gültig); zusätzlich kann der Inhaber unter
  Team einen Passwort-Link erzeugen (24 Stunden), und jeder ändert sein Passwort unter Mein Konto.
- Kollegen registrieren sich selbst; der Server schickt dem Inhaber eine Freigabe-Anfrage per
  E-Mail, und erst nach seiner Freigabe ist eine Anmeldung möglich. Kunden werden per Link eingeladen.

## Technik

- Python 3.12, FastAPI, SQLite, eine einzige Prozessinstanz auf dem VPS (Docker + Caddy).
- Claude über das offizielle `anthropic`-SDK, Modell `claude-opus-5-5`,
  serverseitige Fallbacks bei Ablehnungen eingeschaltet.
- Websuche über Claudes `web_search`/`web_fetch`. Ablauf in zwei Schritten:
  1. Recherche mit Websuche (Freitext mit Quellen),
  2. Extraktion in ein festes JSON-Schema (Structured Outputs, ohne Websuche).
  Ein Projekt wird nur gespeichert, wenn mindestens eine seiner Quellen in der
  Recherche tatsächlich abgerufen wurde. Erfundene Links fallen so heraus.
- Zeitplan im Server: Alerts alle 2 Stunden, Suche nachts (rotierend über Länder
  und Regionen), Nachfass-Termine täglich.
- Jede KI-Anfrage wird mit Tokens und Suchanzahl protokolliert (Kostenübersicht).

## Suchlogik

- Länder sind in Regionen aufgeteilt (Bundesländer, Bundesstaaten). Jede Region
  wird mit mehreren Suchschwerpunkten abgefragt (Neubau, Sanierung,
  Wettbewerb/Ausschreibung, Ratsbeschluss/Haushalt), in den Landessprachen.
- Bekannte Projekte des Landes werden mitgegeben, damit Claude nach Neuem sucht
  und Bekanntes aktualisiert.
- Zusammenführen: gleiches Land + ähnlicher Ort + ähnlicher Titel → ein Projekt,
  neue Quellen werden angehängt.
- Erweiterbar über Portal-Anbindungen (`app/search/sources/`), z. B. TED (DE/AT),
  simap.ch, PNCP (Brasilien), SECOP (Kolumbien).

## Projektstatus

`neu → geprüft → strategie → kontaktiert → termin (beim Inhaber) → nachfassen
(Assistent ab Datum) → gewonnen / verloren`, außerdem `verworfen`.

## Rechtlicher Rahmen

- Keine automatische Kontaktaufnahme und kein Mailversand über den Server: Entwürfe und
  Einladungen öffnen sich in Outlook, gesendet wird dort vom Menschen (UWG §7, DSGVO).
- Personen werden nur mit öffentlich genannter beruflicher Rolle und Quelle erfasst.
- Kein automatisches LinkedIn-Anschreiben (Nutzungsbedingungen).

## Phasen

1. Grundgerüst, Login, Rollen, Einladungen ✔
2. Projektsuche + Google Alerts + Kostenprotokoll ✔
3. Assistent mit Entwürfen (Öffnen in Outlook), Übergabe und Nachfassen ✔
4. Oberfläche (Radar, Projekt, Assistent, Quellen, Team, Kosten) ✔
5. Docker-Betrieb und Tests ✔
6. LinkedIn (Inhaber und Kollegen, je eigenes Konto) ✔: Übersicht, Redaktion, Redaktionsplan mit
   automatischer Veröffentlichung (bis 20 Bilder, Video oder PDF), Projekte und Verbindungen,
   Suche, Aktionen (Kommentarvorschläge), gemeinsame Wissensdatenbank mit Link-Import, Profil mit
   persönlicher Marke und Profilcheck, Hilfe. Alle KI-Funktionen über Claude. Das Firmenwissen
   fließt auch in die Strategien des Assistenten ein.
7. Court-Member-Bereich ✔: Der Inhaber macht Kollegen unter Team zu Court Buddies. Buddies laden
   ihre Kunden ein (Organisation, Kontakt, Sprache), legen Courts mit Foto, Beschreibung und
   Dokumentenbibliothek an. Kunden sehen ihren Buddy, ihre Courts und Dokumente, senden
   Serviceanfragen und J-SHOP-Bestellanfragen (Mengenrechner aus dem bisherigen Katalog).
   Anfragen liegen beim Buddy unter COURT-MEMBER → Anfragen; der Server schickt ihm nur einen
   Hinweis per Systemmail, die Antwort geht über Outlook. Ohne Buddy landen Kunden beim Inhaber.
   Löschen von Kunden und Courts nur durch den Inhaber, mit Eingabe des Namens.
8. Portale und Suchplan ✔: TED (DE/AT/CH), simap.ch, PNCP (Brasilien, täglich alle Concorrências
   plus Stichwortsuche) und SECOP II (Kolumbien) werden jede Nacht abgefragt, vorgefiltert und von
   Claude bewertet. Die Websuche läuft am Wochenende über alle Regionen aus mehreren Blickwinkeln
   (seit Phase 10: je Junckers-Bereich plus Architekten und Wettbewerbe). Ein Quellenverzeichnis je Land steht unter „Quellen“. Montags geht an
   jede Person mit Radar-Zugang eine Mail mit den neuen Projekten ihrer Regionen.
9. CRM und Ansprechpartner ✔: Jedes Projekt bekommt einen Kontaktvorschlag (Kontaktsuche mit
   Quellenbeleg, nachts und beim Öffnen). Alle im Team schreiben ohne Assistent eine individuelle
   Erstkontakt-Mail (Claude, geöffnet in Outlook); das Projekt landet dann in ihrem CRM. „Mein CRM“
   zeigt die eigenen Projekte nach Stand mit Ansprechpartner. „Uninteressant“ löscht ein Projekt für
   alle und sperrt es für künftige Suchen (der Inhaber kann es unter Quellen wieder zulassen). Der
   Inhaber gibt und entzieht Rechte per Haken, sperrt oder löscht Konten.
10. Junckers-Bereiche ✔: Suche, Portale, Alerts und Assistent arbeiten nach einer gemeinsamen
   Abgrenzung (junckers.de/.com): Sport, Wohnungsbau und Gewerblich. Jedes Projekt trägt seinen
   Bereich (Filter im Radar, korrigierbar); die Wochenendsuche hat je Bereich einen Blickwinkel.
11. Alerts und Lernen ✔: Alarme zeilenweise anlegen – Suchbegriffe je Land (JSCAN fragt Google News
   ab) oder Google-Alerts-Feeds –, pausieren, entfernen. Bestandsprüfung gegen die Junckers-Abgrenzung.
   JSCAN lernt jeden Freitag aus den Entscheidungen des Teams (CRM, Kontakte, Gewinne vs. entfernte
   Projekte mit Grund) Regeln und Suchbegriffe, die Websuche, Alerts, Portale und Bestandsprüfung
   nutzen; der Inhaber sieht, streicht und ergänzt sie und sieht je Kanal Treffer und Rauschen.
12. Premium-Mails ✔: Wochenmail in Kacheln (Kennzahlen, Projektkacheln mit Ansprechpartner, CRM-Block,
   Bereiche je Person wählbar, Vorschau). Einladungen (Team vom Hauptpostfach, Court Member vom
   Court-Buddy-Postfach), Passwort-Links und Freigaben als gestaltete Mails mit Reply-To. Eigener Reiter
   Alerts mit Sortierung durch Claude und Recht „Alerts verwalten“.
13. Möglich: weitere Portale mit offener Schnittstelle (z. B. Mercado Público Chile mit Ticket,
   ComprasMX), sobald sich zeigt, wo die Websuche Lücken lässt.
