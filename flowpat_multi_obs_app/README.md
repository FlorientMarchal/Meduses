# Flow-map graph of one or several observations

From a CSV of back-tracked drift trajectories and a list of observation ids, it computes the FlowPat graph of those
observations together: a weighted directed graph of the places the trajectories go through. The web application draws
the flows from it (`../flowmap/flowpat-layout/`). Everything runs in Python, with no other part of the FlowPat
repository.

## Install

Python 3.10 or later:

```bash
pip install -r requirements.txt     # numpy, pandas, scipy, scikit-learn
```

## Use

Several observations merged in one graph:

```bash
python multi_obs.py trajectories.csv Jellyfish_record_196683 Jellyfish_record_199764 -o out/
python multi_obs.py trajectories.csv --ids-file ids.txt -o out/ --name my_map --bandwidth-km 20 --time-window 2
```

This writes `out/<name>.json` (`{meta, nodes, edges}`). `--bandwidth-km` is the spatial reach h (default 20) and
`--time-window` the time window in days (default 1.8); `python multi_obs.py -h` lists the options.

One graph per observation, for the whole CSV (which must be sorted by observation):

```bash
python batch_single.py trajectories.csv -o out/ --workers 8
```

This writes `out/pelagia_<record>.json` for each observation, then `out/index.json`. Observations already written are
skipped, so an interrupted run can be resumed.

From Python:

```python
from flowpat.multi_obs import merged_graph

graph = merged_graph("trajectories.csv", ["Jellyfish_record_196683", "Jellyfish_record_199764"])
```

The source is a CSV path or a pandas DataFrame with the columns below. A run on 3 observations (700 trajectories,
125,000 points) takes about 6 s.

## Input

One row per trajectory point:

| column           | content                                                                |
|------------------|------------------------------------------------------------------------|
| `observation_id` | the observation the trajectory was back-tracked from                   |
| `traj_id`        | the trajectory, unique within its observation                          |
| `latitude`, `longitude` | position, degrees                                               |
| `time`           | date of the point (ISO 8601)                                           |
| `start_time`     | date of the observation (ISO 8601)                                     |

Other columns are ignored. Time is counted in days before each observation, so every observation shares the same
time axis, and particles drifting the same way the same number of days before their observation are aggregated,
whatever their dates. Trajectories are cut 90 days before the observation.

## Steps

1. Read the points of the given observations. Trajectory `t` of observation `o` becomes `o/t`, because ids are only
   unique within an observation.
2. **Bundling** ([`flowpat/bundling.py`](flowpat/bundling.py)): intermediate points move towards the points of other
   trajectories at the same time heading the same way. The bandwidth h is 20 km, the anchor is 0.03, and no point
   moves more than 2h. The first and last points stay in place.
3. **Read-off** ([`flowpat/clustering.py`](flowpat/clustering.py)): within each time window, the bundled points are
   covered by balls of radius h/2. Clusters whose centres are within h merge, and clusters that a window boundary
   split merge again.
4. **Graph** ([`flowpat/graph.py`](flowpat/graph.py)): each trajectory becomes the sequence of clusters it crosses,
   and edges are weighted by the trajectories taking them. The graph is a DAG and flow is conserved. Each
   observation is a *start* node and each trajectory origin an *end* node, never aggregated.
5. **Simplification** ([`flowpat/simplify.py`](flowpat/simplify.py)): light nodes join a heavier node within 3h
   (less for heavier nodes), and flows carrying half of the trajectories never move.

## Output

`{meta, nodes, edges}`:

- `meta`: `trajectories` (their number) and `points`;
- `nodes`: `id`, `lat`, `lon`, `time` (days before the observation), `role` (`start`, `intermediate` or `end`),
  `trajectories` (how many cross the node), `weight` (their share of all trajectories) and `points`;
- `edges`: `source`, `target`, `trajectories` and `weight`.

## Files

```
multi_obs.py           command line, merged graph of several observations
batch_single.py        one graph per observation
flowpat/multi_obs.py   reading, and the steps above
flowpat/bundling.py    bundling
flowpat/clustering.py  read-off
flowpat/graph.py       graph
flowpat/simplify.py    simplification
```
