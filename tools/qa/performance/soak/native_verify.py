"""Check exact X11 phases and report observable memory trends at matched home anchors."""

import argparse
import csv
import hashlib
import json
from itertools import combinations, pairwise
from pathlib import Path
from statistics import median

from PIL import Image

from tools.qa.performance.soak.native_launch import (
    EXPORT,
    GODOT_SHA256,
    GODOT_VERSION,
    PATCH,
    SLOT_NAMES,
    git,
    sha256,
)
from tools.qa.performance.soak.read_timeline import (
    EVENTS,
    JsonObject,
    read_boundaries,
    rss_samples,
    summarize,
)
from tools.qa.performance.soak.route_check import ROUTE, require, verify

MIB = 1024 * 1024
# Allow four nominal 250 ms sampling intervals, including gaps at each window edge.
MAX_RSS_GAP_US = 1_000_000
HOME_CHECKPOINT_PHASE = ROUTE["phases"].index("home-checkpoint")
QUIET_RSS_WINDOW_US = 2_000_000
FRAME_FIELDS = (
    "frame",
    "monotonic_us",
    "physics_frame",
    "frame_interval_us",
    "draw_calls",
    "static_bytes",
    "texture_bytes",
)


def read(path: Path) -> JsonObject:
    data: JsonObject = json.loads(path.read_bytes())
    require(isinstance(data, dict), f"JSON receipt is not an object: {path.name}")
    return data


def percentile(values: list[int], quantile: float) -> float:
    ordered = sorted(values)
    rank = quantile * (len(ordered) - 1)
    lower = int(rank)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)


def stats(values: list[int], factor: float = 1.0) -> JsonObject:
    return {
        label: percentile(values, q) / factor
        for label, q in (("p50", 0.5), ("p95", 0.95), ("p99", 0.99), ("max", 1.0))
    }


def frame_trace(path: Path, witnessed: dict[int, int]) -> JsonObject:
    require(len(witnessed) > 1, "not enough presented route frames")
    first, last = min(witnessed), max(witnessed)
    fields: dict[str, list[int]] = {name: [] for name in FRAME_FIELDS[3:]}
    missing = set(witnessed)
    previous_frame = previous_stamp = previous_tick = 0
    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.reader(source)
        require(tuple(next(reader)) == FRAME_FIELDS, "changed frame journal format")
        for row in reader:
            require(len(row) == len(FRAME_FIELDS), "ragged frame row")
            frame, stamp, tick, interval, *metrics = map(int, row)
            require(
                frame > 0
                and stamp > previous_stamp
                and tick >= previous_tick
                and min(metrics) >= 0
                and (
                    (previous_frame == 0 and interval == 0)
                    or (frame == previous_frame + 1 and interval == stamp - previous_stamp)
                ),
                "invalid or discontinuous frame journal",
            )
            previous_frame, previous_stamp, previous_tick = frame, stamp, tick
            if frame in witnessed:
                require(stamp == witnessed[frame], "frame clock differs from the route")
                missing.remove(frame)
            if first < frame <= last:
                for name, value in zip(FRAME_FIELDS[3:], (interval, *metrics), strict=True):
                    fields[name].append(value)
    require(not missing, "frame journal does not cover the presented route")
    return {
        "rows": len(fields["frame_interval_us"]),
        "render_interval_ms": stats(fields["frame_interval_us"], 1000),
        "draw_calls": stats(fields["draw_calls"]),
        "static_bytes": stats(fields["static_bytes"]) if min(fields["static_bytes"]) > 0 else None,
        "texture_bytes": stats(fields["texture_bytes"])
        if min(fields["texture_bytes"]) > 0
        else None,
    }


def largest_rss_gap(samples: list[JsonObject], start: int, end: int) -> int | None:
    if not samples:
        return None
    gaps = [int(samples[0]["utc_start_us"]) - start, end - int(samples[-1]["utc_end_us"])]
    gaps.extend(
        int(right["utc_start_us"]) - int(left["utc_end_us"]) for left, right in pairwise(samples)
    )
    return max(gaps)


def same_phase_memory(
    marks: list[JsonObject],
    rss: list[JsonObject],
    boundaries: list[tuple[str, JsonObject, JsonObject]],
) -> list[JsonObject]:
    begins: dict[int, int] = {}
    home_confirmed: dict[int, int] = {}
    windows = []
    for mark in marks:
        cycle = int(mark["cycle"])
        event = EVENTS[mark["event"]]
        if event == "loop-begin":
            begins[cycle] = int(mark["utc_us"])
        if event == "phase" and mark["phase"] == HOME_CHECKPOINT_PHASE:
            home_confirmed[cycle] = int(mark["utc_us"])
        if event != "loop-end":
            continue
        end = int(mark["utc_us"])
        quiet_start = end - QUIET_RSS_WINDOW_US
        confirmed = cycle in home_confirmed and home_confirmed[cycle] <= quiet_start
        overlaps = any(
            first["utc_us"] <= end and last["utc_us"] >= quiet_start
            for _, first, last in boundaries
        )
        cycle_samples = [
            item
            for item in rss
            if begins[cycle] <= item["utc_start_us"] <= item["utc_end_us"] <= end
        ]
        anchor_samples = [
            item for item in cycle_samples if confirmed and item["utc_start_us"] >= quiet_start
        ]
        peak_gap = largest_rss_gap(cycle_samples, begins[cycle], end)
        anchor_gap = largest_rss_gap(anchor_samples, quiet_start, end)
        anchor_reason = None
        if not confirmed:
            anchor_reason = "unconfirmed-home-window"
        elif overlaps:
            anchor_reason = "overlapping-cleanup"
        elif len(anchor_samples) < 4 or anchor_gap is None:
            anchor_reason = "missing-rss"
        elif anchor_gap > MAX_RSS_GAP_US:
            anchor_reason = "rss-cadence-gap"
        peak_reason = None
        if peak_gap is None:
            peak_reason = "missing-rss"
        elif peak_gap > MAX_RSS_GAP_US:
            peak_reason = "rss-cadence-gap"
        windows.append(
            {
                "cycle": cycle,
                "start_utc_us": begins[cycle],
                "anchor_rss_bytes": median(item["rss_bytes"] for item in anchor_samples)
                if anchor_reason is None
                else None,
                "peak_rss_bytes": max(item["rss_bytes"] for item in cycle_samples)
                if peak_reason is None
                else None,
                "static_bytes": mark["static_bytes"] if mark["static_bytes"] > 0 else None,
                "texture_bytes": mark["texture_bytes"] if mark["texture_bytes"] > 0 else None,
                "anchor_gap": anchor_reason,
                "peak_gap": peak_reason,
                "anchor_rss_samples": len(anchor_samples),
                "peak_rss_samples": len(cycle_samples),
                "anchor_largest_gap_us": anchor_gap,
                "peak_largest_gap_us": peak_gap,
            }
        )
    return windows


def trend(windows: list[JsonObject], field: str) -> JsonObject:
    usable = [
        row
        for row in windows[ROUTE["initial_cycles_retained_but_excluded_from_fit"] :]
        if row[field] is not None
    ]
    if len(usable) < ROUTE["minimum_tail_cycles"]:
        return {"status": "insufficient-matched-cycles", "cycles": len(usable)}
    slopes = [
        (right[field] - left[field])
        / MIB
        / ((right["start_utc_us"] - left["start_utc_us"]) / 60_000_000)
        for left, right in combinations(usable, 2)
    ]
    first, last = usable[:3], usable[-3:]
    delta = (median(row[field] for row in last) - median(row[field] for row in first)) / MIB
    slope = median(slopes)
    limits = ROUTE["draft_rss_limits"]
    return {
        "status": (
            "above-growth-limits"
            if delta > limits["delta_mib"] or slope > limits["slope_mib_per_minute"]
            else "compatible-with-plateau-at-these-limits"
        ),
        "cycles": len(usable),
        "tail_delta_mib": delta,
        "median_pair_slope_mib_per_minute": slope,
        "limits": limits,
    }


def cabinet_pixels(path: Path, actions: JsonObject) -> list[str]:
    event = next(row for row in actions["phases"] if row["phase"] == "cabinet-open")
    hashes = []
    for frame in event["data"]["selection_frames"]:
        filename = f"frame-{int(frame['frame'])}.png"
        require(frame["png"] == filename, "cabinet frame name does not match its presented ID")
        with Image.open(path / filename) as image:
            require(
                image.format == "PNG" and list(image.size) == ROUTE["window"],
                "cabinet image is not the accepted physical framebuffer",
            )
            data = image.convert("RGBA").crop((446, 262, 566, 366)).tobytes()
        actual = hashlib.sha256(data).hexdigest()
        require(actual == frame["icon_sha256"], "cabinet preview pixels differ from the producer")
        hashes.append(actual)
    require(len(hashes) == 3 and hashes[0] == hashes[2] != hashes[1], "cabinet A/B/A images differ")
    return hashes


def inspect(folder: Path, expected: str, mode: str) -> JsonObject:
    source = read(folder / "source.json")
    require(
        source["head"] == expected
        and source["tree"] == git("rev-parse", f"{expected}^{{tree}}").decode().strip()
        and source["export_git_blobs_sha256"]
        == hashlib.sha256(git("ls-tree", "-rz", expected, "--", *EXPORT)).hexdigest()
        and source["observer_patch_sha256"]
        == hashlib.sha256(git("show", f"{expected}:{PATCH}")).hexdigest(),
        "unexpected Git revision or inputs",
    )
    require(
        source["engine_sha256"] == GODOT_SHA256,
        "Godot binary differs from the pinned Linux X11 engine",
    )
    for name, digest in zip(SLOT_NAMES, ("save_sha256", "settings_sha256"), strict=True):
        require(sha256(folder / "fixture" / name) == source[digest], "fixture hash differs")
    path = folder / mode
    request = read(path / "request.json")
    actions = read(path / "actions.json")
    timeline = read(path / "timeline.json")
    rss = read(path / "rss.json")
    require(
        all(request[key] == value for key, value in source.items()), "launch differs from export"
    )
    require(
        all(
            request[key] == actions[key]
            for key in ("pid", "process_start_ticks", "run_id", "head", "mode")
        ),
        "wrong process or input revision",
    )
    require(
        actions["engine"] == GODOT_VERSION
        and isinstance(actions["renderer"], str)
        and "llvmpipe" in actions["renderer"].lower()
        and type(actions["vsync"]) is int
        and actions["vsync"] in (0, 1, 2, 3),
        "wrong pinned Godot version, Linux adapter or effective VSync",
    )
    run_mode = "replay" if mode.startswith("replay-") else mode
    require(actions["mode"] == run_mode, "mode disagrees with the evidence path")
    if run_mode != "calibration":
        calibration = read(folder / "calibration" / "actions.json")
        require(
            request["paths"] == actions["paths"] == calibration["paths"]
            and calibration["complete"],
            "timed paths differ from calibration",
        )
    route = verify(actions, timeline, run_mode, expected)
    boundaries, marks, _, _ = read_boundaries(timeline)
    issue, samples = rss_samples(timeline, rss)
    require(issue is None and len(samples) >= 20, "external RSS did not track the Godot process")
    shown = [*actions["phases"], *actions["loop_ends"]]
    for row in actions["phases"]:
        if row["phase"] == "cabinet-open":
            shown.extend(row["data"]["selection_frames"])
    witnessed = {int(row["frame"]): int(row["presented_us"]) for row in shown}
    require(len(witnessed) == len(shown), "duplicate presented route frame")
    first = int(marks[0]["mono_us"])
    last = int(marks[-1]["mono_us"])
    windows = same_phase_memory(marks, samples, boundaries)
    return {
        "source": source,
        "route": route,
        "renderer": actions["renderer"],
        "engine": actions["engine"],
        "vsync": actions["vsync"],
        "calibration_cabinet_pixel_hashes": cabinet_pixels(path, actions)
        if run_mode == "calibration"
        else None,
        "duration_seconds": (last - first) / 1_000_000,
        "frame_trace": frame_trace(path / "frames.csv", witnessed),
        "cleanup_timeline": summarize(timeline, rss),
        "rss_samples": len(samples),
        "cycle_memory": windows,
        "observed_rss_trend": {
            field: trend(windows, field) for field in ("anchor_rss_bytes", "peak_rss_bytes")
        },
        "gpu_time_ms": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument(
        "--mode",
        choices=["calibration", "replay-1", "replay-2", "replay-3", "measurement"],
        default="calibration",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            inspect(args.output, args.expected_head, args.mode), indent=2, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
