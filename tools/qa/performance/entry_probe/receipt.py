"""Join the measured host markers to GDScript observations and replay the admission reader."""

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from tools.qa.performance.entry_probe.entry_reader import NATIVE, SIZE, check, integer, verify

Record = dict[str, Any]

PREFIX = b"VPERF008 "
HOST_EXIT = "host-exit.json"
ENTRY_VSYNC_MODE = 1
MARKERS = ("armed", "language", "title", "initial-cottage", "first-usable", "repeat-usable")
WITNESS_ROLES = ("first-usable", "repeat-usable")


def marker_from_line(line: bytes, received_ns: int) -> Record | None:
    if not line.startswith(PREFIX):
        return None
    marker = json.loads(line[len(PREFIX) :])
    check(
        isinstance(marker, dict) and marker.get("name") in MARKERS and "received_ns" not in marker,
        "unrecognized live marker",
    )
    return {**marker, "received_ns": received_ns}


def verify_log(path: Path, launch: Record, markers: dict[str, Record]) -> None:
    """Match stdout payloads in order, taking receive times from the host receipt."""
    names: list[str] = []
    for line in path.read_bytes().splitlines():
        marker = marker_from_line(line, 0)
        if marker is None:
            continue
        name = marker["name"]
        check(
            (marker.get("pid"), marker.get("launch_id")) == (launch["pid"], launch["launch_id"]),
            "stdout marker belongs to another process",
        )
        check(name not in names, f"duplicate stdout marker: {name}")
        host = markers.get(name)
        check(
            host is not None and {**marker, "received_ns": host["received_ns"]} == host,
            f"stdout marker differs from host receipt: {name}",
        )
        names.append(name)
    check(tuple(names) == MARKERS, "stdout readiness markers missing or reordered")


def host_lifetime(launch: Record, markers: dict[str, Record], exit_record: Record) -> Record:
    """Bind the confirmed host process exit to the last readiness marker."""
    spawn = launch.get("host_spawn_ns")
    exit_ns = launch.get("host_exit_ns")
    marker_ns = markers["repeat-usable"]["received_ns"]
    check(
        integer(spawn)
        and integer(marker_ns)
        and integer(exit_ns)
        and spawn <= marker_ns <= exit_ns,
        "invalid host lifetime: expected spawn, last marker, then process exit",
    )
    binding = {"pid": launch["pid"], "launch_id": launch["launch_id"], "host_exit_ns": exit_ns}
    check(
        isinstance(exit_record, dict)
        and integer(exit_record.get("host_exit_ns"))
        and type(launch.get("exit_code")) is int
        and type(exit_record.get("exit_code")) is int
        and exit_record == binding | {"exit_code": launch["exit_code"]},
        "host exit belongs to another process or encoded exit",
    )
    return {**binding, "host_spawn_ns": spawn, "last_marker_ns": marker_ns}


def join(
    raw: Record, launch: Record, markers: dict[str, Record], *, origin: str = NATIVE
) -> Record:
    check(
        raw.get("status") == "complete" and raw["mode"] == launch["mode"],
        "incomplete native capture or wrong capture mode",
    )
    check(tuple(markers) == MARKERS, "missing or reordered live markers")
    previous = launch["host_spawn_ns"]
    for row in markers.values():
        check(
            row["launch_id"] == launch["launch_id"] and row["pid"] == launch["pid"],
            "host marker belongs to another process",
        )
        check(
            integer(row["received_ns"]) and row["received_ns"] >= previous,
            "host clock moved backwards",
        )
        previous = row["received_ns"]
    title = markers["title"]
    check(
        all(
            type(value) is int and value == ENTRY_VSYNC_MODE
            for value in (
                launch.get("vsync_requested"),
                title.get("vsync_requested"),
                raw.get("vsync_requested"),
            )
        ),
        "entry VSync request differs from the fixed enabled mode",
    )
    readback = title.get("vsync")
    check(
        type(readback) is int
        and readback in (0, 1)
        and type(raw.get("vsync")) is int
        and raw["vsync"] == readback,
        "invalid or inconsistent Godot X11 VSync readback",
    )
    vsync = {"requested": ENTRY_VSYNC_MODE, "godot_readback": readback}
    check(title["adapter"] == raw["adapter"], "title render configuration differs from trace")
    initial = raw["events"][0]
    armed = markers["armed"]
    check(
        armed["drawn"] == 0 and initial["type"] == "armed" and armed["us"] == initial["us"],
        "host arming marker differs from raw",
    )
    data = deepcopy(raw)
    data["events"][0]["host_launch_delta_us"] = (
        armed["received_ns"] - launch["host_spawn_ns"]
    ) // 1000
    observed = {**launch, "adapter": title["adapter"], "vsync": title["vsync"]}
    first = markers["first-usable"]
    observed["host_first_frame_receipt"] = {
        "frame": first["drawn"],
        "monotonic_ns": first["received_ns"],
        "launch_id": first["launch_id"],
    }
    report = verify(data, observed, origin=origin)
    frames = {row["drawn"]: row for row in raw["events"] if row["type"] == "frame"}
    real_draws = [row["engine_drawn"] for row in frames.values()]
    check(
        all(integer(value) for value in real_draws)
        and real_draws[0] <= 1
        and all(b == a + 1 for a, b in zip(real_draws, real_draws[1:], strict=False)),
        "engine frame counter lost or skipped a presented frame",
    )
    surfaces = {
        "language": (0, "language"),
        "title": (0, "title"),
        "initial-cottage": (1, "cottage-world"),
    }
    for name, (seq, surface) in surfaces.items():
        row = frames[markers[name]["drawn"]]
        check(
            row["surface"] == surface
            and row["action_seq"] == seq
            and row["focus"] is True
            and row["window"] == row["framebuffer"] == SIZE,
            "readiness marker does not identify a usable observed surface",
        )
    for name, row in markers.items():
        if name != "armed":
            check(
                frames[row["drawn"]]["us"] == row["us"], "live marker differs from recorded frame"
            )
    check(
        markers["repeat-usable"]["drawn"] == report["repeat"]["frame"],
        "repeat marker is not the first usable frame",
    )
    collect_endpoints = {row["seq"]: row["us"] for row in raw["events"] if row["type"] == "input"}
    delays = [
        collect_endpoints[1] - title["us"],
        collect_endpoints[2] - markers["initial-cottage"]["us"],
    ]
    check(min(delays) >= 0, "input precedes its readiness boundary")
    report["separate_startup"] = {
        "spawn_to_arm_receipt_us": data["events"][0]["host_launch_delta_us"],
        "spawn_to_language_receipt_us": (
            markers["language"]["received_ns"] - launch["host_spawn_ns"]
        )
        // 1000,
        "spawn_to_title_receipt_us": (title["received_ns"] - launch["host_spawn_ns"]) // 1000,
        "title_to_continue_us": delays[0],
        "cottage_to_entry_us": delays[1],
    }
    if launch["mode"] == "witness":
        pngs = raw["frame_pngs"]
        check(set(pngs) == set(WITNESS_ROLES), "missing first-frame PNGs")
        frames_and_readbacks = {}
        for name in WITNESS_ROLES:
            row, marker = pngs[name], markers[name]
            readback = marker.get("readback_rgba_sha256")
            check(row["frame"] == marker["drawn"], "PNG belongs to another frame")
            check(
                isinstance(readback, str) and re.fullmatch(r"[0-9a-f]{64}", readback),
                f"{name}: missing independent framebuffer readback",
            )
            frames_and_readbacks[name] = {
                "frame": row["frame"],
                "sha256": row["sha256"],
                "readback_rgba_sha256": readback,
            }
        witness = {
            "mode": "witness",
            "case": report["case"],
            "origin": origin,
            "revision": report["revision"],
            "frames": frames_and_readbacks,
            "scene_clock": report["scene_clock"],
            "entry_vsync": vsync,
        }
        if "selected_item" in report:
            witness["selected_item"] = report["selected_item"]
        return witness
    check(
        launch["mode"] == "timed"
        and raw["frame_pngs"] == {}
        and all("readback_rgba_sha256" not in marker for marker in markers.values()),
        "readback present in latency sample",
    )
    return {"mode": "timed", "entry_vsync": vsync, **report}


def read(path: Path) -> Record:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"missing or redirected JSON input: {path}")
    data: object = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return data
