"""Force-based trajectory bundling, then a ball-cover read-off of clusters from the bundled points.

Bundling moves the intermediate points of the trajectories towards the
intermediate points of the same time window that head in a compatible direction, so that trajectories following the same flow gather into
bundles before they are clustered. Each iteration:

1. attraction: every intermediate point moves up the Gaussian density (bandwidth
   ``bandwidth_km``) of the intermediate points of the same time window heading in a
   compatible direction (in the same of ``directions`` heading sectors). This is a
   mean-shift step, i.e. the sum of the Gaussian pulls of the other points, computed
   on a grid for speed;
2. spring: every intermediate point is pulled towards the midpoint of its
   neighbours along its trajectory;
3. anchor: every intermediate point is pulled back towards its original
   position, so that bundling reaches an equilibrium between attraction and
   faithfulness.

The extremities of each trajectory (its first and last points: the observation
and the origin, for back-tracked trajectories) are left out: they stay in place
and attract no other point. Where trajectories start and end is data; the spring
still pulls the bundles out towards them.
With ``max_shift_km`` (40 km by default; None: no limit), no point ends further than that from its original
position: otherwise a small group of trajectories next to a large one can be
pulled onto it, since the mean-shift steps are normalised by the local density.
Bundling stops when the mean move falls under ``tolerance * bandwidth_km``.

Clusters are then read off the bundled positions of the intermediate points,
separately inside each partition given by the caller (``cover_clusters``): a
density-ordered cover by balls of radius ``radius_km`` (h/2 in the pipeline), then
clusters whose centroids are within ``merge_km`` (h) merge (complete linkage: merged
clusters stay compact, no chaining).

Distances are in km on a plane: longitude scaled by the cosine of the mean
latitude.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates, uniform_filter1d
from scipy.spatial import cKDTree
from sklearn.cluster import AgglomerativeClustering

from .land import to_sea

KM_PER_DEGREE = 111.2


@dataclass
class BundlingParams:
    bandwidth_km: float = 20.0  # reach of the attraction between trajectories
    anchor: float = 0.03  # alpha: pull back towards the original positions (lower: tighter bundles, more distortion;
    # 0.03 since 2026-11-16, was 0.01, which moved Pelagia points up to ~200 km)
    attraction: float = 0.5  # step factor of the attraction (mean-shift step)
    spring: float = 0.5  # pull towards the neighbours along the trajectory
    directions: int = 4  # heading sectors of 90 degrees: points only attract points of their own sector
    tolerance: float = 0.01  # stop when the mean move < tolerance * bandwidth_km
    max_iterations: int = 100
    max_shift_km: float | None = 40.0  # no point moves further than this from its original position (None: no
    # limit; 40 km = 2 h with the default bandwidth, since 2026-11-16, was None)
    # time weighting of the attraction (study, 2026-11-09): "window" (points attract only within the same disjoint
    # window of width omega), "gaussian" (every point attracts, weighted by a Gaussian of the time difference, of
    # standard deviation time_sigma * omega) or "sliding" (points within omega/2 of each point's own time attract)
    time_kernel: str = "window"
    time_sigma: float = 12 ** -0.5  # Gaussian kernel: sigma_t / omega (default: the spread of a window of width omega)
    # heading weighting: "sectors" (points attract only within their own of `directions` sectors) or "smooth"
    # (circular Gaussian of the heading difference, with the spread of one sector)
    heading_kernel: str = "sectors"
    # land barrier (app copy): a point never moves onto land (flowpat/land.py mask); needs lat0 (see bundle_trajectories)
    avoid_land: bool = False


HEADING_BINS = 16  # heading bins of the smooth heading kernel (22.5 degrees)
TIME_BINS_PER_WINDOW = 8  # time bins per omega of the gaussian and sliding time kernels
CHUNK_BINS = 32  # time bins whose density is computed together (plus the kernel's reach on both sides)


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


def bundle_trajectories(xy: np.ndarray, time: np.ndarray, trajectory: np.ndarray, params: BundlingParams,
                        heading: np.ndarray | None = None, weight: np.ndarray | None = None,
                        omega: float | None = None, lat0: float | None = None) -> tuple[np.ndarray, dict]:
    """Bundled positions (km) of points sorted along each trajectory, with the bundling log.

    With the "window" time kernel (default), points with the same ``time`` attract each other: ``time`` holds the
    time window of every point (or its timestamp, for points attracted only by simultaneous ones). With the
    "gaussian" and "sliding" time kernels, ``time`` holds the timestamps and ``omega`` the window width.
    ``trajectory`` holds the trajectory id of every point. The first and last point
    of each trajectory (its extremities) stay in place and attract no other point.
    ``heading`` holds the unit heading of every point (default: ``headings`` of ``xy``). ``weight`` counts how
    many identical copies each point stands for (default: 1): a point attracts as much as its copies together.
    With ``params.avoid_land`` (and ``lat0``, the latitude of the plane, see ``to_plane``), a point whose move would put
    it on land is moved to the nearest sea cell (land mask of 0.02 degrees, ``flowpat/land.py``) after every iteration: the
    bundles follow the coast instead of cutting across it. The shift limit applies before this, so a point can end up to
    a few km further than ``max_shift_km``.
    """
    h = params.bandwidth_km
    if params.time_kernel not in ("window", "gaussian", "sliding"):
        raise ValueError(f"unknown time kernel {params.time_kernel!r} (window, gaussian or sliding)")
    if params.heading_kernel not in ("sectors", "smooth"):
        raise ValueError(f"unknown heading kernel {params.heading_kernel!r} (sectors or smooth)")
    windowed = params.time_kernel == "window"
    if not windowed and not omega:
        raise ValueError("the gaussian and sliding time kernels need omega")
    first = np.r_[True, trajectory[1:] != trajectory[:-1]]
    last = np.r_[trajectory[1:] != trajectory[:-1], True]
    inner = np.flatnonzero(~first & ~last)
    max_shift = params.max_shift_km
    if heading is None:
        heading = headings(trajectory, xy)
    weight = np.ones(len(xy)) if weight is None else np.asarray(weight, float)
    smooth_heading = params.heading_kernel == "smooth"
    n_headings = HEADING_BINS if smooth_heading else params.directions
    # a circular Gaussian with the spread of one sector (360 / directions degrees), in heading bins
    heading_sigma = n_headings / (params.directions * 12 ** 0.5) if smooth_heading else 0.0
    angle = np.arctan2(heading[inner, 1], heading[inner, 0]) + np.pi
    direction = np.floor(angle / (2 * np.pi) * n_headings).astype(int) % n_headings
    if windowed:
        instant = np.unique(np.round(time[inner], 6), return_inverse=True)[1].ravel()
        order = np.argsort(instant, kind="stable")
        by_instant = np.split(order, np.flatnonzero(np.diff(instant[order])) + 1)  # positions in ``inner``
    else:
        t_inner = np.asarray(time, float)[inner]
        t_coord = (t_inner - t_inner.min()) / omega * TIME_BINS_PER_WINDOW if len(inner) else t_inner
    cell = h / 3
    sigma = h / cell

    position = xy.copy()
    moves = []
    blocked_total = 0
    for _ in range(params.max_iterations if len(inner) else 0):
        shift = np.zeros_like(position)
        if not windowed:
            shift[inner] = _attraction_in_time(position[inner], direction, t_coord, weight[inner], params, cell,
                                               sigma, n_headings, heading_sigma)
        for members in by_instant if windowed else []:
            p, w = position[inner[members]], weight[inner[members]]
            if smooth_heading:
                zero = np.zeros(len(members), dtype=int)
                shift[inner[members]] = _block_moves(p, direction[members], zero, w, p, direction[members], zero, 1,
                                                     n_headings, heading_sigma, None, params, cell, sigma)
            else:
                shift[inner[members]] = _attraction(p, direction[members], w, params, cell, sigma)
        new = position + shift
        new[inner] += params.spring * (0.5 * (new[inner - 1] + new[inner + 1]) - new[inner])
        new[inner] += params.anchor * (xy[inner] - new[inner])
        if max_shift is not None:
            offset = new[inner] - xy[inner]
            norm = np.linalg.norm(offset, axis=1, keepdims=True)
            new[inner] = xy[inner] + offset * np.minimum(1.0, max_shift / np.maximum(norm, 1e-12))
        if params.avoid_land and lat0 is not None:
            lon, lat = from_plane(new[inner], lat0)
            lon2, lat2 = to_sea(lon, lat, lat0)
            moved = (lon2 != lon) | (lat2 != lat)
            new[inner[moved]] = to_plane(lon2[moved], lat2[moved], lat0)
            blocked_total += int(moved.sum())
        move = float(np.average(np.linalg.norm(new[inner] - position[inner], axis=1), weights=weight[inner]))
        position = new
        moves.append(move)
        if move < params.tolerance * h:
            break
    displacement = np.linalg.norm(position[inner] - xy[inner], axis=1) if len(inner) else np.zeros(1)
    log = {
        "iterations": len(moves),
        "converged": bool(not moves or moves[-1] < params.tolerance * h),
        "shift_p50_km": float(np.median(displacement)),  # over the intermediate points: the others stay in place
        "shift_p90_km": float(np.quantile(displacement, 0.9)),
    }
    if max_shift is not None:
        log["max_shift_km"] = max_shift
    if params.avoid_land and lat0 is not None:
        log["land_snaps"] = blocked_total
    return position, log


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


def _attraction_in_time(p, direction, t_coord, weight, params, cell, sigma, n_headings, heading_sigma):
    """Mean-shift moves of the points ``p`` under the gaussian or sliding time kernel. ``t_coord`` is each point's
    time in time bins (omega / TIME_BINS_PER_WINDOW) from the first point. The density lives on a
    (heading, time, y, x) grid, computed by chunks of CHUNK_BINS time bins plus the kernel's reach on both sides,
    so that every chunk sees all the points that can attract its own."""
    if params.time_kernel == "gaussian":
        t_sigma = params.time_sigma * TIME_BINS_PER_WINDOW
        reach = int(np.ceil(3 * t_sigma))
        time_filter = lambda g: gaussian_filter1d(g, t_sigma, axis=1, mode="constant", truncate=3.0)
    else:  # sliding: the points within omega / 2 of the point's own time
        reach = TIME_BINS_PER_WINDOW // 2
        time_filter = lambda g: uniform_filter1d(g, 2 * reach + 1, axis=1, mode="constant")
    t_bin = np.floor(t_coord).astype(int)
    order = np.argsort(t_bin, kind="stable")
    sorted_bins = t_bin[order]
    moves = np.zeros_like(p)
    for c0 in range(0, int(t_bin.max()) + 1, CHUNK_BINS):
        start = c0 - reach  # the chunk's first time bin, with its reach
        i0, i1 = np.searchsorted(sorted_bins, [c0 - reach, c0 + CHUNK_BINS + reach])
        j0, j1 = np.searchsorted(sorted_bins, [c0, c0 + CHUNK_BINS])
        if j1 == j0:
            continue
        src, dst = order[i0:i1], order[j0:j1]
        moves[dst] = _block_moves(p[src], direction[src], t_bin[src] - start, weight[src],
                                  p[dst], direction[dst], t_coord[dst] - 0.5 - start, CHUNK_BINS + 2 * reach,
                                  n_headings, heading_sigma, time_filter, params, cell, sigma)
    return moves


def _block_moves(src, src_heading, src_time, src_weight, dst, dst_heading, dst_time, n_times, n_headings,
                 heading_sigma, time_filter, params, cell, sigma):
    """Mean-shift moves of the points ``dst`` up the density of the points ``src`` on a (heading, time, y, x) grid:
    Gaussian in space (bandwidth h), then ``time_filter`` along time and, with ``heading_sigma`` > 0, a circular
    Gaussian along heading. ``src_time`` holds time bins, ``dst_time`` fractional bin coordinates (bin centres at
    integers); ``dst`` must lie within the bounding box of ``src``."""
    h = params.bandwidth_km
    lo = src.min(axis=0) - 3 * h
    shape = np.ceil((src.max(axis=0) + 3 * h - lo) / cell).astype(int) + 1
    ij = (src - lo) / cell
    grid = np.zeros((n_headings, n_times, shape[1], shape[0]))
    np.add.at(grid, (src_heading, src_time, np.rint(ij[:, 1]).astype(int), np.rint(ij[:, 0]).astype(int)), src_weight)
    density = gaussian_filter(grid, sigma=(0, 0, sigma, sigma), mode="constant")
    if time_filter is not None:
        density = time_filter(density)
    if heading_sigma:
        density = gaussian_filter1d(density, heading_sigma, axis=0, mode="wrap", truncate=3.0)
    q = (dst - lo) / cell

    def at(dx, dy):
        return map_coordinates(density, np.vstack([dst_heading, dst_time, q[:, 1] + dy, q[:, 0] + dx]), order=1)

    # central differences of the interpolated density = the interpolated np.gradient of the window kernel
    rho = np.maximum(at(0, 0), 1e-12)
    gx, gy = (at(1, 0) - at(-1, 0)) / 2, (at(0, 1) - at(0, -1)) / 2
    move = params.attraction * np.column_stack([gx / rho, gy / rho]) * sigma**2 * cell
    norm = np.linalg.norm(move, axis=1, keepdims=True)
    return move * np.minimum(1.0, (h / 2) / np.maximum(norm, 1e-12))


def _partitions(partition: np.ndarray):
    order = np.argsort(partition, kind="stable")
    return np.split(order, np.flatnonzero(np.diff(partition[order])) + 1) if len(partition) else []


def cover_clusters(xy: np.ndarray, partition: np.ndarray, radius_km: float, merge_km: float | None = None,
                   weight: np.ndarray | None = None) -> np.ndarray:
    """Cluster labels of the points ``xy`` (km; extra columns count as coordinates) inside each partition.

    1. Density-ordered ball cover: points are visited by decreasing density (the weight within ``radius_km``, the
       point's own included); a point no earlier centre covers becomes a centre and covers the points within
       ``radius_km``; every point then joins its nearest centre, so it lies within ``radius_km`` of it. No chaining.
    2. With ``merge_km``, clusters whose centroids are within ``merge_km`` merge, complete linkage: the centroids of
       a merged cluster all lie within ``merge_km`` of each other, so it is at most 4 ``radius_km`` + ``merge_km``
       across (a centroid lies within ``radius_km`` of its centre).

    ``weight`` counts how many identical copies each point stands for (default: 1). Labels are 0, 1, 2, ..."""
    weight = np.ones(len(xy)) if weight is None else np.asarray(weight, float)
    labels = np.empty(len(xy), dtype=int)
    next_id = 0
    for members in _partitions(partition):
        p, w = xy[members], weight[members]
        tree = cKDTree(p)
        pairs = tree.query_pairs(radius_km, output_type="ndarray")
        density = w + np.bincount(pairs[:, 0], w[pairs[:, 1]], len(p)) + np.bincount(pairs[:, 1], w[pairs[:, 0]], len(p))
        covered = np.zeros(len(p), dtype=bool)
        centres = []
        for i in np.lexsort((np.arange(len(p)), -density)):  # ties: input order, so labels are deterministic
            if not covered[i]:
                centres.append(i)
                covered[tree.query_ball_point(p[i], radius_km)] = True
        sub = cKDTree(p[centres]).query(p)[1]
        if merge_km is not None and len(centres) > 1:
            size = np.bincount(sub, weights=w)
            centroids = np.column_stack([np.bincount(sub, weights=w * p[:, k]) / size for k in range(p.shape[1])])
            merged = AgglomerativeClustering(n_clusters=None, distance_threshold=merge_km,
                                             linkage="complete").fit_predict(centroids)
            sub = merged[sub]
        sub = np.unique(sub, return_inverse=True)[1].ravel()
        labels[members] = sub + next_id
        next_id += int(sub.max()) + 1
    return labels
