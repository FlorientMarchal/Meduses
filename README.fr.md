# Jellyfish Dynamics

[English](README.md) | **Français**

Application web d'exploration des observations de méduses en Méditerranée (base Cnidaria / Ctenophora) et de leurs
**flowmaps** : des cartes de flux qui montrent d'où peut venir une méduse observée en un point, d'après des trajectoires simulées.

Projet LIRMM / MARBEC.

## Ce que fait le site

- **Parcours guidé** : choisir d'abord une espèce, puis une période dans la heatmap (clic sur un mois, ou glisser sur
  plusieurs) ; les autres commandes se débloquent étape par étape.
- **Carte et heatmap** : stations d'observation (colorées selon le nombre d'observations) filtrées par espèce
  (taxonomie) et par période. L'interrupteur **View** affiche soit les flowmaps, soit la heatmap de leurs croisements ;
  l'interrupteur **Observations** affiche ou masque les autres stations (les voisins des flowmaps affichées sont en
  vert).
- **Flowmaps** (deux onglets dans le panneau de gauche) :
  - **Select** : afficher une flowmap (clic sur une station), toutes celles d'une période, ou une sélection au lasso ;
    modifier la sélection (ajouter ou retirer des stations). Plusieurs flowmaps sont regroupées en une seule, calculée
    par le serveur et conservée dans `flowmap/pelagia_multi/`.
  - **Compare** : une grille de cartes, chacune montrant un choix enregistré. On ajoute des lignes et des colonnes
    (jusqu'à 36 cartes, la page défile au-delà de deux lignes) ; toutes les cartes zooment et se déplacent ensemble.
    **One year per column** place les choix automatiquement (un mois par ligne). Les lignes se chargent l'une après
    l'autre pour que le site reste fluide. Chaque carte chargée garde son graphe en mémoire (50 à 80 Mo) :
    au-delà de 24 cartes la page demande confirmation, et les cartes qui ne tiennent pas (plus de 36, ou en
    cas de refus) sont affichées en grisé au lieu d'être chargées.
- **Zones et mois** : une zone dessinée au lasso est conservée, et ses flowmaps suivent la période choisie dans la
  heatmap. Des **zones** prédéfinies (régions côtières et îles, `backend/zones.json`) sont aussi proposées, avec leurs
  fusions annuelles précalculées (`backend/precalcul_zones.py`). L'option **Split by month** transforme une sélection
  sur plusieurs mois en un choix enregistré par mois, au lieu d'une seule flowmap fusionnée énorme.
- **Curseur d'opacité** des flowmaps.
- **Choix enregistrés** : nommés d'après leur mois et leur année et toujours triés par date, chacun avec la liste de
  ses observations (on peut en retirer). Stockés dans le navigateur (`localStorage`) et liés à l'espèce.
- **Annuler / rétablir** (boutons flèches ou Ctrl + Z / Ctrl + Maj + Z) : revient en arrière dans les choix et dans la
  sélection affichée.
- **Export PNG et SVG** de la carte telle qu'affichée, légende comprise, y compris pour les cartes comparées, avec une
  ligne de titre optionnelle (période, espèce, nombre de flowmaps, date).
- **Mode sombre**.

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `frontend/` | Interface : Svelte 5 + d3 + Vite. `src/App.svelte` (panneau et comparaison), `src/lib/Carte.svelte` (carte, flux, heatmap des croisements), `src/lib/exportMap.js` (export), `src/lib/colors.js` (palettes clair / sombre) |
| `backend/` | API FastAPI (`main.py`), script d'import des observations dans MySQL avec calcul des cellules H3 (`calcul_h3.py`), zones (`zones.json`) et leur précalcul (`precalcul_zones.py`) |
| `flowmap/` | Bibliothèque `flowpat-layout` (calcul des flux dans le navigateur) et graphes précalculés `pelagia_graphs_v5/` (un JSON par observation). Non versionné : `pelagia_multi/` (cache des flowmaps fusionnés, créé par le serveur) |
| `flowpat_multi_obs_app/` | Pipeline Python (trajectoires → graphe) : regroupe plusieurs observations à la demande pour le serveur, et régénère les graphes individuels (`batch_single.py`) |
| `data/` | Non versionnés : le fichier source des observations (`BD_Cnidaria_Ctenophora.csv`) et les trajectoires des fusions (`pelagia_sample100.parquet`) |
| `deploy/` | Installation Docker (nginx + API + MySQL), voir `deploy/README.md` ; `docker-compose.yml` est à la racine |
| `docs/` | Guide d'installation pour les utilisateurs (`installation.pdf`) |

## Démarrage rapide (sans ligne de commande)

Installer Docker Desktop, télécharger le projet (**Code → Download ZIP** sur GitHub), le décompresser, puis
double-cliquer sur `Lancer le site.command` (Mac) ou `Lancer le site.bat` (Windows). Les trajectoires des fusions sont préparées
au premier lancement (téléchargement de 6,7 Go, une seule fois) et le site s'ouvre sur http://localhost:8080. Guide pas à pas : [docs/installation.pdf](docs/installation.pdf).

## Installation pour le développement

Prérequis : Python 3, Node.js 22.12 ou plus récent, MySQL (par exemple via MAMP, port 8889).

### 1. Base de données

Créer une base `meduses` et ses tables (`deploy/db/00-schema.sql`), puis importer les observations. La connexion se
fait par défaut en `root` / `root` sur `127.0.0.1:8889` ; les variables d'environnement `DB_HOST`, `DB_PORT`, `DB_USER`,
`DB_PASSWORD` et `DB_NAME` la modifient, pour le script d'import comme pour le backend :

```bash
mysql -h127.0.0.1 -P8889 -uroot -proot meduses < deploy/db/00-schema.sql
python3 -m venv venv && source venv/bin/activate
pip install fastapi uvicorn mysql-connector-python h3 pandas
python backend/calcul_h3.py        # lit data/BD_Cnidaria_Ctenophora.csv
```

### 2. Backend

```bash
cd backend
uvicorn main:app --reload --port 8001   # http://127.0.0.1:8001/api
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

`npm run build` produit le site statique dans `frontend/dist/`.

## Mise en ligne

Une configuration Docker prête à l'emploi (nginx + API + MySQL) est fournie : `./deploy/lancer.sh` (ou les fichiers à
double-cliquer ci-dessus), puis http://localhost:8080. Voir [deploy/README.md](deploy/README.md).

## Notes

- Les flowmaps sont calculées dans le navigateur (Web Workers) à partir des graphes JSON : la première
  vue d'un mois entier peut prendre une vingtaine de secondes, ensuite le résultat est mis en cache.
- Les graphes utilisés sont ceux de `flowmap/pelagia_graphs_v5/` : 100 trajectoires par flowmap, jusqu'à 150 jours. Les
  trajectoires gardées sont listées dans `backend/trajectoires_v5.json.gz` (une observation qui en a moins de 100 les garde toutes).
- `data/pelagia_sample100.parquet` (0,6 Go, ces trajectoires) n'est **pas** versionné. L'affichage des flowmaps n'en a pas
  besoin, mais la fusion de plusieurs flowmaps oui : le script de lancement le fabrique une fois à partir du fichier complet
  des trajectoires (`pelagia_cleaned.parquet`, 6,7 Go, téléchargé puis supprimé), voir `deploy/README.md`.
- Le site a besoin du backend et de MySQL : il ne peut pas être publié tel quel sur GitHub Pages (l'API est appelée
  sur `http://127.0.0.1:8001`).
- Cette branche ne contient que ce que le site utilise. Le code complet, avec les options non affichées (hexagones,
  couleur des points, infobulles, onglet Neighbors, comparaison en slider et en superposition, densité d'arrivées,
  mise en valeur d'une flowmap, zone de croisements) et les commentaires explicatifs, est sur la branche `historique`.
