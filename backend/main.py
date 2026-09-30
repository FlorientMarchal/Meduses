from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import mysql.connector
import h3
from datetime import date 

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


def query(sql):
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    cursor.execute(sql)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def get_neighbors(lat, long, ref_date, radius, time_window):
    d=load_data()
    res=[]
    for station_id, days in d["dates"].items():
        lat_station, lon_station = d["coords"][station_id]
        dist = h3.great_circle_distance((lat,long),(lat_station,lon_station), unit="km")
        if dist>radius:
            continue
        ecarts=[]
        for i in days:
            ecart=abs((i-ref_date).days)
            if ecart<= time_window:
                ecarts.append(ecart)
        if len(ecarts)==0:
            continue
        count=len(ecarts)
        gap=min(ecarts)
        res.append({
            "id":d["numbers"][station_id],
            "lat":lat_station,
            "lon":lon_station,
            "count": count,
            "gap": gap,
            "dist": dist
        })
    return res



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

    lat_centre = (lat_max + lat_min) / 2
    lon_centre = (lon_min + lon_max) / 2
    centre = h3.latlng_to_cell(lat_centre, lon_centre, res)
    for voisin in h3.grid_disk(centre, 1):
        cells.add(voisin)

    return list(cells)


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

    rows = query("""
        SELECT station_id, fieldwork_year, fieldwork_month, COUNT(*)
        FROM Observation
        GROUP BY station_id, fieldwork_year, fieldwork_month
    """)

    obs = {}
    for row in rows:
        if row[0] not in obs:
            obs[row[0]] = []
        obs[row[0]].append((row[1], row[2], row[3]))

    station_ids = list(coords.keys())
    numbers = {}
    for number, station_id in enumerate(station_ids):
        numbers[station_id] = number
    rows = query("SELECT station_id, fieldwork_date FROM Observation")
    dates={}
    for station_id, day in rows:
        if station_id not in dates:
            dates[station_id]=[]
        dates[station_id].append(day)
    data = {
        "coords": coords,
        "cell_index": cell_index,
        "obs": obs,
        "boundaries": {},
        "station_ids": station_ids,
        "numbers": numbers,
        "dates": dates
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


@app.get("/api/years")
def years():
    rows = query("SELECT MIN(fieldwork_year), MAX(fieldwork_year) FROM Observation")
    return {"min": rows[0][0], "max": rows[0][1]}


@app.get("/api/calendar")
def calendar(lat_max: float = None, lon_min: float = None, lat_min: float = None, lon_max: float = None,
             center_lat: float = None, center_lon: float = None, radius: float = None):
    d = load_data()
    counts = {}
    for station_id, obs_list in d["obs"].items():
        lat, lon = d["coords"][station_id]
        if center_lat is not None:
            if h3.great_circle_distance((center_lat, center_lon), (lat, lon), unit="km") > radius:
                continue
        elif lat_max is not None:
            if lat > lat_max or lat < lat_min or lon < lon_min or lon > lon_max:
                continue
        for year, month, n in obs_list:
            if year is None or month is None:
                continue
            counts[(year, month)] = counts.get((year, month), 0) + n

    result = []
    for (year, month), count in counts.items():
        result.append({"year": year, "month": month, "count": count})
    return result


@app.get("/api/stations")
def stations(res: int, lat_max: float, lon_min: float, lat_min: float, lon_max: float,
             ranges: str = ""):
    d = load_data()
    cells = get_h3(lat_max, lon_min, lat_min, lon_max, res)
    ranges_list = parse_ranges(ranges)

    result = []
    for cell in cells:
        for station_id in d["cell_index"][res].get(cell, []):
            by_year = {}
            by_month = {}
            by_selection = [0] * len(ranges_list)
            count = 0
            for year, month, n in d["obs"].get(station_id, []):
                if is_in_any_range(year, month, ranges_list):
                    count += n
                    by_year[year] = by_year.get(year, 0) + n
                    by_month[month] = by_month.get(month, 0) + n
                    for i, r in enumerate(ranges_list):
                        if is_in_range(year, month, r):
                            by_selection[i] += n

            if count == 0:
                continue

            lat, lon = d["coords"][station_id]
            point = {
                "id": d["numbers"][station_id],
                "lat": lat,
                "lon": lon,
                "count": count,
                "year": max(by_year, key=by_year.get),
                "month": max(by_month, key=by_month.get)
            }
            if len(ranges_list) > 0:
                point["sel"] = by_selection.index(max(by_selection))
            result.append(point)
    return result


@app.get("/api/station/{number}")
def station_detail(number: int, ranges: str = ""):
    d = load_data()
    station_id = d["station_ids"][number]
    ranges_list = parse_ranges(ranges)

    by_year = {}
    by_month = {}
    for year, month, n in d["obs"].get(station_id, []):
        if is_in_any_range(year, month, ranges_list):
            by_year[year] = by_year.get(year, 0) + n
            by_month[month] = by_month.get(month, 0) + n

    return {"station_id": station_id, "by_year": by_year, "by_month": by_month}


@app.get("/api/hexagons/{res}")
def hexagons(res: int, ranges: str = ""):
    d = load_data()
    ranges_list = parse_ranges(ranges)

    result = []
    for cell, station_ids in d["cell_index"][res].items():
        count = 0
        for station_id in station_ids:
            for year, month, n in d["obs"].get(station_id, []):
                if is_in_any_range(year, month, ranges_list):
                    count += n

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

@app.get("/api/station/{number}/dates")
def station_dates(number:int):
    d=load_data()
    station_id=d["station_ids"][number]
    counts={}
    for day in d["dates"].get(station_id,[]):
        counts[day]=counts.get(day,0)+1
    days = sorted(counts,reverse=True)
    return{
        "station_id": station_id,
        "dates":[{"date": day.isoformat(), "count": counts[day]} for day in days]
    }

@app.get("/api/neighbors/{number}")
def neighbors(number:int, ref:str, radius:float=50, window:int=30):
    d = load_data()
    lat,lon = d["coords"][d["station_ids"][number]]
    return get_neighbors(lat, lon, date.fromisoformat(ref), radius, window)    

load_data()
