"""Clustering of trajectory points.

Trajectories are first bundled (``bundling.py``), then clusters are read off the bundled points inside each time
window of ``time_window`` days: a cover by balls of radius h/2, then clusters whose centroids are within h merge
(h is the bundling bandwidth). Points are first inserted along the bundled trajectories (every h/4 km), so that a
fast trajectory sampled on both sides of a cluster still crosses it. Clusters that a window boundary split merge
again when their times are within ``merge_dt``. Points are clustered on their heading too, so flows crossing or
running against each other keep apart.

Identical trajectories (the same positions at the same times, point by point) share a ``duplicate_group``: only one
of them is bundled and clustered, counting for all of them, and its copies get its results.

Every point gets a role: ``extremity`` (the first or last point of its trajectory) or ``intermediate``. Only
intermediate points are bundled and clustered; extremities stay in place and are only grouped with the extremities
of the same kind at the same position (one node per place where trajectories start, and one per place where they
end).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from .bundling import BundlingParams, bundle_trajectories, cover_clusters, from_plane, headings, to_plane

EXTREMITY, INTERMEDIATE = "extremity", "intermediate"


def cluster_points(points: pd.DataFrame, time_window: float, merge_dt: float, bundling: BundlingParams) -> pd.DataFrame:
    """Bundle the trajectories, then read clusters off the bundled points.

    ``points`` has the columns ``traj_id, time, lat, lon``. Adds ``role``, ``duplicate_group``, ``time_slice`` and
    ``cluster``; ``lon`` and ``lat`` are replaced by the bundled positions, and the points inserted along the
    trajectories are flagged ``inserted``."""
    h = bundling.bandwidth_km
    points = points.sort_values(["traj_id", "time"], kind="stable")  # the index is kept: it identifies the points
    points["role"] = assign_roles(points)
    lat0 = float(points["lat"].mean())

    # identical trajectories: the first of each group goes on, standing for its copies
    points["duplicate_group"] = duplicate_groups(points)
    next_label = points.index.max() + 1  # of the points inserted below
    group_of = points.drop_duplicates("traj_id").set_index("traj_id")["duplicate_group"]
    copies_per_group = group_of.value_counts()
    kept = points["traj_id"].isin(group_of.index[~group_of.duplicated()])
    copies = points[~kept]
    points = points[kept].copy()

    time = points["time"].to_numpy(dtype=float)
    window = np.floor((time - time.min()) / time_window + 1e-9).astype(int)
    xy = to_plane(points["lon"], points["lat"], lat0)
    heading = headings(points["traj_id"].to_numpy(), xy)
    multiplicity = points["duplicate_group"].map(copies_per_group).to_numpy(dtype=float)
    position = bundle_trajectories(xy, window, points["traj_id"].to_numpy(), bundling, heading, multiplicity)

    points["inserted"] = False
    points, position, time, heading = _densify(points, position, time, heading, h / 4, first_label=next_label)
    points["duplicate_group"] = points["traj_id"].map(group_of)  # inserted points too
    multiplicity = points["duplicate_group"].map(copies_per_group).to_numpy(dtype=float)
    points["time_slice"] = np.floor((time - time.min()) / time_window + 1e-9).astype(int)

    # only the intermediate points are clustered, on (x, y, h * heading), one time slice at a time
    intermediate = points["role"].to_numpy() == INTERMEDIATE
    traj = points["traj_id"].to_numpy()
    features = np.column_stack([position[intermediate], h * heading[intermediate]])
    partition = pd.factorize(points.loc[intermediate, "time_slice"], sort=True)[0]
    labels = cover_clusters(features, partition, h / 2, h, multiplicity[intermediate])
    labels = _merge_across_windows(traj[intermediate], features, time[intermediate], labels, h, merge_dt,
                                   multiplicity[intermediate])

    points["lon"], points["lat"] = from_plane(position, lat0)
    points["cluster"] = -1
    points.loc[intermediate, "cluster"] = labels
    points = _with_copies(points, copies)
    intermediate = points["role"].to_numpy() == INTERMEDIATE
    points["cluster"] = _with_extremities(points, intermediate, points["cluster"].to_numpy()[intermediate])
    return points


def assign_roles(points: pd.DataFrame) -> pd.Series:
    """Role of each point; ``points`` must be sorted along each trajectory."""
    by_traj = points.groupby("traj_id", sort=False)
    extremity = (by_traj.cumcount() == 0) | (by_traj.cumcount(ascending=False) == 0)
    return pd.Series(np.where(extremity, EXTREMITY, INTERMEDIATE), index=points.index, name="role")


def duplicate_groups(points: pd.DataFrame) -> pd.Series:
    """Id of the group of identical trajectories of every point; ``points`` are sorted along each trajectory."""
    row = pd.util.hash_pandas_object(points[["lon", "lat", "time"]], index=False).to_numpy()
    signature = pd.Series(row, index=points.index).groupby(points["traj_id"], sort=False).agg(tuple)
    group = pd.Series(pd.factorize(signature)[0], index=signature.index)
    return points["traj_id"].map(group).rename("duplicate_group")


def _with_extremities(points: pd.DataFrame, intermediate: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """Cluster labels of all ``points``: ``labels`` for the intermediate ones, and one cluster per position and kind
    (first or last point) for the extremities. ``points`` are sorted along each trajectory."""
    last = (points.groupby("traj_id", sort=False).cumcount(ascending=False) == 0).to_numpy()
    extremities = pd.DataFrame({"last": last, "lon": points["lon"].to_numpy(), "lat": points["lat"].to_numpy()})[~intermediate]
    full = np.empty(len(points), dtype=int)
    full[intermediate] = labels
    full[~intermediate] = (labels.max() + 1 if len(labels) else 0) + extremities.groupby(list(extremities.columns), sort=True).ngroup().to_numpy()
    return full


def _with_copies(points: pd.DataFrame, copies: pd.DataFrame) -> pd.DataFrame:
    """``points`` (the trajectories kept, results included) and the ``copies`` (the original points of the other
    trajectories of their duplicate group, sorted along each trajectory), each copy with the results of the kept
    trajectory of its group: positions, roles, time slices and clusters of its points, and the points inserted by
    densification (new index labels). Rows are sorted along each trajectory."""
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


def _merge_across_windows(traj, position, time, labels, merge_km, merge_dt, weight) -> np.ndarray:
    """Merge the clusters that a window boundary split, and return the new labels.

    Candidates are clusters of several points whose centres are within ``merge_km`` and mean times within
    ``merge_dt``, merged closest first. A merge keeps all the merged centres pairwise within both limits (complete
    linkage, no chaining), and is refused if it would create a cycle in the graph of the clusters visited by the
    trajectories. Points are sorted along each trajectory. ``weight`` counts how many identical copies each point
    stands for."""
    ids, node = np.unique(labels, return_inverse=True)
    # the cluster graph, its cycles (inside windows) contracted as build_graph will do
    step = (traj[1:] == traj[:-1]) & (node[1:] != node[:-1])
    adjacency = coo_matrix((np.ones(step.sum()), (node[:-1][step], node[1:][step])), shape=(len(ids), len(ids)))
    n, component = connected_components(adjacency, directed=True, connection="strong")
    node = component[node]
    step = (traj[1:] == traj[:-1]) & (node[1:] != node[:-1])
    successors = [set() for _ in range(n)]
    for a, b in set(zip(node[:-1][step], node[1:][step])):
        successors[a].add(b)
    size = np.bincount(node, weights=weight, minlength=n)
    centre = _centroids(position, node, weight)
    mean_time = np.bincount(node, weights=weight * time, minlength=n) / size

    candidates = []
    members = np.flatnonzero(size > 1)
    for i, j in cKDTree(centre[members]).query_pairs(merge_km, output_type="ndarray"):
        a, b = members[i], members[j]
        if abs(mean_time[a] - mean_time[b]) <= merge_dt:
            candidates.append((float(np.linalg.norm(centre[a] - centre[b])), a, b))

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

    for _, a, b in sorted(candidates):
        a, b = find(a), find(b)
        if a == b:
            continue
        u, v = merged_nodes[a], merged_nodes[b]
        if (np.linalg.norm(centre[u][:, None] - centre[v][None], axis=2).max() > merge_km
                or np.abs(mean_time[u][:, None] - mean_time[v][None]).max() > merge_dt):
            continue
        out = {find(s) for s in successors[a] | successors[b]} - {a, b}
        if reaches(out, {a, b}):
            continue
        parent[b] = a
        merged_nodes[a] = u + v
        successors[a] |= successors[b]
    return np.array([find(a) for a in range(n)])[node]


def _densify(points: pd.DataFrame, position: np.ndarray, time: np.ndarray, heading: np.ndarray, max_km: float,
             first_label: int):
    """Insert intermediate points, evenly spaced, between successive points of a trajectory more than ``max_km``
    apart. ``points`` are sorted along each trajectory; inserted points get new index labels (from
    ``first_label``), interpolated positions, times and headings (normalized), and the intermediate role."""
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
        {"traj_id": points["traj_id"].to_numpy()[segment], "time": lerp(original_time), "role": INTERMEDIATE,
         "inserted": True},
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
