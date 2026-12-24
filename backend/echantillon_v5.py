"""v5 : garde 100 trajectoires par observation du parquet complet, celles de ``backend/trajectoires_v5.json.gz``.

    ./venv/bin/python backend/echantillon_v5.py [entrée.parquet] [sortie.parquet]

Écrit un parquet plus petit (mêmes colonnes, observations contiguës) et son index ``.index.json``. Les trajectoires
gardées sont celles de la liste versionnée dans git (``{observation: [identifiants de trajectoire]}``) : le résultat ne
dépend ni du hasard ni de la version de NumPy. Si la liste n'existe pas, elle est créée par un tirage au hasard (graine 5,
100 trajectoires par observation, ou toutes celles de l'observation s'il y en a moins). Le code des multi-flowmaps
n'est pas modifié : on lui donne simplement ce fichier à lire.
"""
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "flowpat_multi_obs_app"))
from batch_single import parquet_observations  # noqa: E402

N = 100
LIST = Path(__file__).resolve().parent / "trajectoires_v5.json.gz"
source = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "data/pelagia_cleaned.parquet")
target = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "data/pelagia_sample100.parquet")
chosen = json.loads(gzip.decompress(LIST.read_bytes())) if LIST.exists() else None
created = {}
rng = np.random.default_rng(5)
writer, index, batch, group, done = None, {}, [], 0, 0


def flush():
    global writer, batch, group
    if not batch:
        return
    table = pa.Table.from_pandas(pd.concat(batch, ignore_index=True), preserve_index=False)
    writer = writer or pq.ParquetWriter(target, table.schema, compression="zstd")
    writer.write_table(table, row_group_size=len(table))
    batch = []
    group += 1


for record, rows in parquet_observations(source):
    if chosen is not None:
        rows = rows[rows["traj_id"].isin(chosen.get(record, []))]
    else:
        ids = rows["traj_id"].unique()
        keep = rng.choice(ids, N, replace=False) if len(ids) > N else ids
        created[record] = sorted(int(i) for i in keep)
        rows = rows[rows["traj_id"].isin(keep)]
    batch.append(rows)
    index[record] = [group, group]
    done += 1
    if sum(len(b) for b in batch) > 2_000_000:
        flush()
        if done % 200 < 20:
            print(done, "observations", flush=True)
flush()
writer.close()
Path(str(target) + ".index.json").write_text(json.dumps(index))
if chosen is None:
    LIST.write_bytes(gzip.compress(json.dumps(created, separators=(",", ":")).encode(), 9))
    print("liste créée :", LIST)
print("fini :", done, "observations ->", target)
