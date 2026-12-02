"""Отказы для двух точных серий воды без движка и Actions ZIP."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

from PIL import Image

from tools.qa.world.lighting import contract as shared
from tools.qa.world.lighting.daycycle import contract as calendar
from tools.qa.world.lighting.quality import contract as quality
from tools.qa.world.lighting.water_gate import controls


class Store:
    def __init__(self) -> None:
        self.frames: dict[str, Image.Image] = {}

    def document(self, name: str) -> Any:
        if name != "inputs/" + controls.REFERENCE:
            raise ValueError("unexpected document: " + name)
        return json.loads((shared.ROOT / controls.REFERENCE).read_text())

    def image(self, name: str, size: list[int]) -> Image.Image:
        if name not in self.frames:
            raise ValueError("missing image: " + name)
        image = self.frames[name]
        if list(image.size) != size:
            raise ValueError("PNG size differs")
        return image


class WaterGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Store()
        self.width = 1152
        state = {
            "owner": {"game": 1},
            "geometry": {"camera": [288.000030517578, 344]},
            "save": {"coins": 20},
            "legacy": True,
        }
        self.native: dict[str, Any] = {
            "before": state,
            "after": copy.deepcopy(state),
            "stretch": [1, 0, 0, 1, 0, 0],
            "file": "main.png",
            "hud": "hud.png",
            "hidden": {"hero": "hero.png"},
        }
        self.full = copy.deepcopy(self.native)
        self.old = copy.deepcopy(self.native)
        for phase in ("before", "after"):
            self.old[phase]["legacy"] = False
        visible = {"bottom": False, "surface": False, "visible": True}
        native = {"bottom": True, "surface": True, "visible": True}
        hud = visible | {"visible": False}
        self.full["water_deck_control"] = copy.deepcopy(
            {
                "mode": "full",
                "original": native,
                "before": visible,
                "after": visible,
                "hud": {"before": hud, "after": hud},
                "hidden": {"hero": {"before": visible, "after": visible}},
                "restored": native,
            }
        )
        roles = controls.roles(self.native)
        for label in ("baseline", "candidate", "full"):
            for image in roles.values():
                self.store.frames[f"{label}/1152/{image}"] = Image.new(
                    "RGBA", (1152, 648), (99 if label == "candidate" else 98, 67, 31, 255)
                )
        self.pinned: dict[str, Any] = {
            "state": controls.state_digest(self.native),
            "rgba": {
                role: controls.rgba_digest(self.store.frames[f"candidate/1152/{file}"])
                for role, file in roles.items()
            },
        }

    def check(self) -> None:
        controls.check_frame(
            self.store,
            "daycycle",
            self.width,
            "street-dawn",
            self.native,
            self.full,
            self.old,
            self.pinned,
        )

    def test_two_comparisons_use_different_exact_references(self) -> None:
        self.check()

    def test_reserved_roles_and_reused_paths_are_rejected(self) -> None:
        for hidden in ({"frame": "elsewhere.png"}, {"hud": "elsewhere.png"}):
            with self.subTest(hidden=hidden), self.assertRaisesRegex(ValueError, "overlaps"):
                controls.roles(self.native | {"hidden": hidden})
        with self.assertRaisesRegex(ValueError, "shared by multiple roles"):
            controls.roles(self.native | {"hidden": {"hero": self.native["hud"]}})

    def test_native_mutated_pixel_is_rejected(self) -> None:
        self.store.frames["candidate/1152/main.png"].putpixel((7, 5), (100, 67, 31, 255))
        with self.assertRaisesRegex(ValueError, "Native differs"):
            self.check()

    def test_full_hidden_and_hud_alpha_are_checked(self) -> None:
        for name in ("hero", "hud"):
            with self.subTest(name=name):
                image = self.store.frames[f"full/1152/{name}.png"]
                image.putpixel((7, 5), (98, 67, 31, 254))
                with self.assertRaisesRegex(ValueError, "Full differs"):
                    self.check()
                image.putpixel((7, 5), (98, 67, 31, 255))

    def test_camera_and_save_mutations_are_rejected(self) -> None:
        for name, value in (("geometry", {"camera": [288, 344]}), ("save", {"coins": 21})):
            with self.subTest(name=name):
                frame = self.full["before"]
                old = frame[name]
                frame[name] = value
                with self.assertRaisesRegex(ValueError, "camera or state differs"):
                    self.check()
                frame[name] = old

    def test_declared_mode_does_not_replace_both_water_boundary_reads(self) -> None:
        control = self.full["water_deck_control"]
        control["hidden"]["hero"]["after"] = {"bottom": True, "surface": True, "visible": True}
        with self.assertRaisesRegex(ValueError, "Full water pass readback"):
            self.check()

    def test_mode_and_boolean_types_are_verified(self) -> None:
        control = self.full["water_deck_control"]
        control["mode"] = "native"
        with self.assertRaisesRegex(ValueError, "Full water pass readback"):
            self.check()
        control["mode"] = "full"
        control["before"] = {"bottom": 0, "surface": False, "visible": True}
        with self.assertRaisesRegex(ValueError, "Full water pass readback"):
            self.check()

    def test_restoration_and_missing_png_are_rejected(self) -> None:
        self.full["water_deck_control"]["restored"] = {
            "bottom": False,
            "surface": True,
            "visible": True,
        }
        with self.assertRaisesRegex(ValueError, "restoration"):
            self.check()
        self.full["water_deck_control"]["restored"] = {
            "bottom": True,
            "surface": True,
            "visible": True,
        }
        self.store.frames.pop("full/1152/hero.png")
        with self.assertRaisesRegex(ValueError, "missing image"):
            self.check()

    def test_window_and_renderer_must_match(self) -> None:
        actual = dict.fromkeys(controls.CAPTURE_KEYS, "fixed")
        for name in ("size", "renderer"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "window or renderer"):
                    controls.check_window(actual, actual | {name: "foreign"}, actual, actual)

    def test_real_frozen_reference_and_required_artifacts_need_no_actions_archive(self) -> None:
        for suite, contract, pairs in (("daycycle", calendar, 36), ("quality", quality, 30)):
            with self.subTest(suite=suite):
                reference = controls.reference(self.store, suite)
                result = controls.summary(controls.SUITES[suite], reference)
                self.assertEqual(result["native_rgba"], result["full_historical_rgba"])
                self.assertEqual(result["native_rgba"], pairs)
                ordinary = contract.artifacts()
                added = contract.artifacts(True) - ordinary
                self.assertEqual(
                    added,
                    {
                        f"full/{name.removeprefix('candidate/')}"
                        for name in ordinary
                        if name.startswith("candidate/")
                    },
                )


if __name__ == "__main__":
    unittest.main()
