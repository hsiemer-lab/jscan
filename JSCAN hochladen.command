#!/bin/bash
# JSCAN auf den Server bringen: sichern, hochladen, neu bauen, prüfen. Per Doppelklick starten.
SERVER=root@217.154.79.200
cd "$(dirname "$0")" || exit 1

restart_on_error() {
  echo ""
  echo "FEHLER – die App wird mit dem alten Stand wieder gestartet."
  ssh $SERVER 'cd /opt/jscan && docker compose up -d app'
  read -r -p "Bitte einen Screenshot an Claude schicken. Enter zum Schließen."
  exit 1
}

echo "1/4  Daten auf dem Server sichern …"
ssh $SERVER 'cd /opt/jscan && docker compose stop app && cp -a data /root/jscan-data-$(date +%F-%H%M)' || restart_on_error

echo "2/4  Neuen Stand hochladen …"
rsync -av --exclude .venv --exclude data --exclude demo-data --exclude __pycache__ --exclude .pytest_cache --exclude .env \
  hallenradar3/ $SERVER:/opt/jscan/ || restart_on_error

echo "3/4  App neu bauen und starten (1–2 Minuten) …"
# the app in the container runs as its own user: it must be able to read every file
ssh $SERVER 'cd /opt/jscan && chmod -R a+rX app static && docker compose up -d --build' || restart_on_error

echo "4/4  Prüfen …"
sleep 5
ssh $SERVER 'cd /opt/jscan && docker compose ps && docker compose logs --tail=20 app'
echo ""
echo "Fertig. Bei app und caddy sollte \"Up\" stehen und oben kein \"Traceback\"."
read -r -p "Enter zum Schließen."
