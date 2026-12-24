"""Précalcule les « possible matches » (candidats) de toutes les flowmaps, par lots, pour que l'affichage d'un mois soit
immédiat. Utilise l'API : les résultats sont enregistrés par le serveur (volume des fusions).

    python backend/precalcul_candidats.py [--base http://127.0.0.1:8001] [--radius 20] [--window 2] [--species Pelagia]
"""
import argparse
import json
import time
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--base", default="http://127.0.0.1:8001")
parser.add_argument("--radius", type=float, default=20)
parser.add_argument("--window", type=int, default=2)
parser.add_argument("--species", default="Pelagia")
parser.add_argument("--batch", type=int, default=100)
args = parser.parse_args()


def call(path, body=None):
    request = urllib.request.Request(args.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=900) as response:
        return json.load(response)


records = [item["record"] for item in call("/api/flowmaps?ranges=&species=")]
print(f"{len(records)} flowmaps", flush=True)
started = time.time()
for start in range(0, len(records), args.batch):
    chunk = records[start:start + args.batch]
    call("/api/flowmap-candidates", {"records": chunk, "radius": args.radius, "window": args.window, "species": args.species})
    print(f"{min(start + args.batch, len(records))}/{len(records)} ({time.time() - started:.0f} s)", flush=True)
