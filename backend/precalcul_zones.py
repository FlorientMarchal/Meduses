"""Précalcule les flowmaps fusionnées par zone et par année (ou par mois si une année dépasse MAX_YEAR flowmaps).

Utilise l'API en HTTP : les fusions arrivent dans le cache habituel (flowmap/pelagia_multi) et sont ensuite
instantanées dans l'interface (zone + année dans la heatmap).

    python precalcul_zones.py --dry-run          # compte seulement
    python precalcul_zones.py                    # calcule, une fusion à la fois
    python precalcul_zones.py --species Pelagia --radius 20 --window 2
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_MERGE = 300
MAX_YEAR = 100  # au-delà, une fusion annuelle manque de mémoire : on calcule mois par mois


def call(base, path, body=None):
    request = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def in_zone(item, box):
    lon_min, lon_max, lat_min, lat_max = box
    return lon_min <= item["lon"] <= lon_max and lat_min <= item["lat"] <= lat_max


def merge(base, records, radius, window, version):
    while True:
        try:
            status = call(base, "/api/flowmap-merge", {"records": records, "radius": radius, "window": window, "version": version})
            break
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(10)
                continue
            raise
    key = status["key"]
    while status["status"] == "running":
        time.sleep(3)
        status = call(base, f"/api/flowmap-merge/{key}")
    return status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--species", action="append", default=None)
    parser.add_argument("--radius", type=float, default=20)
    parser.add_argument("--window", type=float, default=2)
    parser.add_argument("--version", default="v5", help="graphes utilisés pour les fusions (v5 : échantillon de 100 trajectoires)")
    parser.add_argument("--whole-months", action="store_true", help="une fusion par mois pour toute la carte (sans zone), au lieu des zones")
    parser.add_argument("--zone-months", action="store_true", help="chaque zone, chaque mois (en plus du mode par année)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    species_list = args.species or ["Pelagia"]
    zones = json.loads((Path(__file__).parent / "zones.json").read_text())

    jobs = []  # (taxon, zone, période, flowmaps de l'année ou du mois, flowmaps de chaque mois si l'année est refusée)
    for species in species_list:
        everything = call(args.base, "/api/flowmaps?species=" + urllib.parse.quote(species))
        years = sorted({int(item["date"][:4]) for item in everything if item.get("date")})
        if args.whole_months:  # chaque mois, toute la carte : les mêmes flowmaps que la sélection d'un mois dans l'interface
            for year in years:
                for month in range(1, 13):
                    items = call(args.base, f"/api/flowmaps?ranges={year}-{year}:{month}-{month}&species=" + urllib.parse.quote(species))
                    records = sorted(item["record"] for item in items)
                    if 2 <= len(records) <= MAX_MERGE:
                        jobs.append((species, "Whole map", f"{year}-{month:02d}", records, []))
            continue
        for year in years:
            items = call(args.base, f"/api/flowmaps?ranges={year}-{year}:1-12&species=" + urllib.parse.quote(species))
            for name, box in zones.items():
                inside = [item for item in items if in_zone(item, box)]
                if len(inside) < 2:
                    continue
                months = {}
                for item in inside:
                    if item.get("date"):
                        months.setdefault(item["date"][:7], []).append(item["record"])
                monthly = [(month, sorted(records)) for month, records in sorted(months.items()) if 2 <= len(records) <= MAX_MERGE]
                if args.zone_months:  # chaque mois de la zone, y compris quand l'année est calculée d'un bloc
                    for month, records in monthly:
                        jobs.append((species, name, month, records, []))
                elif len(inside) <= MAX_YEAR:
                    jobs.append((species, name, str(year), sorted(item["record"] for item in inside), monthly))
                else:
                    for month, records in monthly:
                        jobs.append((species, name, month, records, []))

    estimate = sum(8 + 0.65 * len(job[3]) for job in jobs)
    print(f"{len(jobs)} fusions, environ {estimate / 60:.0f} min si rien n'est en cache", flush=True)
    if args.dry_run:
        return
    for number, (species, name, period, records, monthly) in enumerate(jobs, 1):
        started = time.time()
        try:
            result = merge(args.base, records, args.radius, args.window, args.version)["status"]
            if result == "error" and monthly:  # manque de mémoire en cours de calcul : mois par mois aussi
                raise urllib.error.HTTPError(args.base, 422, "memory", None, None)
        except urllib.error.HTTPError as e:
            if e.code == 422 and monthly:  # année trop lourde pour la mémoire : mois par mois
                done = 0
                for month, month_records in monthly:
                    try:
                        done += merge(args.base, month_records, args.radius, args.window, args.version)["status"] == "done"
                    except Exception:
                        pass
                result = f"trop lourde pour la mémoire, {done}/{len(monthly)} mois calculés"
            else:
                result = f"refusée ({e.code})"
        except Exception as e:
            result = f"erreur : {e}"
        print(f"[{number}/{len(jobs)}] {species} · {name} · {period} · {len(records)} flowmaps → {result} ({time.time() - started:.0f} s)", flush=True)


if __name__ == "__main__":
    sys.exit(main())
