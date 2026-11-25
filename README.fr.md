# Jellyfish Dynamics

[English](README.md) | **Français**

Application web d'exploration des observations de méduses en Méditerranée (base Cnidaria / Ctenophora) et de leurs
**flowmaps** : des cartes de flux qui montrent d'où peut venir une méduse observée en un point, d'après des trajectoires simulées.

Projet LIRMM / MARBEC.

## Ce que fait le site

- **Carte et heatmap** : stations d'observation regroupées par cellules H3, filtrées par espèce (taxonomie) et par période
  (clic sur un mois ou une année dans la heatmap).
- **Flowmaps** (trois onglets dans le panneau de gauche) :
  - **Select** : afficher une flowmap (clic sur une station entourée), toutes celles d'une période, ou une sélection au
    lasso ; analyses : densité d'arrivées, croisements, heatmap des croisements (pondérée par les poids des arêtes,
    sans auto-croisements), couleur unique, mise en valeur d'une flowmap.
  - **Neighbors** : partir d'une flowmap et enchaîner ses plus proches voisins (rayon et fenêtre de dates réglables),
    en retirant n'importe quelle flowmap de la chaîne.
  - **Compare** : comparer deux vues (période, espèce ou sélection enregistrée) en **slider**, **superposition** (overlay)
    ou **côte à côte**, chaque côté avec sa propre fiche de réglages et son bouton *Show*.
- **Choix enregistrés** : sauvegarder, mettre à jour, réinitialiser ou supprimer des sélections (stockées dans le
  navigateur, `localStorage`).
- **Export PNG et SVG** de la carte telle qu'affichée, légende comprise, y compris pour les vues comparées, avec une
  ligne de titre optionnelle (période, espèce, nombre de flowmaps, date).
- **Mode sombre**.

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `frontend/` | Interface : Svelte 5 + d3 + Vite. `src/App.svelte` (panneau et comparaison), `src/lib/Carte.svelte` (carte, flux, analyses), `src/lib/exportMap.js` (export), `src/lib/colors.js` (palettes clair / sombre) |
| `backend/` | API FastAPI (`main.py`) et script d'import des observations dans MySQL avec calcul des cellules H3 (`calcul_h3.py`) |
| `flowmap/` | Bibliothèque `flowpat-layout` (calcul des flux) et graphes pré-calculés `pelagia_graphs_v2/` (un JSON par observation). **Ne pas modifier.** |
| `data/` | Logos et fichier source des observations (`BD_Cnidaria_Ctenophora.csv`, non versionné) |

## Installation

Prérequis : Python 3, Node.js, MySQL (par exemple via MAMP, port 8889).

### 1. Base de données

Créer une base `meduses` (identifiants dans `backend/main.py` : `root` / `root`, port `8889`), puis importer les
observations :

```bash
python3 -m venv venv && source venv/bin/activate
pip install fastapi uvicorn mysql-connector-python h3 pandas
python backend/calcul_h3.py        # lit data/BD_Cnidaria_Ctenophora.csv
```

Le schéma des tables (`station`, `Observation`, `Taxonomie`, `Projet`) n'est pas versionné dans ce dépôt.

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

Une configuration Docker prête à l'emploi (nginx + API + MySQL) est fournie : `docker compose up -d --build`, puis
http://localhost:8080. Voir [deploy/README.md](deploy/README.md).

## Notes

- Les flowmaps sont calculées dans le navigateur (Web Workers) à partir des graphes JSON : la première
  vue d'un mois entier peut prendre une vingtaine de secondes, ensuite le résultat est mis en cache.
- Les graphes utilisés sont ceux de `flowmap/pelagia_graphs_v2/` (100 trajectoires par flowmap, jusqu'à 90 jours).
- `flowmap/pelagia_trajectories.csv` (3,4 Go, trajectoires brutes servant à générer les graphes) n'est **pas** versionné
  et n'est pas utilisé par le site.
- Le site a besoin du backend et de MySQL : il ne peut pas être publié tel quel sur GitHub Pages (l'API est appelée
  sur `http://127.0.0.1:8001`).
- Options masquées : le code des hexagones, de la couleur des points par mois / année, des infobulles, des sélections
  multiples et des voisins d'une station est conservé ; la constante `ALL_OPTIONS` dans `frontend/src/App.svelte`
  permet de les réafficher.
