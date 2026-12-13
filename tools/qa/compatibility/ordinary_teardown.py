"""Run the separate verbose-teardown role from the pinned ordinary-entry source."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

if TYPE_CHECKING:
    from tools.qa.compatibility.ordinary_entry import hosted as stock
else:
    # Keep the root tools package unloaded until stock Quality enters the pinned runtime.
    stock_path = Path(__file__).resolve().parent / "ordinary_entry" / "hosted.py"
    stock_spec = importlib.util.spec_from_file_location("ordinary_entry_hosted", stock_path)
    if stock_spec is None or stock_spec.loader is None:
        raise ImportError("cannot load the pinned ordinary-entry runner")
    stock = importlib.util.module_from_spec(stock_spec)
    stock_spec.loader.exec_module(stock)

SOURCE = "91189b1088fc95c8468f1aef7ce859e9a1651817"
SOURCE_TREE = "ff250dbf77b38e74e411a13458eb87ffd20cf9a7"
BASE = "5595d8c98e9ddc005ad7d15acc932bc80e8caae5"
BASE_TREE = "d19496e5af69ef1627dba4b13b6204060ca657d1"
BASE_BRANCH = "codex/vrelease004-ordinary-entry-x11"
RUNTIME = "9bee83c1f1680d71b7c6ef4326f36ea0c08b73bb"
INHERITED_SOURCE = (
    "4782a49400e63a6e50c3c242e741ecc573c054ad",
    "c152b775998e57b7ec85129ea30c11ef03a84811",
    "fc7161f5f959c9aefae20b60a1caad1dbb523a8b",
)
INVENTORY = {
    "blob_bytes": 8327626723,
    "files": 30797,
    "sha256": "f0d877f788556ea4c80a955a8219086a3ed0e02538ce2c5914778b6c0f5b585e",
}
RUNTIME_PROJECT = "ff6cfc7455cddc2c9e052550d742153c7dd5f76b024125615b3ec75630a835f1"
RUNTIME_PLAN = "ad63ad74a3cfd5b95eaf951940c842d763aebc966d0d953e64754d33d71c9cc4"
RUNTIME_PINS = "1f7814564a6e52af608a8c826f233b75513f4e2cd93ef213c51733fa0a6e86ad"
BRANCH = "codex/vrelease004-ordinary-x11-teardown-import-origin"
SCRIPT = "tools/qa/compatibility/ordinary_teardown.py"
WORKFLOW = ".github/workflows/vrelease004-ordinary-teardown-x11.yml"
WORK = "ordinary-teardown-x11-work"
UPLOAD = "ordinary-teardown-x11-upload"
SCOPE = "vrelease004-ordinary-x11-v3-verbose-teardown"
ORIGINAL_PYTHON = "e6bebe7992fbcd9d08b808634436eb9ef9ad05f4014adea439514e888ac3a077"
VERBOSE_PYTHON = "79d7eb61413e8f39d4ad1365d1c47b05bacd7780f636e90a908b6b7521d6cd4f"
STOCK_HOSTED = "537de311fc39662c4ef90d80c4cfba84b088c635384b22794df813f81b004903"
STOCK_PINS = "969d91532ca972b07130527066c1a1711204e938d591dfc569442c2dfaeb1f37"
STOCK_WORKFLOW = "78dfbf8566319fedf4360470090a2b3ee2cf8458b64f62cc630fb05d83231e86"
VERSION_BLOBS = {
    "VERSION": "707b052dbe439adb7fcea54160d7c1766f916def",
    "project.godot": "67c556646cb458df4d91757240d263faca5d7523",
    "Бабушкина ферма.app/Contents/Info.plist": "e45bc391fd921da7c3de5d100eeedc07b6f790c9",
}


def verbose_reader(original: bytes) -> bytes:
    stock.need(hashlib.sha256(original).hexdigest() == ORIGINAL_PYTHON, "foreign stock reader")
    scope = b'\nSCOPE = "vrelease004-ordinary-x11-v3"\n'
    audio = b'        "Dummy",\n    ]'
    stock.need(original.count(scope) == original.count(audio) == 1, "foreign diagnostic anchors")
    result = original.replace(scope, b'\nSCOPE = "' + SCOPE.encode() + b'"\n').replace(
        audio, b'        "Dummy",\n        "--verbose",\n    ]'
    )
    stock.need(hashlib.sha256(result).hexdigest() == VERBOSE_PYTHON, "foreign diagnostic reader")
    return result


def expect_event(event: stock.Json, head: str, base: str) -> None:
    pull = event["pull_request"]
    stock.need(
        event.get("action") == "opened"
        and pull["draft"] is True
        and pull["head"]["repo"]["full_name"] == stock.REPOSITORY
        and pull["head"]["ref"] == BRANCH
        and pull["head"]["sha"] == head
        and pull["base"]["repo"]["full_name"] == stock.REPOSITORY
        and pull["base"]["ref"] == BASE_BRANCH
        and pull["base"]["sha"] == base
        and re.fullmatch(r"[0-9a-f]{40}", head),
        "requires an exact same-repository diagnostic draft on the pinned PR head",
    )


def validate_source(workspace: Path, head: str) -> stock.Json:
    with patch.object(stock, "expect_event", expect_event):
        stock.check_context(workspace, head, SOURCE)
    parents = stock.git(workspace, "--no-replace-objects", "rev-list", "--parents", "-n1", head)
    stock.need(parents.split() == [head.encode(), SOURCE.encode()], "foreign diagnostic parent")
    source_tree = stock.git(workspace, "--no-replace-objects", "rev-parse", SOURCE + "^{tree}")
    stock.need(source_tree.strip() == SOURCE_TREE.encode(), "foreign source tree")
    delta = stock.git(
        workspace,
        "--no-replace-objects",
        "diff",
        "--no-renames",
        "--name-status",
        "-z",
        SOURCE,
        head,
        "--",
    )
    expected_paths = {SCRIPT: "A", WORKFLOW: "A", **dict.fromkeys(VERSION_BLOBS, "M")}
    expected = b"".join(
        f"{status}\0{path}\0".encode() for path, status in sorted(expected_paths.items())
    )
    stock.need(delta == expected, "foreign diagnostic changes")
    for path in (SCRIPT, WORKFLOW):
        entry = stock.git(workspace, "--no-replace-objects", "ls-tree", head, "--", path)
        stock.need(entry.startswith(b"100644 blob "), "foreign diagnostic file mode")
    version_entries = stock.git(
        workspace, "--no-replace-objects", "ls-tree", "-z", head, "--", *VERSION_BLOBS
    )
    expected_versions = b"".join(
        f"100644 blob {blob}\t{path}\0".encode() for path, blob in sorted(VERSION_BLOBS.items())
    )
    stock.need(version_entries == expected_versions, "foreign stock version metadata")
    original = workspace / stock.LEAF
    stock.need(
        Path(__file__).resolve() == workspace / SCRIPT
        and stock.__file__ is not None
        and Path(stock.__file__).resolve() == original / "hosted.py"
        and stock.sha(original / "hosted.py") == STOCK_HOSTED
        and stock.sha(original / "hosted-pins.json") == STOCK_PINS,
        "foreign diagnostic launcher or stock runner",
    )
    workflow = stock.git(
        workspace,
        "--no-replace-objects",
        "show",
        head + ":.github/workflows/vrelease004-ordinary-entry-x11.yml",
    )
    stock.need(hashlib.sha256(workflow).hexdigest() == STOCK_WORKFLOW, "ordinary workflow changed")
    stock.need(stock.sha(original / "ordinary.py.in") == ORIGINAL_PYTHON, "foreign ordinary reader")
    pins = stock.json_read(original / "hosted-pins.json")
    stock.need(
        (pins["head"], pins["tree"], pins["runtime_tree"]) == INHERITED_SOURCE,
        "foreign inherited runtime pins",
    )
    return pins | {
        "head": BASE,
        "tree": BASE_TREE,
        "runtime_tree": RUNTIME,
        "inventory": INVENTORY,
        "quality": pins["quality"] | {"project.godot": RUNTIME_PROJECT},
        "kit": pins["kit"] | {"plan.json": RUNTIME_PLAN},
    }


def attempt(head: str) -> stock.Json:
    run = os.environ["GITHUB_RUN_ID"]
    number = os.environ["GITHUB_RUN_ATTEMPT"]
    stock.need(re.fullmatch(r"[1-9][0-9]*", run) and number == "1", "requires the opening attempt")
    return {
        "qa_head": head,
        "draft_base_ref": BASE_BRANCH,
        "draft_head_ref": BRANCH,
        "base_head": BASE,
        "base_tree": BASE_TREE,
        "source_head": SOURCE,
        "source_tree": SOURCE_TREE,
        "runtime_tree": RUNTIME,
        "hosted_pins_sha256": RUNTIME_PINS,
        "diagnostic_only": True,
        "diagnostic_scope": SCOPE,
        "godot_argv_addition": ["--verbose"],
        "published_version": "0.0.557",
        "reader_sha256": VERBOSE_PYTHON,
        "run_id": run,
        "run_attempt": number,
    }


class VerboseRunner(stock.Runner):
    def prepare(self) -> None:
        inherited = stock.HERE
        plan = stock.json_read(inherited / "plan.json")
        stock.need(
            (plan["head"], plan["base_tree"], plan["tree"]) == INHERITED_SOURCE,
            "foreign inherited runtime plan",
        )
        rebound = self.private / "rebound-source"
        rebound.mkdir(mode=0o700)
        stock.json_write(
            rebound / "plan.json", plan | {"head": BASE, "base_tree": BASE_TREE, "tree": RUNTIME}
        )
        stock.json_write(rebound / "hosted-pins.json", self.pins)
        stock.need(
            stock.sha(rebound / "plan.json") == RUNTIME_PLAN
            and stock.sha(rebound / "hosted-pins.json") == RUNTIME_PINS,
            "foreign rebased diagnostic kit",
        )
        for name in ("ordinary.py.in", "ordinary-entry.patch.b64"):
            shutil.copyfile(inherited / name, rebound / name)
        with patch.object(stock, "HERE", rebound):
            super().prepare()
        path = self.kit / "ordinary.py"
        derived = verbose_reader(stock.bounded_bytes(path, stock.MIB))
        stage = path.with_suffix(".verbose")
        with stage.open("xb") as output:
            output.write(derived)
        stage.replace(path)


def execute(phase: str, head: str, work: Path, upload: Path | None) -> None:
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    pins = validate_source(workspace, head)
    root = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    stock.need(work == root / WORK, "foreign diagnostic scratch path")
    marker = work / "raw/setup/qa.json"
    receipt = attempt(head)
    if phase == "preflight":
        work.mkdir(mode=0o700)
        for name in ("setup", "quality", "runtime", "window"):
            (work / "raw" / name).mkdir(mode=0o700, parents=True)
        (work / "private").mkdir(mode=0o700)
        stock.json_write(marker, receipt)
        stock.disk(work, work / "raw/setup/before-fetch.space.json", stock.BEFORE_FETCH, 100_000)
        return
    stock.need(
        work.resolve(strict=True) == work and stock.json_read(marker) == receipt,
        "foreign preflight",
    )
    if phase == "upload":
        if upload != root / UPLOAD:
            raise ValueError("foreign diagnostic upload path")
        print(stock.stage_upload(work, upload))
        return
    space = stock.json_read(work / "raw/setup/before-fetch.space.json")
    stock.need(
        space["minimum_bytes"] == stock.BEFORE_FETCH
        and space["minimum_inodes"] == 100_000
        and space["free_bytes"] >= space["minimum_bytes"]
        and space["free_inodes"] >= space["minimum_inodes"],
        "diagnostic preflight did not admit the run",
    )
    runner = VerboseRunner(work, pins)
    actions = (runner.prepare, runner.quality, runner.runtime_import, runner.x11, runner.verify)
    stock.conduct(list(zip(stock.PHASES, actions, strict=True)), runner.raw)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("preflight", "run", "upload"))
    parser.add_argument("--qa-head", required=True)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--upload", type=Path)
    args = parser.parse_args()
    try:
        execute(args.phase, args.qa_head, args.work, args.upload)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"ordinary-teardown: {exc}\n")


if __name__ == "__main__":
    main()
