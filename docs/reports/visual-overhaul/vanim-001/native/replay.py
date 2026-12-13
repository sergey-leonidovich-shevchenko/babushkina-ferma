"""Recompute the VANIM-001 native readback summary from its preserved bundle."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops

BASE = "4b6ce2a66a7df08c136748b17408c5675783409d"
RELEASE = "f6902734197e0ff049989df4e02f4993d5372e142ccc226fdbe705f6436e596c"
ATLAS = "assets/game/enemies/slime_hurt.png"
CROP = (588, 272, 660, 345)
SIZE = (1152, 648)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def check_files(root: Path, hashes: dict[str, str]) -> None:
    for name, expected in hashes.items():
        require(digest((root / name).read_bytes()) == expected, f"SHA-256 mismatch: {name}")


def motion_summary(root: Path, admitted: dict) -> dict:
    source = json.loads((root / "source.json").read_bytes())
    route = json.loads((root / "routes.json").read_bytes())
    require(admitted["admission"] == "VALID_MOTION_PAIR", "motion reader did not accept the pair")
    require(source["camera_contract"] == admitted["camera_contract"], "motion camera contract")
    require(source["base_commit"] == admitted["base_commit"] == BASE, "motion base")
    check_files(root, source["artifacts"])
    captures = [json.loads((root / run / "capture.json").read_bytes()) for run in source["runs"]]
    first, second = captures
    for key in ("rows", "frames", "conditions", "transitions", "inputs"):
        require(first[key] == second[key], f"motion pair differs: {key}")
    require(first["pid"] != second["pid"], "motion repeats share one process")
    require(len(first["rows"]) == 631 and len(first["frames"]) == 211, "motion coverage")
    for condition in first["conditions"]:
        require(
            condition["valid"]
            and condition["focus"]
            and all(tuple(condition[key]) == SIZE for key in ("root", "texture", "window")),
            "motion view",
        )
    return admitted | {
        "actor_ids": sorted({"hero"} | {a["id"] for row in first["rows"] for a in row["actors"]}),
        "first_cameras": [row["camera"] for row in first["rows"][:2]],
        "frame_rows_per_run": len(first["frames"]),
        "physics_rows_per_run": len(first["rows"]),
        "capture_fps": route["capture_fps"],
        "physics_hz": first["physics_hz"],
        "seed": route["seed"],
        "day": route["day"],
        "start_minutes": route["minutes"],
        "focus": True,
        "size": SIZE,
        "renderer": {
            "display": first["display_server"],
            "engine": first["engine"],
            "driver": first["renderer"],
            "adapter": first["adapter"],
        },
        "capture_sha256": [source["artifacts"][f"{run}/capture.json"] for run in source["runs"]],
    }


def relative_draw_rows(rows: list[dict]) -> list[dict]:
    """Keep draw order independent of the process-local warmup count."""
    return [row | {"draw": row["draw"] - rows[0]["draw"]} for row in rows]


def observer_summary(root: Path, admitted: dict) -> tuple[dict, dict]:
    require(admitted["mode"] == "native", "observer reader mode")
    require(
        [item["role"] for item in admitted["validated"]]
        == ["coop-phases"] * 2 + ["slime-hurt"] * 2,
        "observer role matrix",
    )
    summaries = {}
    forced = {}
    pids = set()
    for role in ("coop-phases", "slime-hurt"):
        pair = [item for item in admitted["validated"] if item["role"] == role]
        paths = [root / f"{role}-{i}" / "frames" for i in (1, 2)]
        captures = []
        for item, path in zip(pair, paths, strict=True):
            require(item["mode"] == "native" and item["pid"] not in pids, f"{role} process")
            pids.add(item["pid"])
            check_files(path, {"capture.json": item["capture_sha256"]} | item["png_sha256"])
            capture = json.loads((path / "capture.json").read_bytes())
            require(capture["pid"] == item["pid"] and capture["role"] == role, f"{role} capture")
            for row in capture["rows"]:
                window = row["window"]
                require(
                    window["focus"]
                    and row["zoom"] == 1
                    and row["reduced_motion"]
                    and all(
                        tuple(window[key]) == SIZE
                        for key in ("root", "texture", "viewport", "window")
                    ),
                    f"{role} view",
                )
                with Image.open(path / row["png"]) as png:
                    require(png.format == "PNG" and png.size == SIZE, f"{role} PNG")
                    require(
                        digest(png.convert("RGBA").tobytes()) == row["rgba_sha256"], f"{role} RGBA"
                    )
            captures.append(capture)
        first, second = captures
        for key in ("events", "feed"):
            require(first[key] == second[key], f"observer pair differs: {role} {key}")
        require(
            relative_draw_rows(first["rows"]) == relative_draw_rows(second["rows"]),
            f"{role} draw sequence",
        )
        require(pair[0]["observed"] == pair[1]["observed"], f"{role} reader observations")
        require(pair[0]["png_sha256"] == pair[1]["png_sha256"], f"{role} PNG pairs")
        rows = first["rows"]
        require(
            len(rows) == len(pair[0]["png_sha256"]) == (5 if role == "coop-phases" else 36),
            f"{role} coverage",
        )
        for key in ("camera", "player", "seed", "zoom", "reduced_motion"):
            require(all(row[key] == rows[0][key] for row in rows), f"{role} changed {key}")
        summary = {
            key: rows[0][key] for key in ("camera", "player", "seed", "zoom", "reduced_motion")
        }
        summary.update(
            size=SIZE,
            step_mode=first["step_mode"],
            png_per_process=len(rows),
            observed=pair[0]["observed"],
            events=first["events"],
            feed=first["feed"],
            capture_sha256=[item["capture_sha256"] for item in pair],
            png_sha256=pair[0]["png_sha256"],
        )
        if role == "coop-phases":
            summary["poses"] = [
                {
                    "phase": row["id"],
                    "origin": row["origin"],
                    "minutes": row["minutes"],
                    "packets": row["packets"],
                }
                for row in rows
            ]
        else:
            forced = {row["id"]: row for row in rows if row["origin"] == "qa-forced-draw"}
            require(set(forced) == {"forced-4", "forced-5"}, "forced frames mislabeled")
        summaries[role] = summary
    return summaries, forced


def pixel_comparison(repo: Path, root: Path, forced: dict, out: Path) -> dict:
    atlas_data = subprocess.check_output(["git", "-C", str(repo), "show", f"{BASE}:{ATLAS}"])
    with Image.open(BytesIO(atlas_data)) as atlas:
        atlas.load()
        width, height = atlas.size
    frames = {}
    images = []
    for i in (4, 5):
        name = f"forced-{i}"
        row = forced[name]
        packet = row["packets"]["slime"]
        x, y, w, h = packet["source"]
        require(packet["index"] == i and tuple(packet["atlas"]) == (width, height), name)
        with Image.open(root / "slime-hurt-1" / "frames" / row["png"]) as png:
            rgba = png.convert("RGBA")
        images.append(rgba)
        crop = rgba.crop(CROP)
        crop_name = f"slime-hurt-{i}.png"
        crop.save(out / crop_name)
        frames[name] = {
            "origin": row["origin"],
            "tick": row["tick"],
            "minutes": row["minutes"],
            "hp": row["hp"],
            "screen": packet["screen"],
            "anchor": packet["anchor"],
            "source": packet["source"],
            "in_bounds": 0 <= x <= x + w <= width and 0 <= y <= y + h <= height,
            "full_rgba_sha256": row["rgba_sha256"],
            "crop_png": crop_name,
            "crop_rgba_sha256": digest(crop.tobytes()),
        }
    difference = ImageChops.difference(*images)
    bounds = difference.getbbox(alpha_only=False)
    x, y, right, bottom = CROP
    require(
        bounds is not None
        and x <= bounds[0] < bounds[2] <= right
        and y <= bounds[1] < bounds[3] <= bottom,
        "unexpected pixels outside crop",
    )
    return {
        "atlas": ATLAS,
        "atlas_sha256": digest(atlas_data),
        "atlas_size": (width, height),
        "crop_box": CROP,
        "difference_box": bounds,
        "different_rgba_pixels": sum(any(pixel) for pixel in difference.getdata()),
        "different_pixels_outside_crop": 0,
        "frames": frames,
    }


def replay(repo: Path, root: Path, out: Path, inventory: Path) -> dict:
    check_files(root, {"release.json": RELEASE})
    release = json.loads((root / "release.json").read_bytes())
    require(
        release["released"]
        and release["supervisor_exit"] == 0
        and set(release["phase_direct_exit"].values()) == {0},
        "incomplete release",
    )
    check_files(root / "receipts", release["phase_files_sha256"])
    check_files(root, release["raw_evidence_sha256"])
    motion = motion_summary(
        root / "hero-residents", json.loads((root / "receipts/motion-read.stdout").read_bytes())
    )
    motion["overlay_tree"] = (root / "receipts/motion-tree.stdout").read_text().strip()
    observers, forced = observer_summary(
        root, json.loads((root / "receipts/read-observer.stdout").read_bytes())
    )
    ids = sorted(
        set(motion["actor_ids"] + observers["coop-phases"]["observed"]["hen_ids"] + ["slime"])
    )
    with inventory.open(encoding="utf-8", newline="") as stream:
        units = {r["actor_id"]: r["art_unit"] for r in csv.DictReader(stream, delimiter="\t")}
    return {
        "release": {
            "sha256": RELEASE,
            "released_at_almaty": release["released_at_almaty"],
            "phase_codes": release["phase_direct_exit"],
            "phase_files": len(release["phase_files_sha256"]),
            "raw_files": len(release["raw_evidence_sha256"]),
            "reader_stdout_sha256": {
                key: release["phase_files_sha256"][key]
                for key in ("motion-read.stdout", "read-observer.stdout")
            },
            "observer_tree": release["stock"]["tree"],
        },
        "inventory": {
            "ids": len(units),
            "art_units": len(set(units.values())),
            "native_id_to_art_unit": {actor: units[actor] for actor in ids},
        },
        "motion": motion,
        "observers": observers,
        "slime_atlas_edge": pixel_comparison(repo, root, forced, out),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Git repository containing the accepted base")
    parser.add_argument("bundle", type=Path, help="native bundle containing release.json")
    parser.add_argument("out", type=Path, help="directory for regenerated JSON and PNG crops")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    inventory = Path(__file__).resolve().parents[1] / "inventory.tsv"
    summary = replay(args.repo, args.bundle, args.out, inventory)
    (args.out / "evidence.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
