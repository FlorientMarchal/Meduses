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
from flowpat.multi_obs import COLUMNS, MAX_DAYS, merged_graph  # noqa: E402


def compute(job):
    """The graph of one observation, written to its file. Returns (record, summary or None, error or None)."""
    record, frame, out, max_days = job
    try:
        graph = merged_graph(frame, [record], max_days=max_days)
        graph["meta"]["name"] = f"pelagia_{record}"
        graph["meta"]["group"] = {"observation_id": record}
        final = Path(out) / f"pelagia_{record}.json"
        partial = final.with_suffix(".tmp")  # written whole or not at all: a resumed run trusts existing files
        partial.write_text(json.dumps(graph, separators=(",", ":")))
        partial.replace(final)
        nodes = graph["nodes"]
        return record, {
            "name": f"pelagia_{record}", "file": f"pelagia_{record}.json", "group": {"observation_id": record},
            "trajectories": graph["meta"]["trajectories"], "points": graph["meta"]["points"], "nodes": len(nodes),
            "start_nodes": sum(n["role"] == "start" for n in nodes), "end_nodes": sum(n["role"] == "end" for n in nodes),
            "edges": len(graph["edges"]),
        }, None
    except Exception as e:  # noqa: BLE001 : one bad observation must not stop the batch
        return record, None, f"{type(e).__name__}: {e}"


def parquet_observations(path):
    """(record, rows) for each observation of a parquet file whose observations are contiguous (read row group by row group)."""
    import pyarrow.parquet as pq
    parquet = pq.ParquetFile(path)
    pending = None
    for group in range(parquet.metadata.num_row_groups):
        chunk = parquet.read_row_group(group, columns=COLUMNS).to_pandas()
        if len(chunk) == 0:
            continue
        if pending is not None:
            chunk = pd.concat([pending, chunk], ignore_index=True)
        ids = chunk["observation_id"].to_numpy()
        cuts = [0] + [i for i in range(1, len(ids)) if ids[i] != ids[i - 1]] + [len(ids)]
        for a, b in zip(cuts[:-2], cuts[1:-1]):
            yield ids[a], chunk.iloc[a:b]
        pending = chunk.iloc[cuts[-2]:]
    if pending is not None and len(pending):
        yield pending["observation_id"].iloc[0], pending


def observations(csv, chunksize=1_000_000):
    """(record, rows) for each observation of the CSV, which must be sorted by observation."""
    if str(csv).endswith(".parquet"):
        yield from parquet_observations(csv)
        return
    pending = None
    for chunk in pd.read_csv(csv, usecols=COLUMNS, chunksize=chunksize):
        if pending is not None:
            chunk = pd.concat([pending, chunk], ignore_index=True)
        ids = chunk["observation_id"].to_numpy()
        # rows are contiguous per observation: the last one may continue in the next chunk
        cuts = [0] + [i for i in range(1, len(ids)) if ids[i] != ids[i - 1]] + [len(ids)]
        for a, b in zip(cuts[:-2], cuts[1:-1]):
            yield ids[a], chunk.iloc[a:b]
        pending = chunk.iloc[cuts[-2]:]
    if pending is not None and len(pending):
        yield pending["observation_id"].iloc[0], pending


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("trajectories", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True, help="output folder")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--limit", type=int, help="only the first N observations (test)")
    parser.add_argument("--max-days", type=float, default=MAX_DAYS, help="trajectories are cut this many days before the observation")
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
            running.append(pool.submit(compute, (record, frame, str(out), args.max_days)))
            while len(running) >= args.workers * 2:  # do not hold every observation in memory
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                running = deque(f for f in running if f not in finished)
                collect(finished)
        for future in list(running):
            collect([future])

    # the backend reads this index to know which observations have a graph
    graphs = [done[r] for r in sorted(done)]
    (out / "index.json").write_text(json.dumps({"name": "pelagia", "graphs": graphs}, indent=1))
    (out / "batch.log").write_text(
        f"{len(graphs)} graphs written, {len(failed)} failed, {time.time() - started:.0f} s\n"
        + "".join(f"{r}: {e}\n" for r, e in sorted(failed.items())))
    print(f"{len(graphs)} graphs written, {len(failed)} failed -> {out}")


if __name__ == "__main__":
    main()
