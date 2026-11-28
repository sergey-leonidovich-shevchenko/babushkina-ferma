"""Verify phase chronology and allocation observations of the X11 foliage probe."""

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from tools.qa.performance.hot_path import engine_identity

Record = dict[str, Any]

KEYS = ("builds", "atlas_reads", "materials")
SIZE = [1152, 648]
NATIVE = "godot-x11-foliage-hot-path"
PLAN = (
    ("cold-100", 12, (1, 1, 2), "overworld", 1, 1.0),
    ("warm-100", 120, (0, 0, 0), "overworld", 1, 1.0),
    ("scale-120", 12, (1, 0, 2), "overworld", 2, 1.2),
    ("warm-120", 120, (0, 0, 0), "overworld", 2, 1.2),
    ("enter-house", 12, (0, 0, 0), "cottage_interior", 2, 1.0),
    ("leave-house", 12, (0, 0, 0), "overworld", 2, 1.2),
    ("replacement-cold", 8, (1, 1, 2), "overworld", 2, 1.2),
    ("replacement-warm", 8, (1, 0, 2), "overworld", 2, 1.2),
)


def check(condition: object, error: str) -> None:
    if not condition:
        raise ValueError(error)


def integer(value: object) -> bool:
    return type(value) is int and value >= 0


def number(value: Any) -> bool:
    return type(value) in {int, float} and math.isfinite(value)


def counts(record: Record) -> tuple[int, ...]:
    fields = record["counts"]
    check(set(fields) == set(KEYS) and all(integer(v) for v in fields.values()), "invalid counters")
    return tuple(fields[key] for key in KEYS)


def snapshot(record: Record) -> tuple[int, ...]:
    check(
        record["ready"] is True
        and record["focus"] is True
        and record["window"] == SIZE
        and record["framebuffer"] == SIZE,
        "window lost focus or framebuffer size changed",
    )
    for field in ("frame", "us", "active", "groups", "uploads", "scale"):
        check(integer(record[field]), f"invalid observation field: {field}")
    check(re.fullmatch(r"\d+", record["owner"]), "missing owner identity")
    check(len(record["camera"]) == 2 and all(number(a) for a in record["camera"]), "invalid camera")
    check(number(record["world_zoom"]), "invalid world zoom")
    return counts(record)


def check_location(record: Record, location: str, scale: int, zoom: float, owner: str) -> None:
    check(
        record["location"] == location
        and record["scale"] == scale
        and record["owner"] == owner
        and record["groups"] == 2
        and abs(record["world_zoom"] - zoom) < 1e-6,
        "incorrect stage location, atlas scale or owner",
    )
    if location == "overworld":
        check(record["active"] > 0, "overworld frame has no visible live foliage")
    else:
        check(record["active"] == 0, "wind remains visible inside the house")


def verify(data: Record, expected_head: str, *, origin: str = NATIVE) -> Record:
    check(
        re.fullmatch(r"[0-9a-f]{40}", expected_head)
        and data["source"] == expected_head
        and data["schema"] == 1
        and data["status"] == "complete"
        and data["origin"] == origin
        and data["partial"] == {},
        "not a complete trace of the expected Git commit",
    )
    check(
        data["profile"].startswith("Codex-VPERF-007-foliage-")
        and engine_identity.observed(data["engine"], data["engine_build"])
        and data["renderer"] == "gl_compatibility"
        and "llvmpipe" in data["adapter"].lower(),
        "incorrect QA runtime, renderer or profile",
    )
    atlas, other = data["production_atlas"], data["replacement_atlas"]
    check(
        all(re.fullmatch(r"-?[1-9]\d*", value) for value in (atlas, other)) and atlas != other,
        "diagnostic atlas did not use a distinct imported texture",
    )
    phases = data["phases"]
    check(
        [phase["name"] for phase in phases] == [item[0] for item in PLAN], "unexpected phase order"
    )
    serial = 0
    previous = phases[0]["begin"]
    check(
        snapshot(previous) == (0, 0, 0)
        and previous["frame"] == 0
        and previous["owner"] == "0"
        and previous["active"] == 0
        and previous["location"] == "overworld",
        "cold phase must start unbuilt with fresh counters",
    )
    owner = "0"
    summaries = []
    for phase, spec in zip(phases, PLAN, strict=True):
        label, count, expected, location, scale, zoom = spec
        start, end, frames = phase["begin"], phase["end"], phase["frames"]
        start_counts = snapshot(start)
        check(
            {key: value for key, value in start.items() if key != "us"}
            == {key: value for key, value in previous.items() if key != "us"}
            and start["us"] >= previous["us"],
            f"{label}: discontinuous phase boundary",
        )
        check(len(frames) == count and end == frames[-1], f"{label}: incomplete phase range")
        prior_counts = start_counts
        prior_time = start["us"]
        for frame in frames:
            serial += 1
            observed = snapshot(frame)
            check(
                frame["frame"] == serial and frame["us"] > prior_time,
                f"{label}: duplicated or unordered frame",
            )
            check(
                all(a <= b for a, b in zip(prior_counts, observed, strict=True)),
                f"{label}: counter reset",
            )
            prior_counts, prior_time = observed, frame["us"]
        delta = tuple(b - a for a, b in zip(start_counts, counts(end), strict=True))
        check(delta == expected, f"{label}: expected allocation delta {expected}, got {delta}")
        if label == "cold-100":
            owner = end["owner"]
            check(owner != "0", "positive cold control did not create a foliage owner")
        check_location(end, location, scale, zoom, owner)
        if label.startswith("warm-"):
            for frame in frames:
                check_location(frame, location, scale, zoom, owner)
            check(end["uploads"] > start["uploads"], f"{label}: wind did not advance")
        summaries.append(
            {
                "name": label,
                "frame_range": [frames[0]["frame"], end["frame"]],
                "start_us": start["us"],
                "end_us": end["us"],
                "counts_before": start["counts"],
                "counts_after": end["counts"],
                "delta": dict(zip(KEYS, delta, strict=True)),
                "owner": owner,
                "owner_scale": scale,
                "observed_atlas": other if label.startswith("replacement-") else atlas,
            }
        )
        previous = end
    return {
        "origin": origin,
        "source": expected_head,
        "profile": data["profile"],
        "native_configuration": {
            key: data[key] for key in ("engine", "engine_build", "renderer", "adapter")
        },
        "processed_frames": serial,
        "phases": summaries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--expected-head", required=True)
    options = parser.parse_args()
    try:
        outcome = verify(json.loads(options.trace.read_bytes()), options.expected_head)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"VPERF-007 REJECTED: {error}", file=sys.stderr)
        return 2
    print(json.dumps(outcome, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
