from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
import mysql.connector
import h3
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
import json
import math
import os
import re
import sys
import hashlib
import shutil
import subprocess
import threading
import time
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(GZipMiddleware, minimum_size=10000)  # les graphes fusionnés pèsent plusieurs Mo en JSON
app.add_middleware(
    CORSMiddleware,
    # Le serveur de dev Vite peut tourner sur localhost ou 127.0.0.1, sur n'importe quel port (5174 si 5173 est pris…)
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
)

db_config = {
    'host': '127.0.0.1',
    'port': 8889,
    'user': 'root',
    'password': 'root',
    'database': 'meduses'
}

# Versions des graphes de flowmap : flowmap/pelagia_graphs_v2, _v3… (le dossier d'origine pelagia_graphs, la v1, n'est plus utilisé).
# Une version existe dès que son dossier contient un index.json : il suffit de déposer le dossier, sans rien modifier ici.
FLOWMAP_ROOT = Path(__file__).resolve().parent.parent / "flowmap"
DEFAULT_VERSION = "v3"
# Barrière terre/mer (flowpat/land.py) : toujours appliquée aux fusions, quelle que soit la version des graphes simples
# (pour ceux-ci, c'est la version : v4 est calculée avec --avoid-land, v3 sans)
MERGE_AVOID_LAND = False  # barrière en pause : les fusions sont calculées comme la v3 (sans barrière)
# Versions proposées dans l'appli (les autres dossiers restent sur le disque mais sont masqués) ; None = toutes
VISIBLE_VERSIONS = {"v3"}


def flowmap_versions():
    found = {}
    for folder in sorted(FLOWMAP_ROOT.glob("pelagia_graphs_v*")):
        found[folder.name.removeprefix("pelagia_graphs_")] = folder
    return {v: d for v, d in found.items()
            if (d / "index.json").exists() and (VISIBLE_VERSIONS is None or v in VISIBLE_VERSIONS)}


def flowmap_dir(version):
    folders = flowmap_versions()
    if version not in folders:
        raise HTTPException(status_code=400, detail="version de graphes inconnue")
    return folders[version]

data = None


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

    h3_columns = ", ".join([f"h3_res{r}" for r in range(10)])
    rows = query(f"SELECT station_id, latitude, longitude, {h3_columns} FROM station")

    coords = {}
    cell_index = {}
    for res in range(10):
        cell_index[res] = {}
    for row in rows:
        coords[row[0]] = (float(row[1]), float(row[2]))
        for res in range(10):
            cell = row[3 + res]
            if cell is not None:
                if cell not in cell_index[res]:
                    cell_index[res][cell] = []
                cell_index[res][cell].append(row[0])

    rows = query("SELECT worms_id, worms_species, worms_genus, worms_family, worms_order, worms_class, worms_phylum FROM Taxonomie")
    ranks = ["species", "genus", "family", "order", "class", "phylum"]
    species_names = {}
    species_rank = {}
    value_to_ids = {}
    value_to_rank = {}
    for worms_id, sp, genus, family, order, cls, phylum in rows:
        wid = str(worms_id)
        values = {"species": sp, "genus": genus, "family": family, "order": order, "class": cls, "phylum": phylum}
        for rank in ranks:
            value = values[rank]
            if value:
                value_to_ids.setdefault(value, set()).add(wid)
                value_to_rank.setdefault(value, rank)
        if sp:
            name, rank = sp, "species"
        elif genus:
            name, rank = genus, "genus"
        elif family:
            name, rank = family, "family"
        elif order:
            name, rank = order, "order"
        elif cls:
            name, rank = cls, "class"
        elif phylum:
            name, rank = phylum, "phylum"
        else:
            name, rank = wid, ""
        species_names[wid] = name
        species_rank[wid] = rank

    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, worms_id, COUNT(*)
        FROM Observation
        WHERE presence_absence = 1
        GROUP BY station_id, fieldwork_year, fieldwork_month, worms_id
    """)
    obs = {}
    for station_id, year, month, sp, n in rows:
        if station_id not in coords:
            continue
        if station_id not in obs:
            obs[station_id] = []
        obs[station_id].append({"year": year, "month": month, "date": None, "species": str(sp), "n": n})

    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id, COUNT(*)
        FROM Observation
        WHERE presence_absence = 1 AND fieldwork_year IS NOT NULL AND fieldwork_month IS NOT NULL AND fieldwork_day IS NOT NULL
        GROUP BY station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id
    """)
    obs_dates = {}
    for station_id, year, month, day, sp, n in rows:
        if station_id not in coords:
            continue
        try:
            obs_date = date(year, month, day)
        except (ValueError, TypeError):
            continue
        if station_id not in obs_dates:
            obs_dates[station_id] = []
        obs_dates[station_id].append({"year": year, "month": month, "date": obs_date, "species": str(sp), "n": n})

    station_ids = list(coords.keys())
    numbers = {}
    for number, station_id in enumerate(station_ids):
        numbers[station_id] = number

    data = {
        "coords": coords,
        "cell_index": cell_index,
        "obs": obs,
        "obs_dates": obs_dates,
        "species_names": species_names,
        "species_rank": species_rank,
        "value_to_ids": value_to_ids,
        "value_to_rank": value_to_rank,
        "boundaries": {},
        "station_ids": station_ids,
        "numbers": numbers
    }
    return data


def parse_ranges(ranges):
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
        d = load_data()
        species_ids = d["value_to_ids"].get(species, {species})
    return {
        "ranges": parse_ranges(ranges),
        "species_ids": species_ids,
        "ref_date": ref_date,
        "window": window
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


def no_filter(f):
    return f["species_ids"] is None and len(f["ranges"]) == 0 and f["ref_date"] is None


def get_obs(station_id, f):
    d = load_data()
    if f["ref_date"] is None:
        liste = d["obs"].get(station_id, [])
    else:
        liste = d["obs_dates"].get(station_id, [])

    if no_filter(f):
        return liste

    result = []
    for o in liste:
        if matches_filters(o, f):
            result.append(o)
    return result


def get_h3(lat_max, lon_min, lat_min, lon_max, res):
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


def pick_resolution(span_km):
    for res in range(9):
        if h3.average_hexagon_edge_length(res, unit="km") <= span_km / 8:
            return res
    return 9


def stations_in_view(res=None, lat_max=None, lon_min=None, lat_min=None, lon_max=None,
                     center_lat=None, center_lon=None, radius=None, exact=False):
    d = load_data()
    if center_lat is not None:
        if res is None:
            res = pick_resolution(radius)
        origin = h3.latlng_to_cell(center_lat, center_lon, res)
        edge = h3.average_hexagon_edge_length(res, unit="km")
        k = int(radius / edge) + 1
        cells = h3.grid_disk(origin, k)
        result = []
        for cell in cells:
            for station_id in d["cell_index"][res].get(cell, []):
                lat, lon = d["coords"][station_id]
                if h3.great_circle_distance((center_lat, center_lon), (lat, lon), unit="km") <= radius:
                    result.append(station_id)
        return result

    if lat_max is None:
        return d["station_ids"]

    if res is None:
        span_km = h3.great_circle_distance((lat_max, lon_min), (lat_min, lon_max), unit="km")
        res = pick_resolution(span_km)

    cells = get_h3(lat_max, lon_min, lat_min, lon_max, res)
    while len(cells) == 0 and res < 9:
        res += 1
        cells = get_h3(lat_max, lon_min, lat_min, lon_max, res)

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


def get_neighbors(lat, lon, ref_date, radius, time_window, species=""):
    d = load_data()
    f = make_filters(species=species, ref_date=ref_date, window=time_window)

    res = []
    for station_id in stations_in_view(center_lat=lat, center_lon=lon, radius=radius):
        lat_station, lon_station = d["coords"][station_id]
        dist = h3.great_circle_distance((lat, lon), (lat_station, lon_station), unit="km")
        obs_list = get_obs(station_id, f)
        if len(obs_list) == 0:
            continue

        ecarts = []
        count = 0
        for o in obs_list:
            ecarts.append(abs((o["date"] - ref_date).days))
            count += o["n"]

        res.append({
            "id": d["numbers"][station_id],
            "lat": lat_station,
            "lon": lon_station,
            "count": count,
            "gap": min(ecarts),
            "dist": round(dist, 1)
        })
    return res


@lru_cache(maxsize=4)
def flowmap_records(version=DEFAULT_VERSION):
    """Liste des observations qui ont un graphe de flowmap dans cette version (lu dans index.json)."""
    folder = flowmap_dir(version)
    index = json.loads((folder / "index.json").read_text())
    records = [g["group"]["observation_id"] for g in index["graphs"]]
    # L'index peut citer des graphes dont le fichier manque : on ne garde que ceux qu'on peut réellement lire
    return [r for r in records if (folder / f"pelagia_{r}.json").exists()]


@lru_cache(maxsize=4)
def flowmap_observations(version=DEFAULT_VERSION):
    """Observations qui ont un flowmap, avec leur station, leur date et leur espèce."""
    records = flowmap_records(version)
    return query(
        "SELECT record_id, station_id, fieldwork_year, fieldwork_month, fieldwork_day, worms_id "
        "FROM Observation WHERE presence_absence = 1 AND record_id IN (%s)" % ",".join(["%s"] * len(records)),
        records
    )


@app.get("/api/flowmap-versions")
def get_flowmap_versions():
    return list(flowmap_versions())


@app.get("/api/flowmaps")
def flowmaps(ranges: str = "", species: str = "", version: str = DEFAULT_VERSION):
    """Une entrée par flowmap qui respecte les filtres : observation, date, espèce et numéro de station."""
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
        result.append({
            "record": record_id,
            "id": d["numbers"][station_id],
            "station": station_id,
            "lat": lat,
            "lon": lon,
            "date": f"{year}-{month:02d}-{day:02d}" if year and month and day else None,
            "species": d["species_names"].get(str(worms_id), str(worms_id))
        })
    return result


@app.get("/api/flowmap/{record}")
def flowmap(record: str, version: str = DEFAULT_VERSION):
    """Renvoie le graphe d'un flowmap (fichier JSON en lecture seule)."""
    if record not in flowmap_records(version):
        raise HTTPException(status_code=404, detail="flowmap inconnu")
    return json.loads((flowmap_dir(version) / f"pelagia_{record}.json").read_text())


@lru_cache(maxsize=256)
def flowmap_graph(record, version=DEFAULT_VERSION):
    return json.loads((flowmap_dir(version) / f"pelagia_{record}.json").read_text())


def flowmap_origin(record):
    """Date et station de l'observation à l'origine d'un flowmap."""
    rows = query(
        "SELECT fieldwork_year, fieldwork_month, fieldwork_day, station_id, worms_id FROM Observation WHERE presence_absence = 1 AND record_id = %s",
        (record,)
    )
    year, month, day, station_id, worms_id = rows[0]
    return date(year, month, day), station_id, str(worms_id)


@lru_cache(maxsize=1024)
def compute_flowmap_candidates(record, radius, window, species, version=DEFAULT_VERSION):
    """Stations qui pourraient correspondre à la même population que l'observation d'origine.

    Les trajectoires remontent le temps : un nœud à `time` jours correspond à la date
    (date de l'observation - time jours). Une station est candidate si elle a une observation à moins
    de `radius` km d'un nœud, à moins de `window` jours de cette date. On garde le poids du flux
    (part des trajectoires) du meilleur nœud.
    """
    origin_date, origin_station, origin_species = flowmap_origin(record)
    d = load_data()
    best = {}
    for node in flowmap_graph(record, version)["nodes"]:
        if node["time"] <= 0:
            continue
        target = origin_date - timedelta(days=round(node["time"]))
        f = make_filters(species=species, ref_date=target, window=window)
        for station_id in stations_in_view(center_lat=node["lat"], center_lon=node["lon"], radius=radius):
            if station_id == origin_station:
                continue
            obs_list = get_obs(station_id, f)
            # Toujours la même espèce que l'observation d'origine
            obs_list = [o for o in obs_list if o["species"] == origin_species]
            if len(obs_list) == 0:
                continue
            found = best.get(station_id)
            if found is None or node["weight"] > found["weight"]:
                best[station_id] = {
                    "id": d["numbers"][station_id],
                    "lat": d["coords"][station_id][0],
                    "lon": d["coords"][station_id][1],
                    "weight": node["weight"],
                    "time": node["time"],
                    "count": sum(o["n"] for o in obs_list),
                    "gap": min(abs((o["date"] - target).days) for o in obs_list),
                    # dates des observations qui ont servi à la correspondance (pour les repérer dans les listes)
                    "dates": sorted({o["date"].isoformat() for o in obs_list}),
                }
    return list(best.values())


@app.get("/api/flowmap/{record}/candidates")
def flowmap_candidates(record: str, radius: float = 20, window: int = 7, species: str = "", version: str = DEFAULT_VERSION):
    if record not in flowmap_records(version):
        raise HTTPException(status_code=404, detail="flowmap inconnu")
    return compute_flowmap_candidates(record, radius, window, species, version)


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
        n = sum(counts.get(wid, 0) for wid in ids)
        if n == 0:
            continue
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
    d = load_data()
    f = make_filters(species=species)

    counts = {}
    for station_id in stations_in_view(lat_max=lat_max, lon_min=lon_min, lat_min=lat_min, lon_max=lon_max,
                                        center_lat=center_lat, center_lon=center_lon, radius=radius,
                                        exact=True):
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
    for station_id in stations_in_view(res=res, lat_max=lat_max, lon_min=lon_min, lat_min=lat_min, lon_max=lon_max):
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
            "month": max(by_month, key=by_month.get)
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
    return {
        "station_id": station_id,
        "dates": [{"date": day.isoformat(), "count": counts[day]} for day in days]
    }


@app.get("/api/neighbors/{number}")
def neighbors(number: int, ref: str, radius: float = 50, window: int = 30, species: str = ""):
    d = load_data()
    lat, lon = d["coords"][d["station_ids"][number]]
    return get_neighbors(lat, lon, date.fromisoformat(ref), radius, window, species)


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

        result.append({
            "h3": cell,
            "count": count,
            "boundary": d["boundaries"][cell]
        })
    return result


# ---- Flowmap fusionné : un seul graphe calculé par le pipeline FlowPat (dossier flowpat_multi_obs) ----
# Le script multi_obs.py lit le CSV des trajectoires, regroupe celles des observations demandées et écrit un flowmap ;
# on en garde le graphe. Réglages par variables d'environnement : PIPELINE_DIR (dossier de multi_obs.py), MULTI_OBS_CSV
# (trajectoires), MULTI_OBS_PYTHON (interpréteur), MULTI_OBS_TIMEOUT (secondes), MULTI_OBS_MAX (observations).
# Le résultat est gardé dans flowmap/pelagia_multi/<clé>/graph.json : une même sélection n'est calculée qu'une fois.
MULTI_ROOT = FLOWMAP_ROOT / "pelagia_multi"
# flowpat_multi_obs_app : copie de flowpat_multi_obs (gardé intact) qui accepte la portée spatiale et la fenêtre de temps
PIPELINE_DIR = Path(os.environ.get("PIPELINE_DIR", Path(__file__).resolve().parent.parent / "flowpat_multi_obs_app"))
MULTI_OBS_CSV = Path(os.environ.get("MULTI_OBS_CSV", FLOWMAP_ROOT / "pelagia_trajectories.csv"))
MULTI_MAX_OBSERVATIONS = int(os.environ.get("MULTI_OBS_MAX", "100000"))
multi_jobs = {}  # clé -> {"status": "running" | "error", "message": str}
multi_lock = threading.Lock()
multi_slot = threading.Semaphore(1)  # le calcul est lourd : un seul à la fois


class MergeRequest(BaseModel):
    records: list[str]
    version: str = DEFAULT_VERSION
    radius: float = 20      # portée spatiale du regroupement, km (le « Search radius » de l'appli)
    window: float = 1.8     # fenêtre de temps du regroupement, jours (le « Date window » de l'appli)


def pipeline_revision():
    """Empreinte du code et des données du pipeline : si l'un change, les fusions en cache ne sont plus valables."""
    digest = hashlib.sha1()
    for f in sorted([*PIPELINE_DIR.glob("flowpat/*.py"), *PIPELINE_DIR.glob("flowpat/data/*")]):
        digest.update(f.name.encode() + f.read_bytes())
    return digest.hexdigest()[:8]


PIPELINE_REVISION = pipeline_revision()


def multi_key(records, version, radius, window):
    return hashlib.sha1(f"{PIPELINE_REVISION}|land={MERGE_AVOID_LAND}|{version}|{radius:g}|{window:g}|{','.join(sorted(records))}".encode()).hexdigest()[:16]


def run_multi_obs(key, records, radius, window, avoid_land=False):
    """Lance multi_obs.py dans un dossier de travail à part et range le graphe obtenu dans le cache."""
    work = MULTI_ROOT / f"{key}.work"
    try:
        script = PIPELINE_DIR / "multi_obs.py"
        if not script.exists():
            raise RuntimeError(f"pipeline not found: {script} (set PIPELINE_DIR)")
        if not MULTI_OBS_CSV.exists():
            raise RuntimeError(f"trajectories not found: {MULTI_OBS_CSV} (set MULTI_OBS_CSV)")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        (work / "ids.txt").write_text("\n".join(records) + "\n")
        with multi_slot:
            done = subprocess.run(
                [os.environ.get("MULTI_OBS_PYTHON", sys.executable), str(script), str(MULTI_OBS_CSV),
                 "--ids-file", str(work / "ids.txt"), "-o", str(work), "--name", "merged", "--no-svg",
                 "--bandwidth-km", f"{radius:g}", "--time-window", f"{window:g}", *(["--avoid-land"] if avoid_land else [])],
                cwd=work, capture_output=True, text=True,
                timeout=int(os.environ.get("MULTI_OBS_TIMEOUT", "1800"))
            )
        if done.returncode != 0:
            raise RuntimeError((done.stderr or done.stdout or "multi_obs.py failed").strip()[-300:])
        result = json.loads((work / "merged_flowmap.json").read_text())
        graph = result["graph"]
        graph.pop("paths", None)  # chemins de chaque trajectoire : inutiles pour dessiner, et lourds
        target = MULTI_ROOT / key
        target.mkdir(parents=True, exist_ok=True)
        (target / "graph.json").write_text(json.dumps(graph))
        (target / "observations.txt").write_text("\n".join(records) + "\n")
        with multi_lock:
            multi_jobs.pop(key, None)
    except Exception as e:  # noqa: BLE001 : on renvoie le motif au navigateur
        message = "multi_obs.py timed out" if isinstance(e, subprocess.TimeoutExpired) else str(e)
        with multi_lock:
            multi_jobs[key] = {"status": "error", "message": message}
    finally:
        shutil.rmtree(work, ignore_errors=True)


@app.post("/api/flowmap-merge")
def flowmap_merge(req: MergeRequest):
    """Demande le flowmap fusionné de plusieurs observations : calcul lancé en arrière-plan, ou résultat déjà en cache."""
    known = set(flowmap_records(req.version))
    records = sorted(set(req.records))
    if len(records) < 2:
        raise HTTPException(status_code=400, detail="au moins deux observations")
    if len(records) > MULTI_MAX_OBSERVATIONS:
        raise HTTPException(status_code=400, detail=f"{MULTI_MAX_OBSERVATIONS} observations au maximum")
    if any(r not in known for r in records):
        raise HTTPException(status_code=404, detail="flowmap inconnu")
    if not (1 <= req.radius <= 200 and 0.2 <= req.window <= 30):
        raise HTTPException(status_code=400, detail="portée ou fenêtre hors limites")
    key = multi_key(records, req.version, req.radius, req.window)
    if (MULTI_ROOT / key / "graph.json").exists():
        return {"key": key, "status": "done"}
    with multi_lock:
        job = multi_jobs.get(key)
        if job is None or job["status"] == "error":  # une erreur précédente peut être réessayée
            multi_jobs[key] = {"status": "running", "message": ""}
            threading.Thread(target=run_multi_obs, args=(key, records, req.radius, req.window, MERGE_AVOID_LAND), daemon=True).start()
    return {"key": key, "status": "running"}


@app.get("/api/flowmap-merge/{key}")
def flowmap_merge_status(key: str):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise HTTPException(status_code=400, detail="clé invalide")
    if (MULTI_ROOT / key / "graph.json").exists():
        return {"key": key, "status": "done"}
    with multi_lock:
        job = multi_jobs.get(key)
    if job is None:
        raise HTTPException(status_code=404, detail="calcul inconnu")
    return {"key": key, **job}


@app.get("/api/flowmap-merge/{key}/graph")
def flowmap_merge_graph(key: str):
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        raise HTTPException(status_code=400, detail="clé invalide")
    path = MULTI_ROOT / key / "graph.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="graphe pas encore prêt")
    return Response(path.read_bytes(), media_type="application/json")  # déjà du JSON : inutile de le relire puis de le réécrire



load_data()