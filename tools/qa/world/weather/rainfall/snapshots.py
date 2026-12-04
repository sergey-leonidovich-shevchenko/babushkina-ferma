"""Collect and verify matched VWEATHER-002 stills on remote Linux/X11."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image

from tools.common.git import git_environment
from tools.qa.world.weather import contract as weather
from tools.qa.world.weather.collect import execute, write
from tools.qa.world.weather.rainfall import motion, receipts

PREFIX = "tools/qa/world/weather/rainfall/"
RAIN_SCRIPT = "scripts/presentation/rain_streaks.gd"
TASK_BASE = "a349fb4341a93de30028fd2e977a42cec401658f"
WIDTHS = (1152, 1280)
LOGICAL_VIEWPORT = [1152, 648]
PLACES = {"plaza": [1320, 744], "grass": [1776, 780], "water": [1668, 780], "facade": [1320, 600]}
LIGHTS = {"day": 720, "dusk": 1140, "night": 1320}
ENGINE = "4.7.1-stable (official)"
COMMON = {f"{place}-{light}" for place in PLACES for light in LIGHTS} | {
    "water-dusk-storm-standard",
    "water-dusk-storm-reduced",
}
CANDIDATE = COMMON | {
    "facade-night-low",
    "facade-night-off",
    "facade-night-reduced",
    "weather-only-standard",
    "weather-only-off",
    "weather-only-reduced",
}
RENDERER_PATHS = {
    "scripts/systems/atmosphere_renderer.gd",
    "scripts/presentation/overworld_quality.gd",
    RAIN_SCRIPT,
    RAIN_SCRIPT + ".uid",
}
QA_PATHS = (
    receipts.STATIC_SCRIPT,
    receipts.PROBE,
    "tools/qa/camera/visual_camera_points.gd",
    "tools/qa/world/weather/game.gd",
    "tools/qa/world/weather/scenarios.gd",
    "docs/reports/visual-overhaul/vbase-003/camera-points.json",
    *motion.INPUTS,
)
EXPORT = ("assets", "scripts", "main.tscn", "project.godot", "VERSION")
need = weather.need


def source(base: str, head: str) -> dict[str, Any]:
    """Allow only the accepted ancestry and this renderer's production delta."""
    for ref in (base, head):
        need(
            len(ref) == 40
            and weather.git("rev-parse", f"{ref}^{{commit}}").decode().strip() == ref,
            "exact Git commits required",
        )
    need(
        weather.git("merge-base", TASK_BASE, base).decode().strip() == TASK_BASE
        and weather.git("merge-base", base, head).decode().strip() == base,
        "baseline is outside the assigned accepted history",
    )
    difference = set(
        weather.git("diff", "--name-only", base, head, "--", *EXPORT).decode().splitlines()
    )
    need(difference <= RENDERER_PATHS | {"VERSION", "project.godot"}, "unrelated runtime changed")
    need(
        RENDERER_PATHS - {RAIN_SCRIPT + ".uid"} <= difference,
        "candidate does not contain the rainfall implementation",
    )
    old_project = weather.git("show", f"{base}:project.godot")
    old_version = weather.git("show", f"{base}:VERSION").strip()
    new_project = weather.git("show", f"{head}:project.godot")
    new_version = weather.git("show", f"{head}:VERSION").strip()
    need(
        old_project.replace(
            b'config/version="' + old_version + b'"', b'config/version="' + new_version + b'"'
        )
        == new_project,
        "project configuration changed",
    )
    return {
        "task": "VWEATHER-002",
        "pass": "static-comparison",
        "revisions": {"baseline": base, "candidate": head},
        "trees": {
            ref: weather.git("rev-parse", f"{sha}^{{tree}}").decode().strip()
            for ref, sha in (("baseline", base), ("candidate", head))
        },
        "qa": {path: weather.digest(weather.git("show", f"{head}:{path}")) for path in QA_PATHS},
    }


@contextmanager
def profile(project: Path, engine: Path, log: Path) -> Iterator[str]:
    name = "Codex-VWEATHER-002-" + uuid.uuid4().hex
    override = project / "override.cfg"
    content = (
        f'[application]\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name="{name}"\n'
    ).encode()
    with override.open("xb") as out:
        out.write(content)
    try:
        execute(
            engine, project, ["--headless", "--script", f"res://{receipts.PROBE}", "--", name], log
        )
        need(log.read_text().rstrip().endswith("/" + name), "effective profile differs")
        yield name
    finally:
        need(override.read_bytes() == content, "owned override changed")
        override.unlink()


def export(project: Path, scratch: Path, revision: str, head: str) -> None:
    project.mkdir()
    archive = scratch / "project.tar"
    with archive.open("xb") as stream:
        subprocess.run(
            ["git", "--no-replace-objects", "archive", revision, "--", *EXPORT],
            cwd=weather.ROOT,
            env=git_environment(),
            stdout=stream,
            check=True,
        )
    subprocess.run(["tar", "-xf", str(archive), "-C", str(project)], check=True)
    archive.unlink()
    for relative in QA_PATHS:
        dest = project / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(weather.git("show", f"{head}:{relative}"))


def collect(output: Path, base: str, head: str, with_motion: bool = False) -> None:
    need(sys.platform == "linux" and bool(os.environ.get("DISPLAY")), "remote Linux X11 required")
    manifest = source(base, head)
    need(weather.git("rev-parse", "HEAD").decode().strip() == head, "wrong collector checkout")
    need(not weather.git("status", "--porcelain"), "collector checkout must be clean")
    need(
        not output.is_relative_to(weather.ROOT) and output.parent.is_dir(),
        "external output required",
    )
    output.mkdir()
    engine = Path(os.environ["FARM_GODOT_BIN"]).resolve(strict=True)
    manifest["complete"] = False
    manifest["profiles"] = {}
    manifest["motion"] = with_motion
    write(output / "source.json", manifest)
    previous_xdg = os.environ.get("XDG_DATA_HOME")
    with TemporaryDirectory(prefix="rainfall-projects-", dir=output.parent) as folder:
        scratch = Path(folder)
        os.environ["XDG_DATA_HOME"] = str(scratch / "userdata")
        try:
            for mode, revision in manifest["revisions"].items():
                project = scratch / mode
                target = output / mode
                target.mkdir()
                export(project, scratch, revision, head)
                production = weather.blobs(revision)
                weather.check_export(project, production)
                with profile(project, engine, target / "import-profile.txt"):
                    execute(
                        engine, project, ["--headless", "--editor", "--quit"], target / "import.txt"
                    )
                for width in WIDTHS:
                    with profile(project, engine, target / f"{width}-profile.txt") as name:
                        execute(
                            engine,
                            project,
                            receipts.static_arguments(
                                PurePosixPath(target / str(width)), width, mode, name
                            ),
                            target / f"{width}.txt",
                        )
                    manifest["profiles"][f"{mode}/{width}"] = name
                    if with_motion:
                        with profile(
                            project, engine, target / f"motion-{width}-profile.txt"
                        ) as name:
                            motion.collect(
                                engine, project, target / f"motion-{width}", width, mode, name
                            )
                        manifest["profiles"][f"motion/{mode}/{width}"] = name
                weather.check_export(project, production)
                need(
                    all(
                        weather.digest((project / p).read_bytes()) == h
                        for p, h in manifest["qa"].items()
                    ),
                    "QA inputs changed",
                )
                shutil.rmtree(project)
        finally:
            if previous_xdg is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = previous_xdg
    manifest["hashes"] = {
        str(path.relative_to(output)): weather.digest(path.read_bytes())
        for path in sorted(output.rglob("*"))
        if path.is_file() and path != output / "source.json"
    }
    manifest["complete"] = True
    write(output / "source.json", manifest)


def read(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict):
        raise ValueError(f"JSON object expected: {path}")
    return payload


def capture_fixture(key: str) -> tuple[list[int], int, int, str]:
    if key.startswith("weather-only-"):
        return PLACES["facade"], LIGHTS["night"], 3, key.removeprefix("weather-only-")
    parts = key.split("-")
    mode = parts[-1] if parts[-1] in ("low", "off", "reduced") else "standard"
    return PLACES[parts[0]], LIGHTS[parts[1]], 6 if "storm" in parts else 3, mode


def verify_png(path: Path, size: tuple[int, int], *, readback_sha256: str | None = None) -> None:
    with Image.open(path) as image:
        need(image.size == size and image.format == "PNG", f"invalid PNG: {path.name}")
        image.verify()
    # Pillow's structural check does not decode IDAT. Reopen for a strict pixel read.
    with Image.open(path) as image:
        try:
            image.load()
        except OSError as error:
            raise ValueError(f"undecodable PNG: {path.name}") from error
        if readback_sha256 is not None:
            need(
                weather.digest(image.convert("RGBA").tobytes()) == readback_sha256,
                "PNG differs from captured scene readback: " + path.stem,
            )


def valid_camera(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(axis) in (int, float) and math.isfinite(axis) for axis in value)
    )


def verify(output: Path, base: str, head: str, with_motion: bool = False) -> None:
    manifest = read(output / "source.json")
    need(
        manifest["complete"] and all(manifest[k] == v for k, v in source(base, head).items()),
        "different source",
    )
    paths = {
        str(path.relative_to(output))
        for path in output.rglob("*")
        if path.is_file() and path != output / "source.json"
    }
    need(paths == manifest["hashes"].keys(), "different evidence files")
    need(
        all(weather.digest((output / p).read_bytes()) == manifest["hashes"][p] for p in paths),
        "bad evidence hash",
    )
    profiles = manifest["profiles"]
    expected_profiles = {
        f"{role}/{width}" for width in WIDTHS for role in ("baseline", "candidate")
    }
    if with_motion:
        expected_profiles |= {f"motion/{item}" for item in expected_profiles}
    need(manifest["motion"] is with_motion, "different capture selection")
    need(
        set(profiles) == expected_profiles
        and len(set(profiles.values())) == len(expected_profiles),
        "capture profiles were reused or omitted",
    )
    receipts.verify_launches(
        output,
        profiles,
        {"baseline": len(COMMON), "candidate": len(CANDIDATE)},
        WIDTHS,
        with_motion,
    )
    for width in WIDTHS:
        size = (width, width * 9 // 16)
        dimensions = list(size)
        comparison: dict[str, dict[str, dict[str, Any]]] = {}
        setup: dict[str, tuple[str, ...]] = {}
        for role, keys in (("baseline", COMMON), ("candidate", CANDIDATE)):
            path = output / role / str(width)
            capture = read(path / "capture.json")
            need(
                capture["task"] == "VWEATHER-002"
                and capture.get("schema") == 2
                and capture["pass"] == "static-comparison"
                and capture["variant"] == role
                and capture["profile"] == profiles[f"{role}/{width}"]
                and capture["display"] == "X11"
                and not capture["errors"]
                and set(capture["frames"]) == keys,
                "incomplete native matrix",
            )
            setup[role] = tuple(capture[k] for k in ("engine", "renderer", "adapter"))
            comparison[role] = {}
            for key, frame in capture["frames"].items():
                state = frame["before"]
                player, minutes, day, mode = capture_fixture(key)
                need(
                    valid_camera(state.get("camera"))
                    and valid_camera(frame["after"].get("camera")),
                    "missing or invalid camera: " + key,
                )
                need(
                    frame.get("logical_viewport") == LOGICAL_VIEWPORT,
                    "wrong logical viewport: " + key,
                )
                need(
                    frame["mode"] == mode
                    and state["reduced"] == (mode == "reduced")
                    and state["player"] == player
                    and state["save"]["minutes"] == minutes
                    and state["save"]["day"] == day
                    and not state["paused"]
                    and bool(state["owner"]),
                    "capture differs from the specified scene: " + key,
                )
                need(
                    frame["image"] == key + ".png"
                    and frame["draws"] > 0
                    and frame["window"] == frame["framebuffer"] == dimensions
                    and state == frame["after"]
                    and abs(state["phase"] - 1.83) < 0.001
                    and abs(state["zoom"] - 1.2) < 0.001
                    and state["world"] == "overworld"
                    and state["weather"] == ("storm" if "-storm-" in key else "rain"),
                    "wrong displayed state or frame",
                )
                verify_png(
                    path / frame["image"],
                    size,
                    readback_sha256=frame.get("readback_rgba_sha256") or "",
                )
                comparison[role][key] = {k: v for k, v in state.items() if k != "owner"}
        need(
            setup["baseline"] == setup["candidate"]
            and setup["candidate"][0] == ENGINE
            and setup["candidate"][1] == "gl_compatibility"
            and "llvmpipe" in setup["candidate"][2].lower(),
            "different native renderer",
        )
        for key in COMMON:
            need(
                comparison["baseline"][key] == comparison["candidate"][key],
                "unmatched camera or save: " + key,
            )
        with Image.open(output / "candidate" / str(width) / "weather-only-off.png") as off:
            with Image.open(
                output / "candidate" / str(width) / "weather-only-reduced.png"
            ) as reduced:
                with Image.open(
                    output / "candidate" / str(width) / "weather-only-standard.png"
                ) as rain:
                    need(off.tobytes() == reduced.tobytes(), "reduced rain still draws")
                    need(off.tobytes() != rain.tobytes(), "rain positive control is blank")
        if with_motion:
            motion.verify(output, width, profiles)
    print("VWEATHER-002 matrix verified for both windows; motion:", with_motion)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("collect", "verify"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-base", required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--with-motion", action="store_true")
    args = parser.parse_args()
    method = collect if args.command == "collect" else verify
    method(args.output.resolve(), args.expected_base, args.expected_head, args.with_motion)


if __name__ == "__main__":
    main()
