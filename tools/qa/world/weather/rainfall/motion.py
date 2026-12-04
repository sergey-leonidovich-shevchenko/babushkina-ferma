"""Bind the filmed rain route to the two real native captures."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from tools.qa.world.moving_pilot.collect import video
from tools.qa.world.moving_pilot.verify import read_json, verify_video
from tools.qa.world.weather.collect import execute
from tools.qa.world.weather.contract import need

SCRIPT = "tools/qa/world/weather/rainfall/motion.gd"
INPUTS = (
    SCRIPT,
    "tools/qa/world/weather/rainfall/motion.py",
    "tools/qa/world/moving_pilot/capture.gd",
)
BRIDGES = {
    "north-bridge-cross": (816, 360, 912, 552),
    "lower-bridge-cross": (1560, 864, 1656, 1056),
}


def native_arguments(folder: PurePosixPath, width: int, role: str, profile: str) -> list[str]:
    arguments = [
        "--windowed",
        "--resolution",
        f"{width}x{width * 9 // 16}",
        "--rendering-method",
        "gl_compatibility",
        "--audio-driver",
        "Dummy",
        "--script",
        f"res://{SCRIPT}",
        "--",
        f"--output={folder}",
        f"--profile={profile}",
        f"--mode={role}",
    ]
    if width == 1280:
        arguments.append("--wide")
    return arguments


def collect(engine: Path, project: Path, folder: Path, width: int, role: str, profile: str) -> None:
    arguments = native_arguments(PurePosixPath(folder), width, role, profile)
    execute(engine, project, arguments, folder.with_suffix(".txt"))
    video(folder)


def route(folder: Path, width: int, profile: str, role: str) -> list[dict[str, Any]]:
    data = read_json(folder / "capture.json")
    need(
        data["task"] == "VWEATHER-002"
        and data["pass"] == "motion"
        and data["variant"] == role
        and data["profile"] == profile
        and not data["errors"]
        and data["display"] == "X11"
        and data["rendering_method"] == "gl_compatibility"
        and data["engine"] == "4.7.1-stable (official)"
        and "llvmpipe" in data["adapter"].lower()
        and data["physics_hz"] == 30
        and data["video_hz"] == 10
        and data["ticks"] >= 900
        and data["window"] == [width, width * 9 // 16],
        "incomplete moving rain capture",
    )
    rows: list[dict[str, Any]] = data["frames"]
    need(
        len(rows) >= 300 and rows[-1]["tick"] == data["ticks"], "video covers less than 30 seconds"
    )
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    previous_tick = 0
    previous_phase = 0.0
    for index, row in enumerate(rows):
        need(
            row["file"] == f"frames/{index:04}.png"
            and row["native_draws"] >= 2
            and previous_tick <= row["tick"] <= previous_tick + 3
            and row["weather_seconds"] >= previous_phase
            and row["weather"] == "rain"
            and row["location"] == "overworld",
            "missing, stale or dry rain frame",
        )
        groups[row["label"]].append(row)
        previous_tick = row["tick"]
        previous_phase = row["weather_seconds"]
    for label, bounds in BRIDGES.items():
        x0, y0, x1, y1 = bounds
        need(
            any(
                x0 <= row["ground"][0] < x1 and y0 <= row["ground"][1] < y1 for row in groups[label]
            ),
            f"{label} missing drawn position on the deck",
        )
    for label, sign in (("left", -1), ("right", 1)):
        views = groups[label]
        need(
            len(views) >= 2 and (views[-1]["camera"][0] - views[0]["camera"][0]) * sign > 4,
            "horizontal camera movement not witnessed",
        )
    diagonal = groups["diagonal"]
    need(
        len(diagonal) >= 2
        and all(
            abs(a - b) > 4
            for a, b in zip(diagonal[0]["camera"], diagonal[-1]["camera"], strict=True)
        ),
        "diagonal camera movement not witnessed",
    )
    need({row["zoom"] for row in groups["zoom"]} == {1.0, 1.2}, "missing drawn zoom transition")
    need(rows[-1]["weather_seconds"] > 29.5, "weather clock did not accompany the whole route")
    return rows


def verify(output: Path, width: int, profiles: dict[str, str]) -> None:
    roles = ("baseline", "candidate")
    folders = {role: output / role / f"motion-{width}" for role in roles}
    rows = {
        role: route(folders[role], width, profiles[f"motion/{role}/{width}"], role)
        for role in roles
    }
    keys = ("tick", "label", "ground", "player", "camera", "zoom", "weather_seconds", "save_sha256")
    comparable = {role: [tuple(row[key] for key in keys) for row in rows[role]] for role in roles}
    need(comparable["baseline"] == comparable["candidate"], "motion camera, phase or save differs")
    size = (width, width * 9 // 16)
    for role, other in (roles, roles[::-1]):
        verify_video(folders[role], folders[other], size, len(rows[role]))
