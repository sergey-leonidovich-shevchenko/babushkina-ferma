"""Capture the four standard VPERF-008 route runs through the VPERF-003 protocol."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools.common.git import git_environment
from tools.qa.performance.entry_probe import run_case
from tools.qa.performance.entry_probe.entry_reader import NATIVE
from tools.qa.performance.pass_cost import collect as stock
from tools.qa.performance.pass_cost import contract as route
from tools.qa.performance.pass_cost import verify as reader

Record = dict[str, Any]
SCHEDULE = tuple((run, "baseline", seconds) for run, seconds in route.RUNS)
EXPORT_PATHS = (
    *run_case.GAME_EXPORT_PATHS,
    route.CAPTURE,
    route.ROUTE,
)


def source_contract(repo: Path, head: str, entry_path: Path) -> Record:
    tree = run_case.expected_tree(repo, head)
    entry = route.read(route.ordinary_file(entry_path.parent, entry_path.name))
    environment = entry["environment"]
    run_case.check(
        (entry["head"], entry["tree"], entry["origin"]) == (head, tree, NATIVE)
        and environment[2:5] == [run_case.ENGINE_SHA, "X11", "gl_compatibility"]
        and isinstance(environment[0], list)
        and len(environment[0]) == 2
        and all(isinstance(item, str) and item.isdigit() for item in environment[0])
        and set(entry["cases"]) == set(run_case.POSE),
        "entry matrix and standard route must use the same exact Git source and X11 run",
    )
    input_digests = {}
    for path in (
        route.ROUTE,
        route.CAPTURE,
        run_case.FIXTURE_POINTS,
        run_case.FIXTURE_CAMERA_REGISTRY,
    ):
        local = route.ROOT / path
        exact = subprocess.check_output(
            run_case.git(repo, "show", f"{head}:{path}"), env=git_environment()
        )
        run_case.check(local.read_bytes() == exact, f"standard route differs from Git: {path}")
        input_digests[path] = route.digest(local)
    return {
        "schema": 1,
        "task": "VPERF-008",
        "series": "standard-route",
        "head": head,
        "tree": tree,
        "entry_replay_sha256": route.digest(entry_path),
        "runner": environment[0],
        "source_files": input_digests,
        "export_paths": list(EXPORT_PATHS),
        "schedule": [list(item) for item in SCHEDULE],
        "engine_sha256": run_case.ENGINE_SHA,
    }


def raw_names() -> set[str]:
    return {
        f"{run}/{variant}/{name}" for run, variant, _ in SCHEDULE for name in route.RUN_FILES
    } | {"engine-version.txt", "import.txt"}


def validate_receipt(root: Path, expected: Record) -> Record:
    source: Record = route.read(route.ordinary_file(root, "source.json"))
    run_case.check(
        all(source[key] == value for key, value in expected.items()) and source["complete"] is True,
        "manifest must match the exact complete standard route source",
    )
    required = raw_names()
    run_case.check(
        set(source["artifacts"]) == required
        and {path.name for path in root.iterdir() if path.is_dir()}
        == {run for run, _, _ in SCHEDULE},
        "three short repeats and the 600-second cycle with their raw files are required",
    )
    for name in required:
        run_case.check(
            route.digest(route.ordinary_file(root, name)) == source["artifacts"][name],
            f"raw capture differs: {name}",
        )
    return source


def export_source(head: str, project: Path) -> None:
    project.mkdir()
    with subprocess.Popen(
        run_case.git(route.ROOT, "archive", head, "--", *EXPORT_PATHS),
        stdout=subprocess.PIPE,
        env=git_environment(),
    ) as archive:
        assert archive.stdout is not None
        unpack = subprocess.run(
            ["tar", "-xf", "-", "-C", str(project)], stdin=archive.stdout, check=False
        )
        archive.stdout.close()
        run_case.check(
            unpack.returncode == 0 and archive.wait() == 0,
            "standard route Git export failed",
        )


def collect(expected: Record, output: Path, engine: Path) -> None:
    run_case.check(
        sys.platform == "linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and bool(os.environ.get("DISPLAY"))
        and expected["runner"]
        == [os.environ.get("GITHUB_RUN_ID"), os.environ.get("GITHUB_RUN_ATTEMPT")],
        "collection requires the same Linux/X11 workflow attempt as the entry matrix",
    )
    head = expected["head"]
    run_case.check(
        route.git("rev-parse", "HEAD").decode().strip() == head
        and not route.git("status", "--porcelain", "--untracked-files=all"),
        "clean recorded candidate checkout required",
    )
    run_case.check(
        route.digest(engine) == expected["engine_sha256"],
        "unexpected renderer binary SHA",
    )
    version = subprocess.check_output([str(engine), "--version"], text=True).strip()
    run_case.check(version.startswith(stock.PINNED_ENGINE), "pinned Godot version required")
    output = stock.fresh_output(output)
    source = expected | {"host": stock.host(), "complete": False}
    route.write(output / "source.json", source)
    (output / "engine-version.txt").write_text(version + "\n")
    with TemporaryDirectory(prefix="vperf008-standard-route-") as scratch:
        temporary = Path(scratch)
        project = temporary / f"project-{head}"
        export_source(head, project)
        for path, sha in expected["source_files"].items():
            run_case.check(
                route.digest(project / path) == sha,
                f"exported route input differs: {path}",
            )
        stock.import_project(engine, project, temporary / "import", output, route.TASK)
        for name, variant, seconds in SCHEDULE:
            runtime = temporary / name
            runtime.mkdir()
            print(f"VPERF-008 standard route {name} ({seconds}s)", flush=True)
            stock.capture(engine, project, output / name / variant, runtime, variant, seconds)
    source["artifacts"] = {
        name: route.digest(route.ordinary_file(output, name)) for name in sorted(raw_names())
    }
    source["complete"] = True
    route.write(output / "source.json", source)


def replay(expected: Record, output: Path) -> Record:
    output = output.resolve(strict=True)
    source = validate_receipt(output, expected)
    version = route.ordinary_file(output, "engine-version.txt").read_text().strip()
    run_case.check(version.startswith(stock.PINNED_ENGINE), "pinned Godot version required")
    route_data = route.read(route.ROOT / route.ROUTE)
    setup = None
    seen_pids, seen_profiles = set(), set()
    ended = 0.0
    results: dict[str, Record] = {}
    for name, variant, seconds in SCHEDULE:
        target = output / name / variant
        launch = route.read(target / "launch.json")
        command = launch["command"]
        run_case.check(
            command[1] == "--path"
            and Path(command[2]).name == f"project-{expected['head']}"
            and command.count("--script") == 1
            and command[command.index("--script") + 1] == "res://" + route.CAPTURE,
            "raw launch does not identify the candidate Git export and scheduled collector",
        )
        data, metrics = reader.inspect(target, variant, seconds, route_data, version)
        mode = [data[key] for key in ("display", "driver", "adapter", "refresh_hz")]
        mode.append(data["initial"]["vsync"])
        if setup is None:
            setup = mode
        run_case.check(mode == setup, "native presentation settings differed")
        run_case.check(
            data["pid"] not in seen_pids
            and data["profile"] not in seen_profiles
            and ended <= data["utc_started"] < data["utc_ended"],
            "measurement process, profile or interval reused",
        )
        ended = data["utc_ended"]
        seen_pids.add(data["pid"])
        seen_profiles.add(data["profile"])
        if seconds == 30 and results:
            run_case.check(
                reader.comparable(results[SCHEDULE[0][0]], metrics),
                "short-repeat route, camera, or save drift",
            )
        results[name] = metrics
    return {
        "source": source,
        "presentation": setup,
        "runs": results,
        "gpu_time_ms": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "verify"))
    parser.add_argument("--head", required=True)
    parser.add_argument("--entry-replay", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", type=Path)
    args = parser.parse_args()
    try:
        expected = source_contract(route.ROOT, args.head, args.entry_replay.absolute())
        if args.action == "collect":
            if args.engine is None:
                parser.error("collector requires --engine")
            collect(expected, args.output, args.engine.resolve(strict=True))
        else:
            print(
                json.dumps(
                    replay(expected, args.output),
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                )
            )
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        OSError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(2, f"VPERF-008 standard route rejected: {error}\n")


if __name__ == "__main__":
    main()
