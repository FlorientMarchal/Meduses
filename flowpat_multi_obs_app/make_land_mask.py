"""Builds flowpat/data/land_mask.npz, the land/sea grid used by the bundling to keep trajectories off the land.

    python make_land_mask.py coast.geojson            (needs Pillow: pip install pillow; only to build the mask)

``coast.geojson``: a (Multi)Polygon of the land (the app's frontend/src/assets/med-coast.json). The mask covers
lon -12..44, lat 26..50 at 0.005 degrees (about 500 m); it is stored bit-packed, so the pipeline itself only needs numpy.
"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

LON0, LON1, LAT0, LAT1, STEP = -12.0, 44.0, 26.0, 50.0, 0.005


def main(source):
    geometry = json.loads(Path(source).read_text())
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    width, height = round((LON1 - LON0) / STEP), round((LAT1 - LAT0) / STEP)
    image = Image.new("1", (width, height), 0)  # row 0 = LAT1 (north), as an image
    draw = ImageDraw.Draw(image)
    # cell (row, col) covers lon LON0 + col * STEP .. + STEP, as land.py reads it. Pillow puts the centre of pixel i at
    # coordinate i, so the polygons are shifted by half a pixel: without it the coast moves by half a cell
    pixel = lambda ring: [((lon - LON0) / STEP - 0.5, (LAT1 - lat) / STEP - 0.5) for lon, lat in ring]
    for polygon in polygons:
        draw.polygon(pixel(polygon[0]), fill=1)
        for hole in polygon[1:]:
            draw.polygon(pixel(hole), fill=0)
    land = np.array(image, dtype=bool)
    target = Path(__file__).resolve().parent / "flowpat" / "data" / "land_mask.npz"
    target.parent.mkdir(exist_ok=True)
    np.savez_compressed(target, bits=np.packbits(land, axis=None), shape=land.shape,
                        lon0=LON0, lat1=LAT1, step=STEP)
    print(f"{land.mean():.1%} land, {target.stat().st_size / 1e3:.0f} kB -> {target}")


if __name__ == "__main__":
    main(sys.argv[1])
