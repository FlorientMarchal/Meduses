"""Simplification of a pipeline graph: Python port of ``web/js/simplify/simplifyGraph.js`` (same rules, same result).

Light nodes are absorbed into nearby heavier nodes, so that thin and medium strands running next to each other
collapse onto one flow while the main flows stay in place:

- only intermediate nodes merge: start and end nodes are the places where trajectories start and end;
- nodes are visited lightest first; a node crossed by w trajectories may join the nearest intermediate node of the
  same category crossed by at least as many, within radius(w) = max_radius_km * (1 - w / (frozen_share * N)) km and
  max_dt time units (N: all trajectories). Nodes crossed by frozen_share * N trajectories or more never move;
- no chaining: a node that has absorbed others is never absorbed itself, and nodes only join nodes that have not
  been absorbed, so no point moves more than the radius;
- a merge that would create a cycle is refused: the graph stays a DAG;
- the graph is then rebuilt from the trajectory paths: node weights count the trajectories crossing the merged
  node, edge weights the trajectories taking each step (flow conservation holds), and merged nodes sit at the mean
  of their points.

Input and output are the graph dictionaries of ``export.graph_to_dict`` ({meta, nodes, edges, paths}).
"""

from __future__ import annotations

import math

import numpy as np

KM_PER_DEGREE = 111.2
DEFAULTS = {"max_radius_km": 60.0, "frozen_share": 0.5, "max_dt": 6.0}


def simplify_graph(graph: dict, max_radius_km: float = 60.0, frozen_share: float = 0.5, max_dt: float = 6.0) -> dict:
    if "paths" not in graph:
        raise ValueError("simplify_graph: the graph has no `paths`")
    nodes = graph["nodes"]
    n = len(nodes)
    total = graph["meta"]["trajectories"]
    index = {node["id"]: i for i, node in enumerate(nodes)}

    # positions in km on a plane: longitude scaled by the cosine of the mean latitude
    lat = np.array([node["lat"] for node in nodes], float)
    lon = np.array([node["lon"] for node in nodes], float)
    lat0 = lat.sum() / n if n else 0.0
    cos0 = math.cos(lat0 * math.pi / 180)
    x, y = lon * cos0 * KM_PER_DEGREE, lat * KM_PER_DEGREE
    w = np.array([node["trajectories"] for node in nodes], float)
    time = np.array([node["time"] for node in nodes], float)
    category = np.array([str(node["category"]) for node in nodes], dtype=object)
    intermediate = np.array([node["role"] == "intermediate" for node in nodes])
    frozen = frozen_share * total
    radius = max_radius_km * np.clip(1 - w / frozen, 0, 1) if frozen > 0 else np.zeros(n)

    successors = [set() for _ in range(n)]
    for edge in graph["edges"]:
        successors[index[edge["source"]]].add(index[edge["target"]])
    parent = np.arange(n)
    anchor = np.zeros(n, bool)

    def reaches(sources, targets) -> bool:  # is a node of `targets` reachable from `sources` (merged nodes as one)?
        seen, stack = set(), list(sources)
        while stack:
            a = int(parent[stack.pop()])
            if a in targets:
                return True
            if a in seen:
                continue
            seen.add(a)
            stack.extend(successors[a])
        return False

    merges = 0
    for v in sorted(range(n), key=lambda i: (w[i], i)):  # lightest first
        if anchor[v] or radius[v] <= 0 or not intermediate[v]:
            continue
        d = np.hypot(x - x[v], y - y[v])
        ok = ((parent == np.arange(n)) & (w >= w[v]) & intermediate & (category == category[v])
              & (np.abs(time - time[v]) <= max_dt) & (d <= radius[v]))
        ok[v] = False
        candidates = np.flatnonzero(ok)
        for u in candidates[np.lexsort((candidates, d[candidates]))]:  # nearest first
            u = int(u)
            out = {int(parent[s]) for s in successors[u] | successors[v]} - {u, v}
            if reaches(out, {u, v}):
                continue  # would create a cycle
            parent[v] = u  # v is no anchor: no other node points to it
            successors[u] |= successors[v]
            anchor[u] = True
            merges += 1
            break
    merged = [nodes[parent[i]]["id"] for i in range(n)]
    return _rebuild(graph, merged, {"maxRadiusKm": max_radius_km, "frozenShare": frozen_share, "maxDt": max_dt,
                                    "merges": merges, "nodesBefore": n, "edgesBefore": len(graph["edges"])})


def _rebuild(graph: dict, merged: list, log: dict) -> dict:
    """The graph after merging: the id of node i becomes ``merged[i]``, the id of the node it joined."""
    total = graph["meta"]["trajectories"]
    target = {node["id"]: merged[i] for i, node in enumerate(graph["nodes"])}
    by_id = {node["id"]: node for node in graph["nodes"]}
    groups: dict = {}  # merged id -> point-weighted sums, in order of first appearance
    for i, node in enumerate(graph["nodes"]):
        points = node.get("points", node["trajectories"])
        g = groups.setdefault(merged[i], {"lat": 0.0, "lon": 0.0, "time": 0.0, "points": 0, "node": by_id[merged[i]]})
        g["lat"] += node["lat"] * points
        g["lon"] += node["lon"] * points
        g["time"] += node["time"] * points
        g["points"] += points

    paths, crossings, steps = {}, {}, {}
    for traj, path in graph["paths"].items():
        collapsed = []
        for node_id in path:
            m = target[node_id]
            if not collapsed or collapsed[-1] != m:
                collapsed.append(m)
        paths[traj] = collapsed
        for m in set(collapsed):
            crossings[m] = crossings.get(m, 0) + 1
        for a, b in zip(collapsed, collapsed[1:]):
            steps[(a, b)] = steps.get((a, b), 0) + 1

    nodes = [
        {"id": node_id, "lat": g["lat"] / g["points"], "lon": g["lon"] / g["points"], "time": g["time"] / g["points"],
         "role": g["node"]["role"], "category": g["node"]["category"], "trajectories": crossings.get(node_id, 0),
         "weight": crossings.get(node_id, 0) / total, "points": g["points"]}
        for node_id, g in groups.items()
    ]
    edges = [{"source": a, "target": b, "trajectories": count, "weight": count / total}
             for (a, b), count in steps.items()]
    return {"meta": {**graph["meta"], "simplification": {**log, "nodes": len(nodes), "edges": len(edges)}},
            "nodes": nodes, "edges": edges, "paths": paths}
