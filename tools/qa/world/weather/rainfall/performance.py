"""Candidate-only paired rain overhead on the pinned VBASE-001 route."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools.qa.performance.pass_cost import collect as runner
from tools.qa.performance.pass_cost import contract as contract
from tools.qa.performance.pass_cost import verify as reader
from tools.qa.world.weather.rainfall import snapshots

TASK = "VWEATHER-002"
SCRIPT = snapshots.PREFIX + "measure.gd"
PROFILES = ("off", "standard", "low")
FRAME_SIZE = (1152, 648)
# The trajectory stores minutes from the beginning of day 1; rain starts on day 3.
RAIN_START = (3 - 1) * 1440 + 660
REFERENCE_START = 1200
SEQUENCE = (
    ("repeat-1", 30, ("off", "standard", "low")),
    ("repeat-2", 30, ("low", "off", "standard")),
    ("repeat-3", 30, ("standard", "low", "off")),
    ("long-cycle", 600, PROFILES),
)


def inputs(head: str) -> dict[str, str]:
    paths = (
        SCRIPT,
        contract.CAPTURE,
        contract.ROUTE,
        "tools/qa/camera/visual_camera_points.gd",
        str(Path(__file__).resolve().relative_to(snapshots.weather.ROOT)),
    )
    return {
        name: snapshots.weather.digest(snapshots.weather.git("show", f"{head}:{name}"))
        for name in paths
    }


def collect(output: Path, base: str, head: str) -> None:
    snapshots.need(
        sys.platform == "linux" and bool(os.environ.get("DISPLAY")), "remote X11 required"
    )
    provenance = snapshots.source(base, head)
    snapshots.need(
        snapshots.weather.git("rev-parse", "HEAD").decode().strip() == head, "wrong checkout"
    )
    snapshots.need(not snapshots.weather.git("status", "--porcelain"), "clean checkout required")
    output = runner.fresh_output(output)
    engine = Path(os.environ["FARM_GODOT_BIN"]).resolve(strict=True)
    manifest = {
        "task": TASK,
        "pass": "timed-overhead",
        "source": provenance,
        "inputs": inputs(head),
        "complete": False,
    }
    snapshots.write(output / "source.json", manifest)
    with TemporaryDirectory(prefix="rainfall-timed-", dir=output.parent) as folder:
        scratch = Path(folder)
        project = scratch / "project"
        snapshots.export(project, scratch, head, head)
        for name in inputs(head):
            destination = project / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(snapshots.weather.git("show", f"{head}:{name}"))
        production = snapshots.weather.blobs(head)
        snapshots.weather.check_export(project, production)
        runner.import_project(engine, project, scratch / "import", output, TASK)
        for group, duration, profiles in SEQUENCE:
            for profile in profiles:
                snapshots.weather.check_export(project, production)
                case = scratch / (group + "-" + profile)
                case.mkdir()
                runner.capture(
                    engine,
                    project,
                    output / group / profile,
                    case,
                    profile,
                    duration,
                    task=TASK,
                    script=SCRIPT,
                    source_revision=head,
                )
        snapshots.weather.check_export(project, production)
    manifest["hashes"] = {
        str(path.relative_to(output)): contract.digest(path)
        for path in sorted(output.rglob("*"))
        if path.is_file() and path != output / "source.json"
    }
    manifest["complete"] = True
    snapshots.write(output / "source.json", manifest)


def check_timed_trajectory(
    trajectory: list[tuple[float, ...]], data: dict[str, Any], route: dict[str, Any]
) -> None:
    reader.check_trajectory(
        [(*row[:-1], row[-1] + REFERENCE_START - RAIN_START) for row in trajectory], data, route
    )


def run_summary(
    path: Path, duration: int, profile: str, route: dict[str, Any], head: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    data = snapshots.read(path / "run.json")
    launch = snapshots.read(path / "launch.json")
    snapshots.need(
        data["task"] == TASK
        and data["schema"] == 2
        and not data["error"]
        and data["route_only"] is False
        and data["seconds"] == duration
        and data["pass"] == profile
        and data["engine"] == snapshots.ENGINE
        and "llvmpipe" in data["adapter"].lower()
        and data["driver"] == "opengl3"
        and data["display"] == "X11"
        and data["gpu_time_ms"] is None
        and data["world_scale"] == 1.2
        and data["physics_hz"] == 60
        and data["seed"] == 20261015
        and data["fps_cap"] == 0
        and data["warmup_draws"] == 120
        and not data["audio_enabled"]
        and not data["reduced_motion"]
        and data["frame_boundary"] == "frame_post_draw",
        "wrong render workload",
    )
    snapshots.need(
        launch["exit_code"] == 0
        and not launch["timeout"]
        and data["pid"] == launch["pid"]
        and data["profile"] == launch["profile"]
        and data["profile"].startswith("Codex-VWEATHER-002-")
        and launch["command"][-4].startswith("--output=")
        and launch["command"][-3:]
        == ["--profile=" + data["profile"], "--pass=" + profile, "--seconds=" + str(duration)],
        "process or launch profile differs",
    )
    boundaries = (data["initial"], data["final"])
    snapshots.need(
        launch.get("source_revision") == head
        and all(boundary.get("source_revision") == head for boundary in boundaries),
        "timed case source binding mismatch",
    )
    for boundary in boundaries:
        snapshots.need(
            boundary["valid"] is True
            and boundary["focus"] is True
            and boundary["weather"] == "rain"
            and boundary["streak_profile"] == profile
            and boundary["world_zoom"] == 1.2
            and not boundary["reduced_motion"]
            and boundary["window"] == boundary["framebuffer"] == list(FRAME_SIZE)
            and boundary["vsync"] == data["initial"]["vsync"]
            and all(boundary[key] is True for key in contract.VARIANTS[1:]),
            "rain did not stay on the same native route and profile",
        )
    for name in ("before.png", "after.png"):
        snapshots.verify_png(path / name, FRAME_SIZE)
    clock_delta = data["utc_ended"] - data["utc_started"]
    monotonic_delta = (data["sample_end_usec"] - data["sample_start_usec"]) / 1e6
    snapshots.need(abs(clock_delta - monotonic_delta) < 0.2, "sampling clocks disagree")
    trajectory = reader.csv_rows(path / "trajectory.csv.gz", contract.ROUTE_FIELDS)
    check_timed_trajectory(trajectory, data, route)
    draws = reader.csv_rows(path / "frames.csv.gz", contract.FRAME_FIELDS)
    reader.check_render_camera(draws, trajectory, tuple(route["route_start"]))
    return data, {
        **reader.frames_summary(draws, data),
        "process": reader.cpu_and_rss(
            path / "cpu-rss.json", data["utc_started"], data["utc_ended"]
        ),
        "simulation": {
            "positions_and_clock": snapshots.weather.digest(repr(trajectory).encode()),
            "save_before": contract.digest(path / "save-before.json"),
            "save_after": contract.digest(path / "save-after.json"),
        },
    }


def verify(output: Path, base: str, head: str) -> dict[str, Any]:
    manifest = snapshots.read(output / "source.json")
    snapshots.need(
        manifest["complete"]
        and manifest["task"] == TASK
        and manifest["pass"] == "timed-overhead"
        and manifest["source"] == snapshots.source(base, head)
        and manifest["inputs"] == inputs(head),
        "timed source binding mismatch",
    )
    expected = {"import.txt"} | {
        f"{group}/{profile}/{name}"
        for group, _, profiles in SEQUENCE
        for profile in profiles
        for name in contract.RUN_FILES
    }
    actual = {
        str(path.relative_to(output))
        for path in output.rglob("*")
        if path.is_file() and path != output / "source.json"
    }
    snapshots.need(actual == expected == set(manifest["hashes"]), "timed evidence coverage differs")
    snapshots.need(
        all(manifest["hashes"][name] == contract.digest(output / name) for name in expected),
        "timed evidence file hash differs",
    )
    route = snapshots.read(snapshots.weather.ROOT / contract.ROUTE)
    runs = {}
    profiles: set[str] = set()
    platform = None
    for group, duration, order in SEQUENCE:
        summaries = {}
        for profile in order:
            data, summary = run_summary(output / group / profile, duration, profile, route, head)
            config = (data["engine_build"], data["adapter"], data["initial"]["vsync"])
            if platform is None:
                platform = config
            snapshots.need(config == platform, "one rain profile used a different runner setup")
            snapshots.need(data["profile"] not in profiles, "timed profile reused")
            profiles.add(data["profile"])
            summaries[profile] = summary
        off = summaries["off"]
        for profile in ("standard", "low"):
            candidate = summaries[profile]
            snapshots.need(candidate["simulation"] == off["simulation"], "stock simulation differs")
            candidate["interval_delta_ms_vs_off"] = {
                key: value - off["frame_interval_ms"][key]
                for key, value in candidate["frame_interval_ms"].items()
            }
        runs[group] = summaries
    return {"task": TASK, "head": head, "gpu_time_ms": None, "profile_runs": runs}


def main() -> None:
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("action", choices=("collect", "verify"))
    command.add_argument("--output", type=Path, required=True)
    command.add_argument("--expected-base", required=True)
    command.add_argument("--expected-head", required=True)
    args = command.parse_args()
    if args.action == "collect":
        collect(args.output.resolve(), args.expected_base, args.expected_head)
    else:
        import json

        print(
            json.dumps(
                verify(args.output.resolve(), args.expected_base, args.expected_head), indent=2
            )
        )


if __name__ == "__main__":
    main()
