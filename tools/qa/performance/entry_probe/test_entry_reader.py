"""Synthetic observations that exercise first/repeat and prewarm rejection."""

import unittest
from typing import Any

from tools.qa.performance.entry_probe.entry_reader import (
    ACTIONS,
    ENGINE_VERSION,
    FIXTURE_CLOCK,
    SIZE,
    STEPS,
    verify,
)

Record = dict[str, Any]

FIXTURE = "offline-fixture"


def fixture(case: str) -> tuple[Record, Record]:
    launch = {
        "revision": "a" * 40,
        "tree": "b" * 40,
        "save_sha256": "c" * 64,
        "launch_id": "d" * 32,
        "profile": "Codex-VPERF-008-" + "d" * 32,
        "pid": 40,
        "case": case,
        "engine": "4.7.1.stable.official.a13da4feb",
        "display": "X11",
        "renderer": "gl_compatibility",
        "adapter": "llvmpipe fixture",
        "vsync": 1,
        "fresh_profile": True,
        "fresh_pid": True,
        "host_spawn_ns": 1_000_000_000,
        "expected_camera": [0, 378] if case == "village" else [0, 6],
        "expected_player": [360, 648] if case == "village" else [204, 456],
        "expected_action_player": [576, 500] if case == "village" else [204, 456],
    }
    raw: Record = {
        **launch,
        "schema": 1,
        "origin": FIXTURE,
        "engine": ENGINE_VERSION,
        "engine_build": "a13da4feb" + "a" * 31,
        "events": [],
        "disk_save_sha256_after": launch["save_sha256"],
    }
    events = raw["events"]
    serial = 0

    def add(kind: str, **fields: Any) -> Record:
        record = {
            "type": kind,
            "us": (len(events) + 1) * 100,
            "launch_id": launch["launch_id"],
            "pid": launch["pid"],
            **fields,
        }
        events.append(record)
        return record

    def frame(seq: int, surface: str, location: str, **fields: Any) -> Record:
        nonlocal serial
        serial += 1
        return add(
            "frame",
            **(
                {
                    "drawn": serial,
                    "focus": True,
                    "window": SIZE,
                    "framebuffer": SIZE,
                    "surface": surface,
                    "action_seq": seq,
                    "draw_seq": seq,
                    "draw_us": (len(events) + 1) * 100 - 5,
                    "location": location,
                    "camera": launch["expected_camera"],
                    "player": launch["expected_player"],
                    "zoom": launch["expected_zoom"],
                    "cabinet_open": False,
                    **FIXTURE_CLOCK,
                }
                | fields
            ),
        )

    launch["expected_zoom"] = 1.2 if case == "village" else 1.0
    add(
        "armed",
        main_unloaded=True,
        scope="before-main-load",
        frames_drawn=0,
        host_launch_delta_us=30,
    )
    add("main-load")
    add("work", source="background-ready", target="overworld")
    frame(0, "title", "overworld")
    for sequence, action in enumerate(STEPS[case], 1):
        key, target, source, destination = ACTIONS[action]
        add(
            "input",
            seq=sequence,
            action=action,
            key=key,
            target=target,
            **{"from": source},
            focus=True,
            injection="game-input-router",
            player=launch["expected_action_player"],
            claim="first" if sequence == 2 else "repeat",
            catalog_present=sequence == 4,
            cabinet_open=False,
            cached_preview_ids=["apple"] if sequence == 4 else [],
        )
        if case == "cabinet" and sequence in (2, 4):
            add("work", source="normal-cabinet", target="cabinet")
        if case == "village" and sequence in (2, 4):
            add("work", source="normal-transition", target="overworld")
        add(
            "transition",
            seq=sequence,
            to=destination,
            via=target,
            loaded_save_sha256=launch["save_sha256"],
            cabinet_open=case == "cabinet" and sequence in (2, 4),
        )
        if sequence in (1, 3):
            frame(sequence, "cottage-world", "cottage_interior")
            continue
        frame(sequence, "loading", destination)
        if case == "village":
            for ground_mode in ("direct", "cached"):
                shown = frame(
                    sequence,
                    "village-world",
                    destination,
                    ground_mode=ground_mode,
                    world_draw=True,
                    hud_draw=True,
                )
                if sequence == 2 and ground_mode == "direct":
                    first_frame = shown["drawn"]
        else:
            for detail in ("thumbnail", "preview"):
                shown = frame(
                    sequence,
                    "cabinet-content",
                    destination,
                    cabinet_open=True,
                    open_generation=sequence // 2,
                    item="apple",
                    slot_item="apple",
                    detail_item="apple",
                    detail_role=detail,
                    slot_role="thumbnail",
                )
                if sequence == 2 and detail == "thumbnail":
                    first_frame = shown["drawn"]
    launch["host_first_frame_receipt"] = {
        "monotonic_ns": 1_230_000_000,
        "frame": first_frame,
        "launch_id": launch["launch_id"],
    }
    return raw, launch


class ContinueClockTest(unittest.TestCase):
    def test_first_cottage_frame_must_match_the_frozen_save_clock(self) -> None:
        raw, launch = fixture("village")
        restored = next(
            frame
            for frame in raw["events"]
            if frame.get("surface") == "cottage-world" and frame["action_seq"] == 1
        )
        restored["minutes"] += 2.0
        with self.assertRaisesRegex(ValueError, "after Continue differs from the frozen save"):
            verify(raw, launch, origin=FIXTURE)


def chosen(raw: Record, kind: str, sequence: int) -> Record:
    return next(
        event for event in raw["events"] if event["type"] == kind and event.get("seq") == sequence
    )


class EntryTest(unittest.TestCase):
    def report(self, raw: Record, launch: Record) -> Record:
        return verify(raw, launch, origin=FIXTURE)

    def test_normal_boot_is_counted_separately_from_first_frame_and_cached_world(self) -> None:
        raw, launch = fixture("village")
        result = self.report(raw, launch)
        self.assertEqual(result["startup_preparation"][0]["source"], "background-ready")
        self.assertEqual(result["spawn_to_first_frame_receipt_us"], 230_000)
        self.assertEqual(result["first"]["first_ground_mode"], "direct")
        self.assertGreater(
            result["first"]["input_to_cached_world_us"], result["first"]["input_to_frame_us"]
        )
        self.assertEqual(result["os_page_cache"], "unmeasured")

    def test_cabinet_presents_thumbnail_and_large_separately(self) -> None:
        raw, launch = fixture("cabinet")
        result = self.report(raw, launch)
        self.assertGreater(
            result["first"]["input_to_large_preview_us"], result["first"]["input_to_frame_us"]
        )
        self.assertGreater(result["repeat"]["frame"], result["first"]["frame"])

    def test_hidden_warmup_is_rejected_after_real_boot_anchor(self) -> None:
        raw, launch = fixture("village")
        raw["events"].insert(
            3,
            {
                "type": "work",
                "us": 350,
                "source": "qa-warmup",
                "target": "overworld",
                "launch_id": launch["launch_id"],
                "pid": launch["pid"],
            },
        )
        with self.assertRaisesRegex(ValueError, "hidden or unknown"):
            self.report(raw, launch)

    def test_prebuilt_catalog_and_selected_preview_are_not_cold(self) -> None:
        for control in ("catalog", "preview"):
            with self.subTest(control=control):
                raw, launch = fixture("cabinet")
                entry = chosen(raw, "input", 2)
                if control == "catalog":
                    entry["catalog_present"] = True
                else:
                    entry["cached_preview_ids"] = ["apple"]
                with self.assertRaisesRegex(
                    ValueError, "wrong session cache|hidden cabinet prewarm"
                ):
                    self.report(raw, launch)

    def test_phase_from_action_order_rejects_false_declaration(self) -> None:
        raw, launch = fixture("cabinet")
        chosen(raw, "input", 4)["claim"] = "first"
        with self.assertRaisesRegex(ValueError, "false entry phase label"):
            self.report(raw, launch)

    def test_dropped_earlier_frame_prevents_claiming_later_first(self) -> None:
        raw, launch = fixture("village")
        raw["events"].remove(next(e for e in raw["events"] if e.get("drawn") == 4))
        with self.assertRaisesRegex(ValueError, "incomplete first-frame"):
            self.report(raw, launch)

    def test_standard_return_and_same_camera_are_required(self) -> None:
        raw, launch = fixture("village")
        chosen(raw, "transition", 3)["via"] = "teleport"
        with self.assertRaisesRegex(ValueError, "wrong standard transition"):
            self.report(raw, launch)
        raw, launch = fixture("village")
        next(e for e in raw["events"] if e.get("surface") == "village-world")["camera"] = [0, 377]
        with self.assertRaisesRegex(ValueError, "accepted camera"):
            self.report(raw, launch)

    def test_walking_after_first_cached_frame_keeps_the_same_measured_boundaries(self) -> None:
        raw, launch = fixture("village")
        baseline = self.report(raw, launch)
        events = raw["events"]
        index = next(
            pos
            for pos, event in enumerate(events)
            if event.get("action_seq") == 2 and event.get("ground_mode") == "cached"
        )
        cached = events[index]
        for event in events[index + 1 :]:
            if event["type"] == "frame":
                event["drawn"] += 1
        events.insert(
            index + 1,
            cached
            | {
                "drawn": cached["drawn"] + 1,
                "us": cached["us"] + 2,
                "draw_us": cached["us"] + 1,
                "camera": [0, 371],
                "player": [360, 641],
            },
        )
        actual = self.report(raw, launch)
        self.assertEqual(actual["first"], baseline["first"])
        self.assertEqual(actual["repeat"]["frame"], baseline["repeat"]["frame"] + 1)
        self.assertEqual(
            actual["repeat"]["input_to_frame_us"], baseline["repeat"]["input_to_frame_us"]
        )

    def test_each_first_boundary_rejects_a_pose_mismatch(self) -> None:
        for case, key, members in (
            ("village", "ground_mode", ("direct", "cached")),
            ("cabinet", "detail_role", ("thumbnail", "preview")),
        ):
            for sequence in (2, 4):
                for member in members:
                    with self.subTest(case=case, sequence=sequence, member=member):
                        raw, launch = fixture(case)
                        frame = next(
                            event
                            for event in raw["events"]
                            if event.get("action_seq") == sequence and event.get(key) == member
                        )
                        frame["camera"] = [launch["expected_camera"][0] + 1, 0]
                        with self.assertRaisesRegex(ValueError, "accepted camera or player pose"):
                            self.report(raw, launch)

    def test_launch_receipt_and_initial_save_belong_to_first_frame(self) -> None:
        raw, launch = fixture("cabinet")
        launch["host_first_frame_receipt"]["frame"] += 1
        with self.assertRaisesRegex(ValueError, "matching launch-clock receipt"):
            self.report(raw, launch)
        raw, launch = fixture("cabinet")
        chosen(raw, "transition", 1)["loaded_save_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "wrong initial save"):
            self.report(raw, launch)

    def test_repeat_cannot_borrow_a_frame_from_another_retained_process(self) -> None:
        raw, launch = fixture("village")
        raw["events"][-1]["launch_id"] = "e" * 32
        with self.assertRaisesRegex(ValueError, "different game process"):
            self.report(raw, launch)

    def test_fixtures_cannot_be_passed_as_native(self) -> None:
        raw, launch = fixture("cabinet")
        with self.assertRaisesRegex(ValueError, "wrong trace origin"):
            verify(raw, launch)

    def test_launch_build_must_match_engine_build(self) -> None:
        raw, launch = fixture("cabinet")
        raw["engine_build"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "fresh, isolated X11"):
            self.report(raw, launch)


if __name__ == "__main__":
    unittest.main()
