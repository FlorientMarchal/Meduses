"""Clustering of trajectory points.

Trajectories are first bundled (force-based, see ``bundling.py``), then clusters are
read off the bundled points inside each time window of ``time_window`` time units: a
cover by balls of radius ``readoff_km`` (h/2 by default), then clusters whose centroids
are within ``merge_km`` (h by default) merge, complete linkage.
The bundled positions replace the original ones. Points are first inserted along
the bundled trajectories (``densify_km``, h/4 by default), so that a fast trajectory
sampled on both sides of a cluster still crosses it. With ``merge_dt``, clusters that a
window boundary split merge again. Points are clustered on their heading too
(``heading_km``, h by default; that of the original trajectories, which bundling also
uses), so flows crossing or running against each other keep apart even when time
does not separate them. h is the bundling bandwidth.

Identical trajectories (same category, and the same positions at the same times, point by point) share a
``duplicate_group``: only one of them is bundled and clustered, counting for all of them (it attracts as much
as its copies together, and they all count in cluster centres), and its copies get its results.

Every point gets a role: ``extremity`` (the first or last point of its
trajectory) or ``intermediate``. Only intermediate points are bundled and
clustered; extremities stay in place and are only grouped with the extremities
of the same kind at the same position (one node per place where trajectories
start, and one per place where they end), so where trajectories start and end is
never aggregated. Intermediate points are also only clustered within the same
category and time window.
"""

from __future__ import annotations

import time as clock
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from .bundling import BundlingParams, bundle_trajectories, cover_clusters, from_plane, headings, to_plane

EXTREMITY, INTERMEDIATE = "extremity", "intermediate"


@dataclass
class ClusteringParams:
    time_window: float | None = None  # points are clustered within windows this long (time units)
    densify_km: float | None = None  # points are inserted along the bundled trajectories so that successive
    # points are at most this far apart, and fast trajectories cannot jump over a cluster (default: h/4; 0: off)
    merge_mode: str = "pairs"  # merge_dt candidates: "pairs" (any two clusters, reachability check), "edges" (only
    # clusters a trajectory goes directly between, reachability check) or "local" (edges u -> v, contracted only when
    # u has a single successor or v a single predecessor: no other path joins them, so no cycle, no search)
    sliding: float = 0.0  # > 0: the read-off uses time as a coordinate (time * h / (sliding * time_window)) instead
    # of disjoint windows: points are grouped when close in space-time, wherever window boundaries fall (no merge_dt)
    merge_dt: float | None = None  # clusters of different windows merge too, when their centres are within
    # merge_km and their mean times within merge_dt, unless that creates a cycle (default: windows never merge)
    heading_km: float | None = None  # intermediate points are clustered on (x, y, heading_km * unit heading),
    # so points heading in opposite directions are 2 * heading_km apart (default: h; 0: position only)
    readoff_km: float | None = None  # clusters are read off the bundled points by a density-ordered cover with
    # balls of this radius (default: h/2)...
    merge_km: float | None = None  # ...then clusters whose centroids are within this distance merge, complete
    # linkage, inside a window and across windows (with merge_dt) (default: h)
    bundling: BundlingParams = field(default_factory=BundlingParams)


def assign_roles(points: pd.DataFrame) -> pd.Series:
    """Role of each point; ``points`` must be sorted along each trajectory."""
    by_traj = points.groupby("traj_id", sort=False)
    extremity = (by_traj.cumcount() == 0) | (by_traj.cumcount(ascending=False) == 0)
    return pd.Series(np.where(extremity, EXTREMITY, INTERMEDIATE), index=points.index, name="role")


def _with_extremities(points: pd.DataFrame, intermediate: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """Cluster labels of all ``points``: ``labels`` for the intermediate ones, and one cluster per category,
    position and kind (first or last point) for the extremities. ``points`` are sorted along each trajectory."""
    last = (points.groupby("traj_id", sort=False).cumcount(ascending=False) == 0).to_numpy()
    extremities = pd.DataFrame(
        {"category": points["category"].to_numpy(), "last": last, "lon": points["lon"].to_numpy(), "lat": points["lat"].to_numpy()}
    )[~intermediate]
    full = np.empty(len(points), dtype=int)
    full[intermediate] = labels
    full[~intermediate] = (labels.max() + 1 if len(labels) else 0) + extremities.groupby(list(extremities.columns), sort=True).ngroup().to_numpy()
    return full


def cluster_points(points: pd.DataFrame, params: ClusteringParams) -> tuple[pd.DataFrame, dict]:
    """Bundle the trajectories, then read clusters off the bundled points (ball cover, then merges).

    Adds ``role``, ``duplicate_group``, ``time_slice`` and ``cluster`` columns to ``points`` and returns them with the
    clustering log, whose ``seconds`` holds the duration of bundling and of clustering. ``lon`` and ``lat`` are replaced by the bundled positions, so graph nodes sit
    at the mean bundled position of their points. With ``densify_km``, the points inserted along
    the bundled trajectories are returned too, flagged ``inserted``.
    """
    points = points.sort_values(["traj_id", "time"], kind="stable")  # the index is kept: it identifies the points
    points["role"] = assign_roles(points)
    lat0 = float(points["lat"].mean())
    # identical trajectories: one goes on (the first of its group), standing for its copies, which get its results
    points["duplicate_group"] = duplicate_groups(points)
    next_label = points.index.max() + 1  # of the points inserted by densification
    group_of = points.drop_duplicates("traj_id").set_index("traj_id")["duplicate_group"]
    copies_per_group = group_of.value_counts()
    kept = points["traj_id"].isin(group_of.index[~group_of.duplicated()])
    copies = points[~kept]
    points = points[kept].copy()
    time = points["time"].to_numpy(dtype=float)
    # the time windows of width time_window (omega), within which points are bundled and clustered
    window = np.floor((time - time.min()) / params.time_window + 1e-9).astype(int) if params.time_window \
        else np.zeros(len(time), dtype=int)

    xy = to_plane(points["lon"], points["lat"], lat0)
    # headings of the original trajectories, computed once: bundling attracts points heading the same way, and
    # with heading_km, clustering separates them
    heading = headings(points["traj_id"].to_numpy(), xy)
    start = clock.perf_counter()
    multiplicity = points["duplicate_group"].map(copies_per_group).to_numpy(dtype=float)
    # the gaussian and sliding time kernels weigh the attraction by the time difference instead of the windows
    in_time = params.bundling.time_kernel != "window" and bool(params.time_window)
    position, log = bundle_trajectories(xy, time if in_time else window, points["traj_id"].to_numpy(),
                                        params.bundling, heading, multiplicity,
                                        omega=params.time_window if in_time else None, lat0=lat0)
    bundled = clock.perf_counter()
    points["inserted"] = False
    h = params.bundling.bandwidth_km
    densify_km = h / 4 if params.densify_km is None else params.densify_km
    heading_km = h if params.heading_km is None else params.heading_km
    if densify_km:
        points, position, time, heading = _densify(points, position, time, heading, densify_km,
                                                   first_label=next_label)
        points["duplicate_group"] = points["traj_id"].map(group_of)  # inserted points too
        multiplicity = points["duplicate_group"].map(copies_per_group).to_numpy(dtype=float)
        log.update(inserted_points=int(points["inserted"].sum()))
    if params.time_window:
        points["time_slice"] = np.floor((time - time.min()) / params.time_window + 1e-9).astype(int)
    else:
        points["time_slice"] = 0
    # only the intermediate points are clustered; the extremities stay where they are
    intermediate = points["role"].to_numpy() == INTERMEDIATE
    traj = points["traj_id"].to_numpy()
    features = position[intermediate]
    if heading_km:
        features = np.column_stack([features, heading_km * heading[intermediate]])
    inner = points[intermediate]
    sliding = params.sliding > 0 and bool(params.time_window)
    if sliding:  # sliding * omega in time counts as h in space
        features = np.column_stack([features, time[intermediate] * h / (params.sliding * params.time_window)])
    partition = inner.groupby(["category"] if sliding else ["category", "time_slice"], sort=True).ngroup().to_numpy()
    radius = h / 2 if params.readoff_km is None else params.readoff_km
    merge_km = h if params.merge_km is None else params.merge_km
    labels = cover_clusters(features, partition, radius, merge_km, multiplicity[intermediate])
    if params.merge_dt is not None and not sliding:
        group = inner.groupby("category", sort=True).ngroup().to_numpy()
        labels, merges = _merge_across_windows(traj[intermediate], features, time[intermediate], group, labels, merge_km,
                                               params.merge_dt, multiplicity[intermediate], params.merge_mode)
        log.update(window_merges=merges)
    points["lon"], points["lat"] = from_plane(position, lat0)
    points["cluster"] = -1
    points.loc[intermediate, "cluster"] = labels
    points = _with_copies(points, copies)
    intermediate = points["role"].to_numpy() == INTERMEDIATE
    points["cluster"] = _with_extremities(points, intermediate, points["cluster"].to_numpy()[intermediate])
    log.update(partitions=int(partition.max()) + 1 if len(partition) else 0,
               duplicated_trajectories=len(group_of) - len(copies_per_group))
    # densification, the read-off and merges count as clustering
    log.update(seconds={"bundling": bundled - start, "clustering": clock.perf_counter() - bundled})
    return points, log


def duplicate_groups(points: pd.DataFrame) -> pd.Series:
    """Id of the group of identical trajectories (same category, and the same positions at the same times, point
    by point) of every point; ``points`` are sorted along each trajectory."""
    row = pd.util.hash_pandas_object(points[["category", "lon", "lat", "time"]], index=False).to_numpy()
    signature = pd.Series(row, index=points.index).groupby(points["traj_id"], sort=False).agg(tuple)
    group = pd.Series(pd.factorize(signature)[0], index=signature.index)
    return points["traj_id"].map(group).rename("duplicate_group")


def _with_copies(points: pd.DataFrame, copies: pd.DataFrame) -> pd.DataFrame:
    """``points`` (the trajectories kept, results included) and the ``copies`` (the original points of the other
    trajectories of their duplicate group, sorted along each trajectory), each copy with the results of the kept
    trajectory of its group: positions, roles, time slices and clusters of its points, and the points inserted by
    densification (new index labels). Identical trajectories have the same points, so the original points of a
    copy and of its kept trajectory match one to one. Rows are sorted along each trajectory."""
    if copies.empty:
        return points
    traj = points["traj_id"].to_numpy()
    starts = np.flatnonzero(np.r_[True, traj[1:] != traj[:-1]])  # kept trajectories are contiguous
    lengths = np.diff(np.r_[starts, len(traj)])
    block = pd.Series(np.arange(len(starts)), index=points["duplicate_group"].to_numpy()[starts])
    copy_traj = copies["traj_id"].drop_duplicates()
    which = block[copies.loc[copy_traj.index, "duplicate_group"].to_numpy()].to_numpy()  # kept trajectory of each copy
    n = lengths[which]
    rows = np.repeat(starts[which] - np.r_[0, np.cumsum(n)[:-1]], n) + np.arange(n.sum())
    out = points.iloc[rows].copy()
    out["traj_id"] = np.repeat(copy_traj.to_numpy(), n)
    original = ~out["inserted"].to_numpy()
    # the copies' own input columns on their original points; inserted points get new index labels
    own = [c for c in copies.columns if c not in ("lon", "lat", "role", "inserted", "time_slice", "cluster")]
    values = out[own].to_numpy(dtype=object)
    values[original] = copies[own].to_numpy(dtype=object)
    index = np.empty(len(out), dtype=np.int64)
    index[original] = copies.index.to_numpy()
    index[~original] = max(points.index.max(), copies.index.max()) + 1 + np.arange((~original).sum())
    out = out.set_axis(pd.Index(index), axis=0)
    for k, c in enumerate(own):
        out[c] = pd.Series(values[:, k], index=out.index).astype(points[c].dtype)
    return pd.concat([points, out]).sort_values(["traj_id", "time"], kind="stable")


def _merge_across_windows(traj, position, time, group, labels, merge_km, merge_dt, weight=None,
                          mode: str = "pairs") -> tuple[np.ndarray, int]:
    """Merge the clusters that a window boundary split, and return the new labels with the number of merges.

    Candidates are clusters of several points of the same ``group`` (category) whose centres
    are within ``merge_km`` and mean times within ``merge_dt``, merged closest first. A merge keeps all
    the merged centres pairwise within both limits (complete linkage, no chaining), and is refused if it
    would create a cycle in the graph of the clusters visited by the trajectories: a place revisited
    after a loop keeps its two clusters. Points are sorted along each trajectory. ``weight`` counts how many
    identical copies each point stands for (default: 1).
    """
    ids, node = np.unique(labels, return_inverse=True)
    # the cluster graph, its cycles (inside windows) contracted as build_graph will do
    step = (traj[1:] == traj[:-1]) & (node[1:] != node[:-1])
    adjacency = coo_matrix((np.ones(step.sum()), (node[:-1][step], node[1:][step])), shape=(len(ids), len(ids)))
    n, component = connected_components(adjacency, directed=True, connection="strong")
    node = component[node]
    step = (traj[1:] == traj[:-1]) & (node[1:] != node[:-1])
    successors = [set() for _ in range(n)]
    predecessors = [set() for _ in range(n)]
    edges = set(zip(node[:-1][step], node[1:][step]))
    for a, b in edges:
        successors[a].add(b)
        predecessors[b].add(a)
    weight = np.ones(len(node)) if weight is None else weight
    size = np.bincount(node, weights=weight, minlength=n)
    centre = _centroids(position, node, weight)
    mean_time = np.bincount(node, weights=weight * time, minlength=n) / size
    node_group = np.empty(n, dtype=group.dtype)
    node_group[node] = group

    candidates = []
    if mode == "pairs":
        for g in np.unique(node_group):
            members = np.flatnonzero((node_group == g) & (size > 1))
            for i, j in cKDTree(centre[members]).query_pairs(merge_km, output_type="ndarray"):
                a, b = members[i], members[j]
                if abs(mean_time[a] - mean_time[b]) <= merge_dt:
                    candidates.append((float(np.linalg.norm(centre[a] - centre[b])), a, b))
    elif mode in ("edges", "local"):
        for a, b in edges:
            d = float(np.linalg.norm(centre[a] - centre[b]))
            if (node_group[a] == node_group[b] and size[a] > 1 and size[b] > 1 and d <= merge_km
                    and abs(mean_time[a] - mean_time[b]) <= merge_dt):
                candidates.append((d, a, b))
    else:
        raise ValueError(f"unknown merge mode {mode!r} (pairs, edges or local)")

    parent = np.arange(n)
    merged_nodes = {a: [a] for a in range(n)}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def reaches(sources, targets) -> bool:  # depth-first search over the merged nodes
        seen, stack = set(), list(sources)
        while stack:
            a = find(stack.pop())
            if a in targets:
                return True
            if a not in seen:
                seen.add(a)
                stack.extend(successors[a])
        return False

    merges = 0
    for _, a, b in sorted(candidates):
        a, b = find(a), find(b)
        if a == b:
            continue
        u, v = merged_nodes[a], merged_nodes[b]
        if (np.linalg.norm(centre[u][:, None] - centre[v][None], axis=2).max() > merge_km
                or np.abs(mean_time[u][:, None] - mean_time[v][None]).max() > merge_dt):
            continue
        if mode == "local":
            # contracting p -> q creates no cycle when it is the only path from p to q: p has no other successor, or
            # q no other predecessor
            def only_path(p, q):
                after = {find(x) for x in successors[p]} - {p}
                before = {find(x) for x in predecessors[q]} - {q}
                return q in after and (after == {q} or before == {p})
            if not (only_path(a, b) or only_path(b, a)):
                continue
        else:
            out = {find(s) for s in successors[a] | successors[b]} - {a, b}
            if reaches(out, {a, b}):
                continue
        parent[b] = a
        merged_nodes[a] = u + v
        successors[a] |= successors[b]
        predecessors[a] |= predecessors[b]
        merges += 1
    return np.array([find(a) for a in range(n)])[node], merges


def _densify(points: pd.DataFrame, position: np.ndarray, time: np.ndarray, heading: np.ndarray, max_km: float,
             first_label: int | None = None):
    """Insert intermediate points, evenly spaced, between successive points of a trajectory more than
    ``max_km`` apart. ``points`` are sorted along each trajectory; inserted points get new index labels
    (from ``first_label``, by default after the existing ones), interpolated positions, times and headings (normalized), and the intermediate role."""
    first_label = points.index.max() + 1 if first_label is None else first_label
    same = points["traj_id"].to_numpy()[1:] == points["traj_id"].to_numpy()[:-1]
    step = np.linalg.norm(np.diff(position, axis=0), axis=1)
    extra = np.where(same, np.ceil(step / max_km).astype(int) - 1, 0).clip(0)
    if not extra.any():
        return points, position, time, heading
    segment = np.repeat(np.arange(len(extra)), extra)  # each inserted point lies after point `segment`
    fraction = (np.arange(len(segment)) - np.repeat(np.cumsum(extra) - extra, extra) + 1) / np.repeat(extra + 1, extra)
    lerp = lambda v: v[segment] + fraction.reshape(-1, *[1] * (v.ndim - 1)) * (v[segment + 1] - v[segment])
    original_time = points["time"].to_numpy(dtype=float)
    inserted = pd.DataFrame(
        {"traj_id": points["traj_id"].to_numpy()[segment], "category": points["category"].to_numpy()[segment],
         "time": lerp(original_time), "role": INTERMEDIATE, "inserted": True},
        index=pd.RangeIndex(first_label, first_label + len(segment)),
    )
    # stable order: each inserted point right after the point it follows
    order = np.argsort(np.concatenate([np.arange(len(points)), segment + 0.5]), kind="stable")
    points = pd.concat([points, inserted]).iloc[order]
    between = lerp(heading)
    between /= np.maximum(np.linalg.norm(between, axis=1, keepdims=True), 1e-12)
    return (points, np.concatenate([position, lerp(position)])[order], np.concatenate([time, lerp(time)])[order],
            np.concatenate([heading, between])[order])


def _centroids(coords: np.ndarray, labels: np.ndarray, weight: np.ndarray) -> np.ndarray:
    counts = np.bincount(labels, weights=weight)
    return np.column_stack(
        [np.bincount(labels, weights=weight * coords[:, i]) / counts for i in range(coords.shape[1])]
    )
