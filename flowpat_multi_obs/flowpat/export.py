"""Write a FlowGraph as the JSON consumed by the web demo.

Format::

    {
      "meta":  {"name": ..., "trajectories": N, ...},
      "nodes": [{"id", "lat", "lon", "time", "role", "category", "trajectories", "weight", "points"}],
      "edges": [{"source", "target", "trajectories", "weight"}],
      "paths": {"<traj_id>": [node ids visited, in order]}
    }

``weight`` is the share of all trajectories (``trajectories / N``). ``points`` is the
number of points averaged into the node position (points inserted by densification
included), and ``paths`` gives every trajectory's node sequence: with both, the graph
can be simplified by merging nodes (``web/js/simplify``) without the points.
"""

from __future__ import annotations

import json
from pathlib import Path

from .graph import FlowGraph


def graph_to_dict(graph: FlowGraph, meta: dict) -> dict:
    total = graph.n_trajectories
    nodes = [
        {
            "id": int(row.id),
            "lat": round(float(row.lat), 6),
            "lon": round(float(row.lon), 6),
            "time": round(float(row.time), 4),
            "role": row.role,
            "category": str(row.category),
            "trajectories": int(row.trajectories),
            "weight": row.trajectories / total,
            "points": int(row.points),
        }
        for row in graph.nodes.itertuples(index=False)
    ]
    edges = [
        {
            "source": int(row.source),
            "target": int(row.target),
            "trajectories": int(row.trajectories),
            "weight": row.trajectories / total,
        }
        for row in graph.edges.itertuples(index=False)
    ]
    meta = {**meta, "trajectories": total, "merged_cycles": graph.merged_cycles}
    paths = {str(traj_id): [int(node) for node in path] for traj_id, path in graph.paths.items()}
    return {"meta": meta, "nodes": nodes, "edges": edges, "paths": paths}


def write_graph(graph: FlowGraph, meta: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(graph_to_dict(graph, meta), f, separators=(",", ":"))
