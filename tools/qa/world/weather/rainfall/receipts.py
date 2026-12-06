"""Link rainfall's primary Godot logs and OS probes to the captured runs."""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

from tools.qa.world.weather.contract import need
from tools.qa.world.weather.rainfall import motion

STATIC_SCRIPT = "tools/qa/world/weather/rainfall/snapshots.gd"
PROBE = "tools/qa/world/rollback/profile.gd"
ENGINE_BANNER = "Godot Engine v4.7.1.stable.official.a13da4feb"


def static_arguments(folder: PurePosixPath, width: int, role: str, name: str) -> list[str]:
    arguments = [
        "--windowed",
        "--resolution",
        f"{width}x{width * 9 // 16}",
        "--rendering-method",
        "gl_compatibility",
        "--audio-driver",
        "Dummy",
        "--script",
        f"res://{STATIC_SCRIPT}",
        "--",
        f"--output={folder}",
        f"--profile={name}",
        f"--variant={role}",
    ]
    if width == 1280:
        arguments.append("--wide")
    return arguments


def read_launch(folder: Path, label: str) -> tuple[list[str], str]:
    """Read both primary files and require a completed, successful Godot invocation."""
    receipt = folder / f"{label}.launch.json"
    log = folder / f"{label}.txt"
    need(
        receipt.is_file() and log.is_file(),
        f"missing launch/profile evidence: {folder.name}/{label}",
    )
    launch = json.loads(receipt.read_text())
    need(isinstance(launch, dict), f"invalid launch receipt: {folder.name}/{label}")
    command = launch.get("command")
    need(
        launch.get("complete") is True
        and type(launch.get("exit_code")) is int
        and launch["exit_code"] == 0
        and isinstance(command, list)
        and len(command) >= 4
        and all(isinstance(arg, str) for arg in command)
        and PurePosixPath(command[0]).is_absolute()
        and command[1] == "--path"
        and PurePosixPath(command[2]).is_absolute()
        and PurePosixPath(command[2]).name == folder.name,
        f"invalid launch receipt: {folder.name}/{label}",
    )
    text = log.read_text()
    need(
        ENGINE_BANNER in text
        and not any(mark in text for mark in ("ERROR:", "SCRIPT ERROR", "Parse Error")),
        f"invalid Godot log: {folder.name}/{label}",
    )
    return command, text


def verify_probe(folder: Path, label: str, prefix: list[str], name: str | None = None) -> str:
    command, text = read_launch(folder, label)
    name = command[-1] if name is None else name
    need(
        re.fullmatch(r"Codex-VWEATHER-002-[0-9a-f]{32}", name) is not None
        and command == [*prefix, "--headless", "--script", f"res://{PROBE}", "--", name]
        and text.rstrip().endswith("/" + name),
        f"wrong profile probe: {folder.name}/{label}",
    )
    return name


def verify_launches(
    output: Path,
    profiles: dict[str, str],
    frame_counts: dict[str, int],
    widths: tuple[int, ...],
    with_motion: bool,
) -> None:
    """Bind the setup, OS probes and capture commands to their role and recorded profile."""
    output_root = None
    project_root = None
    engine = None
    names = set(profiles.values())
    for role, frame_count in frame_counts.items():
        folder = output / role
        command, _ = read_launch(folder, "import")
        prefix = command[:3]
        project = PurePosixPath(prefix[2])
        need(
            command[3:] == ["--headless", "--editor", "--quit"]
            and engine in (None, prefix[0])
            and project_root in (None, project.parent),
            f"wrong import launch: {role}",
        )
        engine, project_root = prefix[0], project.parent
        imported = verify_probe(folder, "import-profile", prefix)
        need(imported not in names, "import profile reused")
        names.add(imported)
        for width in widths:
            modes = (False, True) if with_motion else (False,)
            for moving in modes:
                label = f"motion-{width}" if moving else str(width)
                key = f"motion/{role}/{width}" if moving else f"{role}/{width}"
                name = profiles[key]
                verify_probe(folder, f"{label}-profile", prefix, name)
                command, log = read_launch(folder, label)
                targets = [
                    arg.removeprefix("--output=") for arg in command if arg.startswith("--output=")
                ]
                need(len(targets) == 1, f"wrong native output: {role}/{label}")
                target = PurePosixPath(targets[0])
                need(
                    target.is_absolute()
                    and ".." not in target.parts
                    and target.parts[-2:] == (role, label)
                    and output_root in (None, target.parent.parent),
                    f"wrong native output: {role}/{label}",
                )
                output_root = target.parent.parent
                args = motion.native_arguments if moving else static_arguments
                need(
                    command == [*prefix, *args(target, width, role, name)],
                    f"wrong native launch: {role}/{label}",
                )
                if not moving:
                    need(
                        f"RAIN STREAKS SNAPSHOTS: {frame_count} frames; 0 failures"
                        in log.splitlines(),
                        f"missing static completion: {role}/{label}",
                    )
