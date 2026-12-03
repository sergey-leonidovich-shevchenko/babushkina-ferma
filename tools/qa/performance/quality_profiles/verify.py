"""Verify the VPERF-010 software route measurements on one exact Git revision."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import subprocess
from pathlib import Path
from typing import Any

from tools.qa.performance.pass_cost import contract as shared
from tools.qa.performance.pass_cost import verify as route_measurement
from tools.qa.performance.quality_profiles import night, origin

TASK = "VPERF-010"
CAPTURE = "tools/qa/performance/quality_profiles/capture.gd"
METHOD = "gl_compatibility"
PROFILES = ("standard", "low", "high", "fallback")
RENDERING = {
    "standard": ("standard", "normal", True),
    "low": ("low", "low", False),
    "high": ("high", "normal", True),
    "fallback": ("off", "static", False),
}


def schedule() -> tuple[tuple[str, str, int], ...]:
    return tuple(
        (run, profile, seconds)
        for index, (run, seconds) in enumerate(shared.RUNS)
        for profile in PROFILES[index:] + PROFILES[:index]
    )


def expected_files() -> set[str]:
    return (
        {f"{run}/{profile}/{file}" for run, profile, _ in schedule() for file in shared.RUN_FILES}
        | {"engine-version.txt", "import.txt"}
        | {f"night/{name}" for name in night.RUN_FILES}
    )


def verify_quality(profile: str, initial: dict[str, Any], final: dict[str, Any]) -> None:
    light, water, animated_wind = RENDERING[profile]
    expected = {
        "requested": profile,
        "lighting": light,
        "decorative_lighting": animated_wind,
        "water_surface": water,
        "water_shader": water != "static",
        "wind_allowed": animated_wind,
        "visual_overhaul": True,
        "rendering_method": METHOD,
    }
    for endpoint in (initial, final):
        observation = endpoint["quality"]
        shared.require(
            isinstance(observation, dict)
            and observation.keys() == expected.keys()
            and all(
                type(observation[key]) is type(value) and observation[key] == value
                for key, value in expected.items()
            ),
            f"{profile}: observed rendering settings differ from the scheduled profile",
        )
        readback = endpoint["vsync"]
        shared.require(
            type(readback) is int and readback in (0, 1),
            "unexpected VSync readback",
        )


def verify_command(command: list[str], script: str = CAPTURE) -> None:
    shared.require(command.count("--") == 1, "one process argument separator required")
    engine = command[: command.index("--")]
    method_flags = [
        index
        for index, argument in enumerate(engine)
        if argument == "--rendering-method" or argument.startswith("--rendering-method=")
    ]
    shared.require(
        len(method_flags) == 1
        and engine[method_flags[0] : method_flags[0] + 2] == ["--rendering-method", METHOD],
        "launch rendering method differs from the observed method",
    )
    shared.require(
        engine.count("--script") == 1
        and engine[engine.index("--script") + 1 : engine.index("--script") + 2]
        == ["res://" + script],
        "unexpected capture script",
    )


def verify_evidence(root: Path, source: dict[str, Any], expected_head: str) -> bytes:
    tree = shared.tree(expected_head)
    route = shared.git("show", expected_head + ":" + shared.ROUTE)
    shared.require(
        source["schema"] == 2
        and source["task"] == TASK
        and source["complete"] is True
        and source["head"] == expected_head
        and source["tree"] == tree
        and source["schedule"] == [list(entry) for entry in schedule()]
        and source["route_sha256"] == hashlib.sha256(route).hexdigest()
        and re.fullmatch(r"[0-9a-f]{64}", source["engine_sha256"]),
        "manifest does not describe the exact complete profile series",
    )
    origin.validate_source(source)
    expected = expected_files()
    shared.require(set(source["artifacts"]) == expected, "incomplete profile evidence set")
    for name in sorted(expected):
        shared.require(
            shared.digest(shared.ordinary_file(root, name)) == source["artifacts"][name],
            f"evidence bytes differ: {name}",
        )
    return route


def inspect(
    path: Path,
    run: str,
    profile: str,
    seconds: int,
    route: dict[str, Any],
    version: str,
    source: dict[str, Any],
    script_sha: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    data, metrics = route_measurement.inspect(
        path,
        profile,
        seconds,
        route,
        version,
        task=TASK,
        independent_passes=("water", "shadows", "ui"),
    )
    native = data.get("native_origin", {})
    token = native.get("origin", {}).get("token", "")
    expected = origin.case_origin(source, run, profile, seconds, script_sha, token)
    launch = origin.prove_case(path, native, expected, origin.ROUTE_FILES, data)
    verify_quality(profile, data["initial"], data["final"])
    verify_command(launch["command"])
    data["host_spawn_ns"] = launch["host_spawn_ns"]
    data["host_exit_ns"] = launch["host_exit_ns"]
    data["token"] = token
    return data, {
        **metrics,
        "rendering": {phase: data[phase]["quality"] for phase in ("initial", "final")},
    }


def compare_repeats(runs: dict[str, dict[str, Any]]) -> None:
    reference = runs[shared.RUNS[0][0]]["standard"]["simulation"]
    for run, seconds in shared.RUNS:
        for profile, metrics in runs[run].items():
            simulation = metrics["simulation"]
            shared.require(
                simulation["save-before.json"] == reference["save-before.json"],
                f"{run}/{profile}: starting save differs between runs",
            )
            if seconds == shared.RUNS[0][1]:
                shared.require(
                    simulation == reference,
                    f"{run}/{profile}: equal-length repeat changed trajectory or ending state",
                )


def verify(folder: Path, expected_head: str) -> dict[str, Any]:
    root = folder.resolve(strict=True)
    source = shared.read(shared.ordinary_file(root, "source.json"))
    route = json.loads(verify_evidence(root, source, expected_head))
    version = (root / "engine-version.txt").read_text().strip()
    shared.require(version.startswith("4.7.1.stable.official"), "non-pinned engine")
    script_sha = origin.git_digest(expected_head, CAPTURE)
    runs: dict[str, dict[str, Any]] = {}
    processes: set[int] = set()
    userdata: set[str] = set()
    tokens: set[str] = set()
    mode: list[Any] | None = None
    previous_end = 0
    for run, profile, seconds in schedule():
        data, metrics = inspect(
            root / run / profile, run, profile, seconds, route, version, source, script_sha
        )
        shared.require(
            data["pid"] not in processes
            and data["profile"] not in userdata
            and data["token"] not in tokens
            and data["host_spawn_ns"] >= previous_end,
            f"{run}/{profile}: reused process, user directory or overlapping sample",
        )
        previous_end = data["host_exit_ns"]
        processes.add(data["pid"])
        userdata.add(data["profile"])
        tokens.add(data["token"])
        observed = [data["adapter"], data["refresh_hz"], data["initial"]["vsync"]]
        if mode is None:
            mode = observed
        shared.require(mode == observed, "renderer or display settings differed between runs")
        runs.setdefault(run, {})[profile] = metrics

    compare_repeats(runs)
    night_launch, night_summary = night.verify(root / "night", source)
    verify_command(night_launch["command"], night.CAPTURE)
    shared.require(
        night_launch["pid"] not in processes
        and night_launch["profile"] not in userdata
        and night_launch["token"] not in tokens
        and night_launch["host_spawn_ns"] >= previous_end,
        "night witness reused a route process, profile, token or lifetime",
    )
    comparisons = {
        run: {
            profile: route_measurement.deltas(metrics["standard"], metrics[profile])
            for profile in PROFILES[1:]
        }
        for run, metrics in runs.items()
    }
    short_p95 = {
        profile: [runs[run][profile]["frame_interval_ms"]["p95"] for run, _ in shared.RUNS[:3]]
        for profile in PROFILES
    }
    return {
        "task": TASK,
        "head": expected_head,
        "tree": source["tree"],
        "engine_sha256": source["engine_sha256"],
        "host": source["host"],
        "runner_id": source["runner_id"],
        "runner_attempt": source["runner_attempt"],
        "provenance": "capture and launcher replay; GitHub artifact admission is separate",
        "renderer": "Linux/X11, Mesa llvmpipe",
        "display_settings": mode,
        "short_p95_ms": {
            profile: {"median": statistics.median(values), "worst": max(values)}
            for profile, values in short_p95.items()
        },
        "runs": runs,
        "night": night_summary,
        "paired_deltas": comparisons,
        "hardware_budget_accepted": False,
        "gpu_time_ms": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.output, args.expected_head), ensure_ascii=False, indent=2))
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        OSError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
