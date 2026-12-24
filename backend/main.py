from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import h3
import mysql.connector

app = FastAPI()

app.add_middleware(GZipMiddleware, minimum_size=10000)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
)

db_config = {
    "host": os.environ.get("DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("DB_PORT", "8889")),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", "root"),
    "database": os.environ.get("DB_NAME", "meduses"),
}

BASE_DIR = Path(__file__).resolve().parent.parent
FLOWMAP_DIR = BASE_DIR / "flowmap"
MULTI_DIR = FLOWMAP_DIR / "pelagia_multi"
PIPELINE_SCRIPT = BASE_DIR / "flowpat_multi_obs_app" / "multi_obs.py"
# Trajectoires des fusions : 100 trajectoires tirées au hasard par observation (backend/echantillon_v5.py), parquet ou CSV
TRAJECTORIES_CSV = Path(os.environ.get("TRAJECTORIES_CSV", BASE_DIR / "data" / "pelagia_sample100.parquet"))

GRAPHS_NAME = "v5"  # version des graphes (flowmaps simples et fusions)
GRAPHS_DIR = FLOWMAP_DIR / f"pelagia_graphs_{GRAPHS_NAME}"
# Versions disponibles : graphes, trajectoires et coupure (jours). Une seule pour l'instant ; la structure reste
# pour pouvoir en ajouter une autre.
VERSIONS = {
    "v5": {"dir": GRAPHS_DIR, "trajectories": TRAJECTORIES_CSV, "max_days": 150},
}


def check_version(version):
    if version not in VERSIONS:
        raise HTTPException(status_code=400, detail="version inconnue")
    return VERSIONS[version]
MAX_MERGE = 300
MERGE_TIMEOUT = 1800  # secondes : au-delà, le calcul est tué (un mois entier de toute la carte peut prendre 10 à 20 min)
GUARD_LIMIT = {"v5": 150.0}  # estimation (Go) au-delà de laquelle une fusion v5 est refusée avant calcul
TOO_HEAVY = "Too many flowmaps to merge at once for this server's memory: pick a single month, a smaller zone, or tick Split by month."
MAX_JOBS = 4  # merges running or waiting at the same time

data = None
merge_jobs = {}
merge_procs = {}  # key -> processus en cours, pour pouvoir l'arrêter
jobs_lock = threading.Lock()
compute_lock = threading.Lock()


def query(sql, params=None):
    # timeouts : une base qui ne répond plus ne doit pas bloquer l'API indéfiniment
    conn = mysql.connector.connect(**db_config, connection_timeout=10)
    try:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
            return cursor.fetchall()
        finally:
            cursor.close()
    finally:
        conn.close()


def load_data():
    global data
    if data is not None:
        return data

    h3_columns = ", ".join([f"h3_res{resolution}" for resolution in range(10)])
    rows = query(f"SELECT station_id, latitude, longitude, {h3_columns} FROM station")

    coords = {}
    cell_index = {}
    for res in range(10):
        cell_index[res] = {}
    for row in rows:
        station_id = row[0]
        coords[station_id] = (float(row[1]), float(row[2]))
        for res in range(10):
            cell = row[3 + res]
            if cell is not None:
                cell_index[res].setdefault(cell, []).append(station_id)

    station_ids = list(coords.keys())
    numbers = {}
    for number, station_id in enumerate(station_ids):
        numbers[station_id] = number

    rows = query("SELECT worms_id, worms_species, worms_genus, worms_family, worms_order, worms_class, worms_phylum FROM Taxonomie")
    ranks = ["species", "genus", "family", "order", "class", "phylum"]
    species_names = {}
    value_to_ids = {}
    value_to_rank = {}
    for row in rows:
        worms_id = str(row[0])
        name = worms_id
        name_found = False
        for i, rank in enumerate(ranks):
            value = row[1 + i]
            if value:
                value_to_ids.setdefault(value, set()).add(worms_id)
                value_to_rank.setdefault(value, rank)
                if not name_found:
                    name = value
                    name_found = True
        species_names[worms_id] = name

    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, worms_id, COUNT(*)
        FROM Observation
        WHERE presence_absence = 1
        GROUP BY station_id, fieldwork_year, fieldwork_month, worms_id
    """)
    obs = {}
    for station_id, year, month, worms_id, observation_count in rows:
        if station_id in coords:
            obs.setdefault(station_id, []).append(
                {"year": year, "month": month, "date": None, "species": str(worms_id), "n": observation_count})

    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id, COUNT(*)
        FROM Observation
        WHERE presence_absence = 1 AND fieldwork_year IS NOT NULL AND fieldwork_month IS NOT NULL AND fieldwork_day IS NOT NULL
        GROUP BY station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id
    """)
    obs_dates = {}
    for station_id, year, month, day, worms_id, observation_count in rows:
        if station_id not in coords:
            continue
        try:
            obs_date = date(year, month, day)
        except ValueError:
            continue
        obs_dates.setdefault(station_id, []).append(
            {"year": year, "month": month, "date": obs_date, "species": str(worms_id), "n": observation_count})

    data = {
        "coords": coords,
        "cell_index": cell_index,
        "obs": obs,
        "obs_dates": obs_dates,
        "species_names": species_names,
        "value_to_ids": value_to_ids,
        "value_to_rank": value_to_rank,
        "station_ids": station_ids,
        "numbers": numbers,
    }
    return data


def parse_ranges(ranges):
    result = []
    if ranges == "":
        return result
    try:
        for part in ranges.split(","):
            years, months = part.split(":")
            y1, y2 = years.split("-")
            m1, m2 = months.split("-")
            result.append((int(y1), int(y2), int(m1), int(m2)))
    except ValueError:
        raise HTTPException(status_code=400, detail="périodes invalides")
    return result


def is_in_range(year, month, date_range):
    y1, y2, m1, m2 = date_range
    if year is None or year < y1 or year > y2:
        return False
    if m1 == 1 and m2 == 12:
        return True
    return month is not None and m1 <= month <= m2


def is_in_any_range(year, month, ranges):
    if len(ranges) == 0:
        return True
    for date_range in ranges:
        if is_in_range(year, month, date_range):
            return True
    return False


def make_filters(ranges="", species="", ref_date=None, window=30):
    species_ids = None
    if species != "":
        species_ids = load_data()["value_to_ids"].get(species, {species})
    return {
        "ranges": parse_ranges(ranges),
        "species_ids": species_ids,
        "ref_date": ref_date,
        "window": window,
    }


def matches_filters(observation, filters):
    if filters["species_ids"] is not None and observation["species"] not in filters["species_ids"]:
        return False
    if not is_in_any_range(observation["year"], observation["month"], filters["ranges"]):
        return False
    if filters["ref_date"] is not None:
        if observation["date"] is None:
            return False
        if abs((observation["date"] - filters["ref_date"]).days) > filters["window"]:
            return False
    return True


def get_obs(station_id, filters):
    database = load_data()
    if filters["ref_date"] is None:
        station_observations = database["obs"].get(station_id, [])
    else:
        station_observations = database["obs_dates"].get(station_id, [])

    result = []
    for observation in station_observations:
        if matches_filters(observation, filters):
            result.append(observation)
    return result


def pick_resolution(span_km):
    for res in range(9):
        if h3.average_hexagon_edge_length(res, unit="km") <= span_km / 8:
            return res
    return 9


def cells_in_box(lat_max, lon_min, lat_min, lon_max, res):
    if not all(math.isfinite(v) for v in (lat_max, lon_min, lat_min, lon_max)):
        raise HTTPException(status_code=400, detail="coordonnées invalides")
    rectangle = h3.LatLngPoly([
        (lat_max, lon_min),
        (lat_max, lon_max),
        (lat_min, lon_max),
        (lat_min, lon_min),
    ])
    cells = set()
    for cell in h3.h3shape_to_cells(rectangle, res):
        for voisin in h3.grid_disk(cell, 1):
            cells.add(voisin)
    return cells


MAX_BOX_CELLS = 200000


def check_box(lat_max, lon_min, lat_min, lon_max, res):
    """Refuse a box that would need too many H3 cells (memory)."""
    if not all(math.isfinite(v) for v in (lat_max, lon_min, lat_min, lon_max)):
        raise HTTPException(status_code=400, detail="coordonnées invalides")
    height = abs(lat_max - lat_min) * 111.2
    width = abs(lon_max - lon_min) * 111.2 * max(0.05, math.cos(math.radians((lat_max + lat_min) / 2)))
    if height * width / h3.average_hexagon_area(res, unit="km^2") > MAX_BOX_CELLS:
        raise HTTPException(status_code=400, detail="zone trop grande pour cette résolution")


def stations_around(center_lat, center_lon, radius):
    database = load_data()
    res = pick_resolution(radius)
    origin = h3.latlng_to_cell(center_lat, center_lon, res)
    edge = h3.average_hexagon_edge_length(res, unit="km")
    k = int(radius / edge) + 1

    result = []
    for cell in h3.grid_disk(origin, k):
        for station_id in database["cell_index"][res].get(cell, []):
            lat, lon = database["coords"][station_id]
            if h3.great_circle_distance((center_lat, center_lon), (lat, lon), unit="km") <= radius:
                result.append(station_id)
    return result


def stations_in_box(lat_max, lon_min, lat_min, lon_max, res=None, exact=False):
    database = load_data()
    if lat_max is None:
        return database["station_ids"]

    if res is None:
        span_km = h3.great_circle_distance((lat_max, lon_min), (lat_min, lon_max), unit="km")
        res = pick_resolution(span_km)

    cells = cells_in_box(lat_max, lon_min, lat_min, lon_max, res)
    while len(cells) == 0 and res < 9:
        res += 1
        cells = cells_in_box(lat_max, lon_min, lat_min, lon_max, res)

    candidates = []
    for cell in cells:
        candidates.extend(database["cell_index"][res].get(cell, []))

    if not exact:
        return candidates

    result = []
    for station_id in candidates:
        lat, lon = database["coords"][station_id]
        if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
            result.append(station_id)
    return result


@lru_cache(maxsize=4)
def flowmap_records(version=GRAPHS_NAME):
    graphs_dir = VERSIONS[version]["dir"]
    index = json.loads((graphs_dir / "index.json").read_text())
    records = []
    for g in index["graphs"]:
        record = g["group"]["observation_id"]
        if (graphs_dir / f"pelagia_{record}.json").exists():
            records.append(record)
    return records


@lru_cache(maxsize=1)
def flowmap_observations():
    records = flowmap_records()
    if not records:
        return []
    marks = ",".join(["%s"] * len(records))
    return query(
        "SELECT record_id, station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id "
        "FROM Observation WHERE presence_absence = 1 AND record_id IN (" + marks + ")",
        records
    )


@lru_cache(maxsize=256)
def read_graph(record, version=GRAPHS_NAME):
    return json.loads((VERSIONS[version]["dir"] / f"pelagia_{record}.json").read_text())


def check_record(record, version=GRAPHS_NAME):
    check_version(version)
    if record not in flowmap_records(version):
        raise HTTPException(status_code=404, detail="flowmap inconnu")


CANDIDATES_DIR = MULTI_DIR / "candidates"


def cached_candidates(record, radius, window, species):
    """Les « possible matches » d'une flowmap, enregistrés sur disque : le calcul à froid prend environ 0,2 s par flowmap,
    soit une trentaine de secondes pour un mois entier. Le cache est dans le même volume que celui des fusions."""
    key = hashlib.sha1(f"{GRAPHS_NAME}|{radius:g}|{window}|{species}".encode()).hexdigest()[:12]
    path = CANDIDATES_DIR / key / f"{record}.json"
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    result = compute_flowmap_candidates(record, radius, window, species)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(result))
        partial.replace(path)
    except OSError:
        pass
    return result


class GraphsRequest(BaseModel):
    records: list[str]
    version: str = GRAPHS_NAME


class CandidatesRequest(BaseModel):
    records: list[str]
    radius: float = 20
    window: int = 7
    species: str = ""


MAX_BATCH = 400  # flowmaps par requête groupée


@app.post("/api/flowmap-graphs")
def flowmap_graphs(req: GraphsRequest):
    """Les graphes de plusieurs flowmaps en une seule requête : {observation: graphe}. Les fichiers sont recopiés tels quels
    (sans les relire en JSON), ce qui évite des centaines de petites requêtes pour afficher un mois entier."""
    check_version(req.version)
    if len(req.records) > MAX_BATCH:
        raise HTTPException(status_code=400, detail=f"{MAX_BATCH} flowmaps au maximum")
    known = set(flowmap_records(req.version))
    directory = VERSIONS[req.version]["dir"]
    parts = []
    for record in dict.fromkeys(req.records):
        if record not in known:
            raise HTTPException(status_code=404, detail="flowmap inconnu")
        parts.append(json.dumps(record).encode() + b":" + (directory / f"pelagia_{record}.json").read_bytes())
    return Response(b"{" + b",".join(parts) + b"}", media_type="application/json")


@app.post("/api/flowmap-candidates")
def flowmap_candidates_batch(req: CandidatesRequest):
    """Les « possible matches » de plusieurs flowmaps en une seule requête : {observation: liste}."""
    if len(req.records) > MAX_BATCH:
        raise HTTPException(status_code=400, detail=f"{MAX_BATCH} flowmaps au maximum")
    if not (1 <= req.radius <= 200 and 0 <= req.window <= 30):
        raise HTTPException(status_code=400, detail="portée ou fenêtre hors limites")
    known = set(flowmap_records(GRAPHS_NAME))
    out = {}
    for record in dict.fromkeys(req.records):
        if record not in known:
            raise HTTPException(status_code=404, detail="flowmap inconnu")
        out[record] = cached_candidates(record, req.radius, req.window, req.species)
    return out


@app.get("/api/zones")
def zones():
    return json.loads((Path(__file__).parent / "zones.json").read_text())


@app.get("/api/flowmaps")
def flowmaps(ranges: str = "", species: str = ""):
    database = load_data()
    filters = make_filters(ranges=ranges, species=species)

    result = []
    for record_id, station_id, year, month, day, worms_id in flowmap_observations():
        if station_id not in database["numbers"]:
            continue
        observation = {"year": year, "month": month, "date": None, "species": str(worms_id)}
        if not matches_filters(observation, filters):
            continue
        lat, lon = database["coords"][station_id]
        flow_date = None
        if year and month and day:
            flow_date = f"{year}-{month:02d}-{day:02d}"
        result.append({
            "record": record_id,
            "id": database["numbers"][station_id],
            "station": station_id,
            "lat": lat,
            "lon": lon,
            "date": flow_date,
            "species": database["species_names"].get(str(worms_id), str(worms_id)),
        })
    return result


@app.get("/api/flowmap/{record}")
def flowmap(record: str, version: str = GRAPHS_NAME):
    check_record(record, version)
    return Response(json.dumps(read_graph(record, version)), media_type="application/json", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/graph-versions")
def graph_versions():
    """Observations disponibles dans chaque version des graphes."""
    return {version: flowmap_records(version) for version in VERSIONS}


@lru_cache(maxsize=1024)
def compute_flowmap_candidates(record, radius, window, species):
    rows = query(
        "SELECT fieldwork_year, fieldwork_month, fieldwork_day, station_id, worms_id FROM Observation "
        "WHERE presence_absence = 1 AND record_id = %s",
        (record,)
    )
    if not rows:
        return []
    year, month, day, origin_station, worms_id = rows[0]
    if year is None or month is None or day is None:
        return []
    try:
        origin_date = date(year, month, day)
    except ValueError:
        return []
    origin_species = str(worms_id)

    database = load_data()
    best = {}
    for node in read_graph(record)["nodes"]:
        if node["time"] <= 0:
            continue
        target = origin_date - timedelta(days=round(node["time"]))
        filters = make_filters(species=species, ref_date=target, window=window)
        for station_id in stations_around(node["lat"], node["lon"], radius):
            if station_id == origin_station:
                continue
            obs_list = []
            for observation in get_obs(station_id, filters):
                if observation["species"] == origin_species:
                    obs_list.append(observation)
            if len(obs_list) == 0:
                continue

            found = best.get(station_id)
            if found is None or node["weight"] > found["weight"]:
                dates = sorted({observation["date"].isoformat() for observation in obs_list})
                best[station_id] = {
                    "id": database["numbers"][station_id],
                    "lat": database["coords"][station_id][0],
                    "lon": database["coords"][station_id][1],
                    "weight": node["weight"],
                    "time": node["time"],
                    "count": sum(observation["n"] for observation in obs_list),
                    "gap": min(abs((observation["date"] - target).days) for observation in obs_list),
                    "dates": dates,
                }
    return list(best.values())


@app.get("/api/flowmap/{record}/candidates")
def flowmap_candidates(record: str, radius: float = Query(20, ge=1, le=200), window: int = Query(7, ge=0, le=30),
                       species: str = ""):
    check_record(record)
    return cached_candidates(record, radius, window, species)


@app.get("/api/years")
def years():
    rows = query("SELECT MIN(fieldwork_year), MAX(fieldwork_year) FROM Observation WHERE presence_absence = 1")
    return {"min": rows[0][0], "max": rows[0][1]}


@app.get("/api/species")
def species_list():
    database = load_data()
    counts = {}
    for obs_list in database["obs"].values():
        for observation in obs_list:
            counts[observation["species"]] = counts.get(observation["species"], 0) + observation["n"]

    result = []
    for value, ids in database["value_to_ids"].items():
        species_total = sum(counts.get(worms_id, 0) for worms_id in ids)
        if species_total > 0:
            result.append({
                "id": value,
                "name": value,
                "rank": database["value_to_rank"].get(value, ""),
                "count": species_total,
            })
    result.sort(key=lambda item: item["name"])
    return result


@app.get("/api/calendar")
def calendar(lat_max: float = None, lon_min: float = None, lat_min: float = None, lon_max: float = None, species: str = ""):
    box = (lat_max, lon_min, lat_min, lon_max)
    if any(v is None for v in box) and not all(v is None for v in box):
        raise HTTPException(status_code=400, detail="la zone doit être complète")
    if lat_max is not None:
        check_box(*box, 0)
    return compute_calendar(lat_max, lon_min, lat_min, lon_max, species)


@lru_cache(maxsize=200)
def compute_calendar(lat_max, lon_min, lat_min, lon_max, species):
    filters = make_filters(species=species)

    station_ids = stations_in_box(lat_max, lon_min, lat_min, lon_max, exact=True)

    counts = {}
    for station_id in station_ids:
        for observation in get_obs(station_id, filters):
            if observation["year"] is None or observation["month"] is None:
                continue
            key = (observation["year"], observation["month"])
            counts[key] = counts.get(key, 0) + observation["n"]

    result = []
    for (year, month), count in counts.items():
        result.append({"year": year, "month": month, "count": count})
    return result


@app.get("/api/stations")
def stations(lat_max: float, lon_min: float, lat_min: float, lon_max: float,
             res: int = Query(ge=0, le=9), ranges: str = "", species: str = ""):
    database = load_data()
    check_box(lat_max, lon_min, lat_min, lon_max, res)
    filters = make_filters(ranges=ranges, species=species)

    result = []
    for station_id in stations_in_box(lat_max, lon_min, lat_min, lon_max, res=res):
        obs_list = get_obs(station_id, filters)
        if len(obs_list) == 0:
            continue

        lat, lon = database["coords"][station_id]
        result.append({"id": database["numbers"][station_id], "lat": lat, "lon": lon, "count": sum(observation["n"] for observation in obs_list)})
    return result


class MergeRequest(BaseModel):
    records: list[str]
    radius: float = 20
    window: float = 1.8
    version: str = GRAPHS_NAME


def memory_limit_gb():
    """Mémoire dont dispose l'API : variable MERGE_MEMORY_GB, sinon limite du conteneur, sinon mémoire de la machine."""
    if os.environ.get("MERGE_MEMORY_GB"):
        return float(os.environ["MERGE_MEMORY_GB"])
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            value = Path(path).read_text().strip()
            if value.isdigit() and int(value) < 1 << 50:
                return int(value) / 2**30
        except OSError:
            pass
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / 2**20
    except OSError:
        pass
    return None


def merge_cost(records, radius, window, version=GRAPHS_NAME):
    """Estimation de la mémoire (en Go) d'une fusion, d'après le nombre de paires de points proches (à moins de
    `radius` km et `window` × 1,5 jours) dans les graphes des observations. Mesuré sur nos fusions : environ 1 Go par
    milliard de paires pondérées ; elles échouent au-delà de 1,4e10 et réussissent jusqu'à 0,9e10. Renvoie None si
    numpy ou scipy manquent (aucun contrôle)."""
    try:
        import numpy as np
        from scipy.spatial import cKDTree
    except ImportError:
        return None
    blocks = []
    for record in records:
        nodes = read_graph(record, version)["nodes"]
        blocks.append(np.array([[n["lat"], n["lon"], n["time"], n.get("points", 1)] for n in nodes], dtype=float))
    data = np.vstack(blocks)
    lat = np.radians(data[:, 0])
    space = np.c_[data[:, 1] * 111.32 * np.cos(lat) / radius, data[:, 0] * 110.57 / radius, data[:, 2] / (window * 1.5)]
    pairs = cKDTree(space).query_pairs(1.0, output_type="ndarray")
    if len(pairs) == 0:
        return 0.0
    weight = data[:, 3]
    return float((weight[pairs[:, 0]] * weight[pairs[:, 1]]).sum()) / 1e9


def merge_key(records, radius, window, version=GRAPHS_NAME):
    text = f"{version}|{radius:g}|{window:g}|{','.join(records)}"
    return hashlib.sha1(text.encode()).hexdigest()[:16]


CACHE_MAX_GB = float(os.environ.get("CACHE_MAX_GB", "4"))
prune_lock = threading.Lock()


def prune_cache():
    """Garde le cache des fusions et des candidats sous CACHE_MAX_GB : les entrées les moins récemment utilisées partent d'abord."""
    if not prune_lock.acquire(blocking=False):
        return
    try:
        entries = []  # (date d'usage, taille, chemin)
        for path in MULTI_DIR.iterdir() if MULTI_DIR.exists() else []:
            if path.name == "candidates" and path.is_dir():
                for file in path.rglob("*.json"):
                    try:
                        stat = file.stat()
                        entries.append((stat.st_mtime, stat.st_size, file))
                    except OSError:
                        pass
            elif path.is_dir() and not path.name.endswith(".work"):
                graph = path / "graph.json"
                try:
                    stat = graph.stat()
                    entries.append((stat.st_mtime, stat.st_size, path))
                except OSError:
                    pass
        total = sum(size for _, size, _ in entries)
        limit = CACHE_MAX_GB * 2**30
        for _, size, path in sorted(entries, key=lambda e: e[0]):
            if total <= limit:
                break
            try:
                shutil.rmtree(path) if path.is_dir() else path.unlink()
                total -= size
            except OSError:
                pass
    except Exception as e:
        print("nettoyage du cache :", e, flush=True)
    finally:
        prune_lock.release()


def run_merge(key, records, radius, window, version=GRAPHS_NAME):
    config = VERSIONS[version]
    trajectories = config["trajectories"]
    work = MULTI_DIR / f"{key}.work"
    try:
        if not PIPELINE_SCRIPT.exists():
            raise RuntimeError(f"pipeline introuvable : {PIPELINE_SCRIPT}")
        if not trajectories.exists():
            raise RuntimeError(f"trajectoires introuvables : {trajectories}")

        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        (work / "ids.txt").write_text("\n".join(records) + "\n")

        command = [sys.executable, str(PIPELINE_SCRIPT), str(trajectories),
                   "--ids-file", str(work / "ids.txt"), "-o", str(work), "--name", "merged",
                   "--bandwidth-km", f"{radius:g}", "--time-window", f"{window:g}", "--max-days", f"{config['max_days']:g}"]

        with compute_lock:
            with jobs_lock:
                if merge_jobs.get(key, {}).get("status") == "stopped":
                    return
            # Première tentative avec la méthode habituelle ; si le calcul est tué faute de mémoire, seconde tentative avec la
            # méthode économe en mémoire (même résultat, plus lente : FLOWPAT_LOW_MEMORY dans flowpat/bundling.py)
            for attempt in (0, 1):
                env = {**os.environ, "FLOWPAT_LOW_MEMORY": "1"} if attempt else None
                proc = subprocess.Popen(command, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
                with jobs_lock:
                    merge_procs[key] = proc
                try:
                    out, err = proc.communicate(timeout=MERGE_TIMEOUT)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise RuntimeError("calcul trop long, arrêté")
                finally:
                    with jobs_lock:
                        merge_procs.pop(key, None)
                with jobs_lock:
                    stopped = merge_jobs.get(key, {}).get("status") == "stopped"
                if attempt == 0 and proc.returncode in (-9, 137) and not stopped:
                    continue
                break
        if proc.returncode != 0:
            with jobs_lock:
                if merge_jobs.get(key, {}).get("status") == "stopped":
                    return
            if proc.returncode in (-9, 137):
                try:  # on retient l'échec : la même demande sera refusée tout de suite, tant que la mémoire n'augmente pas
                    (MULTI_DIR / f"{key}.failed").write_text(json.dumps({"memory_gb": memory_limit_gb()}))
                except OSError:
                    pass
                raise RuntimeError(TOO_HEAVY)
            raise RuntimeError((err or out or "multi_obs.py a échoué").strip()[-300:])

        target = MULTI_DIR / key
        target.mkdir(parents=True, exist_ok=True)
        shutil.move(work / "merged.json", target / "graph.json")
        with jobs_lock:
            merge_jobs.pop(key, None)
        threading.Thread(target=prune_cache, daemon=True).start()
    except Exception as e:
        with jobs_lock:
            if merge_jobs.get(key, {}).get("status") != "stopped":
                merge_jobs[key] = {"status": "error", "message": str(e)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


@app.post("/api/stop")
def stop_all():
    """Bouton « Stop » : tue tous les calculs de fusion en cours ou en attente."""
    with jobs_lock:
        for key, job in merge_jobs.items():
            if job["status"] == "running":
                merge_jobs[key] = {"status": "stopped", "message": "arrêté"}
        procs = list(merge_procs.values())
    for proc in procs:
        proc.kill()
    return {"stopped": len(procs)}


@app.get("/api/health")
def health():
    """Utilisé par Docker : échoue (503) si la base ne répond pas, ce qui déclenche un redémarrage."""
    try:
        query("SELECT 1")
    except Exception:
        raise HTTPException(status_code=503, detail="base de données injoignable")
    return {"ok": True}


def check_key(key):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise HTTPException(status_code=400, detail="clé invalide")


@app.post("/api/flowmap-merge")
def flowmap_merge(req: MergeRequest):
    check_version(req.version)
    known = flowmap_records(req.version)
    records = sorted(set(req.records))
    if len(records) < 2:
        raise HTTPException(status_code=400, detail="au moins deux observations")
    if len(records) > MAX_MERGE:
        raise HTTPException(status_code=400, detail=f"{MAX_MERGE} observations au maximum")
    for record in records:
        if record not in known:
            raise HTTPException(status_code=404, detail="flowmap inconnu")
    if not (1 <= req.radius <= 200 and 0.2 <= req.window <= 30):
        raise HTTPException(status_code=400, detail="portée ou fenêtre hors limites")

    key = merge_key(records, req.radius, req.window, req.version)
    if (MULTI_DIR / key / "graph.json").exists():
        return {"key": key, "status": "done"}

    failed = MULTI_DIR / f"{key}.failed"
    if failed.exists():
        try:
            tried = json.loads(failed.read_text()).get("memory_gb")
        except (OSError, ValueError):
            tried = None
        now = memory_limit_gb()
        if tried is not None and (now is None or now <= tried + 0.5):
            raise HTTPException(status_code=422, detail=TOO_HEAVY)
        failed.unlink(missing_ok=True)  # la machine a plus de mémoire qu'à l'essai précédent : on réessaie

    needed = merge_cost(records, req.radius, req.window, req.version)
    available = memory_limit_gb()
    # v5 : l'estimation sur les graphes prédit mal la mémoire réelle (mesuré sur 14 fusions : 63 Go estimés pour 7 Go
    # utilisés, 8 Go estimés pour plus de 11 Go). On ne refuse donc que les fusions énormes ; les autres sont lancées et,
    # si la mémoire manque, le calcul est arrêté avec un message clair.
    limit = GUARD_LIMIT.get(req.version, 0.85 * available if available is not None else None)
    if needed is not None and limit is not None and needed > limit:
        raise HTTPException(status_code=422, detail=(
            f"Too many dense flowmaps to merge here: about {needed:.0f} GB of memory needed, {available:.0f} GB available. "
            "Pick a single month, a smaller zone, or tick Split by month."))

    with jobs_lock:
        job = merge_jobs.get(key)
        if job is None or job["status"] in ("error", "stopped"):
            if sum(1 for j in merge_jobs.values() if j["status"] == "running") >= MAX_JOBS:
                raise HTTPException(status_code=429, detail="trop de calculs en cours, réessayez dans un moment")
            merge_jobs[key] = {"status": "running", "message": "", "started": time.time(), "estimate": 8 + 0.65 * len(records)}
            thread = threading.Thread(target=run_merge, args=(key, records, req.radius, req.window, req.version), daemon=True)
            thread.start()
    return {"key": key, "status": "running"}


@app.get("/api/flowmap-merge/{key}")
def flowmap_merge_status(key: str):
    check_key(key)
    if (MULTI_DIR / key / "graph.json").exists():
        return {"key": key, "status": "done"}
    with jobs_lock:
        job = merge_jobs.get(key)
    if job is None:
        raise HTTPException(status_code=404, detail="calcul inconnu")
    if job.get("started"):
        job = {**job, "elapsed": time.time() - job["started"]}
    return {"key": key, **job}


@app.get("/api/flowmap-merge/{key}/graph")
def flowmap_merge_graph(key: str):
    check_key(key)
    path = MULTI_DIR / key / "graph.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="graphe pas encore prêt")
    try:
        os.utime(path)  # date d'usage : les entrées jamais relues sont nettoyées en premier
    except OSError:
        pass
    return Response(path.read_bytes(), media_type="application/json", headers={"Cache-Control": "public, max-age=3600"})


def watchdog():
    """Si l'API ne répond plus 3 fois de suite (blocage, base injoignable), le processus s'arrête : Docker le relance."""
    import urllib.request
    time.sleep(60)
    failures = 0
    while True:
        try:
            urllib.request.urlopen("http://127.0.0.1:8001/api/health", timeout=15)
            failures = 0
        except Exception:
            failures += 1
            if failures >= 3:
                print("watchdog : l'API ne répond plus, arrêt pour redémarrage", flush=True)
                os._exit(1)
        time.sleep(20)


load_data()
threading.Thread(target=prune_cache, daemon=True).start()
if os.environ.get("WATCHDOG", "1") == "1":
    threading.Thread(target=watchdog, daemon=True).start()
