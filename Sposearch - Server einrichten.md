# Hallenradar unter sposearch.de

Hallenradar läuft vollständig im Browser. Die Website speichert Projekte, CRM-Verlauf und Wiedervorlagen zentral in SQLite auf deinem Server. Caddy stellt HTTPS bereit. Registrierung, Anmeldung und Benutzerfreigabe erfolgen in Hallenradar. Ein Junckers-Konto, Microsoft 365 und SharePoint sind für diese Ausgabe überflüssig.

## 1. Domain und Server

Registriere `sposearch.de` bei IONOS. Du brauchst außerdem einen Linux-VPS mit öffentlicher IPv4-Adresse und installiertem Docker samt Compose-Plugin. Der Server kann bei IONOS oder einem anderen Anbieter liegen. Die Domain allein stellt keinen Server bereit.

1. Öffne in IONOS **Domains & SSL → sposearch.de → DNS**.
2. Setze den **A-Eintrag** für `@` auf die öffentliche IPv4-Adresse deines VPS. Falls ein AAAA-Eintrag existiert, verwende dort die IPv6-Adresse desselben Servers oder entferne den Eintrag, wenn du IPv6 nicht nutzt.
3. Erlaube am VPS eingehend TCP-Port 80 und 443. Caddy benötigt sie für HTTPS und die Weiterleitung von HTTP. Der Python-Dienst läuft im internen Docker-Netzwerk. [IONOS DNS-Anleitung](https://www.ionos.de/hilfe/domains/ip-adresse-konfigurieren/domain-mit-statischer-ip-adresse-verbinden) · [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)

## 2. Anwendung auf dem VPS starten

Übertrage das ZIP auf den VPS und entpacke es in einen eigenen Ordner. Führe die Befehle in diesem Ordner aus. Docker und das Compose-Plugin müssen verfügbar sein.

```sh
umask 077
cp web/selfhost/env.example .env
sudo install -d -m 0700 -o 10001 -g 10001 data
```

Bearbeite `.env` in einem Editor. `HALLENRADAR_DOMAIN` ist schon auf `sposearch.de` gesetzt. Den OpenAI-API-Schlüssel kannst du nach der Anmeldung unter **Mein Konto → Benutzerfreigaben → OpenAI-Schlüssel für die Recherche** speichern. Bestätige die Änderung mit deinem Admin-Passwort. Der Schlüssel wird serverseitig in `data/.openai-key` gespeichert und in der Oberfläche nur als „hinterlegt“ angezeigt. Falls du den Schlüssel bisher in `.env` hinterlegt hast, kann die Anwendung ihn weiter verwenden, bis du einen neuen im Admin-Bereich speicherst.

Starte den Dienst:

```sh
docker compose --project-directory . -f web/selfhost/compose.yaml up -d --build
docker compose --project-directory . -f web/selfhost/compose.yaml ps
```

Lege danach einmalig dein Administratorkonto an. Ersetze die Beispieladresse durch deine eigene. Das Passwort gibst du verdeckt im Terminal ein:

```sh
docker compose --project-directory . -f web/selfhost/compose.yaml exec app python -m web.auth harm@example.com
```

Öffne `https://sposearch.de/` und melde dich mit deinem Administratorkonto an. Kollegen wählen auf derselben Seite **Registrieren**. Unter **Mein Konto → Benutzerfreigaben** kannst du neue Konten freigeben oder später sperren. Die Freigabe gibt Zugriff auf den gemeinsamen Radar- und CRM-Bestand. Die E-Mail-Adresse dient als Anmeldename. Bitte prüfe selbst, wem das jeweilige Konto gehört.

Unter **Benutzerfreigaben** kannst du ein registriertes Konto nach einer Bestätigung endgültig löschen oder einem freigegebenen Konto einen Passwort-Link senden. Benutzer können den Link auch über **Passwort vergessen?** anfordern. Der Link ist einmalig und 30 Minuten gültig. Beim Speichern des neuen Passworts werden bisherige Sitzungen beendet. Eine eingerichtete Authenticator-App wird bei der nächsten Anmeldung weiterhin abgefragt.

Unter **Mein Konto → Authenticator-App** kann jedes freigegebene Konto die zweite Stufe aktivieren. Gib dein Passwort ein, scanne den QR-Code oder übertrage den Einrichtungsschlüssel manuell und bestätige den sechsstelligen Code. Bewahre die angezeigten Einmalcodes getrennt vom Passwort auf. Bei einer späteren Anmeldung ist zusätzlich zum Passwort ein App-Code oder ein Wiederherstellungscode nötig.

Unter **Recherche, Bericht und Excel** findest du die Suche. Auf dem iPhone öffnest du dieselbe Adresse in Safari und wählst **Teilen → Zu Home-Bildschirm hinzufügen → Als Web-App öffnen**. [Apple-Anleitung](https://support.apple.com/de-de/guide/iphone/iphea86e5236/ios)

Wenn eine frühere Version mit Caddy-Passwortschutz läuft, übernimm beim Aktualisieren die neuen Compose- und Caddy-Dateien und lege dein Administratorkonto wie oben beschrieben an. Vorhandene Projekte bleiben in `data/hallenradar.sqlite3`. Frühere Caddy-Benutzer erhalten über die Registrierung neue Anwendungskonten.

## 3. Vorhandenen Bestand übernehmen

Für eine einmalige Übernahme kopiere das Webpaket auch auf den bisherigen Rechner und entpacke es. Wenn du dort bereits Python hast, führe im entpackten Ordner diesen Befehl mit deinem tatsächlichen Datenpfad aus:

```sh
python3 -m web.migrate export "/Pfad/zu/hallenradar-daten" > hallenradar-import.json
```

Unter Windows kannst du im Terminal `py -3` anstelle von `python3` verwenden. Übertrage die erzeugte Datei vertraulich auf den VPS und führe dort im entpackten Ordner aus:

```sh
docker compose --project-directory . -f web/selfhost/compose.yaml exec -T app python -m web.migrate import < hallenradar-import.json
```

Der Import übernimmt Projekt-IDs und CRM-Aktivitäten. Er kann mit derselben Datei wiederholt werden. Die Importdatei enthält deine Projektdaten und gehört außerhalb des Webangebots. Im täglichen Betrieb arbeitest du auf allen Geräten ausschließlich über die Webadresse.

## E-Mail-Versand über siemer@sposearch.de

Der Absender und SMTP-Benutzer sind im Serverpaket auf `siemer@sposearch.de` voreingestellt. Die Anwendung nutzt `smtp.ionos.de` auf Port `465` mit TLS. Das Postfach muss bei IONOS angelegt sein. Ergänze im Verzeichnis `/opt/sposearch` in der Datei `.env` folgende Zeile. Ersetze den Platzhalter im Editor durch das Passwort dieses Postfachs:

```dotenv
SMTP_PASSWORD='POSTFACHPASSWORT'
```

Die Empfängeradresse der Registrierungsanfrage ist standardmäßig die E-Mail-Adresse deines Admin-Kontos. Bei Bedarf lässt sie sich in `.env` mit `HALLENRADAR_ADMIN_EMAIL` ändern. Nach der Freigabe erhält das freigegebene Konto eine Mail. Die Mail-Links öffnen die betreffende Anfrage im Admin-Bereich. Die Freigabe oder Ablehnung wird dort nach der Anmeldung bestätigt. Fehlgeschlagene Zustellungen werden erneut versucht. [IONOS-Anleitung zu SMTP](https://www.ionos.de/hilfe/e-mail/allgemeine-themen/serverinformationen-fuer-imap-pop3-und-smtp/)

Lade die Konfiguration neu:

```sh
docker compose --project-directory . -f web/selfhost/compose.yaml up -d
```

## Bestehende Installation aktualisieren

Lade das Update vom Mac hoch:

```sh
scp "/Users/harm/Documents/ChatGPT/Hallenradar/Downloads/Sposearch - Hallenradar Web Update.zip" root@217.154.79.200:/root/sposearch-update.zip
ssh root@217.154.79.200
```

Führe auf dem VPS aus:

```sh
cd /opt/sposearch &&
unzip -t /root/sposearch-update.zip &&
umask 077 &&
test -s data/hallenradar.sqlite3 &&
unzip -o /root/sposearch-update.zip -d /opt/sposearch &&
docker compose --project-directory . -f web/selfhost/compose.yaml build app &&
docker compose --project-directory . -f web/selfhost/compose.yaml stop app &&
tar -czf "/root/sposearch-daten-vor-update-$(date +%Y%m%d-%H%M%S).tar.gz" data &&
docker compose --project-directory . -f web/selfhost/compose.yaml up -d &&
docker compose --project-directory . -f web/selfhost/compose.yaml ps
```

Das ZIP enthält weder die bestehende `.env` noch die Datenbank. Registrierungen, CRM und dein Admin-Konto bleiben beim Update im bestehenden Datenverzeichnis. Lade die Website nach dem Neustart neu. Vorhandene CRM-Projekte erscheinen automatisch in den neuen Zeilen mit ihrem gespeicherten Status und ihrer Wiedervorlage. Im Bericht stehen vorhandene Radarprojekte zur Auswahl. Hinterlegte Kontakte werden beim nächsten Öffnen eines E-Mail-Entwurfs übernommen. Englisch ist die Standardsprache. Die Sprachauswahl listet danach Deutsch und Dänisch. Bestehende Konten behalten ihre gespeicherte Profilsprache. Jeder Benutzer kann seine Profilsprache unter **Mein Konto** ändern. Projekttexte und CRM-Notizen werden mit dem hinterlegten API-Schlüssel in die Profilsprache übersetzt und zwischengespeichert. Bericht und Excel öffnen sofort. Solange die Übersetzung läuft, können noch Originaltexte erscheinen. Für die übersetzte Fassung Bericht neu laden oder Excel erneut herunterladen. Im Bericht führen Sprunglinks zu den Länderabschnitten. Rechercheläufe können gleichzeitig laufen, wenn sich ihre Länder im Arbeitsbereich nicht überschneiden.


Der Radar und seine Suchergebnisse sind für alle freigegebenen Konten gemeinsam. Nutzer sehen im CRM nur ihre eigenen Projekte. Im Radar und Bericht bleibt das Kürzel des zuständigen Kontos sichtbar. Es besteht aus den ersten drei Zeichen vor dem @ der E-Mail-Adresse.

Der Admin kann unter **CRM → CRM-Projekte aller Nutzer anzeigen** die Projekte und Verläufe aller Konten einsehen. In der Detailansicht kann er ein Projekt wieder freigeben oder über **Gesamtes CRM zurücksetzen** sämtliche Projekte freigeben. Beim Bestätigen werden die betroffenen Zuordnungen, CRM-Status, Wiedervorlagen und Notizen gelöscht. Die Projekte bleiben zur erneuten Übernahme im Radar.

CRM-Projekte aus früheren Versionen ohne Zuordnung erscheinen im Administratorkonto. Wird ein zuständiges Konto gelöscht, bleiben seine Projekte mit Kürzel für den Admin verfügbar. Die App bietet unter **Hilfe** eine Schritt-für-Schritt-Anleitung auf Deutsch, Englisch und Dänisch.


## Arbeitsbereiche

DACH übernimmt den vorhandenen Bestand und den bisherigen Zugriff bestehender Konten. EMEA & Afrika beginnt mit einem eigenen, leeren Radar und CRM. Unter **Mein Konto → Benutzerfreigaben** vergibst du Zugriff auf einen oder beide Bereiche und speicherst ihn mit **Zugriff speichern**. Das Admin-Konto hat Zugriff auf beide. Ein CRM-Reset erfasst nur den gerade geöffneten Bereich.



## Radar, CRM und Erinnerungen

Links findest du **Radar**, **CRM** und **Aktualisieren**. Auf schmalen Bildschirmen stehen die drei Punkte oberhalb der Ansicht. Für neue Projekte verschickt Hallenradar eine Sammelmail an freigegebene Nutzer des jeweiligen Arbeitsbereichs. Beim Einspielen des Updates gilt der vorhandene Radarbestand als Ausgangspunkt. Für fällige Wiedervorlagen erhält das zuständige Konto je Termin eine Erinnerung. Bereits fällige, offene Wiedervorlagen werden berücksichtigt. Der Versand läuft auf dem Server über die vorhandene SMTP-Konfiguration und funktioniert auch bei geschlossenem Browser.

## LinkedIn und Redaktion

Öffne **LinkedIn** in der Kopfzeile. Unter **Profil** verknüpfst du dein persönliches LinkedIn-Konto. Verbindung, Entwürfe und Redaktionsplan sind pro Hallenradar-Konto getrennt. Unter **Suche** kannst du Stichwörter, Branche, Ort, Person und Firma zu einer Suchanfrage kombinieren. Die Vorschau zeigt, was an LinkedIn übergeben wird. Die Ergebnisse öffnen sich in LinkedIn. Dort kannst du unter **Alle Filter** etwa den Netzwerkgrad oder einen genauen Ort einstellen. In der **Wissensdatenbank** können freigegebene Hallenradar-Nutzer Unternehmenswissen mit Quellenlinks ablegen. Unter **Redaktion · Ideen & Texte** kannst du aus einem Briefing einen Entwurf erzeugen, bearbeiten und in deinen persönlichen **Redaktionsplan** übernehmen. Die Redaktion zieht passende Einträge aus der gemeinsamen Wissensdatenbank heran. Du kannst zusätzlich einen konkreten Eintrag auswählen. **Eingeplant** speichert Datum und Uhrzeit in der Zeitzone deines Geräts. Bei gültiger Verknüpfung veröffentlicht Sposearch den Beitrag zum Termin auf deinem persönlichen LinkedIn-Profil und verschiebt ihn nach bestätigter Veröffentlichung ins **Archiv**. Du kannst pro Entwurf ein Bild, Video oder PDF bis 25 MB anhängen. Unter **Profil** kannst du deinen Profilslogan und Info-Text prüfen lassen und die Vorschläge in LinkedIn übernehmen. Die KI-Funktionen nutzen den bereits hinterlegten OpenAI-API-Schlüssel.


Unter **Profil** kannst du deine persönliche Marke mit Identität, Tonalität, Schreibsprache und privaten Referenzbildern speichern. Die gespeicherten Textangaben dienen als Grundlage für den Profilcheck und neue Entwürfe.

Der interne Name wird bei einer neuen persönlichen Marke mit dem Hallenradar-Kontonamen vorausgefüllt. Über **LinkedIn-Daten abrufen** kannst du den aktuellen Anzeigenamen in einer Vorschau prüfen und übernehmen. Ein verfügbares LinkedIn-Foto erscheint in beiden Kopfzeilen. Profilslogan und Info-Text ergänzt du in Hallenradar. Vorschläge aus dem Profilcheck kannst du in die persönliche Marke übernehmen und anschließend speichern. Gespeicherte Angaben fließen in den Profilcheck, die Redaktion, Wissensantworten und persönliche CRM-E-Mail-Entwürfe ein.

Unter **Projekte und Verbindungen** werden Radarprojekte aus den freigegebenen Arbeitsbereichen angezeigt. Öffne die vorbereiteten Suchanfragen in LinkedIn, um Profile, Organisationen und Beiträge zu prüfen. Die KI kann aus den Radar-Fakten und deinem Schreibstil einen Kontaktvorschlag erstellen. Nachrichten sendest du selbst.

Der letzte Menüpunkt **Hilfe** erklärt den LinkedIn-Bereich Schritt für Schritt in der Profilsprache.


### LinkedIn-Veröffentlichung auf IONOS einrichten

1. Lege im [LinkedIn Developer Portal](https://www.linkedin.com/developers/apps) eine App an. Aktiviere **Sign In with LinkedIn using OpenID Connect** und **Share on LinkedIn**.
2. Hinterlege unter **Auth** die Redirect-URL `https://sposearch.de/api/editorial/linkedin-callback`.
3. Hinterlege Client-ID und Client Secret in `/opt/sposearch/.env` unter `LINKEDIN_CLIENT_ID` und `LINKEDIN_CLIENT_SECRET`. Starte den App-Dienst anschließend mit `docker compose --project-directory . -f web/selfhost/compose.yaml up -d app` neu.
4. Öffne **LinkedIn → Profil → Mit LinkedIn verbinden** und bestätige die Freigabe. Plane einen Beitrag unter **Redaktionsplan → Eingeplant**. Du kannst den Termin dort ändern. Alte Planungseinträge ohne Uhrzeit werden erst nach erneuter Terminwahl veröffentlicht.
5. Prüfe unter **Archiv** den Link zum veröffentlichten Beitrag. Wenn LinkedIn eine Freigabe nicht mehr akzeptiert, verbinde das Konto erneut und speichere einen neuen Termin. Bei einem unklaren Ergebnis prüfe zuerst auf LinkedIn, ob der Beitrag bereits erschienen ist.

LinkedIn bestimmt die Gültigkeit der Freigabe. Wenn LinkedIn deiner App einen Refresh-Token ausstellt, nutzt Sposearch ihn automatisch. Direkt auf LinkedIn geplante Beiträge werden nicht importiert.


Bei der Anmeldung ist nach dem Passwort ein zweiter Schritt nötig, sobald ein Passkey oder eine Authenticator-App eingerichtet ist. Nach 12 Stunden ohne Bedienung läuft die Sitzung serverseitig ab. Automatische Aktualisierungen verlängern sie nicht. Das LinkedIn-Profilfoto wird bei der Verbindung lokal gespeichert und beim erneuten Verbinden aktualisiert.

## Daten sichern

Die gemeinsame Datenbank liegt in `data/hallenradar.sqlite3`. Sichere das Verzeichnis regelmäßig bei gestopptem App-Dienst oder mit der SQLite-Backupfunktion. Beim Update das Verzeichnis `data` sowie `.env` beibehalten. Die Sicherung enthält auch Konten und Authenticator-Schlüssel. Bewahre sie geschützt auf.


## COURT-MEMBER

Öffne in JSCAN unter **Mein Konto** die **COURT-MEMBER-Administration**. Lege einen Court Buddy an oder weise einem bestehenden JSCAN-Nutzer diese Aufgabe zu. Lade den Kunden ein und wähle seinen Buddy. Erstelle danach den KI-Einladungsentwurf und öffne ihn in Outlook zum Prüfen und Senden. Alternativ gib den einmaligen Einladungslink sicher an die Person weiter. Er gilt 72 Stunden. Nach dem Setzen des Passworts meldet sich der Kunde über **COURT-MEMBER** an.

Court Buddies öffnen in JSCAN **COURT-MEMBER**, bearbeiten die Kontaktdaten ihrer zugeordneten Kunden und legen Courts mit Standort, Beschreibung und Dokumenten an. Pro Datei sind bis zu 15 MB möglich. Unterstützt werden PDF, JPG, PNG, DWG, DXF, DOCX, XLSX und ZIP.

Kunden können unter **Service** eine Nachricht an ihren Court Buddy einreichen. Unter **YOUR COURTS** finden sie ihre Courts und Dateien. Unter **J-SHOP** wählen sie den Court und Produktmengen. Die Anfrage geht über die bestehende IONOS-SMTP-Konfiguration an den Buddy. Preis und Lieferung werden anschließend vereinbart.


## Einladungen über Outlook und individuelle E-Mails

Court Buddies können unter COURT-MEMBER selbst Kunden einladen. Diese Kunden werden automatisch ihrem eigenen Buddy-Konto zugeordnet. Nur Administratoren können andere Buddies auswählen oder neue Buddy-Konten anlegen. Ein Buddy kann Einladungslinks ausschließlich für seine eigenen Kunden erneuern.

Nach „Einladungslink erstellen“ erscheint oben der Link. Wähle „KI-Einladung für Outlook vorbereiten“, prüfe den Text und klicke „In Outlook / E-Mail-App öffnen“. Outlook muss auf deinem Gerät als Standard-Mailprogramm eingerichtet sein. Prüfe das Absenderkonto in Outlook und klicke dort auf „Senden“. Die App versendet diese Einladung nicht automatisch und kann den Versand in Outlook nicht bestätigen. Alternativ kannst du den Text kopieren. Der Link gilt 72 Stunden; ein neuer Link macht den bisherigen ungültig.

Die Einladung verwendet die Sprache des Kunden. Die persönliche Ansprache wird neu mit KI formuliert. Links und Gültigkeitsangaben ergänzt das System unverändert. Auch die bestehenden automatischen E-Mails (Registrierung, Freigabe, Passwort-Reset, Erinnerungen, Service und Bestellanfragen) erhalten bei verfügbarer KI eine frisch formulierte Ansprache. Dafür wird der hinterlegte OpenAI-Schlüssel verwendet. Zugangstokens in URLs werden nicht an die KI übermittelt. Bei einer KI-Störung werden automatische Benachrichtigungen mit dem bisherigen Sachtext verschickt; der Outlook-Entwurf zeigt eine Fehlermeldung und kann erneut angefordert werden. Sprachliche Ähnlichkeiten lassen sich bei KI-Texten nicht vollständig ausschließen.


## Court-Startseite, J-SHOP und neues Court-Postfach (14.11.2026)

Auf der Startseite stehen alle eigenen Courts mit Dateien und direkten Service-/J-SHOP-Buttons. Der angeklickte Court ist im Formular bereits ausgewählt. Im Shop zunächst Farbe bzw. Glanzgrad und Gebinde auswählen, Maße eingeben und „Berechnen und zur Anfrage hinzufügen“ wählen. Mehrere Farben können als getrennte Positionen aufgenommen und einzeln entfernt werden. Vor dem Senden Court und Positionen prüfen.

Berechnungsgrundlagen: HP Sport Linemarking 120 m × 5 cm pro Liter, proportional zur Linienbreite. Flächenbedarf als Spanne bei 6–8 m²/L; Gebinde werden mit 6 m²/L geplant. HP800 SPORT 10 m²/L je Auftrag, 1 oder 2 Aufträge. WB PRIMER 8 m²/L je Auftrag; Clear nur 1 Auftrag, White/Nordic 1 oder 2. Gebinde werden immer aufgerundet; keine zusätzliche Reserve. Technische Daten und Produktlinks sind im Katalog hinterlegt. Gebinde inklusive Härter bei HP800 und Linemarking.

Automatische Service-, Bestell- und Passwort-Mails an Court Member verwenden jetzt ausschließlich courtbuddy@sposearch.de. Nach Upload und vor Neustart in `/opt/sposearch/.env` ergänzen:

```dotenv
COURT_SMTP_HOST=smtp.ionos.de
COURT_SMTP_PORT=465
COURT_SMTP_USER=courtbuddy@sposearch.de
COURT_SMTP_PASSWORD='HIER_DAS_PASSWORT_DES_NEUEN_POSTFACHS'
```

Das echte Postfachpasswort direkt auf dem Server eintragen, nicht im Chat. Einfache Anführungszeichen verhindern die Interpretation von Dollarzeichen durch Compose. Anschließend `docker compose --project-directory . -f web/selfhost/compose.yaml up -d` ausführen. Die bisherigen SMTP-Einstellungen für JSCAN unverändert lassen. Ohne Court-Passwort ist der Court-Versand nicht eingerichtet; bestehende Court-Anfragen bleiben in der Warteschlange.

Outlook-Einladungen bleiben manuell: Das Postfach courtbuddy@sposearch.de in Outlook einrichten und im Entwurf als Absender auswählen. Ein mailto-Link kann das Absenderkonto nicht festlegen. Ohne Zugriff auf dieses Postfach kann der Buddy nicht von dieser Adresse senden.


### Löschen durch den Administrator

Unter COURT-MEMBER → Court Member kann nur der Admin ein Kundenkonto löschen. Dabei werden auch die zugehörigen Courts, Dateien, Sitzungen, Einladungslinks und noch nicht versendeten Court-Anfragen gelöscht. Zum Löschen muss der angezeigte Kundenname eingegeben werden. Einzelne Courts lassen sich im aufgeklappten Court-Bereich löschen; das entfernt auch deren Dateien, erhält aber das Kundenkonto und andere Courts. Court Buddies und Kunden besitzen keine Löschberechtigung. Bereits versendete E-Mails werden nicht zurückgerufen.


### Court-Foto

Als zuständiger Buddy oder Admin unter COURT-MEMBER den Kunden und dessen Court öffnen. Unter „Court-Foto hochladen“ ein JPG-, PNG- oder WebP-Bild wählen (maximal 10 MB und 50 Megapixel). Bei einem neuen Court diesen zuerst speichern. Das Foto wird automatisch verkleinert und als Vorschaubild auf der Kundenstartseite, unter YOUR COURTS und in der Buddy-Verwaltung angezeigt. Mit „Court-Foto ersetzen“ lässt es sich aktualisieren. Andere Kunden und fremde Buddies können das Foto nicht abrufen. Beim Löschen des Courts wird auch das Foto gelöscht.


### Neue Court-Oberfläche

J-SHOP verwendet breite Produktkarten und auf kleinen Geräten eine Spalte. Jeder Court besitzt genau ein eigenes Profilbild. Die getrennte Dokumentenbibliothek sortiert Dateien automatisch nach Zeichnungen/Plänen, Dokumenten, Bildern, Tabellen und Archiven. Innerhalb der Gruppen wird alphabetisch sortiert. Über die Suche lassen sich Dateinamen und Dateitypen filtern. Die Bibliothek steht dem zugeordneten Kunden, seinem Court Buddy und dem Admin zur Verfügung.

Auf der Anmeldeseite steht COURT-MEMBER in einem eigenen dunklen Bereich unter JSCAN. „Zum COURT-MEMBER Login“ öffnet die Anmeldung direkt in diesem Bereich. Kunden werden weiterhin eingeladen; die freie Registrierung gehört zu JSCAN.


### Kompakte Court-Bilder und Dateien löschen

Court-Profilbilder werden als WebP mit maximal 1024 Pixeln Kantenlänge gespeichert. Unterstützt werden JPG, PNG und WebP bis 10 MB und 50 Megapixel. Große JPGs werden schon beim Decodieren verkleinert. Fehlermeldungen stehen direkt beim Upload-Button. Jedes Court besitzt weiterhin genau ein Profilbild.

Bilder in der Dokumentenbibliothek werden bei gleichem Pixelinhalt und gleicher Auflösung verlustfrei nach WebP optimiert. Wenn das neue Format größer wäre, bleibt die vorhandene kleinere Bilddatei erhalten. PDF, DWG, DXF und sonstige Dokumente werden nicht verändert.

Der Administrator und der zugeordnete Court Buddy können einzelne Dateien oder das Profilbild löschen. Dafür gibt es einen Löschbutton mit Namensbestätigung. Kunden und fremde Buddies erhalten diese Einzeldatei-Löschfunktion nicht. Administratoren können die Funktion für alle Courts nutzen. Die bestehenden Admin-Funktionen zum Löschen ganzer Courts oder Court-Member bleiben erhalten.

Bereits gespeicherte Court-Bilder können nach einer Datensicherung mit folgendem Befehl optimiert werden:

```bash
docker compose --project-directory . -f web/selfhost/compose.yaml exec -T app python -m web.optimize_court_images
```

Das Werkzeug überspringt ungültige Bilder und ersetzt nur kleinere Ergebnisse. Die SQLite-Datei kann trotz kleinerer Bildinhalte zunächst gleich groß bleiben, weil freie Datenbankseiten für weitere Uploads wiederverwendet werden.


## Einheitliches Design, Hilfe und Startbildschirm

JSCAN, CRM, LinkedIn, Kontoverwaltung, Administration und Hilfe verwenden das gemeinsame Court-Design. Alle drei Hilfeseiten besitzen ein Themenverzeichnis und Anleitungen für Court-Zugänge, Service, Shop-Rechner, Bilder, Dokumente, Rechte, Outlook-Einladungen und Handy-Verknüpfungen.

Die mobilen App-Namen lauten JSCAN und COURT MEMBER. Beide verwenden das JJ-Symbol. JSCAN wird über die JSCAN-Anmeldeseite gespeichert, COURT MEMBER über die Kundenstartseite oder die Anmeldung mit `?portal=court`. Auf dem iPhone in Safari Teilen → Zum Home-Bildschirm wählen. Vorhandene Verknüpfungen entfernen und neu hinzufügen, damit das neue Symbol und der Name übernommen werden. Beide Apps verwenden dieselbe Website und können die Anmeldung teilen.

Technische Datenbankpfade, Umgebungsvariablen und Cookie-Namen bleiben aus Kompatibilitätsgründen unverändert. Die sichtbare Weboberfläche und neue Berichte verwenden JSCAN. Bereits exportierte Dateien ändern sich nicht nachträglich.


### Handy-Uploads und Bericht-Navigation

Court-Fotos unterstützen nun JPG, PNG, WebP und HEIC/HEIF bis 20 MB. Bilder in der Bibliothek dürfen ebenfalls bis 20 MB groß sein; für sonstige Dokumente gelten weiterhin 15 MB. Der Browser verkleinert lesbare Profilfotos vor dem Upload auf maximal 1024 Pixel; nicht lokal lesbare Bilder werden serverseitig verarbeitet. Auf dem Server gilt weiterhin die Grenze von 50 Megapixeln. HTTP-Uploads ohne Content-Length werden bei einem vom Server begrenzten Datenstrom unterstützt.

Das Update benötigt einen neuen Docker-Build, damit pillow-heif installiert wird. Der Build prüft auch den WebP-Codec. Der Bericht enthält oben einen Zurück-zu-JSCAN-Link, der Sprache und Arbeitsbereich beibehält.

## Design und Engagement – Update vom 17. November 2026

Das Update ergänzt `web/static/experience.css` für JSCAN, LinkedIn, COURT-MEMBER und die drei Hilfeseiten. Die Datei muss mit hochgeladen werden; nicht nur einzelne HTML- oder JavaScript-Dateien austauschen. Den App-Container anschließend mit Docker Compose neu bauen. Daten und `.env` bleiben erhalten.

Auf kleinen Bildschirmen öffnet „Menü“ die Bereichsauswahl. Hilfe steht im JSCAN-Kopfbereich am Ende. Der Bericht stellt Projekte auf kleinen Bildschirmen als beschriftete Blöcke dar. Im J-Shop werden Produktoptionen über „Produkt und Menge auswählen“ geöffnet.

Unter LinkedIn → Aktionen können Nutzer Stichwörter pro Konto speichern und eine LinkedIn-Beitragssuche in einem neuen Tab öffnen. Die Suchergebnisse werden nicht automatisch eingelesen. Nutzer fügen den Text eines ausgewählten Beitrags ein und erhalten mit dem bestehenden OpenAI-Schlüssel Reaktions- und Kommentarvorschläge auf Basis ihres Profils und relevanter Wissensnotizen. Diese Vorschläge werden nicht automatisch veröffentlicht. Die automatische Reaktion und Vollautomatik sind mit der vorhandenen Integration nicht verfügbar; auch der Server akzeptiert diese Modi nicht. Dafür müssen keine neuen Zugangsdaten eingetragen werden.

Die Tabelle `editorial_engagement` wird automatisch angelegt; die Einstellungen sind nach Nutzer getrennt. Das automatische Veröffentlichen eigener eingeplanter Beiträge bleibt unverändert.

## LinkedIn: mehrere Bilder und Vorschauen

Redaktion, Beitragsbearbeitung, Startübersicht und Redaktionsplan unterstützen bis zu 20 Bilder pro Beitrag. Alternativ bleibt ein einzelnes MP4-Video oder PDF möglich. Neue Bilder werden serverseitig zu JPEG mit höchstens 4096 Pixeln Seitenlänge und 5 MB aufbereitet; eine kleine Vorschau wird separat gespeichert. Uploadgrenze: 25 MB pro Datei, 50 Megapixel pro Bild. GIFs werden als Standbild übernommen. HEIC/HEIF benötigt das bereits im Docker-Build enthaltene pillow-heif.

Die zusätzliche Tabelle `editorial_attachments` entsteht automatisch. Vorhandene Einzelanhänge in `editorial_media` werden weiterhin gelesen und können einzeln entfernt werden; es erfolgt kein Löschen oder Überschreiben des Altbestands beim Update. Bei Änderungen an einem gespeicherten, eingeplanten Beitrag wird dessen Veröffentlichung bis zur erneuten Terminfreigabe angehalten. Angefangene Mehrfachuploads bleiben bei einem Fehler als Entwurf erhalten. Erfolgreiche Bild-Uploads werden bei einem Wiederholungsversuch nicht doppelt gespeichert. Veröffentlichte Beiträge werden durch die lokalen Entfernen-Buttons nicht verändert.

Die Content-Security-Policy erlaubt lokale Bildvorschauen über Blob-URLs. Die Veröffentlichung verwendet bei mehreren Bildern LinkedIns `multiImage`-Inhalt. Ein echter LinkedIn-Beitrag wurde während der lokalen Tests nicht veröffentlicht.

## Wissensdatenbank: Link-Import

Das vollständige Update installieren und das App-Image neu bauen. Das neue Modul `web/knowledge_import.py` wird über den aktualisierten Dockerfile mitgeliefert. Keine neuen Zugangsdaten oder Datenbankmigrationen nötig; der vorhandene OpenAI-Schlüssel wird verwendet.

Unter LinkedIn → Profil Position und Firma ergänzen und speichern. Die vorhandene OpenID-Anbindung liefert diese Angaben nicht automatisch. Auch gespeicherter Profilslogan, Hintergrund und Zielgruppe werden zur Relevanzauswahl verwendet.

Unter Wissensdatenbank eine öffentliche HTML-Seite eingeben und „Link mit KI auslesen“ wählen. Titel, Fakten und endgültigen Quellenlink prüfen, dann speichern. Erst das Speichern macht den Inhalt für andere Nutzer verfügbar. Bestehende Einträge können auf diese Weise überarbeitet werden. Es gibt keinen regelmäßigen automatischen Neuabruf. PDF, Login-Seiten und ausschließlich per JavaScript geladene Inhalte benötigen eine manuelle Texteingabe.

Der Abruf ist auf öffentliche HTTP/HTTPS-Ziele, Standardports, maximal fünf Abrufversuche inklusive Weiterleitungen und 2 MB Seitengröße begrenzt. DNS-Adressen werden vor jeder Verbindung geprüft und für diese Verbindung festgelegt. Skripte werden nicht ausgeführt. Gelesene Seitentexte und ausgewählte Profildaten werden zur KI-Auswertung an die konfigurierte OpenAI-API gesendet.

## Südamerika und ausführliche Recherche (19.11.2026)

Das vollständige Update installieren und das App-Image neu bauen. Südamerika ist ein eigener Arbeitsbereich mit getrenntem Radar, Bericht und CRM. Die Tabelle records_southamerica wird beim ersten Zugriff automatisch angelegt; vorhandene Daten bleiben in ihren bisherigen Bereichen. Administratoren haben Zugriff; andere Nutzer benötigen die Freigabe unter Mein Konto. Südamerika ist auch bei Registrierung, Anmeldung und Court-Buddy-Einladungen auswählbar.

Erfasst werden Argentinien, Bolivien, Brasilien, Chile, Kolumbien, Ecuador, Guyana, Paraguay, Peru, Suriname, Uruguay, Venezuela und Französisch-Guayana. Die Recherche nutzt Teilregionen und lokale Suchbegriffe. Alle Bereiche verwenden jetzt getrennte Quellenprüfungen für Kommunen, Presse, Architekten und Vergaben sowie Kontaktrecherche. Auch ältere Clients mit mode=quick führen eine tiefe Recherche aus. Ausführliche Suchen benötigen entsprechend mehr Zeit und API-Aufwand. Quellenlage und Teilfehler begrenzen die Vollständigkeit.
