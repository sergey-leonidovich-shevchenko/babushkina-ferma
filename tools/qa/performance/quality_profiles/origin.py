"""Compare provenance receipts from the process, launcher and Git checkout."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from tools.qa.performance.pass_cost import contract as shared

MARK = "VPERF010_ORIGIN "
TASK = "VPERF-010"
ENGINE_SHA256 = "32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde"
NATIVE_CONTEXT = (
    "head",
    "tree",
    "repository",
    "runner_id",
    "runner_attempt",
    "job",
    "engine_sha256",
)
ROUTE_FILES = (
    "frames.csv",
    "trajectory.csv",
    "save-before.json",
    "save-after.json",
    "before.png",
    "after.png",
)


def validate_source(source: dict[str, Any]) -> None:
    for key, length in (("head", 40), ("tree", 40), ("engine_sha256", 64)):
        shared.require(re.fullmatch(rf"[0-9a-f]{{{length}}}", source[key]), f"invalid native {key}")
    shared.require(
        all(re.fullmatch(r"[1-9][0-9]*", source[key]) for key in ("runner_id", "runner_attempt"))
        and source["engine_sha256"] == ENGINE_SHA256
        and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", source["repository"])
        and source["job"] == "compare-quality-profiles",
        "invalid native GitHub context or Godot executable",
    )


def case_origin(
    source: dict[str, Any], run: str, profile: str, seconds: int, script_sha: str, token: str
) -> dict[str, str]:
    return {
        **{key: source[key] for key in NATIVE_CONTEXT},
        "task": TASK,
        "run": run,
        "variant": profile,
        "seconds": str(seconds),
        "script_sha256": script_sha,
        "token": token,
    }


def git_digest(head: str, path: str) -> str:
    return hashlib.sha256(shared.git("show", f"{head}:{path}")).hexdigest()


def process_record(path: Path) -> dict[str, Any]:
    rows = [
        row.removeprefix(MARK)
        for row in path.read_text(errors="strict").splitlines()
        if row.startswith(MARK)
    ]
    shared.require(len(rows) == 1, f"expected one native process marker in {path.name}")
    return dict(json.loads(rows[0]))


def file_digest(folder: Path, name: str) -> str:
    if name.endswith(".csv"):
        with gzip.open(folder / (name + ".gz"), "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    return shared.digest(folder / name)


def prove_case(
    folder: Path,
    native: dict[str, Any],
    expected: dict[str, str],
    files: tuple[str, ...],
    run_observation: dict[str, Any],
) -> dict[str, Any]:
    launch: dict[str, Any] = shared.read(folder / "launch.json")
    observed = launch.get("process_identity", {})
    shared.require(
        re.fullmatch(r"[0-9a-f]{32}", expected["token"])
        and launch.get("origin") == expected
        and native.get("origin") == expected
        and observed.get("exe_sha256") == expected["engine_sha256"]
        and observed.get("argv") == launch["command"]
        and observed.get("exe") == launch["command"][0]
        and type(observed.get("start_ticks")) is int
        and observed["start_ticks"] > 0
        and launch["pid"] == observed["pid"] == run_observation["pid"] == native["pid"]
        and launch["profile"] == run_observation["profile"] == native["userdata"]
        and launch.get("exit_code") == 0
        and launch.get("timeout") is False,
        "native Git source, binary, schedule or kernel process differs",
    )
    start = launch["host_spawn_ns"]
    end = launch["host_exit_ns"]
    shared.require(
        type(start) is int and type(end) is int and 0 < start < end,
        "invalid native host process lifetime",
    )
    if "utc_started" in run_observation:
        shared.require(
            start
            <= round(run_observation["utc_started"] * 1e9)
            < round(run_observation["utc_ended"] * 1e9)
            <= end,
            "measurement boundaries fall outside the observed process lifetime",
        )
    shared.require(
        process_record(folder / "stdout.txt") == native
        and process_record(folder / "engine.log") == native,
        "native origin differs between the engine record and the raw logs",
    )
    shared.require(
        native["files"] == {name: file_digest(folder, name) for name in files},
        "raw capture bytes differ from the native process marker",
    )
    return launch
