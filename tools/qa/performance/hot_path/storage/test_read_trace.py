"""Synthetic corruption controls. No values here come from an engine run."""

import json
import unittest
from copy import deepcopy
from typing import Any

from tools.common.paths import project_root
from tools.qa.performance.hot_path.storage.packet import ATL
from tools.qa.performance.hot_path.storage.read_trace import (
    FRAME_COUNT,
    KEYS,
    NO_FRAMES,
    ROUTE,
    SIZE,
    validate,
)

Record = dict[str, Any]

ATLAS = json.loads((project_root() / ATL).read_text())["levels"][0]
CONFIG = {
    "mode": "candidate",
    "storage": "cabinet",
    "revision": "a" * 40,
    "tree": "b" * 40,
    "run_id": "1" * 32,
    "profile": "Codex-VPERF-007-" + "1" * 32,
    "launch_sha256": "2" * 64,
}
ORIGIN = "offline-fixture"


def packet(item: str, window: int, seq: int, drawn: int, surface: str, role: str) -> Record:
    return {
        "kind": item,
        "window": window,
        "action_seq": seq,
        "us": drawn,
        "surface": surface,
        "role": role,
        "path": ATLAS["file"]
        if role == "thumbnail"
        else f"res://assets/game/items/ui/preview/{item}.png",
        "region": deepcopy(ATLAS["entries"][item]) if role == "thumbnail" else [],
    }


def fixture(*, baseline: bool = False) -> Record:
    data: Record = {
        **CONFIG,
        "mode": "baseline" if baseline else "candidate",
        "schema": 2,
        "status": "complete",
        "origin": ORIGIN,
        "seed": 20261014,
        "engine": "fixture",
        "renderer": "fixture",
        "adapter": "fixture",
        "window_size": SIZE,
        "events": [],
    }
    clock = 1_000
    serial = 0
    for seq, label in enumerate(ROUTE, 1):
        window = 2 if label == "reopen-warm" else 1
        item = {"next-cold": "bread", "burst-b": "bread", "close": ""}.get(label, "apple")
        cache = {"open-cold": [], "next-cold": ["apple"]}.get(label, ["apple", "bread"])
        data["events"].append(
            {
                "type": "input",
                "label": label,
                "seq": seq,
                "key": KEYS[label],
                "window": window,
                "kind": item,
                "input_us": clock,
                "selected_us": clock + 10,
                "cached_before": cache,
            }
        )
        clock += 100
        if label in NO_FRAMES:
            continue
        for index in range(FRAME_COUNT):
            serial += 1
            role = (
                "thumbnail"
                if not baseline and label.endswith("-cold") and index == 0
                else "preview"
            )
            data["events"].append(
                {
                    "type": "frame",
                    "serial": serial,
                    "us": clock + 10,
                    "focused": True,
                    "window_size": SIZE,
                    "framebuffer": SIZE,
                    "action_seq": seq,
                    "preview_ids": sorted(set(cache + ([item] if role == "preview" else []))),
                    "packets": [
                        packet(item, window, seq, clock, "slot", "thumbnail"),
                        packet(item, window, seq, clock + 1, "detail", role),
                    ],
                }
            )
            clock += 100
    return data


def result(data: Record, **changes: str) -> Record:
    return validate(data, ATLAS, origin=ORIGIN, **(CONFIG | changes))


def after(data: Record, label: str) -> list[Record]:
    events: list[Record] = data["events"]
    start = next(index for index, event in enumerate(events) if event.get("label") == label)
    return events[start + 1 : start + 1 + FRAME_COUNT]


def prepare_within_first_frame(data: Record) -> Record:
    frame = after(data, "open-cold")[0]
    slot, fallback = frame["packets"]
    slot["visual_texture_id"] = "42"
    fallback["visual_texture_id"] = slot["visual_texture_id"]
    second_slot = slot | {"us": fallback["us"] + 3}
    preview = fallback | {
        "us": fallback["us"] + 4,
        "role": "preview",
        "path": f"res://assets/game/items/ui/preview/{fallback['kind']}.png",
        "region": [],
        "visual_texture_id": "72",
    }
    frame["packets"].extend((second_slot, preview))
    frame["preview_ids"] = [preview["kind"]]
    binding = {
        "action_seq": preview["action_seq"],
        "window": preview["window"],
        "frame_serial": frame["serial"],
        "kind": preview["kind"],
        "path": preview["path"],
        "phase": "detail-update",
    }
    frame["io"] = [
        binding
        | {
            "us": fallback["us"] + 1,
            "operation": "preview_load",
            "resource_type": "CompressedTexture2D",
            "loader_cached": False,
            "texture_id": "71",
        },
        binding
        | {
            "us": fallback["us"] + 2,
            "operation": "canvas_texture",
            "resource_type": "CanvasTexture",
            "loader_cached": None,
            "texture_id": "72",
        },
    ]
    return frame


class TraceReader(unittest.TestCase):
    def test_prepared_preview_is_the_only_presented_detail_in_the_frame(self) -> None:
        data = fixture()
        prepare_within_first_frame(data)
        first = result(data)["results"][0]
        self.assertEqual(first["from_input_us"], {"slot_thumbnail": 110, "detail_preview": 110})

    def test_changed_detail_requires_bound_preparation_between_submissions(self) -> None:
        for field, value in (
            ("texture_id", "78"),
            ("window", 2),
            ("kind", "bread"),
            ("frame_serial", 2),
            ("phase", "detail-draw"),
            ("us", 1099),
        ):
            with self.subTest(field=field):
                data = fixture()
                frame = prepare_within_first_frame(data)
                frame["io"][1][field] = value
                with self.assertRaisesRegex(ValueError, "unmatched preparation"):
                    result(data)

    def test_preparation_must_finish_before_the_changed_submission_slot(self) -> None:
        for trailing_repeat in (False, True):
            with self.subTest(trailing_repeat=trailing_repeat):
                data = fixture()
                frame = prepare_within_first_frame(data)
                changed_slot, preview = frame["packets"][-2:]
                preview["us"] = changed_slot["us"] + 3
                if trailing_repeat:
                    frame["packets"].extend(
                        (
                            changed_slot | {"us": preview["us"] + 1},
                            preview | {"us": preview["us"] + 2},
                        )
                    )
                self.assertEqual(
                    result(data)["results"][0]["present_us"]["detail_preview"], frame["us"]
                )
                frame["io"][0]["us"] = changed_slot["us"] + 1
                frame["io"][1]["us"] = changed_slot["us"] + 2
                with self.assertRaisesRegex(ValueError, "unmatched preparation"):
                    result(data)

    def test_identical_native_order_repeat_uses_last_submission(self) -> None:
        data = fixture(baseline=True)
        frame = after(data, "open-cold")[-1]
        original = frame["packets"].copy()
        frame["packets"].extend(packet | {"us": packet["us"] + 2} for packet in original)
        report = result(data, mode="baseline")
        self.assertEqual(
            report["results"][0]["last_confirmed"]["detail"]["draw_us"],
            original[-1]["us"] + 2,
        )

    def test_conflicting_or_incomplete_repeated_packet_is_rejected(self) -> None:
        for field, value in (("window", 2), ("kind", "bread"), ("visual_texture_id", "99")):
            with self.subTest(field=field):
                data = fixture()
                frame = after(data, "open-cold")[0]
                original = frame["packets"].copy()
                frame["packets"].extend(packet | {"us": packet["us"] + 2} for packet in original)
                frame["packets"][-1][field] = value
                with self.assertRaisesRegex(ValueError, "conflicting repeated detail"):
                    result(data)
        data = fixture()
        frame = after(data, "open-cold")[0]
        duplicate = frame["packets"][0]
        frame["packets"].append(duplicate | {"us": duplicate["us"] + 2})
        with self.assertRaisesRegex(ValueError, "incomplete or reordered"):
            result(data)

    def test_rejects_lost_surface_in_a_non_sampled_frame(self) -> None:
        for missing in ({"slot"}, {"detail"}, {"slot", "detail"}):
            with self.subTest(missing=missing):
                data = fixture(baseline=True)
                frame = after(data, "open-cold")[0]
                packets = frame["packets"]
                repeated = packets + [entry | {"us": entry["us"] + 2} for entry in packets]
                frame["packets"] = [entry for entry in repeated if entry["surface"] not in missing]
                with self.assertRaisesRegex(
                    ValueError, "presented frame is missing slot or detail"
                ):
                    result(data, mode="baseline")

    def test_separate_thumbnail_and_preview_for_cold_and_warm(self) -> None:
        report = result(fixture())
        cold, next_cold, warm, superseded, burst, close, reopen = report["results"]
        self.assertEqual(report["origin"], ORIGIN)
        self.assertEqual(
            cold["from_input_us"],
            {"slot_thumbnail": 110, "detail_thumbnail": 110, "detail_preview": 210},
        )
        self.assertEqual(next_cold["cache"], "cold")
        self.assertEqual(warm["cache"], "warm")
        self.assertEqual(warm["from_input_us"], {"slot_thumbnail": 110, "detail_preview": 110})
        self.assertEqual(superseded["status"], "superseded")
        self.assertNotIn("present_us", superseded)
        self.assertEqual(burst["item"], "apple")
        self.assertEqual(close["status"], "closed")
        self.assertEqual(reopen["window"], 2)

    def test_baseline_direct_full_detail_has_no_synthetic_thumbnail(self) -> None:
        report = result(fixture(baseline=True), mode="baseline")
        self.assertNotIn("detail_thumbnail", report["results"][0]["present_us"])
        self.assertIn("slot_thumbnail", report["results"][0]["present_us"])

    def test_rejects_foreign_item_and_foreign_texture_even_with_correct_label(self) -> None:
        for field, value in (
            ("kind", "bread"),
            ("path", "res://assets/game/items/ui/preview/bread.png"),
        ):
            with self.subTest(field=field):
                data = fixture()
                after(data, "open-cold")[1]["packets"][1][field] = value
                with self.assertRaisesRegex(ValueError, "different selected item|foreign item"):
                    result(data)

    def test_rejects_wrong_atlas_region_at_same_size(self) -> None:
        data = fixture()
        after(data, "open-cold")[0]["packets"][0]["region"] = ATLAS["entries"]["bread"]
        with self.assertRaisesRegex(ValueError, "foreign region"):
            result(data)

    def test_rejects_present_or_packet_before_selection(self) -> None:
        for mutate, condition in (
            (lambda frame: frame.update(us=1005), "present timestamp"),
            (lambda frame: frame["packets"][1].update(us=1005), "before selection"),
        ):
            with self.subTest(condition=condition):
                data = fixture()
                mutate(after(data, "open-cold")[0])
                with self.assertRaisesRegex(ValueError, condition):
                    result(data)

    def test_rejects_missing_preview_and_truncated_frames(self) -> None:
        data = fixture()
        for frame in after(data, "reopen-warm"):
            detail = frame["packets"][-1]
            frame["packets"][-1] = packet(
                detail["kind"],
                detail["window"],
                detail["action_seq"],
                detail["us"],
                "detail",
                "thumbnail",
            )
        with self.assertRaisesRegex(ValueError, "missing large preview"):
            result(data)
        data = fixture()
        data["events"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete frame sequence"):
            result(data)

    def test_rejects_stale_a_frame_and_b_frame_after_final_a(self) -> None:
        for violation, message in (
            ("earlier-a", "before selection"),
            ("late-b", "different selected item"),
        ):
            with self.subTest(violation=violation):
                data = fixture()
                first_burst = after(data, "burst-a")[0]
                if violation == "earlier-a":
                    first_burst["packets"][1]["us"] = after(data, "back-warm")[-1]["us"]
                else:
                    first_burst["packets"][1]["kind"] = "bread"
                with self.assertRaisesRegex(ValueError, message):
                    result(data)

    def test_rejects_a_physical_frame_in_unpresented_b_segment(self) -> None:
        data = fixture()
        index = next(i for i, item in enumerate(data["events"]) if item.get("label") == "burst-a")
        data["events"].insert(index, deepcopy(data["events"][index - 2]))
        with self.assertRaisesRegex(ValueError, "burst-b: unexpected frame"):
            result(data)

    def test_rejects_previous_window_even_when_item_matches(self) -> None:
        data = fixture()
        after(data, "reopen-warm")[0]["packets"][1]["window"] = 1
        with self.assertRaisesRegex(ValueError, "old or unbound window"):
            result(data)

    def test_rejects_unproven_temperature_and_fixture_as_native(self) -> None:
        data = fixture()
        data["events"][0]["cached_before"] = ["apple"]
        with self.assertRaisesRegex(ValueError, "cache temperature"):
            result(data)
        with self.assertRaisesRegex(ValueError, "wrong origin"):
            validate(fixture(), ATLAS, **CONFIG)

    def test_rejects_changed_focus_or_configuration(self) -> None:
        data = fixture()
        after(data, "reopen-warm")[0]["focused"] = False
        with self.assertRaisesRegex(ValueError, "lost focus"):
            result(data)
        with self.assertRaisesRegex(ValueError, "revision"):
            result(fixture(), revision="c" * 40)


if __name__ == "__main__":
    unittest.main(verbosity=2)
