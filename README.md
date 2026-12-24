# Jellyfish Dynamics

**English** | [Français](README.fr.md)

Web application to explore jellyfish observations in the Mediterranean (Cnidaria / Ctenophora database) and their
**flowmaps**: flow maps showing where a jellyfish observed at a given point may come from, based on simulated trajectories.

LIRMM / MARBEC project.

## Features

- **Guided start**: choose a species first, then a period in the heatmap (click a month, or drag over several); the
  other controls unlock step by step.
- **Map and heatmap**: observation stations (colored by number of observations) filtered by species (taxonomy) and by
  period. The **View** switch shows either the flowmaps or the heatmap of their crossings; the **Observations** switch
  shows or hides the other stations (the neighbors of the displayed flowmaps are drawn in green).
- **Flowmaps** (two tabs in the left panel):
  - **Select**: show one flowmap (click a station), all the flowmaps of a period, or a lasso selection; edit the
    selection (add or remove stations). Several flowmaps are merged into a single one, computed by the server and
    kept in `flowmap/pelagia_multi/`.
  - **Compare**: a grid of maps, each showing a saved choice. Add rows and columns (up to 36 maps, the page
    scrolls beyond two rows); all the maps zoom and move together. **One year per column** places the choices
    automatically (one month per row). Rows load one after the other to keep the site responsive. Each loaded map
    keeps its graph in memory (50 to 80 MB): above 24 maps the page asks for confirmation, and the
    maps that do not fit (more than 36, or a refusal) are shown greyed out instead of being loaded.
- **Zones and months**: a lasso zone is kept, and its flowmaps follow the period picked in the heatmap. Predefined
  **zones** (coastal regions and islands, `backend/zones.json`) are also available, with their yearly merges
  precomputed (`backend/precalcul_zones.py`). The **Split by month** option turns a selection over several months
  into one saved choice per month, instead of one huge merged flowmap.
- **Flowmap opacity** slider.
- **Saved choices**: named after their month and year and always sorted by date, each with the list of its
  observations (any of them can be removed). Kept in the browser (`localStorage`) and tied to the species.
- **Undo / redo** (arrow buttons or Ctrl + Z / Ctrl + Shift + Z): steps back through the choices and the displayed
  selection.
- **PNG and SVG export** of the map as displayed, legend included, also for the compared maps, with an optional title
  line (period, species, number of flowmaps, date).
- **Dark mode**.

## Repository layout

| Folder | Content |
|---|---|
| `frontend/` | User interface: Svelte 5 + d3 + Vite. `src/App.svelte` (panel and comparison), `src/lib/Carte.svelte` (map, flows, heatmap of crossings), `src/lib/exportMap.js` (export), `src/lib/colors.js` (light / dark palettes) |
| `backend/` | FastAPI API (`main.py`), the script importing the observations into MySQL with H3 cell computation (`calcul_h3.py`), the zones (`zones.json`) and their precomputation (`precalcul_zones.py`) |
| `flowmap/` | `flowpat-layout` library (flow computation in the browser) and precomputed graphs `pelagia_graphs_v5/` (one JSON per observation). Not versioned: `pelagia_multi/` (cache of merged flowmaps, created by the server) |
| `flowpat_multi_obs_app/` | Python pipeline (trajectories → graph): merges several observations on demand for the server, and regenerates the single graphs (`batch_single.py`) |
| `data/` | Not versioned: the observations source file (`BD_Cnidaria_Ctenophora.csv`) and the trajectories used by merges (`pelagia_sample100.parquet`) |
| `deploy/` | Docker setup (nginx + API + MySQL), see `deploy/README.md`; `docker-compose.yml` is at the root |
| `docs/` | Installation guide for users (`installation.pdf`) |

## Quick start (no command line)

Install Docker Desktop, download the project (**Code → Download ZIP** on GitHub), unzip it, then double-click
`Lancer le site.command` (Mac) or `Lancer le site.bat` (Windows). The trajectories used by merges are prepared on the first run (6.7 GB download, once)
and the site opens on http://localhost:8080. Step-by-step guide: [docs/installation.pdf](docs/installation.pdf).

## Installation for development

Requirements: Python 3, Node.js 22.12 or later, MySQL (for example through MAMP, port 8889).

### 1. Database

Create a `meduses` database and its tables (`deploy/db/00-schema.sql`), then import the observations. The connection
defaults to `root` / `root` on `127.0.0.1:8889`; the `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` and `DB_NAME`
environment variables change it, for the import script and the backend alike:

```bash
mysql -h127.0.0.1 -P8889 -uroot -proot meduses < deploy/db/00-schema.sql
python3 -m venv venv && source venv/bin/activate
pip install fastapi uvicorn mysql-connector-python h3 pandas
python backend/calcul_h3.py        # reads data/BD_Cnidaria_Ctenophora.csv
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

`npm run build` produces the static site in `frontend/dist/`.

## Deployment

A ready-to-use Docker setup (nginx + API + MySQL) is provided: `./deploy/lancer.sh` (or the double-click files above),
then open http://localhost:8080. See [deploy/README.md](deploy/README.md).

## Notes

- Flowmaps are computed in the browser (Web Workers) from the JSON graphs: the first display of a whole month can
  take about twenty seconds, then the result is cached.
- The graphs used are those in `flowmap/pelagia_graphs_v5/`: 100 trajectories per flowmap, up to 150 days. The trajectories
  kept are listed in `backend/trajectoires_v5.json.gz` (an observation that has fewer than 100 trajectories keeps all of them).
- `data/pelagia_sample100.parquet` (0.6 GB, those trajectories) is **not** versioned. The displayed flowmaps do not need it,
  but merging several flowmaps does: the launch script builds it once from the full trajectories file
  (`pelagia_cleaned.parquet`, 6.7 GB, downloaded then deleted), see `deploy/README.md`.
- The site needs the backend and MySQL: it cannot be published as is on GitHub Pages (the API is called on
  `http://127.0.0.1:8001`).
- This branch only contains what the site uses. The complete code, with the options that are not shown (hexagons,
  point colors, tooltips, neighbors tab, slider and overlay comparison, arrival density, highlight of one flowmap,
  crossing zone) and the explanatory comments, is on the `historique` branch.
