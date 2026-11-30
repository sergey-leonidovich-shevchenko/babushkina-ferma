"""Use the real matrix and case admission readers with a synthetic capture boundary."""

import hashlib
import shutil
import sys
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase, main
from unittest.mock import patch

from PIL import Image, ImageDraw

from tools.qa.performance.entry_probe import run_case, run_matrix
from tools.qa.performance.entry_probe.entry_reader import FIXTURE_CLOCK
from tools.qa.performance.entry_probe.receipt import HOST_EXIT, SIZE, read
from tools.qa.performance.entry_probe.test_entry_reader import FIXTURE
from tools.qa.performance.entry_probe.test_receipt import marker_lines, wire

Record = dict[str, Any]

BASE = "b" * 40
HEAD = "c" * 40
TREE = "e" * 40
INPUTS = {"main.tscn": "3" * 64}


class MatrixTest(TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.args = Namespace(
            repo=root / "repo",
            fixtures=root / "fixtures",
            output=root / "output",
            fixture_base=BASE,
            head=HEAD,
            engine=None,
        )
        self.addCleanup(patch.stopall)
        patch.object(run_case, "expected_tree", return_value=TREE).start()
        patch.object(run_case, "extract", return_value=INPUTS).start()
        for index, (case, pose) in enumerate(run_case.POSE.items(), 1):
            target = self.args.fixtures / case
            target.mkdir(parents=True)
            run_case.write(target / "farm-save.json", {"case": case, **FIXTURE_CLOCK})
            (target / "farm-settings.cfg").write_text("synthetic settings\n")
            run_case.write(
                target / "fixture.json",
                {
                    "kind": "qa-save-draft",
                    "case": case,
                    "revision": BASE,
                    "tree": TREE,
                    "profile": f"Codex-VPERF-008-save-{index:032x}",
                    "location": "cottage_interior",
                    "position": pose["expected_action_player"],
                    "save_sha256": run_case.digest(target / "farm-save.json"),
                    "settings_sha256": run_case.digest(target / "farm-settings.cfg"),
                    **FIXTURE_CLOCK,
                },
            )
        self.fixtures = run_matrix.load_fixtures(self.args)
        self.scheduled: list[tuple[str, str, str]] = []
        with patch.object(run_case, "collect", side_effect=self.synthetic_run):
            run_matrix.collect(self.args, self.fixtures)

    def synthetic_run(self, run: Namespace) -> None:
        self.scheduled.append((run.case, run.output.name, run.mode))
        number = len(self.scheduled)
        nonce = f"{number:032x}"
        identity = {
            "pid": 100 + number,
            "launch_id": nonce,
            "profile": "Codex-VPERF-008-" + nonce,
        }
        raw, launch, marks = wire(run.case, run.mode)
        frozen = {
            "revision": HEAD,
            "tree": TREE,
            "settings_sha256": run.settings_sha256,
            "save_sha256": run.save_sha256,
            **identity,
        }
        offset = number * 10_000
        launch.update(
            **frozen,
            host_spawn_ns=launch["host_spawn_ns"] + offset,
            runner=["offline", "1"],
            engine_sha256=run.engine_sha256,
            inputs=INPUTS,
            exit_code=0,
            disk_save_after=run.save_sha256,
            disk_settings_after=run.settings_sha256,
            fixture_receipt=read(run.fixture_receipt),
        )
        raw.update(**frozen, disk_save_sha256_after=run.save_sha256)
        for event in raw["events"]:
            event.update(launch_id=nonce, pid=identity["pid"])
            if event.get("loaded_save_sha256"):
                event["loaded_save_sha256"] = run.save_sha256
        for marker in marks.values():
            marker.update(
                launch_id=nonce, pid=identity["pid"], received_ns=marker["received_ns"] + offset
            )
        launch["host_exit_ns"] = marks["repeat-usable"]["received_ns"] + 500
        output = run.output
        output.mkdir()
        run_case.write(
            output / HOST_EXIT,
            {key: launch[key] for key in ("pid", "launch_id", "host_exit_ns", "exit_code")},
        )
        for name, row in raw["frame_pngs"].items():
            image = output / f"{name}.png"
            if run.case == "cabinet":
                # The first fixture models the strongest open transition.
                colours = (
                    ((163, 157, 141), (68, 78, 54), (149, 139, 111))
                    if name == "first-usable"
                    else ((245, 236, 212), (100, 116, 81), (223, 208, 167))
                )
                background, active, inset = colours
                painted = Image.new("RGB", SIZE, background)
                controls = ImageDraw.Draw(painted)
                controls.rectangle((40, 96, 167, 129), fill=active)
                controls.rectangle((978, 96, 1105, 129), fill=inset)
                controls.rectangle((946, 140, 1119, 171), fill=inset)
                painted.save(image)
            else:
                grass = (86, 118, 55) if name == "first-usable" else (88, 120, 60)
                painted = Image.new("RGB", SIZE, grass)
                ImageDraw.Draw(painted).rectangle((284, 90, 484, 594), fill=(143, 109, 78))
                painted.save(image)
            row["sha256"] = run_case.digest(image)
            marks[name]["readback_rgba_sha256"] = hashlib.sha256(
                painted.convert("RGBA").tobytes()
            ).hexdigest()
        run_case.write(output / "entry-events.json", raw)
        run_case.write(output / "host-markers.json", marks)
        (output / "native.log").write_bytes(marker_lines(marks))
        for name in ("engine.log", "import.log"):
            (output / name).write_text("offline-fixture\n")
        launch["artifacts"] = {path.name: run_case.digest(path) for path in output.iterdir()}
        run_case.write(output / "launch.json", launch)
        run_case.write(
            output / "summary.json", run_case.replay(run, output, emit=False, origin=FIXTURE)
        )

    def verify(self) -> Record:
        return run_matrix.verify(self.args, self.fixtures, origin=FIXTURE)

    def test_full_matrix_with_independent_witnesses(self) -> None:
        report = self.verify()
        self.assertEqual(report["origin"], FIXTURE)
        self.assertEqual(len(self.scheduled), 8)
        self.assertEqual({case for case, _, _ in self.scheduled}, {"village", "cabinet"})
        for row in report["cases"].values():
            self.assertEqual([run["slot"] for run in row["timed"]], list(run_matrix.SLOTS[:-1]))
            self.assertEqual(set(row["median_input_to_frame_us"]), {"first", "repeat"})
            for run in row["timed"]:
                lifetime = run["report"]["host_lifetime"]
                self.assertEqual(lifetime["pid"], run["pid"])
                self.assertLessEqual(lifetime["host_spawn_ns"], lifetime["last_marker_ns"])
                self.assertLess(lifetime["last_marker_ns"], lifetime["host_exit_ns"])
            witness = row["witness"]["report"]
            self.assertEqual(witness["mode"], "witness")
            self.assertEqual(set(witness["frames"]), {"first-usable", "repeat-usable"})
            self.assertNotIn("first", witness)
        cabinet = report["cases"]["cabinet"]
        observed = cabinet["witness"]["report"]["selected_item"]
        self.assertEqual(cabinet["selected_item"], observed)
        self.assertTrue(all(run["report"]["selected_item"] == observed for run in cabinet["timed"]))
        self.assertNotIn("selected_item", report["cases"]["village"]["witness"]["report"])

    def rewrite_vsync(self, requested: int, readback: int, *, one_run: bool = False) -> None:
        for _, run in run_matrix.cases(self.args, self.fixtures):
            output = run.output
            launch = read(output / "launch.json")
            launch["vsync_requested"] = requested
            raw = read(output / "entry-events.json")
            raw.update(vsync_requested=requested, vsync=readback)
            markers = read(output / "host-markers.json")
            markers["title"].update(vsync_requested=requested, vsync=readback)
            for name, record in (("entry-events.json", raw), ("host-markers.json", markers)):
                run_case.write(output / name, record)
                launch["artifacts"][name] = run_case.digest(output / name)
            (output / "native.log").write_bytes(marker_lines(markers))
            launch["artifacts"]["native.log"] = run_case.digest(output / "native.log")
            run_case.write(output / "launch.json", launch)
            summary = read(output / "summary.json")
            summary["entry_vsync"] = {"requested": requested, "godot_readback": readback}
            run_case.write(output / "summary.json", summary)
            if one_run:
                return

    def test_vsync_enabled_request_and_uniform_zero_readback_are_distinct(self) -> None:
        self.assertEqual(self.verify()["entry_vsync"], {"requested": 1, "godot_readback": 1})
        self.rewrite_vsync(requested=1, readback=0)
        self.assertEqual(self.verify()["entry_vsync"], {"requested": 1, "godot_readback": 0})

    def test_coherently_rehashed_disabled_vsync_request_is_rejected(self) -> None:
        self.rewrite_vsync(requested=0, readback=0)
        with self.assertRaisesRegex(ValueError, "entry VSync request differs"):
            self.verify()

    def test_coherently_rehashed_unknown_vsync_readback_is_rejected(self) -> None:
        self.rewrite_vsync(requested=1, readback=7)
        with self.assertRaisesRegex(ValueError, "invalid or inconsistent Godot X11 VSync readback"):
            self.verify()

    def test_mixed_vsync_readbacks_are_incomparable(self) -> None:
        self.rewrite_vsync(requested=1, readback=0, one_run=True)
        with self.assertRaisesRegex(ValueError, "VSync or runner changed"):
            self.verify()

    def replace_witness(
        self, flow: Path, role: str, source: Path, *, replace_readback: bool = False
    ) -> None:
        filename = role + ".png"
        path = flow / filename
        original = run_case.digest(path)
        path.write_bytes(source.read_bytes())
        replacement = run_case.digest(path)
        self.assertNotEqual(replacement, original)
        raw_file = flow / "entry-events.json"
        raw = read(raw_file)
        raw["frame_pngs"][role]["sha256"] = replacement
        run_case.write(raw_file, raw)
        launch_file = flow / "launch.json"
        launch = read(launch_file)
        launch["artifacts"][filename] = replacement
        launch["artifacts"][raw_file.name] = run_case.digest(raw_file)
        summary_file = flow / "summary.json"
        summary = read(summary_file)
        summary["frames"][role]["sha256"] = replacement
        if replace_readback:
            with Image.open(path) as image:
                digest = hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest()
            markers = read(flow / "host-markers.json")
            markers[role]["readback_rgba_sha256"] = digest
            run_case.write(flow / "host-markers.json", markers)
            (flow / "native.log").write_bytes(marker_lines(markers))
            for name in ("host-markers.json", "native.log"):
                launch["artifacts"][name] = run_case.digest(flow / name)
            summary["frames"][role]["readback_rgba_sha256"] = digest
        run_case.write(launch_file, launch)
        run_case.write(summary_file, summary)

    def test_rehashed_village_png_cannot_witness_cabinet(self) -> None:
        root = self.args.output
        self.replace_witness(
            root / "cabinet/witness",
            "first-usable",
            root / "village/witness/first-usable.png",
            replace_readback=True,
        )
        with self.assertRaisesRegex(ValueError, "cabinet PNG does not show"):
            self.verify()

    def test_rehashed_cabinet_png_cannot_witness_village(self) -> None:
        root = self.args.output
        self.replace_witness(
            root / "village/witness",
            "first-usable",
            root / "cabinet/witness/first-usable.png",
            replace_readback=True,
        )
        with self.assertRaisesRegex(ValueError, "village PNG lacks"):
            self.verify()

    def test_first_cabinet_png_cannot_replace_independent_repeat_readback(self) -> None:
        flow = self.args.output / "cabinet/witness"
        self.replace_witness(flow, "repeat-usable", flow / "first-usable.png")
        with self.assertRaisesRegex(ValueError, "PNG pixels differ from"):
            self.verify()

    def test_identical_pixels_from_two_observed_frames_are_valid(self) -> None:
        flow = self.args.output / "cabinet/witness"
        self.replace_witness(
            flow, "repeat-usable", flow / "first-usable.png", replace_readback=True
        )
        frames = self.verify()["cases"]["cabinet"]["witness"]["report"]["frames"]
        first, repeat = (frames[name] for name in ("first-usable", "repeat-usable"))
        self.assertNotEqual(first["frame"], repeat["frame"])
        self.assertEqual(first["readback_rgba_sha256"], repeat["readback_rgba_sha256"])

    def test_rehashed_night_repeat_is_incomparable(self) -> None:
        for flow in (self.args.output / "village").iterdir():
            path = flow / "entry-events.json"
            raw = read(path)
            for event in raw["events"]:
                if event["type"] == "frame" and event["action_seq"] == 4:
                    event.update(day=7, minutes=120.0)
            run_case.write(path, raw)
            launch = read(flow / "launch.json")
            launch["artifacts"][path.name] = run_case.digest(path)
            run_case.write(flow / "launch.json", launch)
        with self.assertRaisesRegex(ValueError, "incomparable first/repeat scene clock"):
            self.verify()

    def test_rehashed_foreign_or_duplicate_stdout_marker_is_rejected(self) -> None:
        flow = self.args.output / "village/timed-1"
        path = flow / "native.log"
        original = path.read_bytes()
        marker = read(flow / "host-markers.json")["first-usable"]
        for marker_pid, error in (
            (marker["pid"] + 10_000, "stdout marker belongs to another process"),
            (marker["pid"], "duplicate stdout marker"),
        ):
            with self.subTest(marker_pid=marker_pid):
                marked = {"first-usable": marker | {"pid": marker_pid}}
                path.write_bytes(original + marker_lines(marked))
                launch = read(flow / "launch.json")
                launch["artifacts"][path.name] = run_case.digest(path)
                run_case.write(flow / "launch.json", launch)
                with self.assertRaisesRegex(ValueError, error):
                    self.verify()

    def replace_selected_item(self, slot: str, item: str) -> None:
        run = next(
            run
            for key, run in run_matrix.cases(self.args, self.fixtures)
            if key == slot and run.case == "cabinet"
        )
        target = run.output
        raw_file = target / "entry-events.json"
        raw = read(raw_file)
        frames = [
            event
            for event in raw["events"]
            if event["type"] == "frame" and event.get("surface") == "cabinet-content"
        ]
        self.assertEqual(len(frames), 4)
        original = frames[0]["item"]
        for event in frames:
            event.update(item=item, slot_item=item, detail_item=item)
        for event in raw["events"]:
            if event["type"] == "input" and "cached_preview_ids" in event:
                event["cached_preview_ids"] = [
                    item if value == original else value for value in event["cached_preview_ids"]
                ]
        run_case.write(raw_file, raw)
        launch = read(target / "launch.json")
        launch["artifacts"][raw_file.name] = run_case.digest(raw_file)
        run_case.write(target / "launch.json", launch)
        report = run_case.replay(run, target, emit=False, origin=FIXTURE)
        self.assertEqual(report["selected_item"], item)
        run_case.write(target / "summary.json", report)

    def test_rehashed_timed_item_substitution_is_rejected(self) -> None:
        self.replace_selected_item("timed-2", "carrot")
        with self.assertRaisesRegex(ValueError, "cabinet selected item differs"):
            self.verify()

    def test_rehashed_png_witness_item_substitution_is_rejected(self) -> None:
        self.replace_selected_item("witness", "carrot")
        with self.assertRaisesRegex(ValueError, "cabinet selected item differs"):
            self.verify()

    def test_item_is_derived_from_matching_observations(self) -> None:
        for slot in run_matrix.SLOTS:
            self.replace_selected_item(slot, "carrot")
        result = self.verify()["cases"]["cabinet"]
        self.assertEqual(result["selected_item"], "carrot")

    def test_rehashed_exit_overlapping_next_process_after_last_marker(self) -> None:
        _, first = next(run_matrix.cases(self.args, self.fixtures))
        second = read(self.args.output / "village/timed-2/launch.json")
        target = first.output
        launch = read(target / "launch.json")
        marks = read(target / "host-markers.json")
        self.assertLess(marks["repeat-usable"]["received_ns"], second["host_spawn_ns"])
        launch["host_exit_ns"] = second["host_spawn_ns"] + 1
        changed = read(target / HOST_EXIT) | {"host_exit_ns": launch["host_exit_ns"]}
        run_case.write(target / HOST_EXIT, changed)
        launch["artifacts"][HOST_EXIT] = run_case.digest(target / HOST_EXIT)
        run_case.write(target / "launch.json", launch)
        run_case.write(
            target / "summary.json", run_case.replay(first, target, emit=False, origin=FIXTURE)
        )
        with self.assertRaisesRegex(ValueError, "process lifetimes overlap"):
            self.verify()

    def test_exit_before_last_marker_is_rejected(self) -> None:
        target = self.args.output / "village/timed-1"
        launch = read(target / "launch.json")
        marks = read(target / "host-markers.json")
        launch["host_exit_ns"] = marks["repeat-usable"]["received_ns"] - 1
        changed = read(target / HOST_EXIT) | {"host_exit_ns": launch["host_exit_ns"]}
        run_case.write(target / HOST_EXIT, changed)
        launch["artifacts"][HOST_EXIT] = run_case.digest(target / HOST_EXIT)
        run_case.write(target / "launch.json", launch)
        with self.assertRaisesRegex(ValueError, "invalid host lifetime"):
            self.verify()

    def test_exit_record_for_another_process_is_rejected(self) -> None:
        target = self.args.output / "village/timed-1"
        launch = read(target / "launch.json")
        changed = read(target / HOST_EXIT) | {"pid": launch["pid"] + 1}
        run_case.write(target / HOST_EXIT, changed)
        launch["artifacts"][HOST_EXIT] = run_case.digest(target / HOST_EXIT)
        run_case.write(target / "launch.json", launch)
        with self.assertRaisesRegex(ValueError, "exit belongs to another process"):
            self.verify()

    def test_real_child_exit_is_recorded_after_stdout_marker(self) -> None:
        launch = {"launch_id": "1" * 32}
        code, markers = run_case.live(
            [
                sys.executable,
                "-c",
                (
                    "import json, os, sys, time; "
                    "print('VPERF008 ' + json.dumps({'name': 'repeat-usable', "
                    "'pid': os.getpid(), 'launch_id': sys.argv[1]}), flush=True); "
                    "time.sleep(.05)"
                ),
                launch["launch_id"],
            ],
            run_case.clean_env(),
            self.args.output,
            launch,
        )
        self.assertEqual(code, 0)
        self.assertEqual(launch["pid"], markers["repeat-usable"]["pid"])
        self.assertLessEqual(launch["host_spawn_ns"], markers["repeat-usable"]["received_ns"])
        self.assertLess(markers["repeat-usable"]["received_ns"], launch["host_exit_ns"])

    def test_missing_repeat_rejected(self) -> None:
        shutil.rmtree(self.args.output / "village/timed-3")
        with self.assertRaisesRegex(ValueError, "missing or unexpected repeat"):
            self.verify()

    def test_reused_profile_rejected(self) -> None:
        path = self.args.output / "cabinet/timed-3/launch.json"
        current = read(path)
        other = read(self.args.output / "cabinet/timed-2/launch.json")
        self.assertNotEqual(current["pid"], other["pid"])
        self.assertNotEqual(current["launch_id"], other["launch_id"])
        current["profile"] = other["profile"]
        run_case.write(path, current)
        with self.assertRaisesRegex(ValueError, "profile reused"):
            self.verify()


if __name__ == "__main__":
    main()
