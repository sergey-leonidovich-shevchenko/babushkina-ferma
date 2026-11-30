"""Join QA cleanup boundaries to external Linux RSS observation intervals."""

import argparse
import json
from itertools import pairwise
from pathlib import Path
from typing import Any

JsonObject = dict[str, Any]

COLUMNS = (
    "event",
    "id",
    "cycle",
    "phase",
    "tick",
    "mono_us",
    "utc_us",
    "clock_span_us",
    "location",
    "from",
    "to",
    "forced",
    "static_bytes",
    "texture_bytes",
    "resources",
    "nodes",
    "scanned",
    "removed",
    "completed_cycles",
    "last_slice_us",
)
EVENTS = (
    "loop-begin",
    "phase",
    "loop-end",
    "timer-begin",
    "timer-end",
    "transition-begin",
    "transition-end",
)
LOCATIONS = ("cottage_interior", "overworld", "village_market", "cellar_workshop")
CleanupPair = tuple[str, JsonObject, JsonObject]
METRICS = ("static_bytes", "texture_bytes", "resources", "nodes")
RSS_MARGIN_US = 5_000
RSS_MAX_DISTANCE_US = 1_000_000
MAX_CLOCK_SPAN_US = 1_000
MAX_RSS_READ_US = 30_000
PHASES = json.loads(Path(__file__).with_name("route.json").read_bytes())["phases"]


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def scope(row: JsonObject) -> tuple[int, int, int]:
    return row["cycle"], row["phase"], row["location"]


def compatible_clock(real_delta: int, mono_delta: int) -> bool:
    # Tolerate short read jitter and gradual drift. A step is an RSS gap.
    return real_delta >= 0 and abs(real_delta - mono_delta) <= RSS_MARGIN_US + mono_delta / 1_000


def clock_contiguous(rows: list[JsonObject]) -> bool:
    return all(
        compatible_clock(b["utc_us"] - a["utc_us"], b["mono_us"] - a["mono_us"])
        for a, b in pairwise(rows)
    )


def read_boundaries(
    payload: JsonObject,
) -> tuple[list[CleanupPair], list[JsonObject], list[JsonObject], int]:
    check(
        payload["schema"] == 2
        and payload["origin"] in {"godot-soak-timeline", "offline-fixture"}
        and tuple(payload["columns"]) == COLUMNS
        and tuple(payload["events"]) == EVENTS
        and tuple(payload["locations"]) == LOCATIONS
        and payload["overflow"] is False
        and type(payload["pid"]) is int
        and payload["pid"] > 0
        and type(payload["process_start_ticks"]) is int
        and payload["process_start_ticks"] > 0
        and isinstance(payload["run_id"], str)
        and bool(payload["run_id"]),
        "unknown, unbound or truncated timeline",
    )
    pending: dict[tuple[str, int], JsonObject] = {}
    used = set()
    pairs = []
    phase_marks = []
    rows = []
    cycle, phase, last_loop = 0, -1, 0
    last_tick, last_mono = -1, -1
    for cells in payload["rows"]:
        check(
            len(cells) == len(COLUMNS) and all(type(cell) is int for cell in cells),
            "malformed integer timeline row",
        )
        row = dict(zip(COLUMNS, cells, strict=True))
        check(
            last_tick <= row["tick"]
            and last_mono <= row["mono_us"]
            and min(row["tick"], row["mono_us"], row["clock_span_us"]) >= 0
            and row["utc_us"] > 0
            and 0 <= row["event"] < len(EVENTS)
            and 0 <= row["location"] < len(LOCATIONS)
            and row["forced"] in (0, 1),
            "nonmonotonic or invalid timeline row",
        )
        rows.append(row)
        last_tick, last_mono = row["tick"], row["mono_us"]
        event = EVENTS[row["event"]]
        if event == "loop-begin":
            check(
                not cycle and row["cycle"] == row["id"] == last_loop + 1 and row["phase"] == 0,
                "unexpected loop start",
            )
            cycle, phase = row["cycle"], 0
            phase_marks.append(row)
            continue
        if event == "phase":
            check(
                cycle > 0
                and row["cycle"] == cycle
                and row["phase"] == row["id"] == phase + 1 < len(PHASES),
                "route phase missing or out of order",
            )
            phase = row["phase"]
            phase_marks.append(row)
            continue
        check(
            (row["cycle"], row["phase"]) == (cycle, phase), "boundary claims the wrong route phase"
        )
        if event == "loop-end":
            check(
                cycle > 0 and row["id"] == cycle and phase == len(PHASES) - 1,
                "loop ended before the last route phase",
            )
            last_loop = cycle
            cycle, phase = 0, -1
            phase_marks.append(row)
            continue

        kind, edge = event.split("-")
        key = kind, row["id"]
        check(row["id"] > 0, "invalid cleanup ID")
        if edge == "begin":
            check(key not in used, f"duplicate cleanup start: {kind}:{row['id']}")
            if kind == "timer":
                check(
                    not any(active[0] == kind for active in pending),
                    "cleanup start has no end before the next timer pass",
                )
            used.add(key)
            pending[key] = row
        else:
            check(key in pending, f"cleanup end has no start: {kind}:{row['id']}")
            start = pending.pop(key)
            check(start["forced"] == row["forced"], "cleanup source changed during one invocation")
            if kind == "timer":
                check(
                    start["completed_cycles"] + 1 == row["completed_cycles"] == row["id"]
                    and 0 <= start["scanned"] <= row["scanned"]
                    and 0 <= start["removed"] <= row["removed"],
                    "runtime cleanup completion is missing or inconsistent",
                )
            else:
                check(
                    (start["from"], start["to"]) == (row["from"], row["to"])
                    and 0 <= start["from"] < len(LOCATIONS)
                    and row["to"] == start["location"] == row["location"]
                    and (row["from"] != row["to"] or row["forced"])
                    and row["tick"] == start["tick"],
                    "transition cleanup endpoints changed",
                )
            pairs.append((kind, start, row))
    check(not pending, "cleanup start has no end")
    check(not cycle and last_loop > 0, "incomplete route loop")
    return sorted(pairs, key=lambda pair: pair[1]["mono_us"]), phase_marks, rows, last_loop


def rss_samples(payload: JsonObject, rss: JsonObject | None) -> tuple[str | None, list[JsonObject]]:
    if rss is None:
        return None, []
    check(
        all(rss[key] == payload[key] for key in ("pid", "run_id", "process_start_ticks"))
        and type(rss["page_size"]) is int
        and rss["page_size"] > 0,
        "RSS belongs to another run or process start, or lacks page size",
    )
    fields = (
        "pid",
        "start_ticks",
        "mono_start_us",
        "mono_end_us",
        "utc_start_us",
        "utc_end_us",
        "resident_pages",
    )
    previous = None
    samples = []
    for row in rss["samples"]:
        check(all(type(row[key]) is int and row[key] >= 0 for key in fields), "invalid RSS sample")
        check(
            row["pid"] == payload["pid"] and row["start_ticks"] == payload["process_start_ticks"],
            "RSS sample belongs to another process",
        )
        elapsed = row["mono_end_us"] - row["mono_start_us"]
        wall = row["utc_end_us"] - row["utc_start_us"]
        check(
            elapsed >= 0 and (previous is None or row["mono_start_us"] >= previous["mono_end_us"]),
            "invalid host monotonic sample interval",
        )
        if previous is not None and not compatible_clock(
            row["utc_start_us"] - previous["utc_start_us"],
            row["mono_start_us"] - previous["mono_start_us"],
        ):
            return "clock-discontinuity", []
        if (
            elapsed <= MAX_RSS_READ_US
            and compatible_clock(wall, elapsed)
            and row["resident_pages"] > 0
        ):
            samples.append({**row, "rss_bytes": row["resident_pages"] * rss["page_size"]})
        previous = row
    return None, samples


def bracket(
    start: JsonObject,
    end: JsonObject,
    pair: CleanupPair,
    others: list[CleanupPair],
    phase_marks: list[JsonObject],
    samples: list[JsonObject],
    clock_problem: str | None,
) -> JsonObject:
    if clock_problem:
        return {"status": clock_problem}
    if max(start["clock_span_us"], end["clock_span_us"]) > MAX_CLOCK_SPAN_US:
        return {"status": "engine-clock-read-too-wide"}
    left_cut = start["utc_us"] - RSS_MARGIN_US - start["clock_span_us"]
    right_cut = end["utc_us"] + RSS_MARGIN_US + end["clock_span_us"]
    before = next((row for row in reversed(samples) if row["utc_end_us"] <= left_cut), None)
    after = next((row for row in samples if row["utc_start_us"] >= right_cut), None)
    if before is None or after is None:
        return {"status": "no-bracketing-rss"}
    distances = (
        start["utc_us"] - before["utc_end_us"],
        after["utc_start_us"] - end["utc_us"],
    )
    if max(distances) > RSS_MAX_DISTANCE_US:
        return {"status": "rss-samples-too-far", "distance_us": distances}
    span = before["utc_start_us"], after["utc_end_us"]
    for other in others:
        if other is pair:
            continue
        _, first, last = other
        if first["utc_us"] - RSS_MARGIN_US <= span[1] and last["utc_us"] + RSS_MARGIN_US >= span[0]:
            return {"status": "overlapping-cleanup-rss-gap"}
    if any(span[0] <= row["utc_us"] <= span[1] for row in phase_marks):
        return {"status": "route-boundary-rss-gap"}
    if scope(start) != scope(end):
        return {"status": "route-context-changed"}
    return {
        "status": "bracketing-observations",
        "distance_us": distances,
        "before": before,
        "after": after,
    }


def summarize(timeline: JsonObject, rss: JsonObject | None) -> JsonObject:
    pairs, phase_marks, rows, loops = read_boundaries(timeline)
    fault, samples = rss_samples(timeline, rss)
    if not clock_contiguous(rows):
        fault = "clock-discontinuity"
    operations = []
    for pair in pairs:
        kind, start, end = pair
        phases = [
            {
                "cycle": row["cycle"],
                "phase": PHASES[row["phase"]] if row["phase"] >= 0 else None,
                "location": LOCATIONS[row["location"]],
            }
            for row in (start, end)
        ]
        operation = {
            "kind": kind,
            "id": f"{kind}:{start['id']}",
            "contexts": phases,
            "forced": bool(start["forced"]),
            "start_tick": start["tick"],
            "end_tick": end["tick"],
            "start_mono_us": start["mono_us"],
            "end_mono_us": end["mono_us"],
            "engine": {
                label: {key: row[key] if row[key] > 0 else None for key in METRICS}
                for label, row in (("before", start), ("after", end))
            },
            "rss": bracket(start, end, pair, pairs, phase_marks, samples, fault),
        }
        if kind == "timer":
            operation.update(
                scanned=end["scanned"] - start["scanned"],
                removed=end["removed"] - start["removed"],
                last_slice_us=end["last_slice_us"],
            )
        else:
            operation.update(source=LOCATIONS[start["from"]], destination=LOCATIONS[start["to"]])
        operations.append(operation)
    return {
        "schema": 2,
        "origin": timeline["origin"],
        "loops": loops,
        "run_id": timeline["run_id"],
        "pid": timeline["pid"],
        "process_start_ticks": timeline["process_start_ticks"],
        "operations": operations,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--rss", type=Path)
    options = parser.parse_args()
    timeline = json.loads(options.timeline.read_bytes())
    rss = json.loads(options.rss.read_bytes()) if options.rss else None
    print(json.dumps(summarize(timeline, rss), indent=2))


if __name__ == "__main__":
    main()
