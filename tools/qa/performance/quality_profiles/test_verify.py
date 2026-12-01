"""Offline controls for the four-profile VPERF-010 evidence format."""

from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools.qa.performance.pass_cost import contract as shared
from tools.qa.performance.quality_profiles import night, origin
from tools.qa.performance.quality_profiles import verify as reader


def high_endpoint() -> dict[str, Any]:
    return {
        "quality": {
            "requested": "high",
            "lighting": "high",
            "decorative_lighting": True,
            "water_surface": "normal",
            "water_shader": True,
            "wind_allowed": True,
            "visual_overhaul": True,
            "rendering_method": "gl_compatibility",
        },
        "vsync": 1,
    }


class QualityProfilesReaderTests(unittest.TestCase):
    def test_schedule_rotates_four_profiles_and_retains_all_long_series(self) -> None:
        schedule = reader.schedule()
        self.assertEqual(len(set(schedule)), 16)
        self.assertEqual(
            len(reader.expected_files()), 16 * len(shared.RUN_FILES) + len(night.RUN_FILES) + 2
        )
        self.assertEqual(len({schedule[start][1] for start in range(0, 16, 4)}), 4)
        for profile in reader.PROFILES:
            self.assertEqual(
                [seconds for _, key, seconds in schedule if key == profile], [30, 30, 30, 600]
            )

    def test_quality_matches_observed_passes_and_exact_vsync_type(self) -> None:
        initial = high_endpoint()
        final = high_endpoint()
        reader.verify_quality("high", initial, final)
        for key, bad in (
            ("requested", "standard"),
            ("lighting", "standard"),
            ("rendering_method", "mobile"),
            ("wind_allowed", 1),
            ("water_shader", False),
        ):
            altered = copy.deepcopy(final)
            altered["quality"][key] = bad
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "settings differ"):
                reader.verify_quality("high", initial, altered)
        reader.verify_quality("high", {**initial, "vsync": 0}, {**final, "vsync": 0})
        for bad_vsync in (True, 7, 0.0, 1.0):
            with self.subTest(bad_vsync=bad_vsync), self.assertRaisesRegex(ValueError, "VSync"):
                reader.verify_quality("high", initial, {**final, "vsync": bad_vsync})

    def test_compute_method_is_bound_to_engine_argv(self) -> None:
        capture_args = ["--script", "res://" + reader.CAPTURE, "--"]
        requested = ["--rendering-method", "gl_compatibility"]
        reader.verify_command(["godot", *requested, *capture_args, "--pass=high"])
        scenarios = [
            [*requested, *requested, *capture_args],
            [*requested, "--rendering-method=mobile", *capture_args],
            ["--rendering-method", "mobile", *capture_args],
            [*capture_args, *requested],
        ]
        for command in scenarios:
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, "method"):
                reader.verify_command(["godot", *command])

    def test_complete_manifest_requires_the_exact_head_and_a_long_cycle(self) -> None:
        head = shared.git("rev-parse", "HEAD").decode().strip()
        schedule = [list(entry) for entry in reader.schedule()]
        artifacts: dict[str, str] = {}
        source = {
            "schema": 2,
            "task": reader.TASK,
            "complete": True,
            "head": head,
            "tree": shared.tree(head),
            "schedule": schedule,
            "route_sha256": shared.digest(shared.ROOT / shared.ROUTE),
            "engine_sha256": origin.ENGINE_SHA256,
            "repository": "example/project",
            "runner_id": "123",
            "runner_attempt": "1",
            "job": "compare-quality-profiles",
            "artifacts": artifacts,
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            for name in reader.expected_files():
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(f"synthetic test fixture for {name}")
                artifacts[name] = shared.digest(path)
            self.assertEqual(
                reader.verify_evidence(root, source, head),
                shared.git("show", head + ":" + shared.ROUTE),
            )
            with self.assertRaisesRegex(ValueError, "exact complete profile series"):
                reader.verify_evidence(root, {**source, "head": "a" * 40}, head)
            partial = {**source, "schedule": schedule[:-1]}
            with self.assertRaisesRegex(ValueError, "exact complete profile series"):
                reader.verify_evidence(root, partial, head)
            del artifacts["long-cycle/high/frames.csv.gz"]
            with self.assertRaisesRegex(ValueError, "incomplete profile evidence set"):
                reader.verify_evidence(root, source, head)

    def test_repeat_invariants_keep_independent_times(self) -> None:
        def state(run: str) -> dict[str, Any]:
            return {
                "simulation": {
                    "save-before.json": "coins=20",
                    "save-after.json": "short" if run != "long-cycle" else "long",
                    "trajectory.csv.gz": "short" if run != "long-cycle" else "long",
                },
                "p95_ms": 12 if run == "repeat-1" else 14,
            }

        runs = {run: {profile: state(run) for profile in reader.PROFILES} for run, _ in shared.RUNS}
        reader.compare_repeats(runs)
        affected = runs["repeat-2"]
        for metrics in affected.values():
            metrics["simulation"]["save-before.json"] = "coins=120"
        with self.assertRaisesRegex(ValueError, "starting save differs"):
            reader.compare_repeats(runs)
        for metrics in affected.values():
            metrics["simulation"]["save-before.json"] = "coins=20"
            metrics["simulation"]["save-after.json"] = "substituted exit save"
        with self.assertRaisesRegex(ValueError, "equal-length repeat"):
            reader.compare_repeats(runs)
        for metrics in affected.values():
            metrics["simulation"]["save-after.json"] = "short"
            metrics["simulation"]["trajectory.csv.gz"] = "substituted trajectory"
        with self.assertRaisesRegex(ValueError, "equal-length repeat"):
            reader.compare_repeats(runs)


if __name__ == "__main__":
    unittest.main()
