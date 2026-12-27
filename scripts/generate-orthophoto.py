"""Project Better Photography's stitched PNG pyramid onto MaaNTE's Leaflet grid."""
import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src/data"
PHOTO = json.loads((DATA / "orthophoto.json").read_text(encoding="utf8"))
MAP = json.loads((DATA / "map-data.json").read_text(encoding="utf8"))["map"]
WORLD = json.loads((DATA / "navi-coordinate-calibration.json").read_text(encoding="utf8"))["worldBounds"]
TILE = MAP["tileSize"]
BLOCK = 2048


def axis(key, dimension, zoom):
    # Pixel edges, not centres. Negative tile indices cover the expanded north and west.
    span = WORLD["size"][key]
    start = WORLD["center"][key] - span / 2
    unit = span * TILE / (MAP[dimension] * 2**zoom)
    first = (PHOTO["origin"][key] - start) / unit
    last = first + PHOTO[dimension] * PHOTO["cmPerPixel"] / unit
    return range(math.floor(first), math.ceil(last)), first, unit / PHOTO["cmPerPixel"]


def generate(source, dest, zoom, workers, edges_only):
    columns, left, step_x = axis("x", "width", zoom)
    rows, top, step_y = axis("y", "height", zoom)
    detail = zoom == PHOTO["maxNativeZoom"]
    side = PHOTO["detailSize"] if detail else TILE
    level = 1 if zoom >= 0 else 4 if zoom >= -2 else 16
    step_x /= level
    step_y /= level
    width = math.ceil(PHOTO["width"] / level)
    height = math.ceil(PHOTO["height"] / level)
    margin = math.ceil(3 * max(step_x, step_y) / side) + 2
    cache = {}
    if level == 16:
        overview = Image.open(source / "NTE_10cm_preview.png").convert("RGB")
        assert overview.size == (width, height)
    for x in columns:
        (dest / str(zoom) / str(x)).mkdir(parents=True, exist_ok=True)

    def encode(x):
        x0 = (x - left) * step_x
        edge = x in (columns.start, columns.stop - 1) or y in (rows.start, rows.stop - 1)
        path = dest / str(zoom) / str(x)
        out = path / (f"{y}.avif" if detail else f"{y}.webp")
        if edges_only and not edge:
            return out.stat().st_size
        pixels, offset = band, start
        if edge:
            # Resample with premultiplied alpha so the empty part of the Leaflet
            # cell neither covers the canvas nor tints the last real pixels.
            offset = math.floor(x0) - margin
            stop = math.ceil(x0 + step_x) + margin
            pixels = band.crop((offset - start, 0, stop - start, band.height))
            alpha = Image.new("L", pixels.size)
            alpha.paste(255, (max(0, -offset), max(0, -y_start),
                              min(stop, width) - offset, min(y_end, height) - y_start))
            pixels.putalpha(alpha)
        tile = pixels.resize((side, side), Image.Resampling.LANCZOS,
                             box=(x0 - offset, y0 - y_start, x0 + step_x - offset, y0 + step_y - y_start))
        if detail:
            tile.save(out, quality=58, speed=8, max_threads=1)
        else:
            tile.save(out, quality=82, method=4)
        return out.stat().st_size

    total = 0
    start = math.floor((columns.start - left) * step_x) - margin
    end = math.ceil((columns.stop - left) * step_x) + margin
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for y in rows:
            y0 = (y - top) * step_y
            y_start = math.floor(y0) - margin
            y_end = math.ceil(y0 + step_y) + margin
            # Neighbouring tiles must sample the same pixels across the resampling kernel.
            band = Image.new("RGB", (end - start, y_end - y_start))
            if level == 16:
                band.paste(overview, (-start, -y_start))
            else:
                cache = {k: v for k, v in cache.items() if (k[1] + 1) * BLOCK > y_start}
                for j in range(max(0, y_start // BLOCK), math.ceil(min(y_end, height) / BLOCK)):
                    for i in range(math.ceil(width / BLOCK)):
                        if (i, j) not in cache:
                            file = source / "NTE_10cm_tiles" / f"{level}_{i}_{j}.png"
                            with Image.open(file) as image:
                                assert image.size == (min(BLOCK, width - i * BLOCK), min(BLOCK, height - j * BLOCK)), file
                                cache[i, j] = image.convert("RGB")
                        band.paste(cache[i, j], (i * BLOCK - start, j * BLOCK - y_start))
            total += sum(pool.map(encode, columns))
            if (y - rows.start + 1) % 10 == 0:
                print(f"z{zoom} {y - rows.start + 1}/{len(rows)} rows · {total / 1e6:.1f} MB", flush=True)
    print(f"z{zoom}: {len(columns) * len(rows)} tiles · {total / 1e6:.2f} MB", flush=True)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, nargs="?", default=ROOT.parent / "MapSource/ortho")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--edges-only", action="store_true", help="Refresh the border of an existing pyramid")
    args = parser.parse_args()
    size = sum(generate(args.source, args.destination, z, args.workers, args.edges_only)
               for z in range(PHOTO["minZoom"], PHOTO["maxNativeZoom"] + 1))
    print(f"Total: {size / 1e6:.2f} MB")
