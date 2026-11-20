# Junckers Hallenradar im Browser

Die Webanwendung bietet Radar, CRM, Online-Recherche, HTML-Berichte und Excel-Export unter einer Adresse. Auf dem iPhone lässt sich dieselbe Adresse in Safari als Web-App zum Home-Bildschirm hinzufügen. Die Oberfläche ist auf Deutsch. Der Datenbestand liegt in der privaten Junckers-SharePoint-Liste.

## Auf diesem Rechner ausprobieren

Entpacke das Webpaket und öffne im entpackten Ordner ein Terminal. Unter macOS oder Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r web/requirements.txt
.venv/bin/python -m web.server
```

Unter Windows im selben Ordner:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r web/requirements.txt
.\.venv\Scripts\python.exe -m web.server
```

Öffne `http://127.0.0.1:8765/`. Die Vorschau läuft nur auf dem eigenen Rechner und verwendet Beispieldaten im Arbeitsspeicher. CRM, Berichte und Excel lassen sich ausprobieren. Online-Recherche und Microsoft-Anmeldung sind in der lokalen Vorschau deaktiviert. Beende den Server mit Strg+C.

## Für die Junckers-IT

### 1. Private SharePoint-Liste

Die vorhandene Hallenradar-Liste aus Version 2.1 kann weiterverwendet werden. Bei einer neuen Liste gelten diese Spalten:

- `Title`, interne Standardspalte, einzeiliger Text mit erzwungen eindeutigen Werten.
- `Payload`, interner Name, mehrzeiliger Nur-Text.

Die vorgesehenen Junckers-Konten brauchen Lese- und Schreibrechte auf der Liste. Für die Hallenradar-Webanwendung die delegierte Graph-Berechtigung `Lists.SelectedOperations.Selected` genehmigen und der Entra-App gezielt die Rolle `write` auf dieser Liste zuweisen. [Microsoft zu ausgewählten Listenberechtigungen](https://learn.microsoft.com/en-us/graph/permissions-selected-overview)

```http
POST https://graph.microsoft.com/v1.0/sites/{siteId}/lists/{listId}/permissions
Content-Type: application/json

{
  "grantedToV2": {
    "application": {"id": "{clientId}", "displayName": "Junckers Hallenradar Web"}
  },
  "roles": ["write"]
}
```

[Microsoft zur Listenzuweisung](https://learn.microsoft.com/en-us/graph/api/list-post-permissions)

### 2. Python-Webanwendung bereitstellen

1. In Azure App Service eine Linux-Web-App mit Python ab 3.11 und HTTPS einrichten. Hallenradar wird am Wurzelpfad seiner eigenen Adresse ausgeliefert, zum Beispiel `https://hallenradar.example.com/`.
2. Das ZIP als Python-Anwendung bereitstellen. Für ZIP-Bereitstellung mit Azure-Build die App-Einstellung `SCM_DO_BUILD_DURING_DEPLOYMENT=true` setzen. Das Paket enthält dafür eine `requirements.txt` auf oberster Ebene.
3. Als Startbefehl setzen:

   ```sh
   gunicorn --workers 1 --threads 8 --bind 0.0.0.0:8000 web.server:application
   ```

   Eine Instanz mit einem Worker verwenden. Die Recherche läuft als Hintergrundauftrag in diesem Prozess. Ein Neustart kann eine laufende Recherche unterbrechen. Gespeicherte Projekte und CRM-Aktivitäten liegen weiterhin in SharePoint.

[Microsoft zur Python-Konfiguration in App Service](https://learn.microsoft.com/en-us/azure/app-service/configure-language-python)

### 3. Microsoft Entra in App Service einschalten

1. In **Authentication** den Microsoft-Anbieter mit einer Single-Tenant-Registrierung für Junckers hinterlegen. Anmeldung für sämtliche Anfragen verlangen und die Web-App auf die vorgesehenen Benutzer oder Gruppen beschränken. Die Web-Weiterleitungsadresse lautet `https://hallenradar.example.com/.auth/login/aad/callback`. App Service übernimmt die Authentifizierung und setzt die vom Server ausgewerteten Identitätsheader.
2. Den App-Service-Tokenspeicher aktivieren. Für `identityProviders.azureActiveDirectory.login.loginParameters` in `authsettingsV2` die folgenden Parameter verwenden. Die Graph-Berechtigung und die Listenzuweisung aus Schritt 1 müssen auf dieselbe App-Registrierung zeigen.

   ```json
   [
     "response_type=code id_token",
     "scope=openid profile email offline_access https://graph.microsoft.com/Lists.SelectedOperations.Selected"
   ]
   ```

[Microsoft zur Entra-Konfiguration](https://learn.microsoft.com/en-us/azure/app-service/configure-authentication-provider-aad) · [Microsoft zu Graph-Tokens in App Service](https://learn.microsoft.com/en-us/azure/app-service/tutorial-connect-app-access-microsoft-graph-as-user-javascript)

3. In den App-Einstellungen diese Werte hinterlegen:

   | Name | Wert |
   |---|---|
   | `HALLENRADAR_AUTH` | `azure-easyauth` |
   | `HALLENRADAR_TENANT_ID` | Verzeichnis-ID des Junckers-Mandanten |
   | `HALLENRADAR_CLIENT_ID` | Anwendungs-ID der Entra-Registrierung |
   | `HALLENRADAR_SITE_ID` | Zusammengesetzte Microsoft-Graph-Site-ID `host,site-guid,web-guid` |
   | `HALLENRADAR_LIST_ID` | GUID der Hallenradar-Liste |
   | `HALLENRADAR_WEB_ORIGIN` | Exakte Browser-Origin, z. B. `https://hallenradar.example.com`, ohne Schrägstrich am Ende |
   | `OPENAI_API_KEY` | Serverseitiger API-Schlüssel, vorzugsweise per Azure-Key-Vault-Referenz |
   | `HALLENRADAR_MODELL` | Optionales Recherchemodell, passend zum vorhandenen OpenAI-Projekt |

   `OPENAI_API_KEY` gehört in die Serverkonfiguration. Der Browser erhält weder den API-Schlüssel noch den Graph-Zugriffstoken. [Microsoft zu Key-Vault-Referenzen](https://learn.microsoft.com/en-us/azure/app-service/app-service-key-vault-references)

### 4. Bestand übernehmen und prüfen

Wenn die SharePoint-Liste bereits aus 2.1 befüllt ist, zeigt die Website diesen Bestand direkt. Liegt der Bestand noch lokal, einmalig in der Desktop-App 2.1 **SharePoint abgleichen** ausführen. Danach ist für den täglichen Betrieb die Webadresse ausreichend.

Vor dem Einsatz mit einem Junckers-Testkonto anmelden. Prüfe eine Recherche, den HTML-Bericht, den Excel-Download und das Erfassen einer Wiedervorlage. Öffne die Adresse anschließend auf einem zweiten Gerät und prüfe denselben Eintrag. Ein Konto ohne Freigabe darf auf die Liste nicht zugreifen.

Auf dem iPhone die Webadresse in Safari öffnen und **Teilen → Zu Home-Bildschirm hinzufügen → Als Web-App öffnen** wählen. [Apple-Anleitung](https://support.apple.com/de-de/guide/iphone/iphea86e5236/ios)
