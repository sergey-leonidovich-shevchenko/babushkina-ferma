import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image

from tools.qa.performance.pass_cost import contract
from tools.qa.performance.quality_profiles import night as high


class NightHigh(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source: dict[str, Any] = {
            "kind": "godot-x11-night-halo",
            "profile": "Codex-VPERF-010-" + "a" * 32,
            "rendering_method": "gl_compatibility",
            "display": "X11",
            "renderer": "llvmpipe synthetic",
            "scene": high.SCENE,
            "zoom": 1.2,
            "reduced_motion": True,
            "journal": [],
        }
        for index, (label, requested, policy, effective, count) in enumerate(high.STEPS):
            image = Image.new("RGB", (high.WIDTH, high.HEIGHT))
            if count == 1152:
                image.putpixel((576, 197), (2, 3, 4))
            path = self.root / (label + ".png")
            image.save(path)
            lamps = []
            for x, y in ((768, 576), (1728, 696)):
                y_offset = 62 if count == 0 else (484.3860369609856 - 214.32443531827516) / 4
                lamps.append(
                    {
                        "center": [(x - 288) * 1.2, (y - 344 - y_offset) * 1.2],
                        "zoom": 1.2,
                        "strength": 0.95,
                        "backend": "legacy" if count == 0 else "mesh",
                        "mesh": "0" if count == 0 else str(count + 10),
                        "vertices": count,
                        "circles": 5 if count == 0 else 0,
                        "requested_mesh_high": policy == "high",
                    }
                )
            self.source["journal"].append(
                {
                    "label": label,
                    "requested": requested,
                    "policy_profile": policy,
                    "effective": effective,
                    "save_sha256": "b" * 64,
                    "visual_overhaul": effective != "legacy",
                    "frames": [
                        {
                            "draw": index * 10 + value,
                            "dispatch": index * 10 + value,
                            "previous_draw": index * 10 + value - 1,
                            "previous_dispatch": index * 10 + value - 1,
                            "builds": 1 + int(index > 0),
                            "scene": high.SCENE,
                            "zoom": 1.2,
                            "rows": json.loads(json.dumps(lamps)),
                        }
                        for value in (1, 2)
                    ],
                    "png": path.name,
                    "sha256": contract.digest(path),
                    "png_observation": {
                        "draw": index * 10 + 2,
                        "dispatch": index * 10 + 2,
                        "rgba_sha256": hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest(),
                    },
                }
            )

    def verify(self) -> dict[str, object]:
        contract.write(self.root / "night.json", self.source)
        return high.verify_view(self.root)

    def test_pair_fallback_and_warm_cache(self) -> None:
        result = self.verify()
        self.assertEqual(result["captured_stages"], 7)
        self.assertEqual(result["changed_pixels_inside_west_halo"], 1)
        self.assertEqual(result["changed_pixels_outside_west_halo"], 0)

    def replace_camera(self, camera: list[float]) -> None:
        self.source["scene"] = high.SCENE | {"camera": camera}
        for entry in self.source["journal"]:
            for frame in entry["frames"]:
                frame["scene"] = high.SCENE | {"camera": camera}

    def test_native_serialized_camera_is_exact(self) -> None:
        self.replace_camera([288.000030517578, 344.0])
        self.assertEqual(self.verify()["captured_stages"], 7)

    def test_adjacent_float32_cameras_are_rejected(self) -> None:
        for x in (288.0, 288.000061035156, 289.0):
            self.replace_camera([x, 344.0])
            with (
                self.subTest(x=x),
                self.assertRaisesRegex(ValueError, "fixed night camera differs"),
            ):
                self.verify()

    def test_adjacent_float32_drift_in_one_frame_is_rejected(self) -> None:
        frame = self.source["journal"][1]["frames"][0]
        frame["scene"] = high.SCENE | {"camera": [288.0, 344.0]}
        with self.assertRaisesRegex(ValueError, "changed camera"):
            self.verify()

    def test_high_label_substitution(self) -> None:
        self.source["journal"][1]["effective"] = "standard"
        with self.assertRaisesRegex(ValueError, "effective High label"):
            self.verify()

    def test_24_sector_mesh_cannot_disguise_high(self) -> None:
        for frame in self.source["journal"][1]["frames"]:
            for lamp in frame["rows"]:
                lamp["vertices"] = 576
        with self.assertRaisesRegex(ValueError, "actual submitted mesh"):
            self.verify()

    def test_rebuild_during_warm_draw_is_rejected(self) -> None:
        self.source["journal"][3]["frames"][1]["builds"] += 1
        with self.assertRaisesRegex(ValueError, "warm mesh cache"):
            self.verify()

    def test_geometry_fallback_must_use_existing_standard_mesh(self) -> None:
        for frame in self.source["journal"][4]["frames"]:
            for lamp in frame["rows"]:
                lamp["mesh"] = "999"
        with self.assertRaisesRegex(ValueError, "cached mesh identity"):
            self.verify()

    def test_high_cannot_use_a_different_strength_for_the_same_lamp(self) -> None:
        for frame in self.source["journal"][1]["frames"]:
            frame["rows"][0]["strength"] = 0.125
        with self.assertRaisesRegex(ValueError, "submitted lamp strength differs from Standard"):
            self.verify()

    def test_legacy_strength_is_independent_of_mesh_strength(self) -> None:
        for frame in self.source["journal"][-1]["frames"]:
            for lamp in frame["rows"]:
                lamp["strength"] = 0.125
        self.assertEqual(self.verify()["captured_stages"], 7)

    def test_frame_mismatched_camera_is_rejected(self) -> None:
        self.source["journal"][1]["frames"][0]["scene"] = high.SCENE | {"camera": [289, 344]}
        with self.assertRaisesRegex(ValueError, "changed camera"):
            self.verify()

    def test_stale_dispatch_is_rejected(self) -> None:
        frames = self.source["journal"][1]["frames"]
        frames[-1]["dispatch"] = frames[0]["dispatch"]
        with self.assertRaisesRegex(ValueError, "unsettled lamp draw"):
            self.verify()

    def test_png_from_old_stage_with_recomputed_file_sha_is_rejected(self) -> None:
        entry = self.source["journal"][1]
        destination = self.root / entry["png"]
        destination.write_bytes((self.root / "standard.png").read_bytes())
        entry["sha256"] = contract.digest(destination)
        with self.assertRaisesRegex(ValueError, "not tied to the observed completed dispatch"):
            self.verify()

    def test_missing_rollback_is_rejected(self) -> None:
        self.source["journal"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete High experiment"):
            self.verify()

    def test_forged_png_frame_binding_is_rejected(self) -> None:
        entry = self.source["journal"][1]
        entry["png_observation"]["draw"] -= 1
        with self.assertRaisesRegex(ValueError, "not tied to the observed completed dispatch"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
