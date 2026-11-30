"""Collect one isolated VPERF-008 case on the remote GitHub Linux/X11 runner."""

import argparse
import hashlib
import json
import os
import platform
import re
import selectors
import shutil
import subprocess
import tempfile
import time
from argparse import Namespace
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image, ImageStat

from tools.common.git import parse_git_tree, regular_git_blob
from tools.qa.performance.entry_probe import observer
from tools.qa.performance.entry_probe.entry_reader import FIXTURE_CLOCK, NATIVE, read_clock
from tools.qa.performance.entry_probe.receipt import (
    ENTRY_VSYNC_MODE,
    HOST_EXIT,
    SIZE,
    check,
    host_lifetime,
    join,
    marker_from_line,
    read,
    verify_log,
)

Record = dict[str, Any]

PACKAGE = Path(__file__).resolve().parent
PROBE = "tools/qa/performance/entry_probe/probe"
PROBE_SOURCES = ("capture.gd", "make_save.gd", "shape.gd", "sink.gd", "trace.gd")
FIXTURE_POINTS = "tools/qa/camera/visual_camera_points.gd"
FIXTURE_CAMERA_REGISTRY = "docs/reports/visual-overhaul/vbase-003/camera-points.json"
GAME_EXPORT_PATHS = (
    "project.godot",
    "main.tscn",
    "VERSION",
    "assets",
    "scripts",
    "level_designs",
    FIXTURE_POINTS,
    FIXTURE_CAMERA_REGISTRY,
    "docs/.gdignore",
    "docs/reports/visual-overhaul/vbase-003/.gdignore",
)
ENGINE_SHA = "32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde"
POSE = {
    "village": {
        "expected_camera": [0, 378],
        "expected_player": [360, 648],
        "expected_action_player": [576, 500],
        "expected_zoom": 1.2,
    },
    "cabinet": {
        "expected_camera": [0, 6],
        "expected_player": [204, 456],
        "expected_action_player": [204, 456],
        "expected_zoom": 1.0,
    },
}


# Flat regions of the cabinet-only controls and the opaque storage background.
# Keep them outside the transition sweep (x=170..982) and away from glyphs.
CABINET_BACKGROUND = (245, 236, 212)
CABINET_DIM = (5, 4, 3)
CABINET_SAMPLES = (
    ((10, 10), CABINET_BACKGROUND),
    ((1128, 636), CABINET_BACKGROUND),
    ((160, 112), (100, 116, 81)),
    ((1080, 114), (223, 208, 167)),
    ((1108, 163), (223, 208, 167)),
)


def check_cabinet_surface(image: Image.Image) -> None:
    """Identify the painted cabinet with the same dimming across its controls."""
    rgb = image.convert("RGB")
    samples = [
        ImageStat.Stat(rgb.crop((x - 2, y - 2, x + 3, y + 3))).median
        for (x, y), _ in CABINET_SAMPLES
    ]
    darkening = (CABINET_BACKGROUND[0] - samples[0][0]) / (CABINET_BACKGROUND[0] - CABINET_DIM[0])
    error = "cabinet PNG does not show the storage interface"
    check(-0.01 <= darkening <= 0.35, error)
    fade = min(0.34, max(0.0, darkening))
    for measured, (_, fill) in zip(samples, CABINET_SAMPLES, strict=True):
        check(
            all(
                abs(actual - (original * (1 - fade) + shade * fade)) <= 2
                for actual, original, shade in zip(measured, fill, CABINET_DIM, strict=True)
            ),
            error,
        )


def check_village_surface(image: Image.Image) -> None:
    """Look for the broad vegetation palette of the fixed afternoon village view."""
    rgb = image.convert("RGB")
    bands = ((130, 292), (292, 453), (453, 596))
    ground_bands = 0
    for top, bottom in bands:
        pixels = rgb.crop((104, top, 1048, bottom)).resize((96, 24), Image.Resampling.BOX)
        channels = pixels.tobytes()
        green = sum(
            44 <= g <= 183 and g - r >= 5 and g - b >= 12 and r - b >= 2
            for r, g, b in zip(channels[::3], channels[1::3], channels[2::3], strict=True)
        )
        ground_bands += green >= pixels.width * pixels.height * 0.12
    check(ground_bands >= 2, "village PNG lacks the expected outdoor terrain palette")


def check_fixture_clock(path: Path, receipt: Record) -> None:
    check(
        read_clock(read(path), "frozen save")
        == read_clock(receipt, "fixture receipt")
        == FIXTURE_CLOCK,
        "frozen save and fixture receipt must agree on the fixed afternoon clock",
    )


def script_failure(path: Path) -> str | None:
    with path.open(errors="replace") as log:
        return next((line.strip() for line in log if "SCRIPT ERROR:" in line), None)


def digest(path: Path) -> str:
    check(path.is_file() and not path.is_symlink(), f"missing or redirected input: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def clean_env() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}


def git(repo: Path, *args: str) -> list[str]:
    return ["git", "--no-replace-objects", "-C", str(repo), *args]


def expected_tree(repo: Path, head: str) -> str:
    check(re.fullmatch(r"[a-f0-9]{40}", head), "full SHA required")
    actual = subprocess.check_output(git(repo, "rev-parse", f"{head}^{{commit}}"), env=clean_env())
    check(actual.decode().strip() == head, "expected an actual commit object")
    return (
        subprocess.check_output(git(repo, "rev-parse", f"{head}^{{tree}}"), env=clean_env())
        .decode()
        .strip()
    )


def extract(repo: Path, head: str, project: Path, inputs_only: bool = False) -> dict[str, str]:
    """Extract game files or replay inputs with the same observation receipt keys."""
    project.mkdir()
    detail = observer.STORAGE_DETAIL_RENDERER
    entries = parse_git_tree(
        subprocess.check_output(git(repo, "ls-tree", "-z", head, "--", detail), env=clean_env())
    )
    check(
        not entries or set(entries) == {detail} and regular_git_blob(entries[detail]),
        "unsupported storage detail renderer in Git export",
    )
    files = [*observer.anchors_for(bool(entries)), "project.godot", "main.tscn", FIXTURE_POINTS]
    paths = files if inputs_only else GAME_EXPORT_PATHS
    with subprocess.Popen(
        git(repo, "archive", head, "--", *paths), stdout=subprocess.PIPE, env=clean_env()
    ) as proc:
        assert proc.stdout is not None
        unpack = subprocess.run(
            ["tar", "-xf", "-", "-C", str(project)], stdin=proc.stdout, check=False
        )
        proc.stdout.close()
        check(unpack.returncode == 0 and proc.wait() == 0, "Git export failed")
    check(
        (project / detail).is_file() == bool(entries), "storage detail renderer lost in Git export"
    )
    observer.apply(project)
    probe = project / PROBE
    probe.mkdir(parents=True, exist_ok=True)
    for name in PROBE_SOURCES:
        shutil.copyfile(PACKAGE / "probe" / f"{name}.in", probe / name)
    return {
        name: digest(project / name)
        for name in sorted([*files, *(f"{PROBE}/{name}" for name in PROBE_SOURCES)])
    }


def xdg(folder: Path) -> dict[str, str]:
    env = clean_env() | {"LIBGL_ALWAYS_SOFTWARE": "1"}
    for upper in ("DATA", "CONFIG", "CACHE"):
        path = folder / upper.lower()
        path.mkdir(parents=True)
        env[f"XDG_{upper}_HOME"] = str(path)
    return env


def live(
    command: list[str], env: dict[str, str], output: Path, launch: Record
) -> tuple[int, dict[str, Record]]:
    markers: dict[str, Record] = {}
    file = output / "native.log"
    with file.open("wb") as log:
        launch["host_spawn_ns"] = time.monotonic_ns()
        with subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env
        ) as process:
            launch["pid"] = process.pid
            assert process.stdout is not None
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                pending = b""
                deadline = time.monotonic() + 100
                try:
                    while time.monotonic() < deadline:
                        if not selector.select(max(0.0, deadline - time.monotonic())):
                            break
                        chunk = os.read(process.stdout.fileno(), 8192)
                        received = time.monotonic_ns()
                        log.write(chunk)
                        if not chunk:
                            code = process.wait(timeout=3)
                            launch["host_exit_ns"] = time.monotonic_ns()
                            return code, markers
                        parts = (pending + chunk).split(b"\n")
                        pending = parts.pop()
                        for line in parts:
                            row = marker_from_line(line, received)
                            if row is not None:
                                name = row["name"]
                                check(name not in markers, f"duplicate live marker: {name}")
                                markers[name] = row
                    raise TimeoutError("native capture timed out")
                finally:
                    if process.poll() is None:
                        process.kill()


def collect(args: Namespace) -> None:
    check(
        platform.system() == "Linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("DISPLAY")
        and os.environ.get("GITHUB_RUN_ID"),
        "remote X11 runner required",
    )
    reference = args.repo.resolve(strict=True)
    engine = args.engine.resolve(strict=True)
    check(digest(engine) == args.engine_sha256 == ENGINE_SHA, "unverified Godot executable")
    version = subprocess.check_output([str(engine), "--version"], text=True).strip()
    check(version.startswith("4.7.1.stable.official"), "pinned Godot 4.7.1 required")
    fixture = read(args.fixture_receipt)
    check(
        fixture["kind"] == "qa-save-draft"
        and fixture["case"] == args.case
        and fixture["location"] == "cottage_interior"
        and fixture["position"] == POSE[args.case]["expected_action_player"]
        and re.fullmatch(r"Codex-VPERF-008-save-[a-f0-9]{32}", fixture["profile"])
        and expected_tree(reference, fixture["revision"]) == fixture["tree"]
        and fixture["save_sha256"] == args.save_sha256
        and fixture["settings_sha256"] == args.settings_sha256,
        "expected matching isolated QA-save receipt",
    )
    for file, expected in ((args.save, args.save_sha256), (args.settings, args.settings_sha256)):
        check(digest(file) == expected, "QA fixture SHA differs")
    check_fixture_clock(args.save, fixture)
    output = args.output.resolve()
    check(
        reference not in output.parents and output != reference,
        "external output directory required",
    )
    output.mkdir(exist_ok=False)
    launch_id = uuid4().hex
    launch = {
        "launch_id": launch_id,
        "profile": "Codex-VPERF-008-" + launch_id,
        "revision": args.head,
        "tree": expected_tree(reference, args.head),
        "case": args.case,
        "mode": args.mode,
        "engine": version,
        "engine_sha256": args.engine_sha256,
        "save_sha256": args.save_sha256,
        "settings_sha256": args.settings_sha256,
        "display": "X11",
        "renderer": "gl_compatibility",
        "vsync_requested": ENTRY_VSYNC_MODE,
        "fresh_profile": True,
        "fresh_pid": True,
        "runner": [os.environ["GITHUB_RUN_ID"], os.environ.get("GITHUB_RUN_ATTEMPT")],
        "fixture_receipt": fixture,
        **POSE[args.case],
    }
    with tempfile.TemporaryDirectory(prefix="vperf008-export-") as temp:
        area = Path(temp).resolve()
        project = area / "project"
        launch["inputs"] = extract(reference, args.head, project)
        with (output / "import.log").open("wb") as log:
            subprocess.run(
                [str(engine), "--headless", "--editor", "--import", "--path", str(project)],
                stdout=log,
                stderr=subprocess.STDOUT,
                env=xdg(area / "import"),
                timeout=600,
                check=True,
            )
        import_error = script_failure(output / "import.log")
        check(import_error is None, f"{args.case}/{args.mode}: Godot import: {import_error}")
        check(
            all(digest(project / path) == sha for path, sha in launch["inputs"].items()),
            "import changed a measured source input",
        )
        env = xdg(area / "native")
        userdata = Path(env["XDG_DATA_HOME"]) / launch["profile"]
        userdata.mkdir()
        shutil.copyfile(args.save, userdata / "farm-save.json")
        shutil.copyfile(args.settings, userdata / "farm-settings.cfg")
        override = project / "override.cfg"
        override.write_text(
            "[application]\nconfig/use_custom_user_dir=true\n"
            f'config/custom_user_dir_name="{launch["profile"]}"\n'
        )
        command = [
            str(engine),
            "--path",
            str(project),
            "--display-driver",
            "x11",
            "--rendering-method",
            "gl_compatibility",
            "--audio-driver",
            "Dummy",
            "--log-file",
            str(output / "engine.log"),
            "--script",
            f"res://{PROBE}/capture.gd",
            "--",
            f"--case={args.case}",
            f"--mode={args.mode}",
            f"--revision={args.head}",
            f"--tree={launch['tree']}",
            f"--launch-id={launch_id}",
            f"--save-sha256={args.save_sha256}",
            f"--output={output / 'entry-events.json'}",
        ]
        launch["command"] = command
        try:
            code, markers = live(command, env, output, launch)
            write(output / "host-markers.json", markers)
            launch["exit_code"] = code
            write(
                output / HOST_EXIT,
                {key: launch[key] for key in ("pid", "launch_id", "host_exit_ns", "exit_code")},
            )
            launch["disk_settings_after"] = digest(userdata / "farm-settings.cfg")
            launch["disk_save_after"] = digest(userdata / "farm-save.json")
            live_error = script_failure(output / "native.log")
            check(
                code == 0 and live_error is None,
                f"{args.case}/{args.mode}: Godot exit {code}: {live_error or 'see native.log'}",
            )
            artifacts = [
                "entry-events.json",
                "host-markers.json",
                HOST_EXIT,
                "native.log",
                "import.log",
                "engine.log",
            ]
            if args.mode == "witness":
                artifacts.extend(("first-usable.png", "repeat-usable.png"))
            launch["artifacts"] = {name: digest(output / name) for name in artifacts}
        finally:
            write(output / "launch.json", launch)
    replay(args, output)


def replay(args: Namespace, output: Path, *, emit: bool = True, origin: str = NATIVE) -> Record:
    launch = read(output / "launch.json")
    for key, expected in (
        ("revision", args.head),
        ("tree", expected_tree(args.repo, args.head)),
        ("save_sha256", args.save_sha256),
        ("settings_sha256", args.settings_sha256),
        ("engine_sha256", args.engine_sha256),
        ("case", args.case),
        ("mode", args.mode),
    ):
        check(launch[key] == expected, f"{key}: exact expected launch input differs")
    with tempfile.TemporaryDirectory(prefix="vperf008-replay-") as temp:
        project = Path(temp).resolve() / "project"
        check(
            extract(args.repo, args.head, project, inputs_only=True) == launch["inputs"],
            "instrumented source differs from pinned Git and package",
        )
    check(
        launch["exit_code"] == 0
        and launch["disk_settings_after"] == args.settings_sha256
        and launch["disk_save_after"] == args.save_sha256,
        "incomplete run or QA profile files changed",
    )
    expected_artifacts = {
        "entry-events.json",
        "host-markers.json",
        HOST_EXIT,
        "native.log",
        "import.log",
        "engine.log",
    }
    if args.mode == "witness":
        expected_artifacts.update(("first-usable.png", "repeat-usable.png"))
    check(
        set(launch["artifacts"]) == expected_artifacts
        and all(digest(output / name) == sha for name, sha in launch["artifacts"].items()),
        "saved artifacts differ from launcher receipt",
    )
    raw = read(output / "entry-events.json")
    markers = read(output / "host-markers.json")
    verify_log(output / "native.log", launch, markers)
    report = join(raw, launch, markers, origin=origin)
    report["host_lifetime"] = host_lifetime(launch, markers, read(output / HOST_EXIT))
    if args.mode == "witness":
        for name, row in report["frames"].items():
            path = output / (name + ".png")
            check(digest(path) == row["sha256"], "frame PNG differs from raw witness")
            with Image.open(path) as image:
                check(image.format == "PNG" and list(image.size) == SIZE, "invalid frame PNG")
                image.load()
                check(
                    hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest()
                    == row["readback_rgba_sha256"],
                    f"{name}: PNG pixels differ from the independent framebuffer readback",
                )
                if args.case == "cabinet":
                    check_cabinet_surface(image)
                else:
                    check_village_surface(image)
    if emit:
        write(output / "summary.json", report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "verify"))
    for name in ("repo", "output", "engine", "save", "settings", "fixture-receipt"):
        parser.add_argument("--" + name, type=Path, required=name in ("repo", "output"))
    for name in ("head", "save-sha256", "settings-sha256"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--engine-sha256", default=ENGINE_SHA)
    parser.add_argument("--case", choices=tuple(POSE), required=True)
    parser.add_argument("--mode", choices=("timed", "witness"), required=True)
    args = parser.parse_args()
    if args.action == "collect":
        check(
            args.save and args.settings and args.engine and args.fixture_receipt,
            "engine and QA fixture paths required",
        )
        collect(args)
    else:
        replay(args, args.output.resolve(strict=True))


if __name__ == "__main__":
    main()
