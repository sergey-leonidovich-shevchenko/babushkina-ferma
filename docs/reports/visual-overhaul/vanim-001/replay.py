"""Rebuild the VANIM-001 frame inventory from the frozen Wiki catalog and PNGs."""

import argparse
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

CATALOG = "generated/catalog.json"
CATALOG_SHA = "035298042e47140642377ac465c1d795a90a6578e30977ab1fcc27d79070b2f9"
HENS = {"hen", "hen_2", "hen_3"}
DIRECTIONS = {
    "south",
    "south-west",
    "west",
    "north-west",
    "north",
    "north-east",
    "east",
    "south-east",
}
PNG_PATH = re.compile(r"generated/sprites/([0-9a-f]{24})\.png")
HEADER = (
    "actor_id",
    "art_unit",
    "source",
    "clip",
    "fps",
    "direction",
    "frame",
    "atlas",
    "atlas_w",
    "atlas_h",
    "x",
    "y",
    "w",
    "h",
    "pivot_x",
    "pivot_y",
    "scale",
    "flip",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def checked_frame(
    frame: dict, dimensions: list[int], location: str
) -> tuple[list[int], list[float], float, bool]:
    rect = frame["rect"]
    pivot = frame["pivot"]
    scale = frame["scale"]
    flip = frame["flip"]
    require(len(rect) == 4 and all(type(n) is int for n in rect), f"Invalid rect: {location}")
    x, y, width, height = rect
    atlas_w, atlas_h = dimensions
    require(
        0 <= x < x + width <= atlas_w and 0 <= y < y + height <= atlas_h,
        f"Rect outside atlas: {location}",
    )
    require(
        len(pivot) == 2
        and all(type(n) in (int, float) and math.isfinite(n) for n in pivot)
        and 0 <= pivot[0] <= width
        and 0 <= pivot[1] <= height,
        f"Pivot outside local rect: {location}",
    )
    require(
        type(scale) in (int, float) and math.isfinite(scale) and scale > 0,
        f"Invalid scale: {location}",
    )
    require(type(flip) is bool, f"Invalid flip: {location}")
    return rect, pivot, scale, flip


def scan(archive: ZipFile) -> tuple[str, dict]:
    catalog_bytes = archive.read(CATALOG)
    require(hashlib.sha256(catalog_bytes).hexdigest() == CATALOG_SHA, "Catalog SHA-256 mismatch")
    catalog = json.loads(catalog_bytes)
    require(catalog["schema"] == 1, "Unexpected Wiki schema")
    actors = {row["id"]: row for row in catalog["entries"] if row["category"] == "characters"}
    count = sum(row["category"] == "characters" for row in catalog["entries"])
    require(
        count == len(actors) == catalog["meta"]["counts"]["characters"] == 42,
        "Expected 42 unique IDs",
    )
    require(HENS <= actors.keys(), "Incomplete hen family")
    require(
        all(actors[hen]["animation"] == actors["hen"]["animation"] for hen in HENS),
        "Hen aliases differ in their clip or frame data",
    )

    names = {
        frame["image"]
        for actor in actors.values()
        for clip in actor["animation"]["clips"]
        for frames in clip["frames"].values()
        for frame in frames
    }
    require(
        Counter(archive.namelist()) == Counter({CATALOG, *names}),
        "ZIP must contain the exact catalog and one copy of each referenced PNG",
    )
    bounds = check_atlases(archive, names, catalog["images"])
    return rows_for(actors, bounds)


def check_atlases(archive: ZipFile, names: set[str], images: dict) -> dict[str, list[int]]:
    bounds = {}
    for name in sorted(names):
        digest = PNG_PATH.fullmatch(name)
        if digest is None:
            raise ValueError(f"Invalid atlas path: {name}")
        data = archive.read(name)
        require(
            hashlib.sha256(data).hexdigest().startswith(digest[1]),
            f"Atlas SHA-256 prefix mismatch: {name}",
        )
        with Image.open(io.BytesIO(data)) as png:
            require(png.format == "PNG", f"Expected PNG: {name}")
            require(list(png.size) == images[name], f"Atlas dimensions mismatch: {name}")
            png.load()
            bounds[name] = list(png.size)
    return bounds


def rows_for(actors: dict, bounds: dict[str, list[int]]) -> tuple[str, dict]:
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter="\t", lineterminator="\n")
    writer.writerow(HEADER)
    units = set()
    counts: Counter[str] = Counter()
    for actor_id, actor in sorted(actors.items()):
        unit = "hen" if actor_id in HENS else actor_id
        units.add(unit)
        clips = actor["animation"]["clips"]
        require(len(clips) > 0, f"No clips: {actor_id}")
        require(len({clip["id"] for clip in clips}) == len(clips), f"Duplicate clip: {actor_id}")
        for clip in clips:
            fps = clip["fps"]
            require(
                type(fps) in (int, float) and math.isfinite(fps) and fps > 0,
                f"Invalid fps: {actor_id}/{clip['id']}",
            )
            require(
                bool(clip["frames"]) and clip["frames"].keys() <= DIRECTIONS,
                f"Invalid direction: {actor_id}/{clip['id']}",
            )
            counts["clips"] += 1
            for direction, frames in sorted(clip["frames"].items()):
                require(len(frames) > 0, f"No frames: {actor_id}/{clip['id']}/{direction}")
                counts["clip_directions"] += 1
                for i, frame in enumerate(frames):
                    image = frame["image"]
                    location = f"{actor_id}/{clip['id']}/{direction}/{i}"
                    rect, pivot, scale, flip = checked_frame(frame, bounds[image], location)
                    if pivot[1] == rect[3]:
                        counts["pivots_on_bottom_edge"] += 1
                    writer.writerow(
                        (
                            actor_id,
                            unit,
                            actor["source"],
                            clip["id"],
                            fps,
                            direction,
                            i,
                            image,
                            *bounds[image],
                            *rect,
                            *pivot,
                            scale,
                            str(flip).lower(),
                        )
                    )
                    counts["frame_slots"] += 1
    require(len(units) == 40, "Expected 40 art units")
    return output.getvalue(), {
        "actors": len(actors),
        "art_units": len(units),
        "atlases": len(bounds),
        "catalog_sha256": CATALOG_SHA,
        **counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        tsv, summary = scan(archive)
    args.inventory.write_bytes(tsv.encode("utf-8"))
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
