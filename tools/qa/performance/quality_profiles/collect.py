"""Collect the four VPERF-010 profiles sequentially with the shared X11 sampler."""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.qa.performance.pass_cost import collect as sampler
from tools.qa.performance.pass_cost import contract as shared
from tools.qa.performance.quality_profiles import night, origin, verify


def collect(path: Path, head: str) -> None:
    shared.require(
        sys.platform == "linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and bool(os.environ.get("DISPLAY")),
        "native collection requires remote GitHub Actions Linux/X11",
    )
    shared.require(
        shared.git("rev-parse", "HEAD").decode().strip() == head
        and not shared.git("status", "--porcelain", "--untracked-files=all"),
        "exact clean Git checkout required",
    )
    tree = shared.tree(head)
    engine = Path(os.environ["FARM_GODOT_BIN"]).resolve(strict=True)
    output = sampler.fresh_output(path)
    version = subprocess.check_output([str(engine), "--version"], text=True).strip()
    shared.require(version.startswith(sampler.PINNED_ENGINE), "pinned Godot 4.7.1 required")
    (output / "engine-version.txt").write_text(version + "\n")
    route_path = shared.ROOT / shared.ROUTE
    route = shared.read(route_path)
    source = {
        "schema": 2,
        "task": verify.TASK,
        "head": head,
        "tree": tree,
        "host": sampler.host(),
        "engine_sha256": shared.digest(engine),
        "runner_id": os.environ["GITHUB_RUN_ID"],
        "runner_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "repository": os.environ["GITHUB_REPOSITORY"],
        "job": os.environ["GITHUB_JOB"],
        "route_sha256": shared.digest(route_path),
        "schedule": verify.schedule(),
        "complete": False,
    }
    origin.validate_source(source)
    script_sha = origin.git_digest(head, verify.CAPTURE)
    shared.write(output / "source.json", source)
    with tempfile.TemporaryDirectory(prefix="vperf-010-project-") as directory:
        temporary = Path(directory)
        project = temporary / "project"
        sampler.export_project(head, project)
        shared.require(shared.digest(project / verify.CAPTURE) == script_sha, "export drift")
        sampler.import_project(engine, project, temporary / "import", output, verify.TASK)
        for run, profile, seconds in verify.schedule():
            runtime = temporary / f"{run}-{profile}"
            runtime.mkdir()
            target = output / run / profile
            print(f"{verify.TASK} {run}/{profile} {seconds}s", flush=True)
            sampler.capture(
                engine,
                project,
                target,
                runtime,
                profile,
                seconds,
                task=verify.TASK,
                script=verify.CAPTURE,
                origin=origin.case_origin(
                    source, run, profile, seconds, script_sha, secrets.token_hex(16)
                ),
            )
            verify.inspect(target, run, profile, seconds, route, version, source, script_sha)
        print(f"{verify.TASK} separate stationary night witness", flush=True)
        overlay = night.prepare(project, head)
        night_runtime = temporary / "night"
        night_runtime.mkdir()
        try:
            sampler.capture(
                engine,
                project,
                output / "night",
                night_runtime,
                "night",
                0,
                task=verify.TASK,
                script=night.CAPTURE,
                timeout_seconds=180,
                origin=origin.case_origin(
                    source,
                    "night",
                    "night",
                    0,
                    overlay["outputs"][night.CAPTURE],
                    secrets.token_hex(16),
                ),
            )
        finally:
            if (output / "night").is_dir():
                shared.write(output / "night" / "overlay.json", overlay)
    source["artifacts"] = {
        name: shared.digest(shared.ordinary_file(output, name))
        for name in sorted(verify.expected_files())
    }
    source["complete"] = True
    shared.write(output / "source.json", source)
    try:
        summary = verify.verify(output, head)
    except (ValueError, TypeError, IndexError, KeyError, OSError, subprocess.SubprocessError):
        source["complete"] = False
        shared.write(output / "source.json", source)
        raise
    shared.write(output / "summary.json", summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    args = parser.parse_args()
    try:
        collect(args.output, args.expected_head)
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
