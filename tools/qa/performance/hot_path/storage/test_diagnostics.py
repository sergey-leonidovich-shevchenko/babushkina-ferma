"""Offline controls. Generated pixels and events carry the fixture origin."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase, main

from PIL import Image, ImageDraw

from tools.qa.performance.hot_path import engine_identity
from tools.qa.performance.hot_path.storage import packet
from tools.qa.performance.hot_path.storage import read_diagnostics as diagnostics
from tools.qa.performance.hot_path.storage.test_read_trace import ATLAS, ORIGIN, fixture

Record = dict[str, Any]

ENGINE = engine_identity.CLI_VERSION
ENGINE_HASH = "a" * 64
VARIANTS = {
    mode: {"revision": str(index) * 40, "tree": str(index + 2) * 40, "inputs": {}, "atlas": ATLAS}
    for index, mode in enumerate(("baseline", "candidate"), 1)
}


def produce_case(folder: Path, mode: str, storage: str, launch: Record) -> Record:
    data = fixture(baseline=mode == "baseline")
    data.update(
        diagnostic="storage-io-and-pixels-v1",
        engine=engine_identity.RUNTIME_VERSION,
        engine_build=engine_identity.BUILD_PREFIX + "a" * 31,
        adapter="llvmpipe fixture",
        renderer="gl_compatibility",
        camera=[0, 37],
        storage=storage,
        **{key: launch[key] for key in ("revision", "tree", "profile", "run_id")},
        launch_sha256=packet.digest(folder / "launch.json"),
    )
    current: Record | None = None
    for event in data["events"]:
        if event["type"] == "input":
            current = event
            continue
        assert current is not None
        role = event["packets"][1]["role"]
        selected = current["kind"]
        preview_id = "-112" if selected == "apple" else "-122"
        slot = [52 if selected == "apple" else 112, 227, 40, 40]
        for record, rect in zip(event["packets"], (slot, diagnostics.ICON), strict=True):
            record["sample_rect"] = rect
            record["visual_texture_id"] = preview_id if record["role"] == "preview" else "21"
        event.update(io=[], pixel_sha256="", reduced_motion=True, transition_ratio=0.0)
        start = current["label"]
        if (start, role, (event["serial"] - 1) % 5) in {
            ("open-cold", "preview", int(mode == "candidate")),
            ("next-cold", "preview", int(mode == "candidate")),
        }:
            work = {
                "phase": "detail-draw" if mode == "baseline" else "detail-update",
                "kind": selected,
                "path": diagnostics.PREVIEW_ROOT + selected + ".png",
                "action_seq": current["seq"],
                "window": current["window"],
                "frame_serial": event["serial"],
                "us": event["us"] - 15,
            }
            event["io"] = [
                dict(
                    work,
                    operation="preview_load",
                    texture_id="41",
                    resource_type="CompressedTexture2D",
                    loader_cached=False,
                ),
                dict(
                    work,
                    operation="canvas_texture",
                    texture_id=preview_id,
                    resource_type="CanvasTexture",
                    loader_cached=None,
                ),
            ]
        if event["serial"] in diagnostics.SAMPLES:
            file = folder / f"frame-{event['serial']}.png"
            image = Image.new("RGB", diagnostics.SIZE, (195, 161, 119))
            painter = ImageDraw.Draw(image)
            edge_x, edge_y, _, height = diagnostics.focus_box(slot)
            painter.line(
                (edge_x, edge_y, edge_x, edge_y + height - 1), fill=diagnostics.SELECTED_EDGE
            )
            painter.line(
                (edge_x + 1, edge_y, edge_x + 1, edge_y + height - 1),
                fill=diagnostics.SELECTED_FILL,
            )
            ink = (13, 74, 89) if selected == "apple" else (26, 39, 78)
            for box in (slot, diagnostics.CARD, diagnostics.CARD_DETAILS, diagnostics.ICON):
                x, y, _, _ = box
                painter.rectangle((x + 3, y + 3, x + 10, y + 10), fill=ink)
            image.save(file)
            event["pixel_sha256"] = packet.digest(file)
    return data


class DiagnosticTest(TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source: Record = {"schema": 1, "origin": ORIGIN, "runs": {}}
        for index, (mode, storage) in enumerate(packet.MATRIX, 1):
            folder = self.root / mode / storage
            folder.mkdir(parents=True)
            launch = packet.launch_record(
                mode, storage, VARIANTS[mode], ENGINE_HASH, ENGINE, str(index) * 32
            )
            packet.write(folder / "launch.json", launch)
            raw = produce_case(folder, mode, storage, launch)
            packet.write(folder / "raw.json", raw)
            result = packet.raw_summary(raw, ATLAS, launch, raw["launch_sha256"], ORIGIN, folder)
            packet.write(folder / "diagnostic.json", result)
            for file in ("import.txt", "capture.txt"):
                (folder / file).write_text("offline fixture\n")
            self.source["runs"][f"{mode}/{storage}"] = {
                "run_id": launch["run_id"],
                "files": packet.hashes(folder, packet.PAYLOAD),
            }
        (self.root / "manifest.json").write_bytes(packet.encode(self.source))
        self.target = self.root / "candidate/cabinet"

    def rewrite(self, root: Path, filename: str, body: object) -> None:
        (root / filename).write_bytes(packet.encode(body))

    def check(self) -> Record:
        return packet.verify(self.root, VARIANTS, ENGINE_HASH, ENGINE, origin=ORIGIN)

    def test_full_pair(self) -> None:
        report = self.check()
        self.assertEqual(set(report["matched_pixel_crops"]), {"cabinet", "chest"})
        for run in report["launches"].values():
            self.assertEqual(
                run["diagnostic"]["presentation"],
                {"reduced_motion": True, "transition_ratio": 0.0, "verified_frames": 25},
            )
        self.assertIsNone(
            report["launches"]["candidate/cabinet"]["diagnostic"]["codec_internal_calls"]
        )

    def test_readback_must_match_launch_in_every_presented_frame(self) -> None:
        launch = packet.read(self.target / "launch.json")
        self.assertIs(launch["reduced_motion"], True)
        raw_path = self.target / "raw.json"
        original = raw_path.read_bytes()
        for field, value in (
            ("reduced_motion", False),
            ("reduced_motion", 1),
            ("transition_ratio", 0.4),
            ("transition_ratio", False),
            ("transition_ratio", None),
        ):
            with self.subTest(field=field, value=value):
                raw = json.loads(original)
                frame = next(event for event in raw["events"] if event.get("serial") == 1)
                frame[field] = value
                self.rewrite(self.target, "raw.json", raw)
                self.source["runs"]["candidate/cabinet"]["files"] = packet.hashes(
                    self.target, packet.PAYLOAD
                )
                self.rewrite(self.root, "manifest.json", self.source)
                with self.assertRaisesRegex(ValueError, "frame 1: storage motion readback"):
                    self.check()

    def test_missing_positive_wrong_phase_or_warm_io(self) -> None:
        for control in ("missing", "draw", "warm", "wrong-texture", "cached"):
            with self.subTest(control=control):
                cap = packet.read(self.target / "raw.json")
                launch = packet.read(self.target / "launch.json")
                frames = [event for event in cap["events"] if event["type"] == "frame"]
                events = frames[1]["io"]
                if control == "missing":
                    frames[1]["io"] = []
                if control == "draw":
                    events[0]["phase"] = "detail-draw"
                if control == "warm":
                    warm = frames[10]
                    warm["io"] = [
                        events[0] | {"action_seq": 3, "frame_serial": 11, "us": warm["us"] - 2}
                    ]
                if control == "wrong-texture":
                    events[1]["texture_id"] = "913"
                if control == "cached":
                    events[0]["loader_cached"] = True
                with self.assertRaises(ValueError):
                    packet.raw_summary(
                        cap, ATLAS, launch, cap["launch_sha256"], ORIGIN, self.target
                    )

    def test_pixel_change_in_each_crop_even_after_refreshing_hashes(self) -> None:
        filename = "frame-5.png"
        image_file = self.target / filename
        original = image_file.read_bytes()
        for name, (x, y, _, _) in {
            "slot": [52, 227, 40, 40],
            "card-title": diagnostics.CARD,
            "card-details": diagnostics.CARD_DETAILS,
            "large-preview": diagnostics.ICON,
            "outside": [0, 0, 1, 1],
        }.items():
            with self.subTest(crop=name):
                image_file.write_bytes(original)
                with Image.open(image_file) as image:
                    modified = image.convert("RGB")
                modified.putpixel((x, y), (4, 209, 192))
                modified.save(image_file)
                raw = packet.read(self.target / "raw.json")
                frame = next(event for event in raw["events"] if event.get("serial") == 5)
                frame["pixel_sha256"] = packet.digest(image_file)
                self.rewrite(self.target, "raw.json", raw)
                self.source["runs"]["candidate/cabinet"]["files"] = packet.hashes(
                    self.target, packet.PAYLOAD
                )
                self.rewrite(self.root, "manifest.json", self.source)
                if name == "outside":
                    self.check()
                else:
                    with self.assertRaisesRegex(ValueError, f"(open-cold|back-warm)/{name}"):
                        self.check()

    def test_native_style_swapped_selection_rejected_for_each_paired_side(self) -> None:
        for mode in ("baseline", "candidate"):
            target = self.root / mode / "cabinet"
            (target / "frame-10.png").write_bytes((target / "frame-5.png").read_bytes())
            raw = packet.read(target / "raw.json")
            launch = packet.read(target / "launch.json")
            frame = next(event for event in raw["events"] if event.get("serial") == 10)
            frame["pixel_sha256"] = packet.digest(target / "frame-10.png")
            self.rewrite(target, "raw.json", raw)
            self.source["runs"][f"{mode}/cabinet"]["files"] = packet.hashes(target, packet.PAYLOAD)
            with (
                self.subTest(mode=mode),
                self.assertRaisesRegex(ValueError, "highlight the selected slot"),
            ):
                packet.raw_summary(raw, ATLAS, launch, raw["launch_sha256"], ORIGIN, target)
        self.rewrite(self.root, "manifest.json", self.source)
        with self.assertRaisesRegex(ValueError, "highlight the selected slot"):
            self.check()

    def test_focused_slot_with_stale_card_and_updated_png_hash_is_rejected(self) -> None:
        raw = packet.read(self.target / "raw.json")
        launch = packet.read(self.target / "launch.json")
        frame = next(event for event in raw["events"] if event.get("serial") == 10)
        filename = self.target / "frame-10.png"
        with Image.open(filename) as png:
            original = png.convert("RGB")
        with Image.open(self.target / "frame-5.png") as png:
            first = png.convert("RGB")
        for name, box in (("card-title", diagnostics.CARD), ("large-preview", diagnostics.ICON)):
            with self.subTest(name=name):
                mixed = original.copy()
                mixed.paste(diagnostics.crop(first, box), tuple(box[:2]))
                mixed.save(filename)
                frame["pixel_sha256"] = packet.digest(filename)
                with self.assertRaisesRegex(ValueError, f"next-cold/{name}: captured B displays A"):
                    packet.raw_summary(
                        raw, ATLAS, launch, raw["launch_sha256"], ORIGIN, self.target
                    )

    def test_rejects_runtime_build_that_does_not_match_the_pinned_launch(self) -> None:
        raw = packet.read(self.target / "raw.json")
        launch = packet.read(self.target / "launch.json")
        raw["engine_build"] = "e" * 40
        with self.assertRaisesRegex(ValueError, "engine differs"):
            packet.raw_summary(raw, ATLAS, launch, raw["launch_sha256"], ORIGIN, self.target)


if __name__ == "__main__":
    main()
