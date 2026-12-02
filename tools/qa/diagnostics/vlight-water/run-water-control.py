"""Plan or collect an independent water-only side experiment with exact runtime exports."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from water_contract import JsonObject, planned_rows

from tools.qa.world.lighting import contract as shared
from tools.qa.world.lighting.daycycle import collect as calendar
from tools.qa.world.lighting.quality import collect as quality

# The workflow runs this CLI from the exact PR118 source checkout.
ENGINE_SHA256: str = import_module("tools.qa.performance.quality_profiles.origin").ENGINE_SHA256

Capture = Callable[[Path, Path, str, dict[str, bytes], bool], JsonObject]

PINS: JsonObject = json.loads(Path(__file__).with_name("pins.json").read_text())
CANDIDATE = PINS["runtime"]["candidate"]["commit"]
PARENT = "57126d3f99901ea15939bf35e95327a5c7d3c480"
BACKGROUND = "scripts/world_background.gd"
BACKGROUND_STOCK_BLOB = "5d90e0631925d76e1e1809d1fac464c9c82ae500"
OVERLAY = {
    BACKGROUND: "b408323892975a063be09f8bdf300562eb3cf3667eae74575ce585b284530bc6",
    "tools/qa/world/lighting/inventory_cases.gd": "16f352cc5e4d2290790485745f0c634a032ccd919ce4e6fae3e6c4510e3cab04",
    "tools/qa/world/lighting/daycycle/capture.gd": "70eb347080fddca678579e7920bddb1f746cb718f6312c551c91c7ad94719c01",
    "tools/qa/world/lighting/quality/capture.gd": "3cb625a8b4be7d285f7c29b20f35cc7ce81febee6f4a2fc9a76e2c3660af76c2",
}
RUNNERS = {
    "calendar": (calendar.c.INPUTS, calendar.run_variant),
    "quality": (quality.c.INPUTS, quality.variant),
}


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def tree(commit: str) -> str:
    return shared.git("rev-parse", commit + "^{tree}").decode().strip()


def cases(overlay: Path) -> Iterator[tuple[JsonObject, dict[str, bytes], Capture]]:
    head = shared.git("rev-parse", "HEAD").decode().strip()
    require(head == CANDIDATE, "run from the original exact candidate checkout")
    require(shared.git("rev-parse", "HEAD^").decode().strip() == PARENT, "parent drift")
    patched = {}
    for name, want in OVERLAY.items():
        path = overlay / name
        require(path.is_file() and not path.is_symlink(), "missing QA overlay " + name)
        patched[name] = path.read_bytes()
        require(digest(patched[name]) == want, "QA overlay drift " + name)
    for label, ref in PINS["runtime"].items():
        commit = ref["commit"]
        runtime_tree = tree(commit)
        require(runtime_tree == ref["tree"], "runtime tree drift: " + label)
        for suite, (paths, capture) in RUNNERS.items():
            inputs = {
                path: patched.get(path) or shared.git("show", commit + ":" + path)
                for path in (*paths, BACKGROUND)
            }
            for mode in ("native", "full"):
                state = {
                    "name": f"{label}-{suite}-{mode}",
                    "suite": suite,
                    "mode": mode,
                    "runtime_commit": commit,
                    "runtime_tree": runtime_tree,
                    "kind": PINS["kind"],
                    "acceptance": False,
                    "qa_overlay": {name: sha for name, sha in OVERLAY.items() if name in inputs},
                    "input_hashes": {name: digest(raw) for name, raw in inputs.items()},
                    "launches": ["profile", "import", "check-only", "1152", "1280"],
                    "engine_sha256": ENGINE_SHA256,
                    "source": "planning",
                }
                yield state, inputs, capture


def capture_with_water_overlay(
    capture: Capture, case: Path, engine: Path, commit: str, inputs: dict[str, bytes]
) -> JsonObject:
    """Keep the stock export checks and pin the one replaced production blob for this case."""
    require(digest(inputs[BACKGROUND]) == OVERLAY[BACKGROUND], "diagnostic background drift")
    expected = calendar.c.blobs(commit)
    require(
        expected[BACKGROUND] == BACKGROUND_STOCK_BLOB,
        "stock background blob differs",
    )
    expected[BACKGROUND] = calendar.c.blob_id(inputs[BACKGROUND])

    def effective_blobs(requested: str) -> dict[str, str]:
        require(requested == commit, "diagnostic export requested another commit")
        return dict(expected)

    # The separate diagnostic CLI reuses both stock collectors and their exact byte checks.
    with (
        patch.object(calendar.c, "blobs", effective_blobs),
        patch.object(quality.c, "blobs", effective_blobs),
    ):
        result = capture(case, engine, commit, inputs, False)
    manifest = json.loads((case / "production-blobs.json").read_text())
    require(manifest == expected, "effective diagnostic production manifest differs")
    return result


def cleanup_export(case: Path, suite: str) -> bool:
    """Discard only the freshly owned stock project's disposable files."""
    project = case / "project"
    archive = case / ("project.tar" if suite == "calendar" else "source.tar")
    require(case.resolve() == case and not case.is_symlink(), "foreign case directory")
    require(
        not project.is_symlink()
        and (not project.exists() or project.is_dir())
        and not archive.is_symlink()
        and (not archive.exists() or archive.is_file()),
        "refused to remove a foreign export: " + str(case),
    )
    if project.is_dir():
        shutil.rmtree(project)
    if archive.is_file():
        archive.unlink()
    return not project.exists() and not archive.exists()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    plan = list(cases(args.overlay))
    if "expected_plan_sha256" in PINS:
        require(
            [row for row, _, _ in plan] == planned_rows(PINS),
            "computed Git inputs differ from the pinned plan",
        )
    if args.output is None:
        print(json.dumps([row for row, _, _ in plan], indent=2))
        return

    require(
        sys.platform == "linux" and bool(os.environ.get("DISPLAY")),
        "remote Linux/X11 required",
    )
    require(
        not shared.git("status", "--porcelain", "--untracked-files=all"),
        "checkout is dirty",
    )
    engine = Path(os.environ["FARM_GODOT_BIN"]).resolve(strict=True)
    with engine.open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == ENGINE_SHA256,
            "engine SHA differs",
        )
    require([row for row, _, _ in plan] == planned_rows(PINS), "unsealed collection plan")
    require(PINS["engine_sha256"] == ENGINE_SHA256, "pinned engine differs")
    output = shared.fresh_output(args.output)
    (output / "diagnostic-source.json").write_text(json.dumps(PINS, indent=2) + "\n")
    inputs_root = output / "inputs"
    inputs_root.mkdir()
    for _, inputs, _ in plan:
        for raw in inputs.values():
            path = inputs_root / digest(raw)
            if not path.exists():
                with path.open("xb") as stream:
                    stream.write(raw)
    for plan_row, inputs, capture in plan:
        row = dict(plan_row)
        case = output / row["name"]
        require(
            not case.exists() and not case.is_symlink(),
            "export path was already present",
        )
        receipt = output / (row["name"] + ".json")
        row["source"] = "incomplete native X11 diagnostic"
        row["disk"] = {"free_before_export": shutil.disk_usage(output).free}
        receipt.write_text(json.dumps(row, indent=2) + "\n")
        print(
            f"{row['name']}: free before export {row['disk']['free_before_export']} bytes",
            flush=True,
        )
        os.environ["FARM_VLIGHT_WATER_CONTROL"] = row["mode"]
        try:
            result = capture_with_water_overlay(
                capture, case, engine, row["runtime_commit"], inputs
            )
            require(result["tree"] == row["runtime_tree"], "observed tree differs")
            row["captures"] = result
            row["raw_sha256"] = {
                path.relative_to(case).as_posix(): digest(path.read_bytes())
                for path in sorted(case.rglob("*"))
                if path.is_file() and "project" not in path.relative_to(case).parts
            }
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            row["failure"] = f"{type(error).__name__}: {error}"
            print(f"{row['name']}: {row['failure']}", flush=True)
            raise
        finally:
            row["disk"]["free_before_cleanup"] = shutil.disk_usage(output).free
            try:
                row["disk"]["owned_export_removed"] = cleanup_export(case, row["suite"])
            finally:
                row["disk"]["free_after_cleanup"] = shutil.disk_usage(output).free
                print(
                    f"{row['name']}: free after export cleanup {row['disk']['free_after_cleanup']} bytes",
                    flush=True,
                )
                receipt.write_text(json.dumps(row, indent=2) + "\n")
        row["source"] = "complete native X11 diagnostic"
        receipt.write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    main()
