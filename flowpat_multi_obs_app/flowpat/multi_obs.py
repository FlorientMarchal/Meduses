"""Flow map of several observations: trajectories (CSV) + observation ids -> every component of the flow map.

All the steps of FlowPat, in order, in Python (no browser, no config file):

1. read the trajectories of the given observations (CSV, file object or DataFrame) and express their time as days
   before each observation (``Columns``, ``Params.max_duration``);
2. aggregate them into one set of trajectories (trajectory ``t`` of observation ``o`` becomes ``o/t``: ids are only
   unique within an observation);
3. bundle them and read clusters off the bundled points (``bundling.py``, ``clustering.py``);
4. build the DAG of the clusters, weighted by the trajectories taking each step (``graph.py``);
5. simplify it: light nodes absorbed into nearby heavier ones (``simplify.py``, the web demo's simplification);
6. lay it out: one cubic Bézier flow per edge, joined seamlessly at the nodes, widths set by the magnitude scaling
   (``layout.py``, the web demo's layout), and discs over the start and end nodes;
7. colour flows and discs by time (light salmon at the observations to dark blue at ``max_duration`` days before).

Python::

    from flowpat.multi_obs import flow_map, render_svg
    result = flow_map("trajectories.csv", ["Jellyfish_record_196683", "Jellyfish_record_199764"])
    svg = render_svg(result)

Command line::

    python -m flowpat.multi_obs trajectories.csv Jellyfish_record_196683 Jellyfish_record_199764 -o out/
    python -m flowpat.multi_obs trajectories.csv --ids-file ids.txt -o out/ --name ligurian --simplify 0

writes ``<name>_flowmap.json`` (``flow_map``'s result) and ``<name>_flowmap.svg`` (``render_svg``).

The result (JSON-ready) holds, besides ``meta`` (observations, counts, parameters):

- ``flows``: the flows in drawing order (by time): source and target node, ``trajectories``, ``weight`` (share
  of all trajectories), ``width_km``, ``time`` and ``color`` at both ends (draw a linear gradient between the two
  anchor points), and the Bézier curve: ``bezier`` [[lon, lat] x 4] (anchor, control, control, anchor) and
  ``bezier_km`` (the same on the layout plane);
- ``terminals``: discs over the start nodes (the observations; draw them under the flows) and the end nodes (the
  trajectory origins; over the flows): ``lon``, ``lat``, ``radius_km``, ``time``, ``color``;
- ``legend``: the time colour scale and the widths of flows carrying 25 to 100% of the trajectories;
- ``projection``: the layout plane, x = lon cos(lat0) 111.2, y = -lat 111.2 (km, y pointing down, as screens): an
  equirectangular map. Bézier curves keep their shape under its inverse (an affine map), so ``bezier`` can be
  drawn on a lon/lat map, widths converted with the map's pixels per km;
- ``bounds``: the extent of the flows and discs (lon, lat);
- ``graph``: the graph drawn (after simplification) and ``pipeline_graph``: the graph before it, both
  {meta, nodes, edges, paths} (``paths``: each trajectory's node sequence).
"""

from __future__ import annotations

import argparse
import dataclasses
import io as _io
import json
import math
import sys
import time as clock
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .bundling import BundlingParams
from .land import to_sea
from .clustering import ClusteringParams, cluster_points
from .export import graph_to_dict
from .graph import build_graph, validate
from .io import InputSpec, TimeSpec, combine_groups, points_from_chunks
from .layout import compute_flow_map, magnitude_scaling, terminal_shapes, to_node_dict
from .simplify import simplify_graph

KM_PER_DEGREE = 111.2  # as bundling.py
COLORS = ("#ffa07a", "#292270")  # time colour scale of the web demo: light salmon -> dark blue (RGB interpolation)
LEGEND_SHARES = (0.25, 0.5, 0.75, 1.0)


@dataclass
class Columns:
    """Columns of the trajectory table (one row per trajectory point)."""

    observation: str = "observation_id"
    traj_id: str = "traj_id"  # unique within an observation
    lat: str = "latitude"
    lon: str = "longitude"
    time: str = "time"  # time of the point...
    origin: str | None = "start_time"  # ...and of the observation: time = days from the observation (None: absolute)


@dataclass
class Params:
    """Parameters of the paper for the drifting particles (Section 5.1, pipeline/configs/pelagia.yaml)."""

    time_format: str = "datetime"  # "datetime" (ISO 8601) or "numeric"
    direction: str = "backward"  # "backward": time counted before the observation (back-tracked trajectories)
    unit: str = "D"  # time unit: days
    max_duration: float | None = 90  # trajectories are cut: the 90 days before the observation
    min_points: int = 2  # shorter trajectories are dropped
    time_window: float = 1.8  # omega (days): points are bundled and clustered within the same window...
    merge_dt: float | None = 3  # ...and clusters split by a window boundary merge again (mean times within 3 days)
    bundling: BundlingParams = field(default_factory=lambda: BundlingParams(bandwidth_km=20))  # h = 20 km
    simplify_km: float = 60  # simplification radius (km; 0: none)
    frozen_share: float = 0.5  # flows carrying this share of the trajectories or more never move
    simplify_dt: float = 6  # nodes only merge with nodes within 6 days
    time_label: str = "Days before observation"


def app_params(bandwidth_km: float | None = None, time_window: float | None = None, simplify_km: float | None = None,
               avoid_land: bool = False) -> Params:
    """Parameters adapted to the web app: the spatial reach h (km) and the time window omega (days) are the two things a
    user chooses; everything else that the paper ties to them keeps its ratio (default h = 20 km, omega = 1.8 days):
    max shift 2h, simplification radius 3h, cross-window merge 3/1.8 omega. None keeps the paper's value.
    ``avoid_land`` (off by default): the land barrier, points on land are moved to the nearest sea (flowpat/land.py)."""
    h = bandwidth_km if bandwidth_km is not None else 20.0
    omega = time_window if time_window is not None else 1.8
    return Params(
        time_window=omega,
        merge_dt=omega * 3 / 1.8,
        bundling=BundlingParams(bandwidth_km=h, max_shift_km=2 * h, avoid_land=avoid_land),
        simplify_km=simplify_km if simplify_km is not None else 3 * h,
    )


def flow_map(trajectories, observation_ids, columns: Columns | None = None, params: Params | None = None) -> dict:
    """Every component of the flow map of the given observations (see the module docstring).

    ``trajectories``: a CSV file (path or file object) or a DataFrame, with the columns of ``columns``.
    Observations not found are listed in ``meta.observations_missing``; none found raises ``ValueError``.
    """
    columns, params = columns or Columns(), params or Params()
    ids = [str(i) for i in dict.fromkeys(observation_ids)]
    if not ids:
        raise ValueError("no observation id")
    seconds = {}
    start = clock.perf_counter()

    # 1-2. the points of the observations, as one set of trajectories
    spec = InputSpec(
        path=Path(str(getattr(trajectories, "name", "trajectories"))), traj_id=columns.traj_id, lat=columns.lat,
        lon=columns.lon, group_by=columns.observation, filters={columns.observation: ids}, min_points=params.min_points,
        time=TimeSpec(column=columns.time, format=params.time_format, origin=columns.origin, direction=params.direction,
                      unit=params.unit, max_duration=params.max_duration),
    )
    points = combine_groups(points_from_chunks(_rows(trajectories, columns, ids), spec))
    found = [str(g) for g in points["group"].cat.categories]
    seconds["read"] = clock.perf_counter() - start

    # 3-4. bundling, read-off, graph
    clustering = ClusteringParams(time_window=params.time_window, merge_dt=params.merge_dt, bundling=params.bundling)
    clustered, log = cluster_points(points.drop(columns=["group", "group_traj_id"]), clustering)
    seconds.update(log.pop("seconds"))
    built = clock.perf_counter()
    graph = build_graph(clustered)
    validate(graph)
    n_points = len(clustered) - int(clustered["inserted"].sum()) if "inserted" in clustered else len(clustered)
    meta = {
        "name": "multi_obs",
        "group": {columns.observation: found},
        "points": n_points,
        "max_duration": params.max_duration,
        "clustering": {**dataclasses.asdict(clustering)},
        "clustering_log": log,
    }
    pipeline_graph = graph_to_dict(graph, meta)
    seconds["graph"] = clock.perf_counter() - built

    # 5. simplification
    started = clock.perf_counter()
    drawn = (simplify_graph(pipeline_graph, params.simplify_km, params.frozen_share, params.simplify_dt)
             if params.simplify_km > 0 else pipeline_graph)
    seconds["simplification"] = clock.perf_counter() - started
    if params.bundling.avoid_land:  # cluster centres and merged nodes are means of positions: a bay can put them on land
        inner = [n for n in drawn["nodes"] if n["role"] not in ("start", "end")]
        if inner:
            lon, lat = to_sea([n["lon"] for n in inner], [n["lat"] for n in inner], sum(n["lat"] for n in inner) / len(inner))
            for n, x, y in zip(inner, lon, lat):
                n["lon"], n["lat"] = float(x), float(y)

    # 6. layout, on the plane of the web demo (equirectangular, km, y pointing down)
    started = clock.perf_counter()
    lats = [n["lat"] for n in pipeline_graph["nodes"]]
    lat0 = (min(lats) + max(lats)) / 2  # as the demo: the middle of the graph's latitudes
    cos0 = math.cos(math.radians(lat0))
    nodes = to_node_dict(drawn)
    for node in nodes.values():
        node["lon"], node["lat"] = node["lon"] * cos0 * KM_PER_DEGREE, -node["lat"] * KM_PER_DEGREE
    mu = magnitude_scaling(nodes)  # km for a flow of all the trajectories
    flows = compute_flow_map(nodes, mu)
    terminals = terminal_shapes(flows)
    seconds["layout"] = clock.perf_counter() - started

    # 7. the components, coloured by time
    to_lonlat = lambda p: [round(p[0] / (cos0 * KM_PER_DEGREE), 7), round(-p[1] / KM_PER_DEGREE, 7)]
    by_id = {n["id"]: n for n in drawn["nodes"]}
    edges = {(e["source"], e["target"]): e for e in drawn["edges"]}
    times = [n["time"] for n in pipeline_graph["nodes"]]
    t0, t1 = min(times), max(times)
    color = lambda t: _color(t, t0, t1)
    flow_items = []
    for f in sorted(flows, key=lambda f: f["time"]):  # drawing order, as the demo: by time (stable)
        source, target = f["points"][0]["parentId"], f["points"][3]["childId"]
        edge = edges[(source, target)]
        km = [[round(c, 5) for c in p["point"]] for p in f["points"]]
        ends = [by_id[source]["time"], by_id[target]["time"]]
        flow_items.append({
            "source": source, "target": target, "trajectories": edge["trajectories"], "weight": edge["weight"],
            "width_km": f["weight"], "time": ends, "color": [color(t) for t in ends],
            "bezier": [to_lonlat(p["point"]) for p in f["points"]], "bezier_km": km,
        })
    terminal_items = [
        {"node": t["id"], "role": t["role"], "lon": to_lonlat(t["point"])[0], "lat": to_lonlat(t["point"])[1],
         "radius_km": t["radius"], "time": by_id[t["id"]]["time"], "color": color(by_id[t["id"]]["time"]),
         "trajectories": by_id[t["id"]]["trajectories"]}
        for t in terminals
    ]
    seconds["total"] = clock.perf_counter() - start
    return {
        "meta": {
            "observations": found,
            "observations_missing": [i for i in ids if i not in set(found)],
            "trajectories": pipeline_graph["meta"]["trajectories"],
            "points": n_points,
            "nodes": len(drawn["nodes"]),
            "edges": len(drawn["edges"]),
            "nodes_before_simplification": len(pipeline_graph["nodes"]),
            "parameters": {"columns": dataclasses.asdict(columns), **dataclasses.asdict(params)},
            "seconds": {step: round(s, 3) for step, s in seconds.items()},  # varies from run to run
        },
        "flows": flow_items,
        "terminals": terminal_items,
        "legend": {
            "time": {"label": params.time_label, "min": t0, "max": t1, "colors": list(COLORS),
                     "interpolation": "rgb"},
            "magnitude": {"km_per_weight": mu,  # width (km) of a flow carrying all the trajectories
                          "widths_km": [{"weight": s, "width_km": s * mu} for s in LEGEND_SHARES]},
        },
        "projection": {"type": "equirectangular", "lat0": lat0, "km_per_degree": KM_PER_DEGREE,
                       "x": "lon * cos(lat0) * km_per_degree", "y": "-lat * km_per_degree"},
        "bounds": _bounds(flow_items, terminal_items, cos0),
        "graph": drawn,
        "pipeline_graph": pipeline_graph,
    }


def render_svg(result: dict, opacity: float = 0.95, margin_km: float = 20.0, px_per_km: float | None = None) -> str:
    """A stand-alone SVG of the flow map (no background map): flows with their time gradients, discs over the start
    and end nodes, and the legends. Drawn on the layout plane (km), ``px_per_km`` scaling it (default: 1000 px
    wide)."""
    xs = [c for f in result["flows"] for p in f["bezier_km"] for c in p[:1]]
    ys = [c for f in result["flows"] for p in f["bezier_km"] for c in p[1:]]
    proj = result["projection"]
    cos0 = math.cos(math.radians(proj["lat0"]))
    discs = [(t["lon"] * cos0 * KM_PER_DEGREE, -t["lat"] * KM_PER_DEGREE, t["radius_km"], t) for t in result["terminals"]]
    xs += [x + s * r for x, _, r, _ in discs for s in (-1, 1)]
    ys += [y + s * r for _, y, r, _ in discs for s in (-1, 1)]
    if not xs:
        raise ValueError("nothing to draw")
    x0, x1, y0, y1 = min(xs) - margin_km, max(xs) + margin_km, min(ys) - margin_km, max(ys) + margin_km
    scale = px_per_km or 1000 / (x1 - x0)
    width, height = (x1 - x0) * scale, (y1 - y0) * scale
    legend_w = 190
    px = lambda x, y: f"{(x - x0) * scale:.2f},{(y - y0) * scale:.2f}"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width + legend_w:.0f}" height="{max(height, 260):.0f}" '
           f'viewBox="0 0 {width + legend_w:.2f} {max(height, 260):.2f}" font-family="sans-serif">', "<defs>"]
    for i, f in enumerate(result["flows"]):
        (ax, ay), (bx, by) = f["bezier_km"][0], f["bezier_km"][3]
        out.append(f'<linearGradient id="g{i}" gradientUnits="userSpaceOnUse" x1="{(ax - x0) * scale:.2f}" '
                   f'y1="{(ay - y0) * scale:.2f}" x2="{(bx - x0) * scale:.2f}" y2="{(by - y0) * scale:.2f}">'
                   f'<stop offset="0%" stop-color="{f["color"][0]}"/><stop offset="100%" stop-color="{f["color"][1]}"/>'
                   "</linearGradient>")
    legend = result["legend"]
    out.append(f'<linearGradient id="time-legend"><stop offset="0%" stop-color="{legend["time"]["colors"][0]}"/>'
               f'<stop offset="100%" stop-color="{legend["time"]["colors"][1]}"/></linearGradient></defs>')
    circle = lambda x, y, r, t: (f'<circle cx="{(x - x0) * scale:.2f}" cy="{(y - y0) * scale:.2f}" '
                                 f'r="{r * scale:.2f}" fill="{t["color"]}"/>')
    out += [circle(*d) for d in discs if d[3]["role"] == "start"]  # under the flows
    for i, f in enumerate(result["flows"]):
        p = [px(*q) for q in f["bezier_km"]]
        out.append(f'<path d="M{p[0]}C{p[1]} {p[2]} {p[3]}" fill="none" stroke="url(#g{i})" '
                   f'stroke-width="{max(0.1, f["width_km"] * scale):.3f}" opacity="{opacity}"/>')
    out += [circle(*d) for d in discs if d[3]["role"] == "end"]  # over the flows
    lx = width + 20
    out.append(f'<text x="{lx}" y="24" font-size="14">Flow magnitude</text>')
    for k, item in enumerate(legend["magnitude"]["widths_km"]):
        y = 48 + 22 * k
        out.append(f'<text x="{lx}" y="{y + 4}" font-size="12">{item["weight"]:.0%}</text>'
                   f'<line x1="{lx + 44}" y1="{y}" x2="{lx + 44 + item["width_km"] * scale:.2f}" y2="{y}" '
                   f'stroke="{COLORS[1]}" stroke-width="5"/>')
    t = legend["time"]
    out.append(f'<text x="{lx}" y="170" font-size="14">{_escape(t["label"])}</text>'
               f'<rect x="{lx}" y="180" width="150" height="14" fill="url(#time-legend)"/>'
               f'<text x="{lx}" y="210" font-size="12">{t["min"]:g}</text>'
               f'<text x="{lx + 150}" y="210" font-size="12" text-anchor="end">{t["max"]:g}</text>')
    out.append("</svg>")
    return "\n".join(out)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="python -m flowpat.multi_obs", description=__doc__.splitlines()[0])
    parser.add_argument("trajectories", type=Path, help="CSV of the trajectory points")
    parser.add_argument("ids", nargs="*", help="observation ids")
    parser.add_argument("--ids-file", type=Path, help="text file of observation ids (one per line, # comments)")
    parser.add_argument("-o", "--output", type=Path, default=Path("."), help="output folder")
    parser.add_argument("--name", default="multi_obs", help="output file prefix")
    parser.add_argument("--simplify", type=float, default=None, help="simplification radius, km (0: off; default: 3 x bandwidth)")
    parser.add_argument("--bandwidth-km", type=float, default=None, help="spatial reach h of the bundling and clustering, km (default 20)")
    parser.add_argument("--avoid-land", action="store_true", help="land barrier: keep the trajectories off the land")
    parser.add_argument("--time-window", type=float, default=None, help="time window omega, days (default 1.8)")
    parser.add_argument("--no-svg", action="store_true", help="only write the JSON")
    for name, default in dataclasses.asdict(Columns()).items():
        parser.add_argument(f"--{name.replace('_', '-')}-column", dest=f"column_{name}", default=default,
                            help=f"column of the {name.replace('_', ' ')} (default: {default})")
    args = parser.parse_args(argv)
    ids = list(args.ids)
    if args.ids_file:
        ids += [line.split("#")[0].strip() for line in args.ids_file.read_text().splitlines()]
    ids = [i for i in ids if i]
    if not ids:
        parser.error("give at least one observation id (arguments or --ids-file)")
    columns = Columns(**{name: getattr(args, f"column_{name}") or None for name in dataclasses.asdict(Columns())})
    result = flow_map(args.trajectories, ids, columns, app_params(args.bandwidth_km, args.time_window, args.simplify, args.avoid_land))
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / f"{args.name}_flowmap.json"
    path.write_text(json.dumps(result, separators=(",", ":")))
    written = [path]
    if not args.no_svg:
        svg = args.output / f"{args.name}_flowmap.svg"
        svg.write_text(render_svg(result))
        written.append(svg)
    m = result["meta"]
    if m["observations_missing"]:
        print(f"warning: {len(m['observations_missing'])} observation(s) not found: {', '.join(m['observations_missing'])}",
              file=sys.stderr)
    print(f"{len(m['observations'])} observations, {m['trajectories']} trajectories, {m['points']} points -> "
          f"{m['nodes']} nodes, {m['edges']} flows ({m['seconds']['total']:.1f} s) -> {', '.join(map(str, written))}")


def _rows(trajectories, columns: Columns, ids: list[str], chunksize: int = 1_000_000):
    """The rows of the given observations, with the needed columns only (CSV read in chunks)."""
    wanted = [c for c in dict.fromkeys([columns.observation, columns.traj_id, columns.lat, columns.lon, columns.time,
                                        columns.origin]) if c]
    if isinstance(trajectories, pd.DataFrame):
        chunks = [trajectories[wanted]]
    else:
        if isinstance(trajectories, (bytes, bytearray)):
            trajectories = _io.BytesIO(trajectories)
        chunks = pd.read_csv(trajectories, usecols=wanted, dtype={columns.observation: str}, chunksize=chunksize)
    for chunk in chunks:
        chunk = chunk[chunk[columns.observation].astype(str).isin(ids)]
        if len(chunk):
            yield chunk.assign(**{columns.observation: chunk[columns.observation].astype(str).astype("category")})


def _color(t: float, t0: float, t1: float) -> str:
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in COLORS)
    k = 0.0 if t1 == t0 else min(1.0, max(0.0, (t - t0) / (t1 - t0)))
    return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(a, b))


def _bounds(flows, terminals, cos0) -> dict:
    lons = [p[0] for f in flows for p in f["bezier"]] + [t["lon"] for t in terminals]
    lats = [p[1] for f in flows for p in f["bezier"]] + [t["lat"] for t in terminals]
    return {"lon": [min(lons), max(lons)], "lat": [min(lats), max(lats)]} if lons else {}


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


if __name__ == "__main__":
    main()
