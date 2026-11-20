"""One flow-map graph per observation, from the trajectory CSV: python batch_single.py trajectories.csv -o out/

Same pipeline and same parameters as multi_obs.py (the paper's defaults), run once per observation, reading the CSV a
single time (it must be sorted by observation, as pelagia_trajectories.csv is). Writes ``out/pelagia_<record>.json`` (the
graph, same format as the earlier graph versions) and, when done, ``out/index.json``. Observations already written are
skipped, so an interrupted run can be resumed.
"""

import argparse
import json
import sys
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flowpat.multi_obs import Columns, app_params, flow_map  # noqa: E402

COLUMNS = Columns()
USECOLS = [COLUMNS.observation, COLUMNS.traj_id, COLUMNS.lat, COLUMNS.lon, COLUMNS.time, COLUMNS.origin]


def compute(job):
    """The graph of one observation, written to its file. Returns (record, summary or None, error or None)."""
    record, frame, out, avoid_land = job
    try:
        result = flow_map(frame, [record], COLUMNS, app_params(avoid_land=avoid_land))
        graph = result["graph"]
        graph.pop("paths", None)  # the node sequence of each trajectory: not needed to draw, and heavy
        graph["meta"]["name"] = f"pelagia_{record}"
        graph["meta"]["group"] = {"observation_id": record}
        (Path(out) / f"pelagia_{record}.json").write_text(json.dumps(graph, separators=(",", ":")))
        nodes = graph["nodes"]
        return record, {
            "name": f"pelagia_{record}", "file": f"pelagia_{record}.json", "group": {"observation_id": record},
            "trajectories": graph["meta"]["trajectories"], "points": graph["meta"]["points"], "nodes": len(nodes),
            "start_nodes": sum(n["role"] == "start" for n in nodes), "end_nodes": sum(n["role"] == "end" for n in nodes),
            "edges": len(graph["edges"]),
        }, None
    except Exception as e:  # noqa: BLE001 : one bad observation must not stop the batch
        return record, None, f"{type(e).__name__}: {e}"


def observations(csv, chunksize=1_000_000):
    """(record, rows) for each observation of the CSV, which must be sorted by observation."""
    pending = None
    for chunk in pd.read_csv(csv, usecols=USECOLS, chunksize=chunksize):
        if pending is not None:
            chunk = pd.concat([pending, chunk], ignore_index=True)
        ids = chunk[COLUMNS.observation].to_numpy()
        # rows are contiguous per observation: the last one may continue in the next chunk
        cuts = [0] + [i for i in range(1, len(ids)) if ids[i] != ids[i - 1]] + [len(ids)]
        for a, b in zip(cuts[:-2], cuts[1:-1]):
            yield ids[a], chunk.iloc[a:b]
        pending = chunk.iloc[cuts[-2]:]
    if pending is not None and len(pending):
        yield pending[COLUMNS.observation].iloc[0], pending


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("trajectories", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True, help="output folder")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--avoid-land", action="store_true", help="land barrier: keep the trajectories off the land (a separate graph version)")
    parser.add_argument("--limit", type=int, help="only the first N observations (test)")
    args = parser.parse_args()
    out = args.output
    out.mkdir(parents=True, exist_ok=True)

    done, failed = {}, {}
    started = time.time()
    running = deque()
    submitted = 0

    def collect(finished):
        for future in finished:
            record, summary, error = future.result()
            if error:
                failed[record] = error
                print(f"FAILED {record}: {error}", flush=True)
            else:
                done[record] = summary
            if (len(done) + len(failed)) % 50 == 0:
                print(f"{len(done)} done, {len(failed)} failed, {time.time() - started:.0f} s", flush=True)

    with ProcessPoolExecutor(args.workers) as pool:
        for record, frame in observations(args.trajectories):
            if args.limit and submitted >= args.limit:
                break
            if (out / f"pelagia_{record}.json").exists():  # resume: read the summary of the existing graph
                graph = json.loads((out / f"pelagia_{record}.json").read_text())
                nodes = graph["nodes"]
                done[record] = {
                    "name": f"pelagia_{record}", "file": f"pelagia_{record}.json", "group": {"observation_id": record},
                    "trajectories": graph["meta"]["trajectories"], "points": graph["meta"]["points"], "nodes": len(nodes),
                    "start_nodes": sum(n["role"] == "start" for n in nodes), "end_nodes": sum(n["role"] == "end" for n in nodes),
                    "edges": len(graph["edges"]),
                }
                continue
            submitted += 1
            running.append(pool.submit(compute, (record, frame, str(out), args.avoid_land)))
            while len(running) >= args.workers * 2:  # do not hold every observation in memory
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                running = deque(f for f in running if f not in finished)
                collect(finished)
        for future in list(running):
            collect([future])

    # the index makes the folder a graph version for the app (backend: any pelagia_graphs_v* folder with an index.json)
    graphs = [done[r] for r in sorted(done)]
    (out / "index.json").write_text(json.dumps({"name": "pelagia", "graphs": graphs}, indent=1))
    (out / "batch.log").write_text(
        f"{len(graphs)} graphs written, {len(failed)} failed, {time.time() - started:.0f} s\n"
        + "".join(f"{r}: {e}\n" for r, e in sorted(failed.items())))
    print(f"{len(graphs)} graphs written, {len(failed)} failed -> {out}")


if __name__ == "__main__":
    main()
