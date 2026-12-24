#!/bin/sh
# Lance tout le site sur cet ordinateur (Docker requis) : ./deploy/lancer.sh
#
# Les fusions de flowmaps lisent 100 trajectoires par observation (0,6 Go, hors git). Elles se fabriquent une fois, à partir
# du fichier complet des trajectoires (6,7 Go) et de la liste backend/trajectoires_v5.json.gz, qui est dans git.
# Le fichier complet est cherché dans data/pelagia_cleaned.parquet, sinon téléchargé depuis le partage Seafile du LIRMM
# (autre adresse : TRAJECTORIES_URL=https://... ./deploy/lancer.sh). Il est supprimé une fois l'échantillon fabriqué.
# Si data/pelagia_sample100.parquet existe déjà, il est utilisé tel quel.
set -e
cd "$(dirname "$0")/.."

docker info >/dev/null 2>&1 || { echo "Docker n'est pas lancé : ouvrir Docker Desktop puis relancer."; exit 1; }

for volume in meduses_trajectories meduses_multi; do
  docker volume inspect "$volume" >/dev/null 2>&1 || docker volume create "$volume" >/dev/null
done

SAMPLE=pelagia_sample100.parquet
FULL=pelagia_cleaned.parquet
URL=${TRAJECTORIES_URL:-"https://seafile.lirmm.fr/d/ecd03d7915e745a082fe/files/?p=%2Fpelagia_cleaned.parquet&dl=1"}
in_volume() { docker run --rm -v meduses_trajectories:/data alpine test -s "/data/$1"; }
to_volume() { docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/$1"; }

if in_volume $SAMPLE; then
  echo "Trajectoires : déjà prêtes."
elif [ -f "data/$SAMPLE" ]; then
  echo "Chargement des trajectoires (une minute)…"
  to_volume $SAMPLE < "data/$SAMPLE"
  [ -f "data/$SAMPLE.index.json" ] && to_volume $SAMPLE.index.json < "data/$SAMPLE.index.json"
else
  if [ -f "data/$FULL" ]; then
    echo "Chargement du fichier des trajectoires (6,7 Go, quelques minutes)…"
    to_volume $FULL < "data/$FULL"
  else
    echo "Téléchargement des trajectoires (6,7 Go, une seule fois, quelques minutes)…"
    curl -L --fail -# "$URL" | to_volume $FULL || {
      echo "Téléchargement impossible : le site démarre, mais les fusions de flowmaps ne marcheront pas."
      echo "Mettre data/$FULL puis relancer ce script."
      docker run --rm -v meduses_trajectories:/data alpine rm -f "/data/$FULL"
    }
  fi
  if in_volume $FULL; then
    echo "Préparation de l'échantillon de 100 trajectoires par observation (quelques minutes)…"
    docker compose build api
    docker run --rm --user root -v meduses_trajectories:/traj meduses-api \
      python /app/backend/echantillon_v5.py "/traj/$FULL" "/traj/$SAMPLE" || {
      echo "Préparation impossible (fichier incomplet ?) : le site démarre, mais les fusions ne marcheront pas."
      docker run --rm -v meduses_trajectories:/data alpine rm -f "/data/$FULL" "/data/$SAMPLE" "/data/$SAMPLE.index.json"
      echo "Relancer ce script pour recommencer."
    }
    docker run --rm -v meduses_trajectories:/data alpine rm -f "/data/$FULL" "/data/$FULL.index.json"
  fi
fi

docker compose up -d --build
# Port publié par Docker : celui de WEB_PORT (dans l'environnement ou dans le fichier .env), sinon 8080
PORT=$(docker compose port web 80 2>/dev/null | head -n 1 | sed 's/.*://')
echo "Site : http://localhost:${PORT:-8080}  (le premier démarrage importe la base : 1 à 2 minutes)"
