from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import mysql.connector
import h3
from datetime import date
from functools import lru_cache

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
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
        WHERE fieldwork_year IS NOT NULL AND fieldwork_month IS NOT NULL AND fieldwork_day IS NOT NULL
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


@app.get("/api/years")
def years():
    rows = query("SELECT MIN(fieldwork_year), MAX(fieldwork_year) FROM Observation")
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
        "SELECT record_id, fieldwork_year, fieldwork_month, worms_id FROM Observation WHERE station_id = %s",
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


load_data()