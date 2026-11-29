"""Synthetic reader controls. These fixtures contain no native timings."""

import copy
import re
import unittest
from pathlib import Path
from typing import Any

from tools.qa.performance.hot_path import engine_identity
from tools.qa.performance.hot_path.foliage.read_trace import KEYS, PLAN, SIZE, verify

Record = dict[str, Any]

SHA = "b97bbb122657c2301b961b8efb12e0508e893491"
TEST = "offline-fixture"


def fixture() -> Record:
    phase_count = []
    state: Record = {
        "ready": True,
        "focus": True,
        "camera": [110, 200],
        "location": "overworld",
        "window": SIZE,
        "framebuffer": SIZE,
        "scale": 0,
        "world_zoom": 1.0,
        "owner": "0",
        "frame": 0,
        "us": 20,
        "active": 0,
        "groups": 0,
        "uploads": 0,
        "counts": dict.fromkeys(KEYS, 0),
    }
    for label, length, delta, location, scale, zoom in PLAN:
        begin = copy.deepcopy(state)
        state.update(
            owner="106",
            groups=2,
            location=location,
            scale=scale,
            world_zoom=zoom,
            active=3 if location == "overworld" else 0,
        )
        for field, amount in zip(KEYS, delta, strict=True):
            state["counts"][field] += amount
        frames = []
        for _ in range(length):
            state["frame"] += 1
            state["us"] += 50
            if location == "overworld":
                state["uploads"] += 1
            frames.append(copy.deepcopy(state))
        phase_count.append(
            {"name": label, "begin": begin, "frames": frames, "end": copy.deepcopy(state)}
        )
    return {
        "schema": 1,
        "origin": TEST,
        "status": "complete",
        "source": SHA,
        "partial": {},
        "profile": "Codex-VPERF-007-foliage-offline-fixture",
        "engine": engine_identity.RUNTIME_VERSION,
        "engine_build": engine_identity.BUILD_PREFIX + "a" * 31,
        "renderer": "gl_compatibility",
        "adapter": "llvmpipe fixture",
        "production_atlas": "200",
        "replacement_atlas": "201",
        "phases": phase_count,
    }


class TraceTest(unittest.TestCase):
    def report(self, trace: Record) -> Record:
        return verify(trace, SHA, origin=TEST)

    def test_regular_positive_and_warm_counts(self) -> None:
        report = self.report(fixture())
        self.assertEqual(report["processed_frames"], 304)
        self.assertEqual(report["phases"][0]["delta"], dict(zip(KEYS, (1, 1, 2), strict=True)))
        self.assertEqual(report["phases"][1]["delta"], dict.fromkeys(KEYS, 0))
        self.assertEqual(report["phases"][-2]["observed_atlas"], "201")

    def test_capture_and_reader_use_the_same_phase_order_and_frame_counts(self) -> None:
        capture = (Path(__file__).parent / "probe/capture.gd.in").read_text()
        schedule = re.search(r"const PLAN := \{(.*?)\}", capture, re.DOTALL)
        assert schedule is not None
        entries = re.findall(r'"([a-z0-9-]+)": (\d+)', schedule[1])
        self.assertEqual(
            [(label, int(count)) for label, count in entries],
            [(label, count) for label, count, *_ in PLAN],
        )

    def test_reordered_phases_fail(self) -> None:
        trace = fixture()
        trace["phases"][1], trace["phases"][2] = trace["phases"][2], trace["phases"][1]
        with self.assertRaisesRegex(ValueError, "unexpected phase order"):
            self.report(trace)

    def test_swapped_contents_even_after_renaming_fail(self) -> None:
        trace = fixture()
        left, right = trace["phases"][0], trace["phases"][2]
        left["frames"], right["frames"] = right["frames"], left["frames"]
        left["end"], right["end"] = right["end"], left["end"]
        with self.assertRaisesRegex(ValueError, "unordered frame"):
            self.report(trace)

    def test_dead_counter_can_never_pass_warm_intervals(self) -> None:
        trace = fixture()
        for phase in trace["phases"]:
            for snapshot in [phase["begin"], *phase["frames"], phase["end"]]:
                snapshot["counts"] = dict.fromkeys(KEYS, 0)
        with self.assertRaisesRegex(ValueError, "cold-100: expected allocation delta"):
            self.report(trace)

    def test_each_always_zero_counter_is_detected_separately(self) -> None:
        for field in KEYS:
            with self.subTest(field=field):
                trace = fixture()
                for phase in trace["phases"]:
                    for snapshot in [phase["begin"], *phase["frames"], phase["end"]]:
                        snapshot["counts"][field] = 0
                with self.assertRaisesRegex(ValueError, "cold-100: expected allocation delta"):
                    self.report(trace)

    def test_an_extra_material_in_warm_draw_fails(self) -> None:
        trace = fixture()
        for index, phase in enumerate(trace["phases"][1:], 1):
            records = [*phase["frames"], phase["end"]]
            if index != 1:
                records.append(phase["begin"])
            for snapshot in records:
                snapshot["counts"]["materials"] += 1
        with self.assertRaisesRegex(ValueError, "warm-100: expected allocation delta"):
            self.report(trace)

    def test_no_ready_frame_or_truncated_stage_cannot_pass(self) -> None:
        trace = fixture()
        trace["phases"][3]["frames"][4]["focus"] = False
        with self.assertRaisesRegex(ValueError, "focus"):
            self.report(trace)
        trace = fixture()
        trace["phases"][3]["frames"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete phase range"):
            self.report(trace)

    def test_no_animation_does_not_count_as_warm_witness(self) -> None:
        trace = fixture()
        phase = trace["phases"][1]
        for snapshot in [*phase["frames"], phase["end"]]:
            snapshot["uploads"] = phase["begin"]["uploads"]
        with self.assertRaisesRegex(ValueError, "wind did not advance"):
            self.report(trace)

    def test_signed_refcounted_atlas_ids_are_distinct_and_nonzero(self) -> None:
        trace = fixture()
        trace["production_atlas"] = "-9223371497450501277"
        trace["replacement_atlas"] = "-9223371497433724060"
        report = self.report(trace)
        self.assertEqual(report["phases"][-2]["observed_atlas"], trace["replacement_atlas"])
        trace["replacement_atlas"] = "0"
        with self.assertRaisesRegex(ValueError, "distinct imported texture"):
            self.report(trace)

    def test_same_replacement_identity_cannot_witness_a_cold_input(self) -> None:
        trace = fixture()
        trace["replacement_atlas"] = trace["production_atlas"]
        with self.assertRaisesRegex(ValueError, "distinct imported texture"):
            self.report(trace)

    def test_fixture_cannot_be_reported_as_native(self) -> None:
        with self.assertRaisesRegex(ValueError, "not a complete trace"):
            verify(fixture(), SHA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
