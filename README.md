# Jellyfish Dynamics

**English** | [Français](README.fr.md)

Web application to explore jellyfish observations in the Mediterranean (Cnidaria / Ctenophora database) and their
**flowmaps**: flow maps showing where a jellyfish observed at a given point may come from, based on simulated trajectories.

LIRMM / MARBEC project.

## Features

- **Map and heatmap**: observation stations grouped in H3 cells, filtered by species (taxonomy) and by period
  (click a month or a year in the heatmap).
- **Flowmaps** (three tabs in the left panel):
  - **Select**: show one flowmap (click a ringed station), all the flowmaps of a period, or a lasso selection;
    analyses: arrival density, crossings, crossings heatmap (weighted by edge weights, without self-crossings),
    single color, highlight of one flowmap.
  - **Neighbors**: start from a flowmap and chain its nearest neighbors (adjustable radius and date window),
    removing any flowmap from the chain.
  - **Compare**: compare two views (period, species or saved selection) as a **slider**, an **overlay** or **side by
    side**, each side with its own settings card and *Show* button.
- **Saved choices**: save, update, reset or delete selections (kept in the browser, `localStorage`).
- **PNG and SVG export** of the map as displayed, legend included, also for compared views, with an optional title
  line (period, species, number of flowmaps, date).
- **Dark mode**.

## Repository layout

| Folder | Content |
|---|---|
| `frontend/` | User interface: Svelte 5 + d3 + Vite. `src/App.svelte` (panel and comparison), `src/lib/Carte.svelte` (map, flows, analyses), `src/lib/exportMap.js` (export), `src/lib/colors.js` (light / dark palettes) |
| `backend/` | FastAPI API (`main.py`) and the script importing the observations into MySQL with H3 cell computation (`calcul_h3.py`) |
| `flowmap/` | `flowpat-layout` library (flow computation) and precomputed graphs `pelagia_graphs_v2/` (one JSON per observation). **Do not modify.** |
| `data/` | Logos and the observations source file (`BD_Cnidaria_Ctenophora.csv`, not versioned) |

## Installation

Requirements: Python 3, Node.js, MySQL (for example through MAMP, port 8889).

### 1. Database

Create a `meduses` database (credentials in `backend/main.py`: `root` / `root`, port `8889`), then import the
observations:

```bash
python3 -m venv venv && source venv/bin/activate
pip install fastapi uvicorn mysql-connector-python h3 pandas
python backend/calcul_h3.py        # reads data/BD_Cnidaria_Ctenophora.csv
```

The table schema (`station`, `Observation`, `Taxonomie`, `Projet`) is not versioned in this repository.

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

A ready-to-use Docker setup (nginx + API + MySQL) is provided: `docker compose up -d --build`, then open
http://localhost:8080. See [deploy/README.md](deploy/README.md).

## Notes

- Flowmaps are computed in the browser (Web Workers) from the JSON graphs: the first display of a whole month can
  take about twenty seconds, then the result is cached.
- The graphs used are those in `flowmap/pelagia_graphs_v2/` (100 trajectories per flowmap, up to 90 days).
- `flowmap/pelagia_trajectories.csv` (3.4 GB, the raw trajectories used to generate the graphs) is **not** versioned
  and is not used by the site.
- The site needs the backend and MySQL: it cannot be published as is on GitHub Pages (the API is called on
  `http://127.0.0.1:8001`).
- Hidden options: the code for hexagons, point colors by month / year, tooltips, multiple selections and station
  neighbors is kept; the `ALL_OPTIONS` constant in `frontend/src/App.svelte` shows them again.
