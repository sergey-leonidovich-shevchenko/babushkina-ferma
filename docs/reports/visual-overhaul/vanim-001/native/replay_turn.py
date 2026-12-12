"""Decode the retained turn pair and regenerate the report's lossless examples."""

from __future__ import annotations

import argparse
import json
from math import floor
from pathlib import Path

from PIL import Image
from replay import BASE, SIZE, check_files, digest, require

TREE = "28b6ae28bc3bcbc3bb43141b8e3e0238b0e06b3c"
RELEASE = "492adbddd11e96f8bda4946fa00d626a30d23f842535007acff8e53c8e3a015d"
PHASES = (
    "apply-check",
    "apply",
    "strict-mirror",
    "strict-import",
    "check-0",
    "cold",
    "cold-evidence",
    "pair",
    "read",
)
STRIPS = {"hero": (61, 62, 597, 631), "miron": (106, 107, 172, 173)}
EXTRA_TICKS = (0, 1, 121, 122, 630, 633)
POSE_FIELDS = (
    "direction",
    "moving",
    "ground",
    "screen_ground",
    "source",
    "texture",
    "submitted_texture",
    "pivot",
    "scale",
    "destination",
)
TILE = (104, 104)
GAP = 4


def json_at(path: Path) -> dict:
    return json.loads(path.read_bytes())


def read_frames(root: Path) -> tuple[dict, dict, dict]:
    launch = json_at(root / "launch.json")
    capture = json_at(root / "capture.json")
    require(
        launch["exit"] == 0
        and launch["mode"] == "native"
        and launch["base"] == BASE
        and launch["tree"] == TREE
        and capture["pid"] == launch["pid"]
        and capture["profile"] == launch["profile"]
        and capture["finished"]
        and not capture["errors"]
        and not capture["route_errors"],
        f"{root.name} launch",
    )
    check_files(root, launch["logs"] | {"capture.json": launch["capture_sha256"]})
    for log in launch["logs"]:
        require(b"ERROR:" not in (root / log).read_bytes(), f"{root.name} {log}")
    rows = {}
    for frame in capture["frames"]:
        tick = frame["post_tick"]
        packet = json.loads(frame["packet_json"])
        name = f"tick-{tick:03d}.png"
        require(
            tick not in rows
            and frame["file"] == name
            and packet["pid"] == capture["pid"]
            and packet["tick"] == tick
            and packet["process_frame"] == frame["post_process_frame"],
            f"{root.name} frame binding {tick}",
        )
        with Image.open(root / name) as image:
            require(image.format == "PNG" and image.size == SIZE, f"{root.name} PNG {tick}")
            rgba = image.convert("RGBA")
        require(digest(rgba.tobytes()) == frame["rgba_sha256"], f"{root.name} RGBA {tick}")
        rows[tick] = (frame, packet, rgba)
    require(len(rows) == 27 and len(capture["physics"]) == 634, f"{root.name} coverage")
    return launch, capture, rows


def tile(actor: str, packet: dict, image: Image.Image) -> tuple[tuple[int, ...], Image.Image]:
    x, y = (floor(value) for value in packet["poses"][actor]["screen_ground"])
    width, height = TILE
    left, top = x - width // 2, y - 92
    box = (left, top, left + width, top + height)
    require(0 <= left < box[2] <= SIZE[0] and 0 <= top < box[3] <= SIZE[1], "crop outside view")
    return box, image.crop(box)


def turn_replay(root: Path, out: Path) -> dict:
    release = json_at(root / "release.json")
    check_files(root, {"release.json": RELEASE})
    codes = {name: phase["exit"] for name, phase in release["phases"].items()}
    require(
        release["released"]
        and release["supervisor_exit"] == 0
        and release["candidate_tree_observed"] == TREE
        and set(codes) == set(PHASES)
        and set(codes.values()) == {0},
        "strict/native release",
    )
    ledger = release["evidence_sha256"]
    require(len(ledger) == 126 and release["prior_native_evidence_count"] == 144, "release scope")
    check_files(root, ledger)
    reader = "phases/read/stdout.log"
    require(
        (root / reader).read_bytes() == (root / "phases/pair/stdout.log").read_bytes(),
        "public reader differs from the pair runner",
    )
    verified = json_at(root / reader)
    require(
        verified["mode"] == "native"
        and verified["tree"] == TREE
        and verified["physics_rows_per_run"] == 634
        and verified["frames_per_run"] == 27
        and verified["stock_input_events"] == 30
        and verified["stock_transition_ticks"] == [562, 597],
        "public reader result",
    )
    pairs = [read_frames(root / f"pair/run-{n}") for n in (1, 2)]
    (_, first, a), (_, second, b) = pairs
    require(
        [first["pid"], second["pid"]] == verified["pids"]
        and first["pid"] != second["pid"]
        and first["profile"] != second["profile"],
        "distinct pair processes",
    )
    require(a.keys() == b.keys(), "different frame samples")
    for tick in a:
        frame, packet, _ = a[tick]
        other, paired, _ = b[tick]
        require(
            frame["view"] == other["view"]
            and frame["view"]["focus"]
            and all(
                tuple(frame["view"][k]) == SIZE for k in ("window", "root", "logical", "texture")
            )
            and packet["camera"] == paired["camera"]
            and packet["zoom"] == paired["zoom"] == 1.0,
            f"camera/view pair {tick}",
        )
    for x, y in zip(first["physics"], second["physics"], strict=True):
        require(
            all(x[k] == y[k] for k in ("tick", "delta", "location", "motion", "player")),
            f"physics pair {x['tick']}",
        )
    require(
        first["inputs"] == second["inputs"] and first["transitions"] == second["transitions"],
        "route inputs and transitions",
    )
    for capture in (first, second):
        require(
            all(capture["physics"][t]["motion"] == [0, 0] for t in (562, 597)),
            "portal visual motion",
        )
    selected = []
    ticks = sorted(set(EXTRA_TICKS).union(*STRIPS.values()))
    for n, (_launch, capture, rows) in enumerate(pairs, 1):
        for t in ticks:
            frame, packet, image = rows[t]
            actor_rows = {}
            for actor, pose in packet["poses"].items():
                box, crop = tile(actor, packet, image)
                actor_rows[actor] = {key: pose[key] for key in POSE_FIELDS} | {
                    "physics_ground": packet["physical"][actor],
                    "crop_bounds_xyxy_exclusive": box,
                    "crop_rgba_sha256": digest(crop.tobytes()),
                }
            name = f"pair/run-{n}/{frame['file']}"
            selected.append(
                {
                    "run": n,
                    "tick": t,
                    "draw": packet["draw"],
                    "process_frame": packet["process_frame"],
                    "camera": packet["camera"],
                    "motion": capture["physics"][t]["motion"],
                    "raw_png": name,
                    "png_sha256": ledger[name],
                    "rgba_sha256": frame["rgba_sha256"],
                    "poses": actor_rows,
                }
            )
    strips = {}
    width, height = TILE
    for actor, samples in STRIPS.items():
        strip = Image.new("RGBA", (len(samples) * (width + GAP) - GAP, 2 * height + GAP))
        for index, (_, _, rows) in enumerate(pairs):
            for column, tick in enumerate(samples):
                _, packet, image = rows[tick]
                _, crop = tile(actor, packet, image)
                strip.paste(crop, (column * (width + GAP), index * (height + GAP)))
        name = f"turn-live-{actor}.png"
        strip.save(out / name)
        strips[actor] = {
            "png": name,
            "ticks": samples,
            "tile_size": TILE,
            "rgba_sha256": digest(strip.tobytes()),
        }
    return {
        "base": BASE,
        "base_tree": "7f58b5e11f87ddc793e8677765c3ce8826431fda",
        "qa_tree": TREE,
        "release_sha256": RELEASE,
        "release_time_almaty": release["released_at_almaty"],
        "files_checked": len(ledger),
        "prior_error_release_sha256": release["predecessor_sha256"],
        "prior_evidence_files_unchanged": release["prior_native_evidence_count"],
        "phase_codes": codes,
        "reader_stdout_sha256": ledger[reader],
        "pids": verified["pids"],
        "engine": first["engine"],
        "engine_sha256": pairs[0][0]["engine_sha256"],
        "driver": first["driver"],
        "display": first["display"],
        "seed": first["seed"],
        "physics_hz": first["physics_hz"],
        "physics_rows_per_run": 634,
        "view_size": SIZE,
        "camera_matches": 27,
        "pngs_per_run": 27,
        "transitions": first["transitions"],
        "inputs": {
            f"run-{n}/{name}": ledger[f"pair/run-{n}/{name}"]
            for n in (1, 2)
            for name in ("launch.json", "capture.json", "engine.log", "stderr.log")
        },
        "selected": selected,
        "strips": strips,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "attempt", type=Path, help="retained attempt containing release.json and pair/"
    )
    parser.add_argument(
        "out", type=Path, help="directory for regenerated JSON and lossless PNG crops"
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    result = turn_replay(args.attempt, args.out)
    (args.out / "turn-live.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
