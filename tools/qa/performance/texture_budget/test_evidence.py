"""Replay real witness frames and check that the matching timing streams stay complete."""

from __future__ import annotations

import csv
import gzip
import json
import shutil
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.qa.performance.texture_budget import pair

CI_01 = pair.ROOT / "docs/reports/visual-overhaul/vperf-005/failures/ci-01-witness.zip"
CI_01_SHA256 = "54f27b58f37b6e4cfabb5cf27db134bc80649f68e8140e67d243b0c2da5080a3"


class NativeWitnessTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = TemporaryDirectory(prefix="vperf-005-ci01-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.assertEqual(pair.digest(CI_01), CI_01_SHA256)
        with zipfile.ZipFile(CI_01) as archive:
            self.source = json.loads(archive.read("evidence/source.json"))
            inventory = json.loads(archive.read("evidence/candidate-inventory.json"))
            self.atlases = pair.selected_atlas_paths(inventory)
            self.assertEqual(self.source["runner_id"], "46149665054")
            self.assertFalse(self.source["complete"])
            for mode in pair.MODES:
                target = self.root / "witness" / mode
                target.mkdir(parents=True)
                for name in ("launch.json", *pair.payload_files(None)):
                    (target / name).write_bytes(archive.read(f"evidence/witness/{mode}/{name}"))
                launch = pair.read(target / "launch.json")
                # The older partial manifest was written before exports were prepared.
                self.source["export_paths"][mode] = launch["source"]["project"]["path"]

    def change_camera(self, mode: str, amount: float) -> None:
        target = self.root / "witness" / mode
        raw = target / "witness.json"
        state = pair.read(raw)
        state["overworld"]["camera"][0] += amount
        pair.write(raw, state)
        launch = pair.read(target / "launch.json")
        launch["payload_sha256"]["witness.json"] = pair.digest(raw)
        pair.write(target / "launch.json", launch)

    def test_equal_native_camera_roundoff_preserves_identical_images(self) -> None:
        images = pair.compare_witnesses(self.root, self.atlases, self.source)["images"]
        self.assertIsNone(images["overworld"]["changed_bounds"])
        self.assertIsNone(images["workshop"]["changed_bounds"])
        self.assertEqual(images["workshop"]["station_region"]["max_channel_rms_0_255"], 0.0)

    def test_equal_cameras_outside_tolerance_are_rejected(self) -> None:
        for mode in pair.MODES:
            self.change_camera(mode, 0.01)
        with self.assertRaisesRegex(ValueError, "witness camera or clock"):
            pair.compare_witnesses(self.root, self.atlases, self.source)

    def test_baseline_and_candidate_must_still_match_exactly(self) -> None:
        self.change_camera("candidate", 0.00001)
        with self.assertRaisesRegex(ValueError, "visual witness changed overworld"):
            pair.compare_witnesses(self.root, self.atlases, self.source)


class BoundRenderTest(unittest.TestCase):
    def test_original_short_and_long_timing_streams_are_complete(self) -> None:
        for name, seconds in pair.RUNS:
            with self.subTest(name=name):
                folder = pair.ROOT / pair.CONTRACT / name
                data = pair.read(folder / "run.json")
                idle = pair.perf.rows(folder / "rows.csv.gz")
                render = pair.perf.rows(folder / "render-rows.csv.gz", pair.RENDER_FIELDS)
                legacy = pair.perf.validate_render(data, render, seconds)
                self.assertEqual(pair.validate_bound_render(data, idle, render, seconds), legacy)

    def test_rehashed_truncation_and_foreign_timing_stream_are_rejected(self) -> None:
        original = pair.ROOT / pair.CONTRACT / "repeat-1"
        original_render = pair.perf.rows(original / "render-rows.csv.gz", pair.RENDER_FIELDS)
        for render, reason in (
            (original_render[:-28], "full idle capture"),
            (
                [
                    row
                    | {"usec": row["usec"] + 3_000_000, "process_frame": row["process_frame"] + 500}
                    for row in original_render
                ],
                "frame and clock do not align",
            ),
        ):
            with (
                self.subTest(reason=reason),
                TemporaryDirectory(prefix="vperf-005-render-") as scratch,
            ):
                folder = Path(scratch).resolve()
                for name in ("rows.csv.gz", "before.png", "after.png", "stdout.txt"):
                    shutil.copyfile(original / name, folder / name)
                shutil.copyfile(original / "engine.txt", folder / "engine.log")
                # RSS is independent of this offline timing control.
                pair.write(folder / "cpu-rss.json", {})
                data = pair.read(original / "run.json")
                data["render_samples"] = len(render)
                pair.write(folder / "run.json", data)
                with gzip.open(folder / "render-rows.csv.gz", "wt", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=pair.RENDER_FIELDS)
                    writer.writeheader()
                    writer.writerows(render)
                project = "/tmp/vperf-005-offline-timing/baseline"
                binding = {"run": "repeat-1", "seconds": 30, "project": {"path": project}}
                pair.write(
                    folder / "launch.json",
                    {
                        "exit": 0,
                        "timeout": False,
                        "source": binding,
                        "command": ["godot", "--path", project],
                        "payload_sha256": {
                            name: pair.digest(folder / name) for name in pair.payload_files(30)
                        },
                    },
                )
                pair.check_launch(folder, binding)
                changed = pair.perf.rows(folder / "render-rows.csv.gz", pair.RENDER_FIELDS)
                idle = pair.perf.rows(folder / "rows.csv.gz")
                pair.perf.validate_render(data, changed, 30)
                with self.assertRaisesRegex(ValueError, reason):
                    pair.validate_bound_render(data, idle, changed, 30)


if __name__ == "__main__":
    unittest.main()
