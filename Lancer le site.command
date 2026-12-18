#!/bin/sh
# Double-clic sur Mac : lance le site (Docker Desktop doit être installé).
cd "$(dirname "$0")"
sh ./deploy/lancer.sh && open "http://localhost:${WEB_PORT:-8080}"
echo
echo "Vous pouvez fermer cette fenêtre. Pour arrêter le site : docker compose down"
read -r _
