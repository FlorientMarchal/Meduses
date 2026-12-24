# Mise en ligne / Deployment

## Démarrage rapide sur un ordinateur

1. Prévoir 15 Go de disque libre pendant l'installation (≈ 5 Go ensuite) et donner au moins 8 Go de mémoire à Docker
   Desktop (Settings → Resources) : les plus gros regroupements de flowmaps en ont besoin. Installer Docker Desktop. Récupérer le projet sans ligne de commande : sur la page GitHub du dépôt, bouton vert
   **Code → Download ZIP**, puis décompresser (ou utiliser l'application GitHub Desktop).
2. Les fusions de flowmaps utilisent 100 trajectoires par observation (0,6 Go). Elles se fabriquent une seule fois à partir
   du fichier complet des trajectoires (`pelagia_cleaned.parquet`, 6,7 Go, hors git), téléchargé automatiquement depuis
   le partage Seafile du LIRMM, et de la liste `backend/trajectoires_v5.json.gz` (dans git, donc le même échantillon pour
   tout le monde). Le fichier complet est supprimé ensuite. Pour éviter le téléchargement, copier `pelagia_cleaned.parquet`
   dans `data/` (ou directement `pelagia_sample100.parquet` et son `.index.json`). Autre adresse :
   `TRAJECTORIES_URL=https://… ./deploy/lancer.sh`.
3. Double-cliquer sur `Lancer le site.command` (Mac) ou `Lancer le site.bat` (Windows), ou lancer `./deploy/lancer.sh`.
   Le site s'ouvre sur http://localhost:8080.

Le script crée les volumes Docker, charge les trajectoires une seule fois et lance le site. Les lancements suivants
sont instantanés. Les graphes des flowmaps (`flowmap/pelagia_graphs_v5/`, 71 Mo compressés) sont dans git, seules les
trajectoires des fusions se préparent. À la main : `python backend/echantillon_v5.py entrée.parquet sortie.parquet`.

Le site complet (interface + API + base MySQL) se lance avec Docker, **sans modifier le code de l'application**.

```bash
docker compose up -d --build        # puis http://localhost:8080
```

Le premier démarrage importe la base (`deploy/db/`) : compter 1 à 2 minutes. Port public : variable `WEB_PORT`
(voir `.env.example`).

## Garde-fous

- Tous les services ont `restart: unless-stopped` et un `healthcheck` (visible avec `docker compose ps`).
- L'API surveille elle-même `/api/health` (qui interroge la base) : après 3 échecs de suite, elle s'arrête et Docker la
  relance. Désactivable avec `WATCHDOG=0`.
- Mémoire limitée par service (`mem_limit`) : un calcul qui s'emballe est tué sans emporter la machine.
- Les calculs lourds de l'API (lots de graphes, « possible matches », estimation de la mémoire d'une fusion) passent par
  des files bornées. Quand elles sont pleines, l'API répond `503` avec `Retry-After: 5` au lieu de se bloquer, et
  `/api/health` continue de répondre. Réglage : `HEAVY_SLOTS` (calculs de « possible matches » en parallèle, 4 par défaut)
  et `HEAVY_QUEUE` (requêtes en attente, 128 par défaut).
- Une zone trop grande pour `/api/stations` ou `/api/calendar` est refusée (`400`) avant tout calcul, de même qu'une fusion
  dont l'estimation de mémoire est énorme (plus de 150 Go, `422`).
- Une fusion de graphes est tuée après 30 minutes (constante `MERGE_TIMEOUT` de `backend/main.py`). Le bouton « Stop » de l'interface annule les
  requêtes en cours et appelle `POST /api/stop` avec les identifiants des fusions lancées depuis la page : seules celles-là
  sont arrêtées (un appel sans identifiant ne fait rien).
- Le cache des fusions est nettoyé toutes les 10 minutes : calculs abandonnés (`.work`) et échecs mémorisés (`.failed`) trop
  anciens, dossiers vides. Il est aussi gardé sous 4 Go (`CACHE_MAX_GB`) : les entrées les moins récemment utilisées partent
  d'abord, y compris les fusions précalculées des zones (elles se recalculent à la demande).
- nginx résout le nom `db` à chaque requête : recréer le conteneur `db` ne demande plus de redémarrer `web`.
- Journaux Docker limités à 3 fichiers de 10 Mo par service, et `no-new-privileges` sur `api` et `web`.
- Les versions des dépendances sont figées (`deploy/requirements.txt` et `deploy/constraints-merge.txt`) : une
  reconstruction redonne la pile qui a été testée. Pour les mettre à jour, retirer les numéros, reconstruire, tester le site,
  puis relever les versions installées (`docker compose exec api pip freeze`).

## Trajectoires (fusion de graphes)

`data/pelagia_sample100.parquet` (0,6 Go) n'est pas dans l'image. Il est stocké dans le volume Docker
`meduses_trajectories`, à remplir une fois (sans partage de dossier Docker Desktop) :

```bash
docker volume create meduses_trajectories
docker create --name traj-loader -v meduses_trajectories:/data meduses-api
docker cp data/pelagia_sample100.parquet traj-loader:/data/pelagia_sample100.parquet
docker cp data/pelagia_sample100.parquet.index.json traj-loader:/data/pelagia_sample100.parquet.index.json
docker rm traj-loader
```

Le cache des fusions (`flowmap/pelagia_multi/`) est dans le volume `meduses_multi`, rempli de la même façon
(`docker cp flowmap/pelagia_multi/. loader:/data/` puis `chown -R app /data`) pour reprendre un cache existant.

Sauvegarde du cache sur le disque (`flowmap/pelagia_multi/`, hors dépôt) : `./deploy/sauvegarde-cache.sh`.

## Architecture

| Service | Rôle |
|---|---|
| `web` | nginx : sert le site statique (`frontend/dist`) et redirige `/api/` vers l'API (même origine, donc pas de CORS) |
| `api` | FastAPI/uvicorn (`backend/main.py`) avec les graphes `flowmap/pelagia_graphs_v5` |
| `db` | MySQL 8, base `meduses` (schéma + données importés depuis `deploy/db/`) |

Le backend cherche MySQL sur `127.0.0.1:8889` par défaut (variables `DB_HOST`, `DB_PORT`, etc.). `api` partage le
réseau de `db` (`network_mode: "service:db"`) et MySQL écoute sur 8889 : ces valeurs par défaut suffisent. Seul le port
de `web` est exposé.

## Sur un serveur (VPS)

1. Installer Docker, cloner le dépôt, lancer `docker compose up -d --build`.
2. Mettre un reverse proxy HTTPS devant (Caddy, Traefik ou nginx + Let's Encrypt) vers le port `WEB_PORT`.
   Exemple Caddy : `mon-domaine.fr { reverse_proxy localhost:8080 }`.
3. Mises à jour : `git pull && docker compose up -d --build`.

## Données

- `deploy/db/00-schema.sql` et `10-data.sql.gz` sont un export de la base locale. Pour les régénérer après une
  mise à jour des observations (`python backend/calcul_h3.py`) :
  ```bash
  D=/Applications/MAMP/Library/bin/mysql80/bin/mysqldump
  $D -h127.0.0.1 -P8889 -uroot -proot --no-data --no-tablespaces meduses > deploy/db/00-schema.sql
  $D -h127.0.0.1 -P8889 -uroot -proot --no-create-info --no-tablespaces --single-transaction meduses | gzip -9 > deploy/db/10-data.sql.gz
  ```
  (adapter `CREATE TABLE` en `CREATE TABLE IF NOT EXISTS`, et ``REFERENCES `Station` `` en ``REFERENCES `station` `` :
  sous Linux, les noms de tables sont sensibles à la casse), puis `docker compose down -v && docker compose up -d --build`
  (`-v` supprime l'ancienne base).
- La base est conservée dans le volume Docker `dbdata`.

## Points d'attention

- **Mot de passe MySQL** : `root` / `root` par défaut. Pour en changer, modifier `MYSQL_ROOT_PASSWORD` et le healthcheck
  dans `docker-compose.yml`, et donner la même valeur à `DB_PASSWORD` dans l'environnement du service `api`. La base
  n'est pas exposée hors du réseau Docker, mais ne publiez jamais le port 8889.
- **Fusion de graphes** (`POST /api/flowmap-merge`) : nécessite `data/pelagia_sample100.parquet` (0,6 Go, non versionné)
  et les dépendances scientifiques. Le volume `meduses_trajectories` est déjà branché dans `docker-compose.yml` et l'image
  est construite avec `WITH_MERGE=1` (voir « Trajectoires »). Sans le fichier, le reste du site fonctionne et la fusion
  renvoie une erreur.
- Les graphes `flowmap/pelagia_graphs_v5` sont inclus dans l'image `api`.
