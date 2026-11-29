"""Collect or verify four independent VPERF-007 X11 storage traces."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from uuid import uuid4

from tools.qa.performance.hot_path import engine_identity
from tools.qa.performance.hot_path.project_export import export_project
from tools.qa.performance.hot_path.storage import instrument, read_diagnostics
from tools.qa.performance.hot_path.storage.read_trace import SIZE, require, validate

Record = dict[str, Any]

PACKAGE = Path(__file__).resolve().parent
TOOLS = "tools/qa/performance/hot_path/storage/probe"
ATL = "assets/game/items/ui/padded/catalog.json"
PALETTE = "scripts/presentation/paper_theme_palette.gd"
THEME = "scripts/presentation/moon_theme.gd"
RENDERERS = (
    "scripts/game_core.gd",
    "scripts/presentation/storage_grid_layout.gd",
    "scripts/game_renderer.gd",
    "scripts/presentation/storage_grid_renderer.gd",
    "scripts/systems/ui_feedback_renderer.gd",
    "scripts/systems/ui_feedback_system.gd",
    PALETTE,
    THEME,
)
PROBES = ("trace.gd", "capture.gd", "io_trace.gd")
PAYLOAD = (
    "launch.json",
    "raw.json",
    "diagnostic.json",
    "import.txt",
    "capture.txt",
    *read_diagnostics.PNG_FILES,
)
MATRIX = tuple(
    (mode, storage) for mode in ("baseline", "candidate") for storage in ("cabinet", "chest")
)


def encode(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def write(path: Path, value: object) -> None:
    with path.open("xb") as stream:
        stream.write(encode(value))


def read(path: Path) -> Record:
    require(
        path.is_file() and not path.is_symlink(),
        f"missing or redirected packet file: {path.name}",
    )
    value: object = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"packet file must contain an object: {path.name}")
    return value


def digest(path: Path) -> str:
    require(
        path.is_file() and not path.is_symlink(),
        f"missing or redirected file: {path.name}",
    )
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hashes(folder: Path, names: Iterable[str]) -> dict[str, str]:
    return {name: digest(folder / name) for name in names}


def git_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def git_command(repo: Path, *args: str) -> list[str]:
    return ["git", "--no-replace-objects", "-C", str(repo), *args]


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(git_command(repo, *args), env=git_env())


def expected_inputs(repo: Path, hashes_by_mode: dict[str, str]) -> dict[str, Record]:
    """Reproduce the hash of each instrumented reader from the selected Git bytes."""
    result = {}
    require(
        hashes_by_mode["baseline"] != hashes_by_mode["candidate"],
        "need two distinct revisions",
    )
    require(
        all(re.fullmatch(r"[0-9a-f]{40}", revision) for revision in hashes_by_mode.values()),
        "full revisions required",
    )
    git(
        repo,
        "merge-base",
        "--is-ancestor",
        hashes_by_mode["baseline"],
        hashes_by_mode["candidate"],
    )
    for mode, revision in hashes_by_mode.items():
        tree = git(repo, "rev-parse", f"{revision}^{{tree}}").decode().strip()
        require(
            git(repo, "rev-parse", f"{revision}^{{commit}}").decode().strip() == revision,
            "expected commit",
        )
        with tempfile.TemporaryDirectory(prefix="vperf007-overlay-") as directory:
            project = Path(directory).resolve()
            inputs = tuple(
                dict.fromkeys((*RENDERERS, *instrument.source_files(mode), ATL, "project.godot"))
            )
            for relative in inputs:
                path = project / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(git(repo, "show", f"{revision}:{relative}"))
            instrument.apply(project, mode)
            palette = (project / PALETTE).read_text()
            theme = (project / THEME).read_text()
            require(
                f'const SELECTED := Color("{bytes(read_diagnostics.SELECTED_FILL).hex()}")'
                in palette
                and f'const ACCENT_TEXT := Color("{bytes(read_diagnostics.SELECTED_EDGE).hex()}")'
                in palette
                and "panel(game,rect,SELECTED if selected else INSET,ACCENT if selected else EDGE)"
                in theme,
                "selected slot pixel contract changed",
            )
            atlas = read(project / ATL)["levels"][0]
            result[mode] = {
                "revision": revision,
                "tree": tree,
                "atlas": atlas,
                "inputs": hashes(project, inputs)
                | {f"{TOOLS}/{name}": digest(PACKAGE / "probe" / f"{name}.in") for name in PROBES},
            }
    require(
        result["baseline"]["inputs"][ATL] == result["candidate"]["inputs"][ATL],
        "comparison changed the trusted thumbnail atlas",
    )
    return result


def launch_record(
    mode: str, storage: str, variant: Record, engine_sha: str, version: str, identifier: str
) -> Record:
    return {
        "schema": 1,
        "mode": mode,
        "storage": storage,
        "revision": variant["revision"],
        "tree": variant["tree"],
        "inputs": variant["inputs"],
        "run_id": identifier,
        "profile": "Codex-VPERF-007-" + identifier,
        "engine_sha256": engine_sha,
        "engine_version": version,
        "window_size": SIZE,
        "display_driver": "x11",
        "rendering_method": "gl_compatibility",
        "software_gl": True,
        "reduced_motion": True,
        "seed": 20261014,
        "purpose": "storage-io-and-pixels-v1",
    }


def raw_summary(
    raw: Record, atlas: Record, launch: Record, launch_sha: str, origin: str, target: Path
) -> Record:
    require(
        launch["engine_version"] == engine_identity.CLI_VERSION
        and engine_identity.observed(raw["engine"], raw["engine_build"])
        and raw["renderer"] == launch["rendering_method"]
        and "llvmpipe" in raw["adapter"].lower(),
        "renderer or engine differs from the launch",
    )
    require(launch.get("reduced_motion") is True, "storage launch must request reduced motion")
    identity = {
        key: launch[key] for key in ("mode", "storage", "revision", "tree", "run_id", "profile")
    }
    verified = validate(raw, atlas, launch_sha256=launch_sha, origin=origin, **identity)
    summary = {
        **identity,
        "results": [
            {key: step[key] for key in ("label", "item", "status", "window", "seq")}
            for step in verified["results"]
        ],
        "diagnostic": read_diagnostics.validate(raw, verified, target),
    }
    summary["environment"] = {
        key: raw[key]
        for key in ("engine", "engine_build", "renderer", "adapter", "camera", "window_size")
    }
    return summary


def save_execution(
    arguments: list[str], folder: Path, environment: dict[str, str], log: Path, timeout: int
) -> None:
    with log.open("xb") as stream:
        result = subprocess.run(
            arguments,
            cwd=folder,
            env=environment,
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    require(result.returncode == 0, f"command exit {result.returncode} in {log.name}")
    contents = log.read_text(errors="replace")
    require(
        not any(
            text in contents for text in ("SCRIPT ERROR", "Parse Error", "Failed to load script")
        ),
        f"compiler/runtime error in {log.name}",
    )


def collect_case(
    repo: Path, target: Path, variant: Record, launch: Record, engine: Path
) -> dict[str, str]:
    mode = launch["mode"]
    target.mkdir(parents=True)
    write(target / "launch.json", launch)
    signature = digest(target / "launch.json")
    with tempfile.TemporaryDirectory(prefix=f"vperf007-{mode}-") as directory:
        scratch = Path(directory).resolve()
        project = scratch / "project"
        export_project(repo, variant["revision"], project)
        instrument.apply(project, mode)
        probe = project / TOOLS
        probe.mkdir(parents=True, exist_ok=True)
        for name in PROBES:
            shutil.copyfile(PACKAGE / "probe" / f"{name}.in", probe / name)
        require(
            hashes(project, variant["inputs"]) == variant["inputs"],
            "instrumented export does not match the launch",
        )
        profile = launch["profile"]
        with (project / "override.cfg").open("x") as stream:
            stream.write(
                f'[application]\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name="{profile}"\n'
            )
        environment = git_env() | {"LIBGL_ALWAYS_SOFTWARE": "1"}
        for suffix in ("DATA", "CONFIG", "CACHE"):
            home = scratch / suffix.lower()
            home.mkdir()
            environment[f"XDG_{suffix}_HOME"] = str(home)
        save_execution(
            [str(engine), "--headless", "--editor", "--path", str(project), "--quit"],
            project,
            environment,
            target / "import.txt",
            240,
        )
        capture_output = scratch / "observations"
        options = {
            "output": str(capture_output),
            "mode": mode,
            "storage": launch["storage"],
            "profile": profile,
            "revision": variant["revision"],
            "tree": variant["tree"],
            "run-id": launch["run_id"],
            "launch-sha256": signature,
            "reduced-motion": "true" if launch["reduced_motion"] else "false",
        }
        require(
            hashes(project, variant["inputs"]) == variant["inputs"],
            "import modified instrumented inputs",
        )
        try:
            save_execution(
                [
                    str(engine),
                    "--path",
                    str(project),
                    "--display-driver",
                    launch["display_driver"],
                    "--rendering-method",
                    launch["rendering_method"],
                    "--script",
                    f"res://{TOOLS}/capture.gd",
                    "--",
                    *(f"--{name}={value}" for name, value in options.items()),
                ],
                project,
                environment,
                target / "capture.txt",
                90,
            )
        finally:
            for filename in ("raw.json", *read_diagnostics.PNG_FILES):
                partial = capture_output / filename
                if partial.is_file():
                    shutil.copyfile(partial, target / filename)
    summary = raw_summary(
        read(target / "raw.json"),
        variant["atlas"],
        launch,
        signature,
        "godot-x11-probe",
        target,
    )
    write(target / "diagnostic.json", summary)
    return hashes(target, PAYLOAD)


def collect(
    repo: Path,
    output: Path,
    variants: dict[str, Record],
    engine: Path,
    engine_sha: str,
    version: str,
) -> None:
    require(
        platform.system() == "Linux" and os.environ.get("DISPLAY"),
        "native runner requires Linux/X11",
    )
    require(
        engine.is_absolute() and digest(engine) == engine_sha,
        "Godot binary hash mismatch",
    )
    reported = subprocess.check_output([str(engine), "--version"], text=True).strip()
    require(
        reported == version and version == engine_identity.CLI_VERSION, "unexpected Godot version"
    )
    require(
        output.resolve() == output and repo not in output.parents and output != repo,
        "external output is required",
    )
    output.mkdir(exist_ok=False)
    runs = {}
    for mode, storage in MATRIX:
        identifier = uuid4().hex
        launch = launch_record(mode, storage, variants[mode], engine_sha, version, identifier)
        tag = f"{mode}/{storage}"
        runs[tag] = {
            "run_id": identifier,
            "files": collect_case(repo, output / tag, variants[mode], launch, engine),
        }
    write(
        output / "manifest.json",
        {"schema": 1, "origin": "godot-x11-probe", "runs": runs},
    )


def verify(
    output: Path,
    variants: dict[str, Record],
    engine_sha: str,
    version: str,
    *,
    origin: str = "godot-x11-probe",
) -> Record:
    root = read(output / "manifest.json")
    require(root["schema"] == 1 and root["origin"] == origin, "wrong packet origin")
    require(
        set(root["runs"]) == {f"{mode}/{storage}" for mode, storage in MATRIX},
        "incomplete launch matrix",
    )
    results = {}
    seen = set()
    for mode, storage in MATRIX:
        tag = f"{mode}/{storage}"
        target = output / tag
        require(target.resolve() == target, "redirected run folder")
        record = root["runs"][tag]
        identifier = record["run_id"]
        require(
            isinstance(identifier, str)
            and re.fullmatch(r"[0-9a-f]{32}", identifier)
            and identifier not in seen,
            "non-unique run ID",
        )
        seen.add(identifier)
        require(
            hashes(target, PAYLOAD) == record["files"],
            f"{tag}: recorded file digests differ",
        )
        launch = read(target / "launch.json")
        expected = launch_record(mode, storage, variants[mode], engine_sha, version, identifier)
        require(launch == expected, f"{tag}: launch identity or exported source differs")
        derived = raw_summary(
            read(target / "raw.json"),
            variants[mode]["atlas"],
            launch,
            record["files"]["launch.json"],
            origin,
            target,
        )
        require(
            read(target / "diagnostic.json") == derived,
            f"{tag}: derived summary differs from raw",
        )
        results[tag] = derived
    comparisons = {}
    for storage in ("cabinet", "chest"):
        base, candidate = (results[f"{mode}/{storage}"] for mode in ("baseline", "candidate"))
        require(
            base["environment"] == candidate["environment"],
            f"{storage}: native conditions differ",
        )
        require(
            [row["item"] for row in base["results"]]
            == [row["item"] for row in candidate["results"]],
            f"{storage}: baseline and candidate selected different items",
        )
        comparisons[storage] = read_diagnostics.compare(
            output / "baseline" / storage,
            output / "candidate" / storage,
            base["diagnostic"],
            candidate["diagnostic"],
        )
    return {"origin": origin, "launches": results, "matched_pixel_crops": comparisons}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preflight", "collect", "verify"])
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--engine-sha256")
    parser.add_argument("--engine-version")
    args = parser.parse_args()
    try:
        repo = args.repo.resolve()
        variants = expected_inputs(repo, {"baseline": args.baseline, "candidate": args.candidate})
        if args.action == "preflight":
            print(
                encode(
                    {
                        mode: {key: value for key, value in row.items() if key != "atlas"}
                        for mode, row in variants.items()
                    }
                ).decode(),
                end="",
            )
            return 0
        require(
            args.output and args.engine_sha256 and args.engine_version,
            "output and pinned engine identity required",
        )
        require(
            re.fullmatch(r"[0-9a-f]{64}", args.engine_sha256),
            "full engine digest required",
        )
        output = args.output.absolute()
        if args.action == "collect":
            require(args.engine is not None, "Godot binary required")
            collect(
                repo,
                output,
                variants,
                args.engine,
                args.engine_sha256,
                args.engine_version,
            )
        print(
            encode(verify(output, variants, args.engine_sha256, args.engine_version)).decode(),
            end="",
        )
        return 0
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        print(f"VPERF-007 REJECTED: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
