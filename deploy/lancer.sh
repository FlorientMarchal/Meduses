#!/bin/sh
# Lance tout le site sur cet ordinateur (Docker requis) : ./deploy/lancer.sh
#
# Le fichier des trajectoires (3 Go) n'est pas dans git. Avant le premier lancement, mettre l'un de ces fichiers
# dans le dossier flowmap/ :
#   flowmap/pelagia_trajectories.csv      (le fichier d'origine)
#   flowmap/pelagia_trajectories.csv.gz   (version compressée, environ 0,5 Go, à transférer plus facilement)
# Sans fichier local, il est téléchargé automatiquement (adresse modifiable : TRAJECTORIES_URL=https://... ./deploy/lancer.sh)
set -e
cd "$(dirname "$0")/.."

docker info >/dev/null 2>&1 || { echo "Docker n'est pas lancé : ouvrir Docker Desktop puis relancer."; exit 1; }

for volume in meduses_trajectories meduses_multi; do
  docker volume inspect "$volume" >/dev/null 2>&1 || docker volume create "$volume" >/dev/null
done

CSV=flowmap/pelagia_trajectories.csv
# Adresse par défaut : partage Seafile du LIRMM (modifiable avec TRAJECTORIES_URL)
URL=${TRAJECTORIES_URL:-"https://seafile.lirmm.fr/d/ecd03d7915e745a082fe/files/?p=%2Fpelagia_trajectories.csv&dl=1"}
if docker run --rm -v meduses_trajectories:/data alpine test -s /data/pelagia_trajectories.csv; then
  echo "Trajectoires : déjà chargées."
elif [ -f "$CSV" ]; then
  echo "Chargement des trajectoires (quelques minutes)…"
  docker run --rm -i -v meduses_trajectories:/data alpine sh -c 'cat > /data/pelagia_trajectories.csv' < "$CSV"
elif [ -f "$CSV.gz" ]; then
  echo "Chargement des trajectoires compressées (quelques minutes)…"
  docker run --rm -i -v meduses_trajectories:/data alpine sh -c 'gunzip -c > /data/pelagia_trajectories.csv' < "$CSV.gz"
else
  echo "Téléchargement des trajectoires (3,4 Go, quelques minutes)…"
  if curl -L --fail -# "$URL" | docker run --rm -i -v meduses_trajectories:/data alpine sh -c 'cat > /data/pelagia_trajectories.csv'; then
    :
  else
    echo "Téléchargement impossible : le site démarre, mais les fusions de flowmaps ne marcheront pas."
    echo "Mettre flowmap/pelagia_trajectories.csv (ou .csv.gz) puis relancer ce script."
    docker run --rm -v meduses_trajectories:/data alpine rm -f /data/pelagia_trajectories.csv
  fi
fi

docker compose up -d --build
PORT=${WEB_PORT:-8080}
echo "Site : http://localhost:$PORT  (le premier démarrage importe la base : 1 à 2 minutes)"
