#!/bin/sh
# Double-clic sur Mac : lance le site (Docker Desktop doit être installé).
cd "$(dirname "$0")"
if sh ./deploy/lancer.sh; then
  # Port publié par Docker (WEB_PORT de l'environnement ou du fichier .env), sinon 8080
  PORT=$(docker compose port web 80 2>/dev/null | head -n 1 | sed 's/.*://')
  open "http://localhost:${PORT:-8080}"
fi
echo
echo "Vous pouvez fermer cette fenêtre. Pour arrêter le site : docker compose down"
read -r _
