# Hallenradar 2.1 mit Junckers Microsoft 365

## SharePoint und Microsoft Entra einrichten

1. In einer privaten Junckers-SharePoint-Site eine leere Liste **Hallenradar** anlegen. Den Zugriff auf die vorgesehenen Junckers-Konten beschränken. Der interne Standardspaltenname `Title` bleibt bestehen. Für diese einzeilige Textspalte eindeutige Werte erzwingen. Eine weitere Spalte mit internem Namen `Payload` als mehrzeiligen Nur-Text anlegen. Die App verwendet beide Spalten für den Datenabgleich.
2. In Microsoft Entra eine **Single-Tenant-App-Registrierung** anlegen. Für **Mobile und Desktopanwendungen** die Weiterleitungs-URI `http://localhost/` registrieren. Für **Single-Page-Anwendung** die exakte HTTPS-Adresse der gehosteten iPhone-Web-App registrieren, einschließlich ihres Pfads und abschließendem Schrägstrich. Beide Clients nutzen Authorization Code mit PKCE. Die App benötigt kein Client-Geheimnis. [Microsoft zu Redirect-URIs](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url)
3. Für die App die **delegierte** Microsoft-Graph-Berechtigung `Lists.SelectedOperations.Selected` genehmigen. Zusätzlich der App auf genau der Hallenradar-Liste die Rolle `write` erteilen. Die vorgesehenen Junckers-Konten benötigen auf derselben Liste ebenfalls Lese- und Schreibrechte. Bei Bedarf in Entra die Zuweisung auf diese Nutzer begrenzen. [Microsoft zu ausgewählten Listenberechtigungen](https://learn.microsoft.com/en-us/graph/permissions-selected-overview)
4. Für die einmalige Listenzuweisung kann die IT mit ihrem eigenen berechtigten Administrationszugang die folgende Microsoft-Graph-Anfrage verwenden. Die Hallenradar-App selbst verwendet ausschließlich die delegierte Listenberechtigung. [Microsoft zur Listenzuweisung](https://learn.microsoft.com/en-us/graph/api/list-post-permissions)

```http
POST https://graph.microsoft.com/v1.0/sites/{siteId}/lists/{listId}/permissions
Content-Type: application/json

{
  "grantedToV2": {
    "application": {
      "id": "{clientId}",
      "displayName": "Junckers Hallenradar"
    }
  },
  "roles": ["write"]
}
```

## Apps konfigurieren

- **Mac und Windows.** Installiere Hallenradar 2.1 und speichere eine Kopie von `iphone/config.example.json` mit den echten Werten als `sharepoint.json` im lokalen Ordner `hallenradar-daten`. In der Standardinstallation liegt er unter `~/Applications/Junckers Hallenradar/` auf dem Mac beziehungsweise `%LOCALAPPDATA%\Junckers Hallenradar\` unter Windows. Klicke im Radar auf **SharePoint abgleichen** und melde dich im Browser an. Während die App geöffnet und die Sitzung gültig ist, gleicht sie etwa jede Minute ab.
- **iPhone.** Stelle den Inhalt des Ordners `iphone` auf dem von der Junckers-IT freigegebenen HTTPS-Host bereit. Lege die gleiche ausgefüllte Vorlage dort als `config.json` ab. Diese Datei enthält nur die Mandanten-, App-, Site- und Listen-IDs. Öffne die registrierte URL in Safari und wähle **Teilen → Zu Home-Bildschirm hinzufügen → Als Web-App öffnen**. Melde dich über die neue Kachel mit dem Junckers-Konto an. Die Web-App benötigt eine Verbindung zu Microsoft 365. [Apple-Anleitung](https://support.apple.com/de-de/guide/iphone/iphea86e5236/ios)

Für die erste Übernahme den Abgleich auf dem Rechner mit dem führenden Bestand auslösen. Dabei werden alle lokalen Radarprojekte sowie die ausgewählten CRM-Projekte und ihre Kontaktaktivitäten in die Liste übertragen. Projekt-IDs und unveränderliche Aktivitäts-IDs verhindern doppelte Einträge bei erneutem Abgleich. Parallel hinzugefügte Notizen bleiben erhalten. Die zeitlich jüngste Statusaktion bestimmt die aktuelle Wiedervorlage. Die Desktop-App behält eine lokale Kopie, mit der sie zwischen den Abgleichen weiterarbeiten kann.

Am iPhone lassen sich Projekte sichten, ins CRM übernehmen, Mailentwürfe öffnen, Versand und Antworten erfassen und Wiedervorlagen und Notizen pflegen. Die Online-Recherche bleibt in der Desktop-App. Die iPhone-Ansicht ist auf Deutsch.

## Abnahme mit Beispieldaten

Melde dich auf einem Desktop und am iPhone mit einem berechtigten Testkonto an. Gleiche ein Testprojekt vom Desktop ab, übernimm es am iPhone ins CRM und erfasse eine Notiz. Nach dem nächsten Desktop-Abgleich sollte das Projekt samt Notiz im CRM erscheinen. Ergänze auf zwei Geräten jeweils eine Notiz zum selben Projekt und prüfe nach dem Abgleich, dass beide im Verlauf stehen. Prüfe anschließend mit einem Konto ohne Listenzugriff, dass die Liste gesperrt bleibt.
