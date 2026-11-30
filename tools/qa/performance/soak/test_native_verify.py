from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main

from tools.qa.performance.soak.native_verify import (
    FRAME_FIELDS,
    HOME_CHECKPOINT_PHASE,
    MIB,
    frame_trace,
    same_phase_memory,
    trend,
)


class NativeReaderTest(TestCase):
    def test_matched_tail_discriminates_plateau_growth_and_missing_cycles(self) -> None:
        baseline = 600 * 1024**2
        flat = [
            {"start_utc_us": i * 135_000_000, "rss": baseline + i % 3 * 1000} for i in range(20)
        ]
        growing = [
            {"start_utc_us": i * 135_000_000, "rss": baseline + i * 2 * 1024**2} for i in range(20)
        ]
        self.assertEqual(trend(flat, "rss")["status"], "compatible-with-plateau-at-these-limits")
        self.assertEqual(trend(growing, "rss")["status"], "above-growth-limits")
        self.assertEqual(trend(flat[:6], "rss")["status"], "insufficient-matched-cycles")

    def test_periodic_drop_can_mask_growth_at_home_but_not_cycle_peaks(self) -> None:
        marks, samples, boundaries = [], [], []
        for index in range(20):
            start = 135_000_000 * index
            end = start + 135_000_000
            cycle = index + 1
            marks.extend(
                [
                    {"cycle": cycle, "event": 0, "utc_us": start},
                    {
                        "cycle": cycle,
                        "event": 1,
                        "phase": HOME_CHECKPOINT_PHASE,
                        "utc_us": start + 95_000_000,
                    },
                    {
                        "cycle": cycle,
                        "event": 2,
                        "utc_us": end,
                        "static_bytes": 0,
                        "texture_bytes": 0,
                    },
                ]
            )
            boundaries.append(
                ("timer", {"utc_us": start + 90_000_000}, {"utc_us": start + 90_500_000})
            )
            for offset in range(500_000, 135_000_000, 500_000):
                stamp = start + offset
                value = 600 + 2 * index if offset == 89_000_000 else 590
                samples.append(
                    {"utc_start_us": stamp, "utc_end_us": stamp + 10, "rss_bytes": value * MIB}
                )
        windows = same_phase_memory(marks, samples, boundaries)
        self.assertEqual(
            trend(windows, "anchor_rss_bytes")["status"], "compatible-with-plateau-at-these-limits"
        )
        self.assertEqual(trend(windows, "peak_rss_bytes")["status"], "above-growth-limits")

        only_after_cleanup = [
            row for row in samples if row["utc_start_us"] % 135_000_000 >= 133_000_000
        ]
        without_peaks = same_phase_memory(marks, only_after_cleanup, boundaries)
        self.assertEqual(
            trend(without_peaks, "anchor_rss_bytes")["status"],
            "compatible-with-plateau-at-these-limits",
        )
        self.assertEqual(
            trend(without_peaks, "peak_rss_bytes")["status"], "insufficient-matched-cycles"
        )
        self.assertEqual(without_peaks[0]["peak_gap"], "rss-cadence-gap")

        with_internal_gap = [
            row for row in samples if not 88_000_000 <= row["utc_start_us"] < 91_000_000
        ]
        first_cycle = same_phase_memory(marks, with_internal_gap, boundaries)[0]
        self.assertIsNone(first_cycle["peak_rss_bytes"])
        self.assertEqual(first_cycle["peak_gap"], "rss-cadence-gap")
        self.assertGreater(first_cycle["peak_largest_gap_us"], 3_000_000)

    def test_anchor_samples_must_follow_the_confirmed_home_checkpoint(self) -> None:
        samples = [
            {
                "utc_start_us": stamp,
                "utc_end_us": stamp + 10,
                "rss_bytes": 600 * MIB,
            }
            for stamp in range(0, 4_000_000, 250_000)
        ]
        marks = [
            {"cycle": 1, "event": 0, "utc_us": 0},
            {"cycle": 1, "event": 1, "phase": HOME_CHECKPOINT_PHASE, "utc_us": 3_900_000},
            {"cycle": 1, "event": 2, "utc_us": 4_000_000, "static_bytes": 0, "texture_bytes": 0},
        ]
        window = same_phase_memory(marks, samples, [])[0]
        self.assertEqual(window["anchor_gap"], "unconfirmed-home-window")
        self.assertEqual(window["anchor_rss_samples"], 0)
        self.assertIsNone(window["anchor_rss_bytes"])
        self.assertEqual(window["peak_rss_bytes"], 600 * MIB)

    def test_frame_trace_must_match_presented_route_without_internal_holes(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory, "frames.csv")
            header = ",".join(FRAME_FIELDS) + "\n"
            rows = [
                (40 + index, 1_000_000 + 20_000 * index, 5 + index, 20_000 if index else 0)
                for index in range(6)
            ]
            witnessed = {41: 1_020_000, 43: 1_060_000, 45: 1_100_000}

            def write(points: list[tuple[int, int, int, int]]) -> None:
                data = "".join(",".join(map(str, (*row, 200, 1024, 512))) + "\n" for row in points)
                path.write_text(header + data, encoding="utf-8")

            write(rows)
            self.assertEqual(frame_trace(path, witnessed)["rows"], 4)
            write(rows[:-1])
            with self.assertRaisesRegex(ValueError, "cover"):
                frame_trace(path, witnessed)
            write([*rows[:2], (43, 1_060_000, 8, 40_000), *rows[4:]])
            with self.assertRaisesRegex(ValueError, "discontinuous"):
                frame_trace(path, witnessed)
            write(
                [
                    (frame, stamp + 100_000, tick + 500, interval)
                    for frame, stamp, tick, interval in rows
                ]
            )
            with self.assertRaisesRegex(ValueError, "clock differs"):
                frame_trace(path, witnessed)


if __name__ == "__main__":
    main()
