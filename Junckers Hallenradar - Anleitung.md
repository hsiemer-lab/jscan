# Junckers Hallenradar

Das Hallenradar sucht in Deutschland, Österreich und der Schweiz nach geplanten Sporthallen und Sanierungen mit möglichem Sportbodenbedarf. Es sammelt Quellen, öffentliche Projektkontakte und Hinweise für die Beratung.

Version 2.1 bündelt Radar und CRM in einem Fenster. Im Kopfbereich stehen das Junckers-Logo und die Navigation zu beiden Ansichten. Unten steht „App by H. Siemer“. [Junckers-Website](https://www.junckers.de/)

## Automatisch installieren

Starte die passende Installationsdatei aus diesem Ordner. Falls du die Dateien als ZIP erhalten hast, entpacke es zuerst vollständig. Die Installation benötigt Python 3.9 oder neuer mit Tkinter (auf macOS Tk 8.6 oder neuer) und eine Internetverbindung, um die Programmpakete zu laden. Falls Python fehlt oder dein Mac nur Apples älteres Python hat, installiere die aktuelle Version von python.org einmalig und führe das Setup erneut aus. Unter Linux installiere bei Bedarf auch die Pakete für Tkinter und venv deiner Distribution. [Python herunterladen](https://www.python.org/downloads/)

| System | Installationsdatei im entpackten Ordner | App-Symbol nach der Installation |
|---|---|---|
| macOS | **Junckers Hallenradar installieren.command** doppelklicken | **Junckers Hallenradar** im Ordner `Programme` deines Benutzerkontos. Im Finder kannst du den Ordner über `~/Applications` öffnen. |
| Windows | **Junckers Hallenradar installieren.cmd** doppelklicken | **Junckers Hallenradar** auf dem Desktop und im Startmenü |
| Linux | Im entpackten Ordner `sh "Junckers Hallenradar installieren.sh"` ausführen | **Junckers Hallenradar** im Anwendungsmenü |

Die Installationsdatei richtet das Programm für dein Benutzerkonto ein, erstellt das App-Symbol und öffnet das Programm. Danach startest du es über das Symbol. Für einen anderen Installationsordner rufe die Installationsdatei im Terminal mit `--ordner "/Pfad/zum/Ordner"` auf. Das App-Symbol wird am selben Ort angelegt und zeigt auf den gewählten Ordner.

## Bestehenden Projektbestand übernehmen

Wenn du das Hallenradar schon benutzt, kannst du das Setup für die bestehende Installation ausführen. Die Installation übernimmt einen vorhandenen Bestand auch aus dem Ordner der Installationsdateien oder dessen direktem übergeordneten Ordner. Alternativ gib den bisherigen Datenordner beim Start der Installationsdatei mit `--daten "/Pfad/zu/hallenradar-daten"` an. Bei einem Update bleibt ein bereits installierter Bestand erhalten. Der im System gespeicherte API-Schlüssel steht weiterhin zur Verfügung, sofern er unter demselben Benutzerkonto im Schlüsselspeicher hinterlegt ist.

## Im Programmfenster

1. Klicke auf **API-Schlüssel speichern**, wenn auf diesem Gerät noch keiner hinterlegt ist. Kopiere den Schlüssel erst, wenn das Eingabefenster geöffnet ist. Der Schlüssel wird im System gespeichert. Unter Linux muss ein Secret-Service-Schlüsselbund wie GNOME Keyring verfügbar und entsperrt sein.
2. Wähle **Deutsch**, **English** oder **Dansk** und markiere die gewünschten Länder. **Breite regionale Suche** sucht getrennt nach Teilregionen und nutzt mehr API-Aufrufe.
3. Klicke auf **Recherche starten**. Sobald der Lauf beendet ist, öffnet **Bericht öffnen** den Bericht im Browser. Bei einem Sprachwechsel übersetzt das Programm auch vorhandene Projekttexte. Übersetzungen werden zwischengespeichert. Live-Recherche und neue Übersetzungen können API-Kosten verursachen. [OpenAI API-Preise](https://openai.com/api/pricing/)
4. Klicke auf **Excel exportieren** und wähle einen Speicherort. Erst dann wird eine `.xlsx`-Datei mit dem gesamten Bestand in der gewählten Sprache erstellt.

## CRM ausprobieren auf dem Mac

Öffne **Hallenradar CRM ausprobieren.command** per Doppelklick und klicke im Programm auf **CRM**. Beim ersten Start übernimmt der Starter eine Kopie von `bestand.json` aus der üblichen Mac-Installation, sofern sie vorhanden ist. Der Testbestand und die CRM-Daten liegen im Ordner `hallenradar-daten` neben dem Starter. Auf Windows und Linux kannst du mit einem geeigneten Python `python hallenradar.py --fenster` ausführen und für den Test eine Kopie von `bestand.json` in diesen Datenordner legen.

## Projekte betreuen und nachfassen

1. Öffne **CRM → Projekte auswählen**, markiere ein oder mehrere Projekte und klicke auf **Auswahl übernehmen**. Mit Umschalt oder ⌘ / Strg kannst du mehrere Zeilen auswählen. Das CRM übernimmt alle Projekt-, Kontakt- und Quellenfelder. Bei gleicher Projekt-ID aktualisiert es die Radardaten im bestehenden CRM-Eintrag und behält den Kontaktverlauf.
2. Wähle unter **CRM-Projekte** ein Projekt. **Erstkontakt entwerfen** öffnet bei belegter Adresse einen bearbeitbaren Entwurf in der Standard-Mail-App, zum Beispiel in Outlook. Die Schaltfläche **E-Mail gesendet** erfasst den Versand, auch wenn du die Nachricht direkt in Outlook geschrieben hast. Ein Entwurf allein erzeugt keinen Versandeintrag.
3. Nach der Versandbestätigung ist die Wiedervorlage standardmäßig in **7 Kalendertagen** fällig. Stell die Frist vor dem Klick neben der Schaltfläche ein oder ändere den Termin später über **Termin setzen**. **Nachfassen entwerfen** erstellt einen Folgetext. Erfasse einen erneuten Versand über dieselbe Schaltfläche.
4. **Antwort erhalten** und **Abgeschlossen** beenden die offene Wiedervorlage. Statuswechsel und Notizen erscheinen mit Datum und Uhrzeit im **Kontaktverlauf**. Die CRM-Übersicht sortiert offene Termine nach Datum. Fällige und überfällige Projekte erscheinen auch am CRM-Knopf im Hallenradar-Hauptfenster. Erinnerungen sind im geöffneten Programm sichtbar.

Beim Öffnen des CRM, nach einer Recherche mit geöffnetem CRM und über **Bestand aktualisieren** gleicht das CRM bereits übernommene Projekte mit dem Radarbestand ab. Es verwendet dafür die vorhandene `bestand.json`. Die CRM-Funktionen benötigen keinen API-Schlüssel und greifen nicht auf das Postfach zu.

Die Datei `hallenradar-daten/crm.sqlite3` enthält die ausgewählten Projekte, den Kontaktverlauf und die Wiedervorlagen. Sichere sie zusammen mit dem Radarbestand bei geschlossener App. Das Setup übernimmt den CRM-Verlauf aus dem Testordner oder aus dem mit `--daten` angegebenen Datenordner, wenn am Ziel noch keine CRM-Datenbank vorliegt.

## Auf einen anderen Rechner wechseln

Der Desktop speichert eine lokale Kopie des Datenbestands. Für einen einmaligen Wechsel zwischen macOS, Windows und Linux schließe die App, kopiere den Ordner `hallenradar-daten` auf den Zielrechner und gib seinen Pfad beim Setup mit `--daten` an. Richte den API-Schlüssel am Ziel separat ein, falls du dort auch recherchieren willst. Für den laufenden Abgleich zwischen Mac, Windows und iPhone kann die Junckers-IT eine gemeinsame SharePoint-Liste einrichten. Siehe „SharePoint und iPhone – Einrichtung“.

## Im Bericht

Neue Treffer stehen oben und tragen die Markierung **Neu**. Bei älteren Projekten steht das Datum der letzten bestätigten Recherche. Jede Zeile enthält eine feste Projekt-ID, die du auch in der Excel-Datei findest.

In der Kontaktspalte findest du den belegten Namen oder die zuständige Stelle, die Funktion, E-Mail, Telefon und Kontaktquelle, soweit verfügbar. Bei belegter E-Mail öffnet **E-Mail-Entwurf öffnen** das Standard-Mailprogramm mit vorausgefülltem Empfänger, Betreff und einem projektbezogenen Vorschlag zum fachlichen Austausch über die Sportbodenwahl. Du kannst den Text bearbeiten und selbst versenden. Auf dem Gerät muss ein Standardprogramm für E-Mail eingerichtet sein.

## Bestehender Wochenmodus

Im Installationsordner kannst du `hallenradar.py` mit dem Python aus der mitinstallierten `.venv` und der Option `--woechentlich` im Terminal starten. Sie startet sofort und wiederholt sich sieben Tage nach Abschluss des letzten Laufs, solange das Programm läuft. Mit `--ordner` kannst du einen anderen Datenordner wählen. Kopiere beim Rechnerwechsel `hallenradar-daten`, wenn du den Bestand mitnehmen möchtest. Den Schlüssel hinterlegst du auf dem neuen Gerät separat.
