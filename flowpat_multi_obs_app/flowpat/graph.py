"""Turn clustered trajectory points into a weighted directed acyclic graph.

Each trajectory becomes the sequence of clusters it visits (consecutive repeats
collapsed); each step of that sequence is an edge. Edge weights count the
trajectories that take them, node weights the trajectories that pass through.
The node sequence of every trajectory is kept in ``FlowGraph.paths``.

Nodes have a role: ``start`` (the first points of trajectories starting at the
same place), ``end`` (the last points of trajectories ending at the same place)
or ``intermediate`` (a cluster of intermediate points).

Clustering only merges points that are close in space, so a group of
trajectories can still visit clusters in opposite orders (A -> B and B -> A).
Such cycles are removed by merging each strongly connected component into a
single cluster. Start nodes have no incoming edges and end nodes no outgoing
ones, so cycles only ever involve intermediate clusters and the merge keeps
clusters role-homogeneous.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .clustering import INTERMEDIATE

START, END = "start", "end"


@dataclass
class FlowGraph:
    nodes: pd.DataFrame  # id, lat, lon, time, role, trajectories, points
    edges: pd.DataFrame  # source, target, trajectories
    n_trajectories: int
    merged_cycles: int
    paths: dict  # traj_id -> list of node ids visited, in order (repeats collapsed)


def build_graph(points: pd.DataFrame) -> FlowGraph:
    """Build the DAG from points carrying ``traj_id, time, cluster, role`` columns."""
    points = points.sort_values(["traj_id", "time"], kind="stable")
    points = points.assign(role=_node_roles(points))
    points, merged_cycles = _merge_cycles(points)
    points = _renumber_clusters(points)

    nodes = (
        points.groupby("cluster")
        .agg(
            lat=("lat", "mean"),
            lon=("lon", "mean"),
            time=("time", "mean"),
            role=("role", "first"),
            n_roles=("role", "nunique"),
            trajectories=("traj_id", "nunique"),
            points=("traj_id", "size"),
        )
        .rename_axis("id")
        .reset_index()
    )
    if (nodes["n_roles"] > 1).any():
        raise AssertionError("A cluster mixes start, intermediate or end points.")
    nodes = nodes.drop(columns="n_roles")

    path = _collapsed_path(points)
    steps = _path_steps(points, path)
    edges = steps.groupby(["source", "target"]).size().rename("trajectories").reset_index()
    paths = {traj_id: clusters.tolist() for traj_id, clusters in path.groupby("traj_id", sort=True)["cluster"]}
    return FlowGraph(nodes, edges, int(points["traj_id"].nunique()), merged_cycles, paths)


def validate(graph: FlowGraph) -> None:
    """Raise if the graph is not a DAG or violates flow conservation."""
    if not is_acyclic(graph.edges, graph.nodes["id"]):
        raise AssertionError("Graph contains a cycle.")
    inflow = graph.edges.groupby("target")["trajectories"].sum()
    outflow = graph.edges.groupby("source")["trajectories"].sum()
    nodes = graph.nodes.set_index("id")
    inflow = inflow.reindex(nodes.index, fill_value=0)
    outflow = outflow.reindex(nodes.index, fill_value=0)
    expected_in = np.where(nodes["role"] == START, 0, nodes["trajectories"])
    expected_out = np.where(nodes["role"] == END, 0, nodes["trajectories"])
    bad = (inflow.to_numpy() != expected_in) | (outflow.to_numpy() != expected_out)
    if bad.any():
        raise AssertionError(f"Flow conservation violated at nodes {nodes.index[bad].tolist()[:10]}")


def is_acyclic(edges: pd.DataFrame, node_ids) -> bool:
    """Kahn's algorithm."""
    indegree = {node: 0 for node in node_ids}
    successors: dict = {node: [] for node in node_ids}
    for source, target in zip(edges["source"], edges["target"]):
        successors[source].append(target)
        indegree[target] += 1
    queue = deque(node for node, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for target in successors[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    return visited == len(indegree)


def _collapsed_path(points: pd.DataFrame) -> pd.DataFrame:
    """Clusters visited by each trajectory, in order, consecutive repeats collapsed."""
    same_traj = points["traj_id"].eq(points["traj_id"].shift())
    repeated = same_traj & points["cluster"].eq(points["cluster"].shift())
    return points.loc[~repeated, ["traj_id", "cluster"]]


def _path_steps(points: pd.DataFrame, path: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per (trajectory, cluster -> next cluster) step, repeats collapsed."""
    if path is None:
        path = _collapsed_path(points)
    nxt = path.shift(-1)
    step = path["traj_id"].eq(nxt["traj_id"])
    return pd.DataFrame(
        {
            "traj_id": path.loc[step, "traj_id"].to_numpy(),
            "source": path.loc[step, "cluster"].to_numpy(),
            "target": nxt.loc[step, "cluster"].astype(points["cluster"].dtype).to_numpy(),
        }
    )


def _merge_cycles(points: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    ids, cluster_index = np.unique(points["cluster"].to_numpy(), return_inverse=True)
    steps = _path_steps(points)
    if steps.empty:
        return points, 0
    source = np.searchsorted(ids, steps["source"].to_numpy())
    target = np.searchsorted(ids, steps["target"].to_numpy())
    adjacency = coo_matrix((np.ones(len(steps)), (source, target)), shape=(len(ids), len(ids))).tocsr()
    n_components, component = connected_components(adjacency, directed=True, connection="strong")
    merged = len(ids) - n_components
    if merged == 0:
        return points, 0
    points = points.copy()
    points["cluster"] = component[cluster_index]
    if points.groupby("cluster")["role"].nunique().gt(1).any():
        raise AssertionError("Cycle merge would mix roles; check role assignment.")
    return points, merged


def _node_roles(points: pd.DataFrame) -> np.ndarray:
    """Role of the node of each point: extremities are start (first point) or end (last point) nodes.
    ``points`` are sorted along each trajectory."""
    first = (points.groupby("traj_id", sort=False).cumcount() == 0).to_numpy()
    return np.where(points["role"].to_numpy() == INTERMEDIATE, INTERMEDIATE, np.where(first, START, END))


def _renumber_clusters(points: pd.DataFrame) -> pd.DataFrame:
    """Contiguous ids ordered by role (start, intermediate, end) then mean time."""
    role_order = points["role"].map({START: 0, INTERMEDIATE: 1, END: 2})
    keys = (
        pd.DataFrame({"cluster": points["cluster"], "role": role_order, "time": points["time"]})
        .groupby("cluster")
        .agg(role=("role", "first"), time=("time", "mean"))
        .sort_values(["role", "time"], kind="stable")
    )
    mapping = pd.Series(np.arange(len(keys)), index=keys.index)
    points = points.copy()
    points["cluster"] = points["cluster"].map(mapping).astype(int)
    return points


def graph_to_dict(graph: FlowGraph) -> dict:
    """The graph as plain data: ``nodes`` (``weight`` is the share of all trajectories), ``edges`` and ``paths``
    (the node sequence of each trajectory)."""
    total = graph.n_trajectories
    nodes = [
        {
            "id": int(row.id),
            "lat": round(float(row.lat), 6),
            "lon": round(float(row.lon), 6),
            "time": round(float(row.time), 4),
            "role": row.role,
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
    paths = {str(traj_id): [int(node) for node in path] for traj_id, path in graph.paths.items()}
    return {"meta": {"trajectories": total}, "nodes": nodes, "edges": edges, "paths": paths}
