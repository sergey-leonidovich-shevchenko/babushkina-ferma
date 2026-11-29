"""Run or replay the VPERF-007 route pair using the existing pass_cost tools."""

import os
import re
import statistics
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools.qa.performance.hot_path.project_export import PROJECT_PATHS, export_project
from tools.qa.performance.pass_cost import contract as contract
from tools.qa.performance.pass_cost.collect import (
    PINNED_ENGINE,
    capture,
    fresh_output,
    host,
    import_project,
)
from tools.qa.performance.pass_cost.verify import deltas, inspect

require = contract.require


def plan() -> Iterator[tuple[str, str, int]]:
    for index, (name, seconds) in enumerate(contract.RUNS):
        order = ("reference", "candidate") if index % 2 == 0 else ("candidate", "reference")
        for side in order:
            yield name, side, seconds


def expected() -> dict[str, Any]:
    refs = {"reference": os.environ["BASE"], "candidate": os.environ["CANDIDATE"]}
    require(refs["reference"] != refs["candidate"], "distinct revisions required")
    trees = {key: contract.tree(sha) for key, sha in refs.items()}
    require(
        contract.git("rev-parse", "HEAD").decode().strip() == refs["candidate"],
        "checkout must match the independently supplied candidate",
    )
    require(
        contract.git("merge-base", *refs.values()).decode().strip() == refs["reference"],
        "baseline must be the supplied accepted ancestor",
    )
    for path in (contract.CAPTURE, contract.ROUTE):
        require(
            all(
                (contract.ROOT / path).read_bytes() == contract.git("show", f"{sha}:{path}")
                for sha in refs.values()
            ),
            f"route or producer changed: {path}",
        )
    version = os.environ["ENGINE_VERSION"]
    digest = os.environ["ENGINE_SHA256"]
    require(
        version.startswith(PINNED_ENGINE) and re.fullmatch(r"[0-9a-f]{64}", digest),
        "pinned engine required",
    )
    return {
        "revisions": {key: {"head": sha, "tree": trees[key]} for key, sha in refs.items()},
        "engine_version": version,
        "engine_sha256": digest,
        "route_sha256": contract.digest(contract.ROOT / contract.ROUTE),
        "producer_sha256": contract.digest(contract.ROOT / contract.CAPTURE),
        "commands_sha256": contract.digest(Path(__file__).resolve()),
        "schedule": [list(row) for row in plan()],
        "mode": "all-passes-enabled",
        "export_paths": list(PROJECT_PATHS),
    }


def collect(output: Path, inputs: dict[str, Any]) -> None:
    require(
        sys.platform == "linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("DISPLAY")
        and os.environ.get("GITHUB_RUN_ID")
        and os.environ.get("GITHUB_RUN_ATTEMPT"),
        "native collection requires Linux/X11",
    )
    require(
        not contract.git("status", "--porcelain", "--untracked-files=all"),
        "clean candidate checkout required",
    )
    engine = Path(os.environ["FARM_GODOT_BIN"]).resolve(strict=True)
    require(
        contract.digest(engine) == inputs["engine_sha256"]
        and subprocess.check_output([str(engine), "--version"], text=True).strip()
        == inputs["engine_version"],
        "engine identity differs",
    )
    output = fresh_output(output)
    source = {
        **inputs,
        "host": host(),
        "runner": [os.environ.get(key) for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")],
        "complete": False,
    }
    contract.write(output / "source.json", source)
    route = contract.read(contract.ROOT / contract.ROUTE)
    with TemporaryDirectory(prefix="vperf-007-uninstrumented-") as directory:
        folder = Path(directory)
        for side, revision in inputs["revisions"].items():
            project = folder / (side + "-" + revision["head"])
            target = output / side
            target.mkdir()
            export_project(contract.ROOT, revision["head"], project)
            import_project(engine, project, folder / (side + "-import"), target, contract.TASK)
        for name, side, seconds in plan():
            revision = inputs["revisions"][side]
            project = folder / (side + "-" + revision["head"])
            target = output / name / side
            runtime = folder / (name + "-" + side)
            runtime.mkdir()
            print(f"{name} {side} {seconds}s", flush=True)
            capture(engine, project, target, runtime, "baseline", seconds)
            data, _ = inspect(target, "baseline", seconds, route, inputs["engine_version"])
            contract.write(
                target / "identity.json",
                {
                    **revision,
                    "experiment": [name, side, seconds],
                    "profile": data["profile"],
                    "exports": str(project),
                    "files": {
                        file: contract.digest(contract.ordinary_file(target, file))
                        for file in contract.RUN_FILES
                    },
                },
            )
    files = {f"{name}/{side}/identity.json" for name, side, _ in plan()} | {
        f"{side}/import.txt" for side in inputs["revisions"]
    }
    source["receipts"] = {file: contract.digest(output / file) for file in sorted(files)}
    source["complete"] = True
    contract.write(output / "source.json", source)


def verify(output: Path, inputs: dict[str, Any]) -> dict[str, Any]:
    output = output.resolve(strict=True)
    source = contract.read(contract.ordinary_file(output, "source.json"))
    require(
        source["complete"] is True and all(source[key] == value for key, value in inputs.items()),
        "incomplete evidence or wrong pinned source",
    )
    expected_receipts = {f"{name}/{side}/identity.json" for name, side, _ in plan()} | {
        f"{side}/import.txt" for side in inputs["revisions"]
    }
    require(set(source["receipts"]) == expected_receipts, "wrong series receipt set")
    for file, digest in source["receipts"].items():
        require(contract.digest(contract.ordinary_file(output, file)) == digest, "receipt differs")
    route = contract.read(contract.ROOT / contract.ROUTE)
    environment = None
    profiles, pids = set(), set()
    ended = 0
    results: dict[str, dict[str, dict[str, Any]]] = {}
    for name, side, seconds in plan():
        target = output / name / side
        identity = contract.read(target / "identity.json")
        revision = inputs["revisions"][side]
        launch = contract.read(target / "launch.json")
        require(
            all(identity[key] == value for key, value in revision.items())
            and identity["experiment"] == [name, side, seconds]
            and launch["profile"] == identity["profile"]
            and launch["command"][1:3] == ["--path", identity["exports"]]
            and Path(identity["exports"]).name == side + "-" + revision["head"],
            "launch belongs to a different side, run or Git revision",
        )
        require(set(identity["files"]) == set(contract.RUN_FILES), "wrong raw file set")
        for file, digest in identity["files"].items():
            require(
                contract.digest(contract.ordinary_file(target, file)) == digest, "raw file differs"
            )
        data, metrics = inspect(target, "baseline", seconds, route, inputs["engine_version"])
        setup = [data[k] for k in ("display", "driver", "adapter", "refresh_hz")]
        setup.append(data["initial"]["vsync"])
        if environment is None:
            environment = setup
        require(environment == setup, "presentation settings differ across the series")
        require(
            data["profile"] not in profiles
            and data["pid"] not in pids
            and ended <= data["utc_started"] < data["utc_ended"],
            "profile, process or measurement period reused",
        )
        profiles.add(data["profile"])
        pids.add(data["pid"])
        ended = data["utc_ended"]
        results.setdefault(name, {})[side] = metrics
    pairs = {name: deltas(runs["reference"], runs["candidate"]) for name, runs in results.items()}
    return {
        "source": source,
        "presentation": environment,
        "runs": results,
        "reference_minus_candidate": pairs,
        "short_median_p95_delta_ms": statistics.median(
            pairs[name]["frame_interval_ms"]["p95"] for name, _ in contract.RUNS[:3]
        ),
        "gpu_time_ms": None,
    }


if __name__ == "__main__":
    action, raw_output = sys.argv[1:]
    output = Path(raw_output)
    inputs = expected()
    if action == "collect":
        collect(output, inputs)
    elif action == "verify":
        summary = verify(output, inputs)
        contract.write(output.parent / "route-summary.json", summary)
    else:
        sys.exit("usage: route_commands.py collect|verify /absolute/output")
