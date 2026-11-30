"""Exercise the wire format and the accepted reader on explicitly synthetic input."""

import json
import re
from pathlib import Path
from typing import Any
from unittest import TestCase, main

from tools.qa.performance.entry_probe.entry_reader import ACTIONS, STEPS
from tools.qa.performance.entry_probe.receipt import PREFIX, join, marker_from_line
from tools.qa.performance.entry_probe.test_entry_reader import FIXTURE, fixture

Record = dict[str, Any]

HERE = Path(__file__).resolve().parent


def wire(case: str, mode: str) -> tuple[Record, Record, dict[str, Record]]:
    raw, launch = fixture(case)
    launch.update(mode=mode, vsync_requested=1)
    raw.update(mode=mode, status="complete", frame_pngs={}, vsync_requested=1)
    events = raw["events"]
    title = next(event for event in events if event.get("surface") == "title")
    lang = {**title, "surface": "language", "us": title["us"] - 40, "draw_us": title["us"] - 45}
    events.insert(events.index(title), lang)
    frames = [event for event in events if event["type"] == "frame"]
    for serial, observation in enumerate(frames, 1):
        observation.update(drawn=serial, engine_drawn=serial)
    surface = "village-world" if case == "village" else "cabinet-content"
    cottage = next(f for f in frames if f["surface"] == "cottage-world" and f["action_seq"] == 1)
    endpoints = [
        ("armed", events[0]),
        ("language", lang),
        ("title", title),
        ("initial-cottage", cottage),
        (
            "first-usable",
            next(f for f in frames if f["surface"] == surface and f["action_seq"] == 2),
        ),
        (
            "repeat-usable",
            next(f for f in frames if f["surface"] == surface and f["action_seq"] == 4),
        ),
    ]
    markers: dict[str, Record] = {}
    for index, (name, event) in enumerate(endpoints, 1):
        event_data = {
            "name": name,
            "us": event["us"],
            "drawn": event.get("drawn", 0),
            "launch_id": launch["launch_id"],
            "pid": launch["pid"],
        }
        if name == "title":
            event_data.update(vsync=raw["vsync"], vsync_requested=1, adapter=raw["adapter"])
        if mode == "witness" and name in ("first-usable", "repeat-usable"):
            event_data["readback_rgba_sha256"] = "a" * 64
        marker = marker_from_line(
            PREFIX + json.dumps(event_data).encode(),
            launch["host_spawn_ns"] + index * 1000,
        )
        assert marker is not None
        markers[name] = marker
        if mode == "witness" and name in ("first-usable", "repeat-usable"):
            raw["frame_pngs"][name] = {"frame": event["drawn"], "sha256": "a" * 64}
    raw["events"][0].pop("host_launch_delta_us")
    return raw, launch, markers


def marker_lines(markers: dict[str, Record]) -> bytes:
    return b"".join(
        PREFIX
        + json.dumps({key: value for key, value in marker.items() if key != "received_ns"}).encode()
        + b"\n"
        for marker in markers.values()
    )


class ReceiptTest(TestCase):
    def test_gdscript_actions_match_the_reader(self) -> None:
        text = (HERE / "probe/shape.gd.in").read_text()
        for kind, names in STEPS.items():
            pattern = re.search(rf'"{kind}": \[([^\n]+)\]', text)
            assert pattern is not None
            self.assertEqual(tuple(re.findall(r'"([^"]+)"', pattern[1])), names)
        for action, (key, target, previous, _) in ACTIONS.items():
            line = next(line for line in text.splitlines() if f'"{action}": [KEY_' in line)
            self.assertIn(f'"{key}", "{target}", "{previous}"', line)

    def test_both_routes_go_through_the_host_marker_reader_and_existing_validator(self) -> None:
        for case in STEPS:
            with self.subTest(case=case):
                result = join(*wire(case, "timed"), origin=FIXTURE)
                self.assertEqual(result["case"], case)
                self.assertEqual(result["origin"], FIXTURE)
                self.assertEqual(result["separate_startup"]["spawn_to_arm_receipt_us"], 1)
                self.assertEqual(result["separate_startup"]["spawn_to_title_receipt_us"], 3)
                self.assertGreater(result["first"]["input_to_frame_us"], 0)

    def test_later_or_foreign_receipt_cannot_substitute_first_frame(self) -> None:
        raw, launch, markers = wire("cabinet", "timed")
        markers["first-usable"] = {**markers["first-usable"], "pid": launch["pid"] + 1}
        with self.assertRaisesRegex(ValueError, "another process"):
            join(raw, launch, markers, origin=FIXTURE)
        raw, launch, markers = wire("cabinet", "timed")
        row = markers["first-usable"]
        later = next(event for event in raw["events"] if event.get("drawn") == row["drawn"] + 1)
        row.update(drawn=later["drawn"], us=later["us"])
        with self.assertRaisesRegex(ValueError, "first eligible frame"):
            join(raw, launch, markers, origin=FIXTURE)

    def test_raw_missing_engine_frame_and_old_startup_binding_fail(self) -> None:
        raw, launch, markers = wire("village", "timed")
        next(event for event in raw["events"] if event.get("drawn") == 3)["engine_drawn"] += 1
        with self.assertRaisesRegex(ValueError, "engine frame counter"):
            join(raw, launch, markers, origin=FIXTURE)
        raw, launch, markers = wire("village", "timed")
        markers["title"]["us"] -= 5
        with self.assertRaisesRegex(ValueError, "live marker differs"):
            join(raw, launch, markers, origin=FIXTURE)

    def test_witness_keeps_frame_ids_and_cannot_enter_timing(self) -> None:
        raw, launch, markers = wire("village", "witness")
        result = join(raw, launch, markers, origin=FIXTURE)
        self.assertNotIn("first", result)
        self.assertEqual(set(result["frames"]), {"first-usable", "repeat-usable"})
        raw["mode"] = launch["mode"] = "timed"
        with self.assertRaisesRegex(ValueError, "readback present"):
            join(raw, launch, markers, origin=FIXTURE)


if __name__ == "__main__":
    main()
