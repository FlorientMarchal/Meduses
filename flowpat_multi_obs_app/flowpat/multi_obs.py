"""Flow-map graph of several observations: trajectories (CSV) + observation ids -> one weighted graph.

The steps, in order:

1. read the trajectories of the given observations and express their time as days before each observation, cut at
   150 days (trajectory ``t`` of observation ``o`` becomes ``o/t``: ids are only unique within an observation);
2. bundle them and read clusters off the bundled points (``bundling.py``, ``clustering.py``);
3. build the graph of the clusters, weighted by the trajectories taking each step (``graph.py``);
4. simplify it: light nodes are absorbed into nearby heavier ones (``simplify.py``).

Python::

    from flowpat.multi_obs import merged_graph
    graph = merged_graph("trajectories.csv", ["Jellyfish_record_196683", "Jellyfish_record_199764"])

Command line::

    python multi_obs.py trajectories.csv Jellyfish_record_196683 Jellyfish_record_199764 -o out/
    python multi_obs.py trajectories.csv --ids-file ids.txt -o out/ --name my_map --bandwidth-km 20 --time-window 2

writes ``<name>.json``: ``{meta, nodes, edges}``. The flows are drawn from it by the web application.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .bundling import BundlingParams
from .clustering import cluster_points
from .graph import build_graph, graph_to_dict, validate
from .simplify import simplify_graph

MAX_DAYS = 150  # trajectories are cut: the 150 days before the observation (the parquet holds 150 days)
MIN_POINTS = 2  # shorter trajectories are dropped
SIMPLIFY_SHARE = 0.5  # nodes crossed by this share of the trajectories or more never move
SIMPLIFY_DAYS = 6  # nodes only merge with nodes within this many days
COLUMNS = ["observation_id", "traj_id", "latitude", "longitude", "time", "start_time"]


def parquet_index(source, build: bool = True) -> dict:
    """``{observation: [first row group, last row group]}`` of a parquet file whose observations are contiguous.
    Read from ``<file>.index.json`` when it exists, otherwise computed by one pass over the file (and saved next to it
    when the folder is writable) so that later reads only touch the row groups of the observations asked for."""
    import json
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    path = Path(str(source) + ".index.json")
    if path.exists():
        return json.loads(path.read_text())
    if not build:
        return {}
    parquet = pq.ParquetFile(str(source))
    index = {}
    for group in range(parquet.metadata.num_row_groups):
        for record in pc.unique(parquet.read_row_group(group, columns=["observation_id"])["observation_id"]).to_pylist():
            index.setdefault(record, [group, group])[1] = group
    try:
        path.write_text(json.dumps(index))
    except OSError:
        pass
    return index


def read_parquet(source, observation_ids) -> pd.DataFrame:
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    index = parquet_index(source)
    groups = sorted({g for record in observation_ids if record in index for g in range(index[record][0], index[record][1] + 1)})
    if not groups:
        return pd.DataFrame(columns=COLUMNS)
    table = pq.ParquetFile(str(source)).read_row_groups(groups, columns=COLUMNS)
    table = table.filter(pc.is_in(table["observation_id"], value_set=__import__("pyarrow").array(list(observation_ids))))
    return table.to_pandas()


def read_points(source, observation_ids, max_days: float = MAX_DAYS) -> pd.DataFrame:
    """The points of the given observations, from a CSV file or a DataFrame with the ``COLUMNS``: ``traj_id``
    (``observation/trajectory``), ``time`` (days before the observation), ``lat`` and ``lon``, sorted along each
    trajectory."""
    if isinstance(source, pd.DataFrame):
        chunks = [source]
    elif str(source).endswith(".parquet"):
        chunks = [read_parquet(source, observation_ids)]
    else:
        chunks = pd.read_csv(source, usecols=COLUMNS, dtype={"observation_id": str}, chunksize=1_000_000)
    rows = [chunk[chunk["observation_id"].astype(str).isin(observation_ids)] for chunk in chunks]
    rows = [chunk for chunk in rows if len(chunk)]
    if not rows:
        raise ValueError(f"No trajectory of {observation_ids} in {source}.")
    rows = pd.concat(rows, ignore_index=True)
    rows["observation_id"] = rows["observation_id"].astype(str)

    time = pd.to_datetime(rows["time"], format="ISO8601", utc=True)
    start = pd.to_datetime(rows["start_time"], format="ISO8601", utc=True)
    points = pd.DataFrame({
        "observation": rows["observation_id"].to_numpy(),
        "trajectory": rows["traj_id"].to_numpy(),
        "time": ((start - time) / pd.Timedelta(1, unit="D")).to_numpy(dtype=float),
        "lat": rows["latitude"].astype(float).to_numpy(),
        "lon": rows["longitude"].astype(float).to_numpy(),
    })
    points = points[points["time"] <= max_days].dropna()
    points = points.sort_values(["observation", "trajectory", "time"], kind="stable").reset_index(drop=True)
    size = points.groupby(["observation", "trajectory"], sort=False)["time"].transform("size")
    points = points[size >= MIN_POINTS].reset_index(drop=True)
    points["traj_id"] = points["observation"].astype(str) + "/" + points["trajectory"].astype(str)
    return points[["traj_id", "time", "lat", "lon"]]


def merged_graph(source, observation_ids, bandwidth_km: float = 20.0, time_window: float = 1.8, max_days: float = MAX_DAYS) -> dict:
    """The simplified graph of the given observations: ``{meta, nodes, edges}``.

    ``source``: a CSV file or a DataFrame, see ``read_points``. ``bandwidth_km`` (the spatial reach h) and ``time_window`` (days) are the two things a user chooses; the other
    distances follow h (maximum shift 2h, simplification radius 3h) and the window merge limit follows the window."""
    observation_ids = [str(i) for i in dict.fromkeys(observation_ids)]
    points = read_points(source, observation_ids, max_days)
    bundling = BundlingParams(bandwidth_km=bandwidth_km, max_shift_km=2 * bandwidth_km)
    clustered = cluster_points(points, time_window, time_window * 3 / 1.8, bundling)
    graph = build_graph(clustered)
    validate(graph)
    drawn = simplify_graph(graph_to_dict(graph), 3 * bandwidth_km, SIMPLIFY_SHARE, SIMPLIFY_DAYS)
    drawn["meta"]["points"] = int(len(clustered) - clustered["inserted"].sum())
    del drawn["paths"]  # the node sequence of each trajectory: not needed to draw, and heavy
    return drawn


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("trajectories", type=Path, help="CSV or parquet file of the trajectory points")
    parser.add_argument("ids", nargs="*", help="observation ids")
    parser.add_argument("--ids-file", type=Path, help="text file of observation ids (one per line, # comments)")
    parser.add_argument("-o", "--output", type=Path, default=Path("."), help="output folder")
    parser.add_argument("--name", default="multi_obs", help="output file name (without .json)")
    parser.add_argument("--bandwidth-km", type=float, default=20.0, help="spatial reach h, km")
    parser.add_argument("--time-window", type=float, default=1.8, help="time window, days")
    parser.add_argument("--max-days", type=float, default=MAX_DAYS, help="trajectories are cut this many days before the observation")
    args = parser.parse_args(argv)
    ids = list(args.ids)
    if args.ids_file:
        ids += [line.split("#")[0].strip() for line in args.ids_file.read_text().splitlines()]
    ids = [i for i in ids if i]
    if not ids:
        parser.error("give at least one observation id (arguments or --ids-file)")
    graph = merged_graph(args.trajectories, ids, args.bandwidth_km, args.time_window, args.max_days)
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / f"{args.name}.json"
    path.write_text(json.dumps(graph, separators=(",", ":")))
    print(f"{len(ids)} observations, {graph['meta']['trajectories']} trajectories, {graph['meta']['points']} points -> "
          f"{len(graph['nodes'])} nodes, {len(graph['edges'])} flows -> {path}")


if __name__ == "__main__":
    main()
