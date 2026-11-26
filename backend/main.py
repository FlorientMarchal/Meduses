from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import math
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
    "host": "127.0.0.1",
    "port": 8889,
    "user": "root",
    "password": "root",
    "database": "meduses",
}

BASE_DIR = Path(__file__).resolve().parent.parent
FLOWMAP_DIR = BASE_DIR / "flowmap"
MULTI_DIR = FLOWMAP_DIR / "pelagia_multi"
PIPELINE_SCRIPT = BASE_DIR / "flowpat_multi_obs_app" / "multi_obs.py"
TRAJECTORIES_CSV = FLOWMAP_DIR / "pelagia_trajectories.csv"

VERSIONS = ["v3"]
DEFAULT_VERSION = "v3"
AVOID_LAND = False
MAX_MERGE = 300

data = None
merge_jobs = {}
jobs_lock = threading.Lock()
compute_lock = threading.Lock()


def query(sql, params=None):
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows


def load_data():
    global data
    if data is not None:
        return data

    # stations
    h3_columns = ", ".join([f"h3_res{r}" for r in range(10)])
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

    # taxonomie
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

    # observations par mois
    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, worms_id, COUNT(*)
        FROM Observation
        WHERE presence_absence = 1
        GROUP BY station_id, fieldwork_year, fieldwork_month, worms_id
    """)
    obs = {}
    for station_id, year, month, worms_id, n in rows:
        if station_id in coords:
            obs.setdefault(station_id, []).append(
                {"year": year, "month": month, "date": None, "species": str(worms_id), "n": n})

    # observations par jour
    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id, COUNT(*)
        FROM Observation
        WHERE presence_absence = 1 AND fieldwork_year IS NOT NULL AND fieldwork_month IS NOT NULL AND fieldwork_day IS NOT NULL
        GROUP BY station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id
    """)
    obs_dates = {}
    for station_id, year, month, day, worms_id, n in rows:
        if station_id not in coords:
            continue
        try:
            obs_date = date(year, month, day)
        except ValueError:
            continue
        obs_dates.setdefault(station_id, []).append(
            {"year": year, "month": month, "date": obs_date, "species": str(worms_id), "n": n})

    data = {
        "coords": coords,
        "cell_index": cell_index,
        "obs": obs,
        "obs_dates": obs_dates,
        "species_names": species_names,
        "value_to_ids": value_to_ids,
        "value_to_rank": value_to_rank,
        "boundaries": {},
        "station_ids": station_ids,
        "numbers": numbers,
    }
    return data


# ---------- filtres ----------

def parse_ranges(ranges):
    # "2000-2005:1-12,2010-2012:6-8" -> [(2000, 2005, 1, 12), (2010, 2012, 6, 8)]
    result = []
    if ranges == "":
        return result
    for part in ranges.split(","):
        years, months = part.split(":")
        y1, y2 = years.split("-")
        m1, m2 = months.split("-")
        result.append((int(y1), int(y2), int(m1), int(m2)))
    return result


def is_in_range(year, month, r):
    y1, y2, m1, m2 = r
    if year is None or year < y1 or year > y2:
        return False
    if m1 == 1 and m2 == 12:
        return True
    return month is not None and m1 <= month <= m2


def is_in_any_range(year, month, ranges):
    if len(ranges) == 0:
        return True
    for r in ranges:
        if is_in_range(year, month, r):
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


def matches_filters(o, f):
    if f["species_ids"] is not None and o["species"] not in f["species_ids"]:
        return False
    if not is_in_any_range(o["year"], o["month"], f["ranges"]):
        return False
    if f["ref_date"] is not None:
        if o["date"] is None:
            return False
        if abs((o["date"] - f["ref_date"]).days) > f["window"]:
            return False
    return True


def get_obs(station_id, f):
    d = load_data()
    if f["ref_date"] is None:
        liste = d["obs"].get(station_id, [])
    else:
        liste = d["obs_dates"].get(station_id, [])

    result = []
    for o in liste:
        if matches_filters(o, f):
            result.append(o)
    return result


# ---------- stations autour d'un point ou dans un rectangle ----------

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


def stations_around(center_lat, center_lon, radius):
    d = load_data()
    res = pick_resolution(radius)
    origin = h3.latlng_to_cell(center_lat, center_lon, res)
    edge = h3.average_hexagon_edge_length(res, unit="km")
    k = int(radius / edge) + 1

    result = []
    for cell in h3.grid_disk(origin, k):
        for station_id in d["cell_index"][res].get(cell, []):
            lat, lon = d["coords"][station_id]
            if h3.great_circle_distance((center_lat, center_lon), (lat, lon), unit="km") <= radius:
                result.append(station_id)
    return result


def stations_in_box(lat_max, lon_min, lat_min, lon_max, res=None, exact=False):
    d = load_data()
    if lat_max is None:
        return d["station_ids"]

    if res is None:
        span_km = h3.great_circle_distance((lat_max, lon_min), (lat_min, lon_max), unit="km")
        res = pick_resolution(span_km)

    cells = cells_in_box(lat_max, lon_min, lat_min, lon_max, res)
    while len(cells) == 0 and res < 9:
        res += 1
        cells = cells_in_box(lat_max, lon_min, lat_min, lon_max, res)

    candidates = []
    for cell in cells:
        candidates.extend(d["cell_index"][res].get(cell, []))

    if not exact:
        return candidates

    result = []
    for station_id in candidates:
        lat, lon = d["coords"][station_id]
        if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
            result.append(station_id)
    return result


# ---------- flowmaps ----------

def flowmap_dir(version):
    if version not in VERSIONS:
        raise HTTPException(status_code=400, detail="version de graphes inconnue")
    return FLOWMAP_DIR / f"pelagia_graphs_{version}"


@lru_cache(maxsize=4)
def flowmap_records(version=DEFAULT_VERSION):
    folder = flowmap_dir(version)
    index = json.loads((folder / "index.json").read_text())
    records = []
    for g in index["graphs"]:
        record = g["group"]["observation_id"]
        if (folder / f"pelagia_{record}.json").exists():
            records.append(record)
    return records


@lru_cache(maxsize=4)
def flowmap_observations(version=DEFAULT_VERSION):
    records = flowmap_records(version)
    marks = ",".join(["%s"] * len(records))
    return query(
        "SELECT record_id, station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id "
        "FROM Observation WHERE presence_absence = 1 AND record_id IN (" + marks + ")",
        records
    )


@lru_cache(maxsize=256)
def read_graph(record, version=DEFAULT_VERSION):
    return json.loads((flowmap_dir(version) / f"pelagia_{record}.json").read_text())


def check_record(record, version):
    if record not in flowmap_records(version):
        raise HTTPException(status_code=404, detail="flowmap inconnu")


@app.get("/api/flowmap-versions")
def get_flowmap_versions():
    result = []
    for v in VERSIONS:
        if (flowmap_dir(v) / "index.json").exists():
            result.append(v)
    return result


@app.get("/api/flowmaps")
def flowmaps(ranges: str = "", species: str = "", version: str = DEFAULT_VERSION):
    d = load_data()
    f = make_filters(ranges=ranges, species=species)

    result = []
    for record_id, station_id, year, month, day, worms_id in flowmap_observations(version):
        if station_id not in d["numbers"]:
            continue
        o = {"year": year, "month": month, "date": None, "species": str(worms_id)}
        if not matches_filters(o, f):
            continue
        lat, lon = d["coords"][station_id]
        flow_date = None
        if year and month and day:
            flow_date = f"{year}-{month:02d}-{day:02d}"
        result.append({
            "record": record_id,
            "id": d["numbers"][station_id],
            "station": station_id,
            "lat": lat,
            "lon": lon,
            "date": flow_date,
            "species": d["species_names"].get(str(worms_id), str(worms_id)),
        })
    return result


@app.get("/api/flowmap/{record}")
def flowmap(record: str, version: str = DEFAULT_VERSION):
    check_record(record, version)
    return read_graph(record, version)


@lru_cache(maxsize=1024)
def compute_flowmap_candidates(record, radius, window, species, version):
    # Les trajectoires remontent le temps : un nœud à `time` jours correspond à la date
    # (date de l'observation - time jours). Une station est candidate si elle a une observation
    # de la même espèce près d'un nœud, à moins de `window` jours de cette date.
    rows = query(
        "SELECT fieldwork_year, fieldwork_month, fieldwork_day, station_id, worms_id FROM Observation "
        "WHERE presence_absence = 1 AND record_id = %s",
        (record,)
    )
    year, month, day, origin_station, worms_id = rows[0]
    origin_date = date(year, month, day)
    origin_species = str(worms_id)

    d = load_data()
    best = {}
    for node in read_graph(record, version)["nodes"]:
        if node["time"] <= 0:
            continue
        target = origin_date - timedelta(days=round(node["time"]))
        f = make_filters(species=species, ref_date=target, window=window)
        for station_id in stations_around(node["lat"], node["lon"], radius):
            if station_id == origin_station:
                continue
            obs_list = []
            for o in get_obs(station_id, f):
                if o["species"] == origin_species:
                    obs_list.append(o)
            if len(obs_list) == 0:
                continue

            found = best.get(station_id)
            if found is None or node["weight"] > found["weight"]:
                dates = sorted({o["date"].isoformat() for o in obs_list})
                best[station_id] = {
                    "id": d["numbers"][station_id],
                    "lat": d["coords"][station_id][0],
                    "lon": d["coords"][station_id][1],
                    "weight": node["weight"],
                    "time": node["time"],
                    "count": sum(o["n"] for o in obs_list),
                    "gap": min(abs((o["date"] - target).days) for o in obs_list),
                    "dates": dates,
                }
    return list(best.values())


@app.get("/api/flowmap/{record}/candidates")
def flowmap_candidates(record: str, radius: float = 20, window: int = 7, species: str = "", version: str = DEFAULT_VERSION):
    check_record(record, version)
    return compute_flowmap_candidates(record, radius, window, species, version)


# ---------- données de la carte ----------

@app.get("/api/years")
def years():
    rows = query("SELECT MIN(fieldwork_year), MAX(fieldwork_year) FROM Observation WHERE presence_absence = 1")
    return {"min": rows[0][0], "max": rows[0][1]}


@app.get("/api/species")
def species_list():
    d = load_data()
    counts = {}
    for obs_list in d["obs"].values():
        for o in obs_list:
            counts[o["species"]] = counts.get(o["species"], 0) + o["n"]

    result = []
    for value, ids in d["value_to_ids"].items():
        n = sum(counts.get(worms_id, 0) for worms_id in ids)
        if n > 0:
            result.append({
                "id": value,
                "name": value,
                "rank": d["value_to_rank"].get(value, ""),
                "count": n,
            })
    result.sort(key=lambda s: s["name"])
    return result


@app.get("/api/calendar")
def calendar(lat_max: float = None, lon_min: float = None, lat_min: float = None, lon_max: float = None,
             center_lat: float = None, center_lon: float = None, radius: float = None,
             species: str = ""):
    return compute_calendar(lat_max, lon_min, lat_min, lon_max, center_lat, center_lon, radius, species)


@lru_cache(maxsize=200)
def compute_calendar(lat_max, lon_min, lat_min, lon_max, center_lat, center_lon, radius, species):
    f = make_filters(species=species)

    if center_lat is not None:
        station_ids = stations_around(center_lat, center_lon, radius)
    else:
        station_ids = stations_in_box(lat_max, lon_min, lat_min, lon_max, exact=True)

    counts = {}
    for station_id in station_ids:
        for o in get_obs(station_id, f):
            if o["year"] is None or o["month"] is None:
                continue
            key = (o["year"], o["month"])
            counts[key] = counts.get(key, 0) + o["n"]

    result = []
    for (year, month), count in counts.items():
        result.append({"year": year, "month": month, "count": count})
    return result


@app.get("/api/stations")
def stations(res: int, lat_max: float, lon_min: float, lat_min: float, lon_max: float,
             ranges: str = "", species: str = ""):
    d = load_data()
    f = make_filters(ranges=ranges, species=species)

    result = []
    for station_id in stations_in_box(lat_max, lon_min, lat_min, lon_max, res=res):
        obs_list = get_obs(station_id, f)
        if len(obs_list) == 0:
            continue

        by_year = {}
        by_month = {}
        by_selection = [0] * len(f["ranges"])
        count = 0
        for o in obs_list:
            count += o["n"]
            by_year[o["year"]] = by_year.get(o["year"], 0) + o["n"]
            by_month[o["month"]] = by_month.get(o["month"], 0) + o["n"]
            for i, r in enumerate(f["ranges"]):
                if is_in_range(o["year"], o["month"], r):
                    by_selection[i] += o["n"]

        lat, lon = d["coords"][station_id]
        point = {
            "id": d["numbers"][station_id],
            "lat": lat,
            "lon": lon,
            "count": count,
            "year": max(by_year, key=by_year.get),
            "month": max(by_month, key=by_month.get),
        }
        if len(f["ranges"]) > 0:
            point["sel"] = by_selection.index(max(by_selection))
        result.append(point)
    return result


@app.get("/api/station/{number}")
def station_detail(number: int, ranges: str = "", species: str = ""):
    d = load_data()
    f = make_filters(ranges=ranges, species=species)
    station_id = d["station_ids"][number]

    by_year = {}
    by_month = {}
    for o in get_obs(station_id, f):
        by_year[o["year"]] = by_year.get(o["year"], 0) + o["n"]
        by_month[o["month"]] = by_month.get(o["month"], 0) + o["n"]

    return {"station_id": station_id, "by_year": by_year, "by_month": by_month}


@app.get("/api/station/{number}/records")
def station_records(number: int, ranges: str = "", species: str = ""):
    d = load_data()
    f = make_filters(ranges=ranges, species=species)
    station_id = d["station_ids"][number]

    rows = query(
        "SELECT record_id, fieldwork_year, fieldwork_month, worms_id FROM Observation WHERE presence_absence = 1 AND station_id = %s",
        (station_id,)
    )

    record_ids = []
    for record_id, year, month, worms_id in rows:
        o = {"year": year, "month": month, "date": None, "species": str(worms_id)}
        if matches_filters(o, f):
            record_ids.append(record_id)

    return {"station_id": station_id, "record_ids": record_ids}


@app.get("/api/station/{number}/dates")
def station_dates(number: int, species: str = ""):
    d = load_data()
    f = make_filters(species=species)
    station_id = d["station_ids"][number]

    counts = {}
    for o in d["obs_dates"].get(station_id, []):
        if matches_filters(o, f):
            counts[o["date"]] = counts.get(o["date"], 0) + o["n"]

    days = sorted(counts, reverse=True)
    dates = []
    for day in days:
        dates.append({"date": day.isoformat(), "count": counts[day]})
    return {"station_id": station_id, "dates": dates}


@app.get("/api/neighbors/{number}")
def neighbors(number: int, ref: str, radius: float = 50, window: int = 30, species: str = ""):
    d = load_data()
    lat, lon = d["coords"][d["station_ids"][number]]
    ref_date = date.fromisoformat(ref)
    f = make_filters(species=species, ref_date=ref_date, window=window)

    result = []
    for station_id in stations_around(lat, lon, radius):
        lat_station, lon_station = d["coords"][station_id]
        obs_list = get_obs(station_id, f)
        if len(obs_list) == 0:
            continue

        gaps = []
        count = 0
        for o in obs_list:
            gaps.append(abs((o["date"] - ref_date).days))
            count += o["n"]

        dist = h3.great_circle_distance((lat, lon), (lat_station, lon_station), unit="km")
        result.append({
            "id": d["numbers"][station_id],
            "lat": lat_station,
            "lon": lon_station,
            "count": count,
            "gap": min(gaps),
            "dist": round(dist, 1),
        })
    return result


@app.get("/api/hexagons/{res}")
def hexagons(res: int, ranges: str = "", species: str = ""):
    return compute_hexagons(res, ranges, species)


@lru_cache(maxsize=200)
def compute_hexagons(res, ranges, species):
    d = load_data()
    f = make_filters(ranges=ranges, species=species)

    result = []
    for cell, station_ids in d["cell_index"][res].items():
        count = 0
        for station_id in station_ids:
            for o in get_obs(station_id, f):
                count += o["n"]
        if count == 0:
            continue

        if cell not in d["boundaries"]:
            boundary = []
            for lat, lon in h3.cell_to_boundary(cell):
                boundary.append([lon, lat])
            boundary.reverse()
            boundary.append(boundary[0])
            d["boundaries"][cell] = boundary

        result.append({"h3": cell, "count": count, "boundary": d["boundaries"][cell]})
    return result


# ---------- graphe fusionné ----------
# multi_obs.py (dossier flowpat_multi_obs_app) regroupe les trajectoires de plusieurs observations
# et écrit un flowmap. On garde son graphe dans flowmap/pelagia_multi/<clé>/graph.json :
# une même sélection n'est calculée qu'une seule fois.

class MergeRequest(BaseModel):
    records: list[str]
    version: str = DEFAULT_VERSION
    radius: float = 20     # km
    window: float = 1.8    # jours


def merge_key(records, version, radius, window):
    text = f"{version}|{radius:g}|{window:g}|{','.join(records)}"
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def run_merge(key, records, radius, window):
    work = MULTI_DIR / f"{key}.work"
    try:
        if not PIPELINE_SCRIPT.exists():
            raise RuntimeError(f"pipeline introuvable : {PIPELINE_SCRIPT}")
        if not TRAJECTORIES_CSV.exists():
            raise RuntimeError(f"trajectoires introuvables : {TRAJECTORIES_CSV}")

        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        (work / "ids.txt").write_text("\n".join(records) + "\n")

        command = [sys.executable, str(PIPELINE_SCRIPT), str(TRAJECTORIES_CSV),
                   "--ids-file", str(work / "ids.txt"), "-o", str(work), "--name", "merged", "--no-svg",
                   "--bandwidth-km", f"{radius:g}", "--time-window", f"{window:g}"]
        if AVOID_LAND:
            command.append("--avoid-land")

        with compute_lock:
            done = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=1800)
        if done.returncode != 0:
            raise RuntimeError((done.stderr or done.stdout or "multi_obs.py a échoué").strip()[-300:])

        graph = json.loads((work / "merged_flowmap.json").read_text())["graph"]
        graph.pop("paths", None)  # inutile pour dessiner, et très lourd

        target = MULTI_DIR / key
        target.mkdir(parents=True, exist_ok=True)
        (target / "graph.json").write_text(json.dumps(graph))
        (target / "observations.txt").write_text("\n".join(records) + "\n")
        with jobs_lock:
            merge_jobs.pop(key, None)
    except Exception as e:
        with jobs_lock:
            merge_jobs[key] = {"status": "error", "message": str(e)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check_key(key):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise HTTPException(status_code=400, detail="clé invalide")


@app.post("/api/flowmap-merge")
def flowmap_merge(req: MergeRequest):
    known = flowmap_records(req.version)
    records = sorted(set(req.records))
    if len(records) < 2:
        raise HTTPException(status_code=400, detail="au moins deux observations")
    if len(records) > MAX_MERGE:
        raise HTTPException(status_code=400, detail=f"{MAX_MERGE} observations au maximum")
    for r in records:
        if r not in known:
            raise HTTPException(status_code=404, detail="flowmap inconnu")
    if not (1 <= req.radius <= 200 and 0.2 <= req.window <= 30):
        raise HTTPException(status_code=400, detail="portée ou fenêtre hors limites")

    key = merge_key(records, req.version, req.radius, req.window)
    if (MULTI_DIR / key / "graph.json").exists():
        return {"key": key, "status": "done"}

    with jobs_lock:
        job = merge_jobs.get(key)
        if job is None or job["status"] == "error":
            merge_jobs[key] = {"status": "running", "message": "", "started": time.time(), "estimate": 8 + 0.65 * len(records)}
            thread = threading.Thread(target=run_merge, args=(key, records, req.radius, req.window), daemon=True)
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
    return Response(path.read_bytes(), media_type="application/json")


load_data()
