"""Synthetic controls for the diagnostic reader and workflow, with no Godot."""

import importlib.util
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image
from water_contract import JsonObject

folder = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("water_control", folder / "check-water-control.py")
assert spec is not None and spec.loader is not None
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def png(color: tuple[int, int, int, int]) -> bytes:
    data = BytesIO()
    Image.new("RGBA", (3, 2), color).save(data, format="PNG")
    return data.getvalue()


class OfflineControls(unittest.TestCase):
    def test_exact_rgba_includes_hud_hidden_and_alpha(self) -> None:
        wanted = {"frame": "a.png", "hud": "b.png", "enemy": "c.png"}
        reference = dict.fromkeys(wanted.values(), png((33, 44, 55, 255)))
        current = dict(reference)

        def replay() -> list[str]:
            result: list[str] = check.compare(
                wanted, wanted, reference.__getitem__, current.__getitem__
            )
            return result

        self.assertEqual(replay(), [])
        current["b.png"] = png((33, 44, 55, 254))
        current["c.png"] = png((33, 44, 54, 255))
        self.assertEqual(replay(), ["hud", "enemy"])

    def test_camera_and_saved_state_stay_in_comparison(self) -> None:
        old: JsonObject = {
            "before": {
                "geometry": [7, 9],
                "save": {"day": 2},
                "owner": 1,
                "legacy": False,
            },
            "after": {
                "geometry": [7, 9],
                "save": {"day": 2},
                "owner": 1,
                "legacy": False,
            },
            "stretch": [1, 1],
        }
        current = {**old, "before": {**old["before"], "owner": 2, "legacy": True}}
        self.assertEqual(check.capture_state(old, True), check.capture_state(current, True))
        self.assertNotEqual(check.capture_state(old), check.capture_state(current))
        current["before"]["geometry"] = [9, 7]
        self.assertNotEqual(check.capture_state(old, True), check.capture_state(current, True))

    def test_wrong_flag_missing_boundary_and_unsafe_name_fail(self) -> None:
        full = {"bottom": False, "surface": False, "visible": True}
        ordinary = {"bottom": True, "surface": True, "visible": True}
        hud = full | {"visible": False}
        trace = {
            "mode": "full",
            "original": ordinary,
            "before": full,
            "after": full,
            "hidden": {"hero": {"before": full, "after": full}},
            "hud": {"before": hud, "after": hud},
            "restored": ordinary,
        }
        row = {"water_deck_control": trace, "hidden": {"hero": "hero.png"}}
        check.check_flags(row, "full")
        with self.assertRaisesRegex(ValueError, "water pass"):
            check.check_flags(row, "native")
        with self.assertRaisesRegex(ValueError, "water pass"):
            check.check_flags({**row, "water_deck_control": {**trace, "restored": full}}, "full")
        with self.assertRaisesRegex(ValueError, "water pass"):
            check.check_flags({**row, "water_deck_control": {**trace, "hidden": {}}}, "full")
        del trace["after"]
        with self.assertRaisesRegex(ValueError, "water pass"):
            check.check_flags(row, "full")
        with self.assertRaisesRegex(ValueError, "unsafe PNG"):
            check.safe("../frame.png")

    def test_diagnostic_pins_have_no_acceptance_flag(self) -> None:
        self.assertEqual(check.PINS["kind"], "native-water-only-diagnostic")
        self.assertIs(check.PINS["acceptance"], False)


if __name__ == "__main__":
    unittest.main()
