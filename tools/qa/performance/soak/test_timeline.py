"""Synthetic points exercising the exact GDScript row format."""

import re
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.qa.performance.soak.read_timeline import (
    COLUMNS,
    EVENTS,
    LOCATIONS,
    PHASES,
    JsonObject,
    summarize,
)
from tools.qa.performance.soak.rss_sample import sample

HERE = Path(__file__).resolve().parent
UTC = 1_790_000_000_000_000


def fixture() -> tuple[JsonObject, JsonObject]:
    payload: JsonObject = {
        "schema": 2,
        "origin": "offline-fixture",
        "columns": COLUMNS,
        "events": EVENTS,
        "locations": LOCATIONS,
        "overflow": False,
        "rows": [],
        "pid": 2204,
        "process_start_ticks": 1810,
        "run_id": "cleanup-example",
    }

    def row(
        name: str, identity: int, phase: int, stamp: int, tick: int, location: str, **fields: int
    ) -> None:
        record = (
            {key: -1 for key in COLUMNS}
            | {
                "event": EVENTS.index(name),
                "id": identity,
                "cycle": 1,
                "phase": phase,
                "tick": tick,
                "mono_us": stamp,
                "utc_us": UTC + stamp,
                "clock_span_us": 2,
                "location": LOCATIONS.index(location),
                "forced": 0,
                "static_bytes": 2000,
                "texture_bytes": 0,
                "resources": 50,
                "nodes": 20,
            }
            | fields
        )
        payload["rows"].append([record[key] for key in COLUMNS])

    second = 1_000_000
    row("loop-begin", 1, 0, second, 60, "cottage_interior")
    locations = (
        "overworld",
        "overworld",
        "overworld",
        "village_market",
        "overworld",
        "cottage_interior",
        "cottage_interior",
        "cottage_interior",
        "cellar_workshop",
        "cellar_workshop",
        "cellar_workshop",
        "cellar_workshop",
        "cellar_workshop",
        "cottage_interior",
        "cottage_interior",
    )
    for phase, location in enumerate(locations, 1):
        if phase == PHASES.index("market-enter"):
            now = 5 * second
            row(
                "timer-begin",
                1,
                phase - 1,
                now,
                300,
                "overworld",
                scanned=1,
                removed=0,
                completed_cycles=0,
                last_slice_us=0,
            )
            row(
                "timer-end",
                1,
                phase - 1,
                now + 60,
                300,
                "overworld",
                scanned=7,
                removed=2,
                completed_cycles=1,
                last_slice_us=40,
                static_bytes=1950,
            )
            route = {"from": LOCATIONS.index("overworld"), "to": LOCATIONS.index("village_market")}
            row("transition-begin", 1, phase - 1, now + 70, 300, "village_market", **route)
            row(
                "transition-end",
                1,
                phase - 1,
                now + 90,
                300,
                "village_market",
                **route,
                static_bytes=1810,
            )
        row("phase", phase, phase, (phase + 1) * second + 100, (phase + 1) * 60, location)
    row(
        "timer-begin",
        2,
        15,
        35 * second,
        2100,
        "cottage_interior",
        scanned=7,
        removed=2,
        completed_cycles=1,
        last_slice_us=40,
    )
    row(
        "timer-end",
        2,
        15,
        35 * second + 200,
        2100,
        "cottage_interior",
        scanned=13,
        removed=4,
        completed_cycles=2,
        last_slice_us=102,
    )
    row("loop-end", 1, 15, 38 * second, 2280, "cottage_interior")

    rss: JsonObject = {key: payload[key] for key in ("pid", "run_id", "process_start_ticks")}
    rss.update(page_size=4096, samples=[])
    for index, offset in enumerate((4_700_000, 5_300_000, 34_800_000, 35_250_000), 1):
        rss["samples"].append(
            {
                "pid": payload["pid"],
                "start_ticks": payload["process_start_ticks"],
                "mono_start_us": offset + 420_000,
                "mono_end_us": offset + 420_010,
                "utc_start_us": UTC + offset,
                "utc_end_us": UTC + offset + 10,
                "resident_pages": 2000 - index * 18,
            }
        )
    return payload, rss


class TimelineTest(TestCase):
    def test_schema_matches_the_producer_and_same_tick_operations_do_not_merge(self) -> None:
        source = (HERE / "cleanup_timeline.gd").read_text()
        for name, expected in (("COLUMNS", COLUMNS), ("EVENTS", EVENTS), ("LOCATIONS", LOCATIONS)):
            text = re.search(rf"const {name} := \[(.*?)\]", source, re.DOTALL)
            assert text is not None
            self.assertEqual(tuple(re.findall(r'"([^"]+)"', text[1])), expected)
        timeline, rss = fixture()
        result = summarize(timeline, rss)
        self.assertEqual(result["origin"], "offline-fixture")
        timer, transition, next_timer = result["operations"]
        self.assertEqual(
            [op["id"] for op in result["operations"]], ["timer:1", "transition:1", "timer:2"]
        )
        self.assertEqual(timer["start_tick"], transition["end_tick"])
        self.assertEqual(timer["removed"], 2)
        self.assertEqual(transition["engine"]["after"]["static_bytes"], 1810)
        self.assertIsNone(timer["engine"]["before"]["texture_bytes"])
        self.assertEqual(timer["rss"]["status"], "overlapping-cleanup-rss-gap")
        self.assertEqual(transition["rss"]["status"], "overlapping-cleanup-rss-gap")
        self.assertEqual(next_timer["rss"]["status"], "bracketing-observations")

    def test_missing_begin_or_missing_end_is_rejected_without_merging_by_tick(self) -> None:
        raw, rss = fixture()
        for edge, message in (
            ("timer-begin", "end has no start"),
            ("timer-end", "start has no end"),
        ):
            with self.subTest(edge=edge):
                partial = deepcopy(raw)
                partial["rows"] = [
                    row for row in partial["rows"] if (row[0], row[1]) != (EVENTS.index(edge), 1)
                ]
                with self.assertRaisesRegex(ValueError, message):
                    summarize(partial, rss)

    def test_rss_gaps_keep_engine_counters_and_do_not_import_another_process(self) -> None:
        raw, rss = fixture()
        without_end = deepcopy(rss)
        without_end["samples"].pop()
        result = summarize(raw, without_end)["operations"][-1]
        self.assertEqual(result["rss"]["status"], "no-bracketing-rss")
        self.assertEqual(result["engine"]["before"]["static_bytes"], 2000)
        with self.assertRaisesRegex(ValueError, "another run"):
            summarize(raw, rss | {"pid": 123})
        jump = deepcopy(rss)
        jump["samples"][-1]["utc_start_us"] += 100_000
        jump["samples"][-1]["utc_end_us"] += 100_000
        self.assertEqual(
            summarize(raw, jump)["operations"][-1]["rss"]["status"], "clock-discontinuity"
        )


class ExternalSamplerTest(TestCase):
    def test_proc_parser_uses_one_record_for_rss_and_process_start(self) -> None:
        with TemporaryDirectory() as scratch:
            proc = Path(scratch)
            target = proc / "44"
            target.mkdir()
            fields = ["S", *("0" for _ in range(21))]
            fields[19] = "418"
            fields[21] = "921"
            stat = target / "stat"
            stat.write_text("44 (Godot ) test process) " + " ".join(fields))
            row = sample(44, proc)
            self.assertEqual(
                (row["pid"], row["start_ticks"], row["resident_pages"]), (44, 418, 921)
            )
            stat.write_text("45 (other app) " + " ".join(fields))
            with self.assertRaisesRegex(ValueError, "launched process"):
                sample(44, proc)

    def test_reused_pid_and_mixed_sample_are_rejected(self) -> None:
        timeline, rss = fixture()
        with self.assertRaisesRegex(ValueError, "another run or process start"):
            summarize(timeline, rss | {"process_start_ticks": timeline["process_start_ticks"] + 1})
        reuse = deepcopy(rss)
        reuse["samples"][0]["start_ticks"] += 1
        with self.assertRaisesRegex(ValueError, "another process"):
            summarize(timeline, reuse)


if __name__ == "__main__":
    unittest.main()
