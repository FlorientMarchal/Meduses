# FlowPat multi-observation flow map

Stand-alone code: from a CSV of back-tracked drift trajectories and a list of observation ids, it computes every
component of the FlowPat flow map of those observations together. All the steps run in Python (no browser, no
configuration file, no other part of the FlowPat repository).

## Install

Python 3.10 or later:

```bash
pip install -r requirements.txt     # numpy, pandas, scipy, scikit-learn
```

## Use

Command line:

```bash
python multi_obs.py trajectories.csv Jellyfish_record_196683 Jellyfish_record_199764 -o out/
python multi_obs.py trajectories.csv --ids-file ids.txt -o out/ --name my_map --simplify 0
```

This writes `out/<name>_flowmap.json`, with every component (below), and `out/<name>_flowmap.svg`, a preview with
legends and no background map (`--no-svg` to skip it). `python multi_obs.py -h` lists the options.

From Python, e.g. in a web application:

```python
from flowpat.multi_obs import flow_map, render_svg, Columns, Params

result = flow_map(source, ["Jellyfish_record_196683", "Jellyfish_record_199764"])  # a JSON-ready dict
svg = render_svg(result)                                                         # optional
```

`source` is a CSV path, a file object (e.g. an upload), the CSV bytes, or a pandas DataFrame.
Ids missing from the CSV are listed in `result["meta"]["observations_missing"]`. If none of the ids are found,
`flow_map` raises `ValueError`. A run on 3 observations (700 trajectories, 125,000 points) takes about 6 s.

## Input

One row per trajectory point. The default column names, changed with `Columns(...)` or `--<name>-column`:

| column           | content                                                                |
|------------------|------------------------------------------------------------------------|
| `observation_id` | the observation the trajectory was back-tracked from                   |
| `traj_id`        | the trajectory, unique within its observation                          |
| `latitude`, `longitude` | position, degrees                                               |
| `time`           | date of the point (ISO 8601)                                           |
| `start_time`     | date of the observation (ISO 8601)                                     |

Other columns are ignored. Time is counted in days before each observation. Every observation therefore shares the
same time axis, and particles drifting the same way the same number of days before their observation are
aggregated, whatever their dates. Trajectories are cut 90 days before the observation.

## Steps

1. Read the points of the given observations. Trajectory `t` of observation `o` becomes `o/t`, because ids are
   only unique within an observation.
2. **Bundling** ([`flowpat/bundling.py`](flowpat/bundling.py)): intermediate points move towards the points of
   other trajectories at the same time heading the same way. The bandwidth h is 20 km, the anchor α is 0.03, and no
   point moves more than 40 km. The first and last points stay in place.
3. **Read-off** ([`flowpat/clustering.py`](flowpat/clustering.py)): within each time window of ω = 1.8 days, the
   bundled points are covered by balls of radius h/2. Clusters whose centres are within h merge, and clusters that
   a window boundary split merge again.
4. **Graph** ([`flowpat/graph.py`](flowpat/graph.py)): each trajectory becomes the sequence of clusters it
   crosses, and edges are weighted by the trajectories taking them. The graph is a DAG and flow is conserved. Each
   observation is a *start* node and each trajectory origin an *end* node, never aggregated.
5. **Simplification** ([`flowpat/simplify.py`](flowpat/simplify.py)): light nodes join a heavier node within
   60 km (less for heavier nodes), and flows carrying half of the trajectories never move.
6. **Layout** ([`flowpat/layout.py`](flowpat/layout.py)): one cubic Bézier flow per edge, joined seamlessly at
   the nodes. Widths are proportional to the trajectories, scaled so that adjacent flows have room to separate.
   Discs cover the start and end nodes.
7. **Colours**: by time, from light salmon at the observations to dark blue 90 days before.

Steps 5 and 6 give the same result as the FlowPat web demo. The parameters (those of the paper) are the fields of
`Params`.

## Output

`flow_map` returns a JSON-ready dict:

- `flows`: the flows, in drawing order (oldest on top). Each flow has:
  - `source` and `target` (node ids), `trajectories`, and `weight` (share of all trajectories);
  - `width_km`;
  - `time` and `color` at both ends: draw a linear gradient from the first anchor to the last;
  - `bezier`: `[[lon, lat], ...]`, the 4 points of the cubic Bézier curve (anchor, control, control, anchor);
  - `bezier_km`: the same on the layout plane.
- `terminals`: discs over the `start` nodes (the observations; draw them *under* the flows) and the `end` nodes
  (the origins; draw them *over* the flows). Each has `lon`, `lat`, `radius_km`, `time`, `color` and
  `trajectories`.
- `legend.time`: `label`, `min`, `max` and the two `colors` (RGB interpolation).
- `legend.magnitude`: `km_per_weight` (the width of a flow carrying every trajectory), and the widths of flows
  carrying 25, 50, 75 and 100% of them.
- `projection`: the layout plane, x = lon cos(lat0) 111.2 and y = -lat 111.2 (km, y pointing down).
- `bounds`: the extent of the flows and discs (`lon` and `lat`, each `[min, max]`).
- `graph`: the graph drawn (after simplification), as `{meta, nodes, edges, paths}`. `paths` maps each
  trajectory `o/t` to its node sequence.
- `pipeline_graph`: the same graph before simplification.
- `meta`: the observations found and missing, counts, parameters and durations.

To draw on a web map, the layout plane is an equirectangular projection of lon/lat, and Bézier curves keep their
shape under it. Draw `bezier` as cubic Bézier curves in lon/lat (projected point by point) and convert `width_km`
and `radius_km` to pixels with the map's pixels per km. Over the extent of a regional map, Web Mercator differs
from it only slightly.

## Files

```
multi_obs.py           command line
flowpat/multi_obs.py   flow_map(), render_svg(): the steps above
flowpat/io.py          reading and time axis
flowpat/bundling.py    bundling
flowpat/clustering.py  read-off
flowpat/graph.py       DAG
flowpat/export.py      graph as a dict
flowpat/simplify.py    simplification
flowpat/layout.py      layout
```

## Modified copy for the web app

This folder is a copy of `../flowpat_multi_obs/` (kept untouched as the reference). The only change is in
`flowpat/multi_obs.py`: `app_params()` and two command-line options, `--bandwidth-km` (spatial reach h, default 20) and
`--time-window` (time window omega in days, default 1.8). The values the paper ties to them keep their ratio: maximum
shift 2h, simplification radius 3h, merge across windows 3/1.8 omega. Without the options the result is the paper's.
