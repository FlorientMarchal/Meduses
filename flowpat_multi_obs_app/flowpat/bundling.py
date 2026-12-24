"""Trajectory bundling, then a ball-cover read-off of clusters from the bundled points.

Bundling moves the intermediate points of the trajectories towards the intermediate points of the same time
window that head the same way, so that trajectories following the same flow gather into bundles before they are
clustered. Each iteration:

1. attraction: every intermediate point moves up the Gaussian density (bandwidth ``bandwidth_km``) of the points of
   its time window heading in the same sector (the heading circle is cut in ``directions`` sectors). This is a
   mean-shift step, computed on a grid for speed;
2. spring: every point is pulled towards the midpoint of its neighbours along its trajectory;
3. anchor: every point is pulled back towards its original position.

The first and last point of each trajectory stay in place and attract no other point. No point ends further than
``max_shift_km`` from its original position. Bundling stops when the mean move falls under
``tolerance * bandwidth_km``.

Clusters are then read off the bundled points (``cover_clusters``): a density-ordered cover by balls of a given
radius, then clusters whose centroids are close merge (complete linkage, no chaining).

Distances are in km on a plane: longitude scaled by the cosine of the mean latitude.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial import cKDTree
from sklearn.cluster import AgglomerativeClustering

KM_PER_DEGREE = 111.2


@dataclass
class BundlingParams:
    bandwidth_km: float = 20.0  # reach of the attraction between trajectories
    max_shift_km: float = 40.0  # no point moves further than this from its original position
    anchor: float = 0.03  # pull back towards the original positions
    attraction: float = 0.5  # step factor of the attraction
    spring: float = 0.5  # pull towards the neighbours along the trajectory
    directions: int = 4  # heading sectors of 90 degrees: points only attract points of their own sector
    tolerance: float = 0.01  # stop when the mean move < tolerance * bandwidth_km
    max_iterations: int = 100


def to_plane(lon, lat, lat0: float) -> np.ndarray:
    """(x, y) in km: longitude scaled by the cosine of ``lat0`` (degrees)."""
    return np.column_stack([np.asarray(lon, float) * np.cos(np.radians(lat0)), np.asarray(lat, float)]) * KM_PER_DEGREE


def from_plane(xy: np.ndarray, lat0: float) -> tuple[np.ndarray, np.ndarray]:
    """(lon, lat) in degrees from ``to_plane`` coordinates."""
    return xy[:, 0] / KM_PER_DEGREE / np.cos(np.radians(lat0)), xy[:, 1] / KM_PER_DEGREE


def headings(trajectory: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """Unit heading of the points ``xy`` along their trajectory (central differences; forward or backward
    differences at the extremities). Points are sorted along each trajectory, ``trajectory`` holds their ids."""
    same_prev = np.r_[False, trajectory[1:] == trajectory[:-1]]
    same_next = np.r_[trajectory[1:] == trajectory[:-1], False]
    prev = np.where(same_prev, np.arange(len(trajectory)) - 1, np.arange(len(trajectory)))
    nxt = np.where(same_next, np.arange(len(trajectory)) + 1, np.arange(len(trajectory)))
    step = xy[nxt] - xy[prev]
    norm = np.linalg.norm(step, axis=1, keepdims=True)
    return step / np.maximum(norm, 1e-12)


def bundle_trajectories(xy: np.ndarray, window: np.ndarray, trajectory: np.ndarray, params: BundlingParams,
                        heading: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """Bundled positions (km) of points sorted along each trajectory.

    Points with the same ``window`` attract each other. ``trajectory`` holds the trajectory id of every point,
    ``heading`` its unit heading and ``weight`` how many identical copies it stands for."""
    h = params.bandwidth_km
    first = np.r_[True, trajectory[1:] != trajectory[:-1]]
    last = np.r_[trajectory[1:] != trajectory[:-1], True]
    inner = np.flatnonzero(~first & ~last)

    angle = np.arctan2(heading[inner, 1], heading[inner, 0]) + np.pi
    direction = np.floor(angle / (2 * np.pi) * params.directions).astype(int) % params.directions
    instant = np.unique(np.round(window[inner], 6), return_inverse=True)[1].ravel()
    order = np.argsort(instant, kind="stable")
    by_instant = np.split(order, np.flatnonzero(np.diff(instant[order])) + 1)  # positions in ``inner``
    cell = h / 3
    sigma = h / cell

    position = xy.copy()
    for _ in range(params.max_iterations if len(inner) else 0):
        shift = np.zeros_like(position)
        for members in by_instant:
            shift[inner[members]] = _attraction(position[inner[members]], direction[members], weight[inner[members]],
                                                params, cell, sigma)
        new = position + shift
        new[inner] += params.spring * (0.5 * (new[inner - 1] + new[inner + 1]) - new[inner])
        new[inner] += params.anchor * (xy[inner] - new[inner])
        offset = new[inner] - xy[inner]
        norm = np.linalg.norm(offset, axis=1, keepdims=True)
        new[inner] = xy[inner] + offset * np.minimum(1.0, params.max_shift_km / np.maximum(norm, 1e-12))
        move = float(np.average(np.linalg.norm(new[inner] - position[inner], axis=1), weights=weight[inner]))
        position = new
        if move < params.tolerance * h:
            break
    return position


def _attraction(p, direction, weight, params, cell, sigma):
    """Mean-shift moves of the simultaneous points ``p`` towards each other."""
    h = params.bandwidth_km
    lo = p.min(axis=0) - 3 * h
    shape = np.ceil((p.max(axis=0) + 3 * h - lo) / cell).astype(int) + 1
    ij = (p - lo) / cell  # fractional (x, y) cell coordinates
    cx, cy = np.rint(ij[:, 0]).astype(int), np.rint(ij[:, 1]).astype(int)
    grid = np.zeros((params.directions, shape[1], shape[0]))
    np.add.at(grid, (direction, cy, cx), weight)
    density = gaussian_filter(grid, sigma=(0, sigma, sigma), mode="constant")
    gy, gx = np.gradient(density, axis=(1, 2))
    coords = np.vstack([direction, ij[:, 1], ij[:, 0]])
    rho = np.maximum(map_coordinates(density, coords, order=1), 1e-12)
    move = params.attraction * np.column_stack(
        [map_coordinates(gx, coords, order=1) / rho, map_coordinates(gy, coords, order=1) / rho]
    ) * sigma**2 * cell
    norm = np.linalg.norm(move, axis=1, keepdims=True)
    return move * np.minimum(1.0, (h / 2) / np.maximum(norm, 1e-12))  # at most half a bandwidth per iteration


def _density(tree: cKDTree, p: np.ndarray, w: np.ndarray, radius_km: float, budget: int = 4_000_000) -> np.ndarray:
    """Weight within ``radius_km`` of each point, its own included: same values as summing over ``query_pairs`` (checked
    byte for byte on merged graphs), without holding every pair in memory at once. The points are processed in blocks of
    about ``budget`` neighbour pairs. Slower (about 1.2 to 2 times), but needs 2 to 5 times less memory on dense zones."""
    counts = tree.query_ball_point(p, radius_km, return_length=True)
    density = np.empty(len(p))
    ends = np.cumsum(counts)
    start = 0
    while start < len(p):
        stop = int(np.searchsorted(ends, (ends[start - 1] if start else 0) + budget, side="right"))
        stop = min(max(stop, start + 1), len(p))
        pairs = cKDTree(p[start:stop]).sparse_distance_matrix(tree, radius_km, output_type="ndarray")
        density[start:stop] = np.bincount(pairs["i"], w[pairs["j"]], stop - start)
        start = stop
    return density


def cover_clusters(xy: np.ndarray, partition: np.ndarray, radius_km: float, merge_km: float, weight: np.ndarray) -> np.ndarray:
    """Cluster labels of the points ``xy`` (km) inside each partition.

    1. Density-ordered ball cover: points are visited by decreasing density (the weight within ``radius_km``, the
       point's own included); a point no earlier centre covers becomes a centre and covers the points within
       ``radius_km``; every point then joins its nearest centre.
    2. Clusters whose centroids are within ``merge_km`` merge (complete linkage).

    ``weight`` counts how many identical copies each point stands for. Labels are 0, 1, 2, ..."""
    labels = np.empty(len(xy), dtype=int)
    next_id = 0
    order = np.argsort(partition, kind="stable")
    for members in np.split(order, np.flatnonzero(np.diff(partition[order])) + 1) if len(partition) else []:
        p, w = xy[members], weight[members]
        tree = cKDTree(p)
        if os.environ.get("FLOWPAT_LOW_MEMORY") == "1":  # fusions trop lourdes pour la mémoire : même résultat, moins de mémoire
            density = _density(tree, p, w, radius_km)
        else:
            pairs = tree.query_pairs(radius_km, output_type="ndarray")
            density = w + np.bincount(pairs[:, 0], w[pairs[:, 1]], len(p)) + np.bincount(pairs[:, 1], w[pairs[:, 0]], len(p))
        covered = np.zeros(len(p), dtype=bool)
        centres = []
        for i in np.lexsort((np.arange(len(p)), -density)):  # ties: input order, so labels are deterministic
            if not covered[i]:
                centres.append(i)
                covered[tree.query_ball_point(p[i], radius_km)] = True
        sub = cKDTree(p[centres]).query(p)[1]
        if len(centres) > 1:
            size = np.bincount(sub, weights=w)
            centroids = np.column_stack([np.bincount(sub, weights=w * p[:, k]) / size for k in range(p.shape[1])])
            merged = AgglomerativeClustering(n_clusters=None, distance_threshold=merge_km,
                                             linkage="complete").fit_predict(centroids)
            sub = merged[sub]
        sub = np.unique(sub, return_inverse=True)[1].ravel()
        labels[members] = sub + next_id
        next_id += int(sub.max()) + 1
    return labels
