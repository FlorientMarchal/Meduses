#!/bin/sh
# Copie le cache des flowmaps fusionnés (volume Docker meduses_multi) vers flowmap/pelagia_multi/ sur le disque.
# À lancer de temps en temps ; l'inverse (disque -> volume) est décrit dans deploy/README.md.
set -e
cd "$(dirname "$0")/.."
docker cp meduses-api-1:/app/flowmap/pelagia_multi/. flowmap/pelagia_multi/
echo "$(ls flowmap/pelagia_multi | wc -l) fusions sauvegardées dans flowmap/pelagia_multi/"
