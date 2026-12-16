# Mise en ligne / Deployment

Le site complet (interface + API + base MySQL) se lance avec Docker, **sans modifier le code de l'application**.

```bash
docker compose up -d --build        # puis http://localhost:8080
```

Le premier démarrage importe la base (`deploy/db/`) : compter 1 à 2 minutes. Port public : variable `WEB_PORT`
(voir `.env.example`).

## Architecture

| Service | Rôle |
|---|---|
| `web` | nginx : sert le site statique (`frontend/dist`) et redirige `/api/` vers l'API (même origine, donc pas de CORS) |
| `api` | FastAPI/uvicorn (`backend/main.py`) avec les graphes `flowmap/pelagia_graphs_v3` |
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
- **Fusion de graphes** (`POST /api/flowmap-merge`) : nécessite `flowmap/pelagia_trajectories.csv` (3,4 Go, non versionné)
  et les dépendances scientifiques. Décommenter le volume dans `docker-compose.yml` et construire avec
  `docker compose build --build-arg WITH_MERGE=1 api`. Sans cela, le reste du site fonctionne et la fusion renvoie une erreur.
- Les graphes `flowmap/pelagia_graphs_v3` sont inclus dans l'image `api`.
