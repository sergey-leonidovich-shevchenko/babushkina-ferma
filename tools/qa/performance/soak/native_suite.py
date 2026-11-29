"""Verify the complete set of independent VPERF-009 X11 runs."""

import argparse
import json
import re
from pathlib import Path

from tools.qa.performance.soak.native_launch import PROFILE
from tools.qa.performance.soak.native_verify import inspect, read
from tools.qa.performance.soak.route_check import JsonObject, require

CALIBRATION = "calibration"
MEASUREMENT_RUNS = (CALIBRATION, "replay-1", "replay-2", "replay-3", "measurement")


def inspect_suite(folder: Path, expected_head: str, measure: bool) -> JsonObject:
    modes = MEASUREMENT_RUNS if measure else (CALIBRATION,)
    directories = {path.name for path in folder.iterdir() if path.is_dir()}
    require(directories == {*modes, "fixture"}, "unexpected or missing run directories")
    requests = {}
    run_ids: set[str] = set()
    profiles: set[str] = set()
    process_starts: set[tuple[int, int]] = set()
    for mode in modes:
        run = folder / mode
        require(not run.is_symlink(), f"aliased run directory: {mode}")
        request = read(run / "request.json")
        run_id, profile = request["run_id"], request["profile"]
        pid, start_ticks = request["pid"], request["process_start_ticks"]
        require(
            isinstance(run_id, str)
            and re.fullmatch(r"[a-f0-9]{32}", run_id) is not None
            and isinstance(profile, str)
            and re.fullmatch(rf"{re.escape(PROFILE)}[a-f0-9]{{32}}", profile) is not None
            and type(pid) is int
            and pid > 0
            and type(start_ticks) is int
            and start_ticks > 0,
            f"invalid launch identity: {mode}",
        )
        require(run_id not in run_ids, f"duplicate run ID: {mode}")
        require(profile not in profiles, f"duplicate QA profile: {mode}")
        require((pid, start_ticks) not in process_starts, f"duplicate process start: {mode}")
        run_ids.add(run_id)
        profiles.add(profile)
        process_starts.add((pid, start_ticks))
        requests[mode] = request

    calibration = requests[CALIBRATION]
    calibration_actions = read(folder / CALIBRATION / "actions.json")
    paths = calibration_actions["paths"]
    require(
        calibration["paths"] == {}
        and calibration.get("calibration_run_id") is None
        and isinstance(paths, dict)
        and bool(paths),
        "invalid route calibration",
    )
    for mode in modes[1:]:
        request = requests[mode]
        require(
            request.get("calibration_run_id") == calibration["run_id"]
            and request["paths"] == paths,
            f"run does not belong to this calibration: {mode}",
        )

    # Every run still validates its own raw traces and the same Git and fixture files.
    summaries = {
        mode: {
            "run_id": requests[mode]["run_id"],
            "profile": requests[mode]["profile"],
            "process": [requests[mode]["pid"], requests[mode]["process_start_ticks"]],
            "summary": inspect(folder, expected_head, mode),
        }
        for mode in modes
    }
    baseline = summaries[CALIBRATION]["summary"]
    for mode in modes[1:]:
        candidate = summaries[mode]["summary"]
        require(
            all(candidate[field] == baseline[field] for field in ("engine", "renderer", "vsync")),
            f"effective renderer, Godot version or VSync differs from calibration: {mode}",
        )
    return {
        "head": expected_head,
        "mode": "measurement" if measure else CALIBRATION,
        "calibration_run_id": calibration["run_id"],
        "runs": summaries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--measure", action="store_true")
    args = parser.parse_args()
    result = inspect_suite(args.output, args.expected_head, args.measure)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
