"""Verify the first and repeated entry from raw observations of one game process."""

import argparse
import json
import math
import re
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

Record = dict[str, Any]

NATIVE = "godot-x11-entry"
SIZE = [1152, 648]
STEPS = {
    "village": ("continue", "exit-cottage", "enter-cottage", "exit-cottage"),
    "cabinet": ("continue", "open-cabinet", "close-cabinet", "open-cabinet"),
}
ACTIONS = {
    "continue": ("Enter", "continue_game", "title", "cottage_interior"),
    "exit-cottage": ("E", "interior_exit", "cottage_interior", "overworld"),
    "enter-cottage": ("E", "building:cottage", "overworld", "cottage_interior"),
    "open-cabinet": ("E", "interior_service:dev_cabinet", "cottage_interior", "cottage_interior"),
    "close-cabinet": ("Escape", "cabinet_open", "cottage_interior", "cottage_interior"),
}
FRAME_MATCH = {"village": "village-world", "cabinet": "cabinet-content"}
ENGINE_VERSION = "4.7.1-stable (official)"
QA_WORK = {"qa-warmup", "qa-preview", "forced-load", "forced-draw"}
FIXTURE_CLOCK = {"day": 6, "minutes": 845.0}
# The game advances one minute per real second. Both entries are in the
# afternoon; small draw/approach delays are allowed within that light state.
CONTINUE_DRIFT_MINUTES = 1.0
ENTRY_DRIFT_MINUTES = 5.0


def check(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def integer(value: object) -> bool:
    return type(value) is int and value >= 0


def camera_matches(a: Sequence[float], b: Sequence[float]) -> bool:
    return (
        len(a) == len(b) == 2
        and all(type(value) in (int, float) and math.isfinite(value) for value in (*a, *b))
        and math.dist(a, b) <= 0.002
    )


def read_clock(state: Record, boundary: str) -> Record:
    day, minutes = state.get("day"), state.get("minutes")
    check(
        integer(day)
        and isinstance(minutes, (int, float))
        and not isinstance(minutes, bool)
        and 0 <= minutes < 1440,
        f"{boundary}: invalid observed scene clock",
    )
    return {"day": day, "minutes": minutes}


def validate_launch(raw: Record, launch: Record, origin: str) -> None:
    check(raw["schema"] == 1 and raw["origin"] == origin, "wrong trace origin")
    for field, digits in (("revision", 40), ("tree", 40), ("save_sha256", 64), ("launch_id", 32)):
        check(
            re.fullmatch(f"[0-9a-f]{{{digits}}}", launch[field]) and raw[field] == launch[field],
            f"{field}: launch identity differs",
        )
    for field in ("profile", "pid", "case", "display", "renderer", "adapter", "vsync"):
        check(raw[field] == launch[field], f"{field}: launch configuration differs")
    check(
        launch["case"] in STEPS
        and launch["profile"] == "Codex-VPERF-008-" + launch["launch_id"]
        and integer(launch["pid"])
        and launch["pid"] > 0
        and launch["fresh_profile"] is True
        and launch["fresh_pid"] is True
        and launch["display"] == "X11"
        and launch["renderer"] == "gl_compatibility"
        and "llvmpipe" in launch["adapter"].lower()
        and re.fullmatch(r"4\.7\.1\.stable\.official\.[0-9a-f]{9}", launch["engine"])
        and raw["engine"] == ENGINE_VERSION
        and raw["engine_build"].startswith(launch["engine"].rsplit(".", 1)[1]),
        "expected fresh, isolated X11/Compatibility process",
    )


def usable(case: str, frame: Record) -> bool:
    if not frame["focus"] or frame["window"] != SIZE or frame["framebuffer"] != SIZE:
        return False
    if frame["surface"] != FRAME_MATCH[case] or frame["draw_seq"] != frame["action_seq"]:
        return False
    if case == "village":
        return (
            frame["location"] == "overworld"
            and frame["ground_mode"] in {"direct", "cached"}
            and frame["world_draw"] is True
            and frame["hud_draw"] is True
        )
    return (
        frame["location"] == "cottage_interior"
        and frame["cabinet_open"] is True
        and frame["open_generation"] > 0
        and isinstance(frame["item"], str)
        and bool(frame["item"])
        and frame["slot_item"] == frame["detail_item"] == frame["item"]
        and frame["slot_role"] == "thumbnail"
        and frame["detail_role"] in {"thumbnail", "preview"}
    )


def verify(raw: Record, launch: Record, *, origin: str = NATIVE) -> Record:
    validate_launch(raw, launch, origin)
    case = launch["case"]
    entries = {"exit-cottage", "open-cabinet"}
    events = raw["events"]
    check(
        events and events[0]["type"] == "armed" and events[0]["main_unloaded"] is True,
        "recorder must arm before loading the game graph",
    )
    check(
        events[0]["scope"] == "before-main-load"
        and events[0]["frames_drawn"] == 0
        and integer(events[0]["host_launch_delta_us"]),
        "first evidence already includes frames or a missing launch boundary",
    )
    expected = STEPS[case]
    actions: dict[int, Record] = {}
    first: dict[int, Record] = {}
    full: dict[int, Record] = {}
    cached: dict[int, Record] = {}
    work: defaultdict[int, list[Record]] = defaultdict(list)
    last_time, last_draw = -1, 0
    started_main, load_count = False, 0
    transitions: dict[int, Record] = {}
    cottage_frames: dict[int, Record] = {}
    for index, event in enumerate(events):
        kind, now = event["type"], event["us"]
        check(integer(now) and now >= last_time, "events have moved backwards in time")
        last_time = now
        check(
            event["launch_id"] == launch["launch_id"] and event["pid"] == launch["pid"],
            "observation belongs to a different game process",
        )
        if index == 0:
            continue
        if kind == "main-load":
            check(
                not started_main and not actions and last_draw == 0,
                "game loaded before arming or twice",
            )
            started_main = True
        elif kind == "work":
            check(started_main, "target work before game load")
            check(
                event["source"] not in QA_WORK
                and event["source"]
                in {
                    "background-ready",
                    "game-bootstrap",
                    "save-sync",
                    "normal-transition",
                    "normal-cabinet",
                },
                "hidden or unknown warm-up",
            )
            check(event["target"] in {"overworld", "cabinet"}, "work target missing")
            if event["target"] == "cabinet":
                check(
                    bool(actions)
                    and actions[max(actions)]["action"] == "open-cabinet"
                    and event["source"] == "normal-cabinet",
                    "cabinet was prepared before its first input or outside open",
                )
            elif len(actions) <= 1:
                check(
                    event["source"] in {"background-ready", "game-bootstrap", "save-sync"},
                    "overworld was primed outside its normal startup",
                )
            work[len(actions)].append(event)
        elif kind == "input":
            seq = len(actions) + 1
            check(started_main and seq <= len(expected), "extra action or input before game load")
            action = expected[seq - 1]
            key, target, source, _ = ACTIONS[action]
            check(
                event["seq"] == seq
                and event["action"] == action
                and event["key"] == key
                and event["target"] == target
                and event["from"] == source
                and event["focus"] is True
                and event["injection"] == "game-input-router",
                "different input or route",
            )
            check(seq == 1 or seq - 1 in transitions, "previous action was not observed")
            if seq == 2:
                check(1 in cottage_frames, "initial save never appeared in a cottage frame")
            if seq == 3:
                check(
                    2 in first and (2 in cached if case == "village" else 2 in full),
                    "left the first entry before its loaded steady frame",
                )
            if seq == 4:
                check(3 in cottage_frames, "repeat did not pass through a new closed cottage frame")
            if action in entries and seq in (2, 4):
                phase = "first" if seq == 2 else "repeat"
                check(event.get("claim", phase) == phase, "false entry phase label")
                check(
                    camera_matches(event["player"], launch["expected_action_player"]),
                    "entry action moved from its fixed approach",
                )
                if case == "cabinet":
                    check(
                        event["cabinet_open"] is False
                        and event["catalog_present"] is (seq == 4)
                        and isinstance(event["cached_preview_ids"], list),
                        "wrong session cache before cabinet input",
                    )
            actions[seq] = event
        elif kind == "transition":
            seq = len(actions)
            check(seq > 0 and seq not in transitions and event["seq"] == seq, "unbound transition")
            action = actions[seq]["action"]
            check(
                event["to"] == ACTIONS[action][3] and event["via"] == ACTIONS[action][1],
                "wrong standard transition",
            )
            if action == "continue":
                check(event["loaded_save_sha256"] == launch["save_sha256"], "wrong initial save")
                load_count += 1
            if case == "cabinet" and seq > 1:
                check(
                    event["cabinet_open"] is (action == "open-cabinet"),
                    "cabinet did not change state",
                )
            transitions[seq] = event
        elif kind == "frame":
            check(event["drawn"] == last_draw + 1, "incomplete first-frame observations")
            last_draw = event["drawn"]
            seq = len(actions)
            check(event["action_seq"] == seq, "frame belongs to another action")
            if seq in (1, 3) and (
                seq in transitions
                and event["surface"] == "cottage-world"
                and event["location"] == "cottage_interior"
                and not event["cabinet_open"]
                and event["focus"] is True
                and event["window"] == SIZE
                and event["framebuffer"] == SIZE
                and event["draw_seq"] == seq
                and transitions[seq]["us"] <= event["draw_us"] <= now
            ):
                cottage_frames.setdefault(seq, event)
            if seq < 2:
                check(not usable(case, event), "target already appeared before its first input")
            if seq in (2, 4):
                check(
                    event["focus"] is True
                    and event["window"] == SIZE
                    and event["framebuffer"] == SIZE,
                    "window lost focus or changed size",
                )
                if not usable(case, event):
                    continue
                check(
                    seq in transitions
                    and actions[seq]["us"] <= transitions[seq]["us"] <= event["draw_us"] <= now,
                    "eligible draw preceded its input or transition",
                )
                first.setdefault(seq, event)
                if case == "cabinet" and event["detail_role"] == "preview":
                    full.setdefault(seq, event)
                if case == "village" and event["ground_mode"] == "cached":
                    cached.setdefault(seq, event)
        else:
            raise ValueError(f"unexpected observation: {kind}")

    check(
        started_main
        and len(actions) == len(transitions) == 4
        and load_count == 1
        and set(first) == {2, 4},
        "incomplete first/repeat session",
    )
    # The first eligible and first steady frames are fixed observations. The
    # subsequent walk to the cottage is still part of the raw trace.
    for boundary, picked in (("usable", first), ("large preview", full), ("cached", cached)):
        for seq, frame in picked.items():
            check(
                camera_matches(frame["camera"], launch["expected_camera"])
                and abs(frame["zoom"] - launch["expected_zoom"]) <= 1e-6
                and camera_matches(frame["player"], launch["expected_player"]),
                f"first {boundary} frame {frame['drawn']} of action {seq} "
                "moved from the accepted camera or player pose",
            )
    check(events[-1]["type"] == "frame", "observation ends before a presented frame")
    check(raw["disk_save_sha256_after"] == launch["save_sha256"], "isolated save changed")
    restored_clock = read_clock(cottage_frames[1], "first cottage frame after Continue")
    check(
        restored_clock["day"] == FIXTURE_CLOCK["day"]
        and 0 <= restored_clock["minutes"] - FIXTURE_CLOCK["minutes"] <= CONTINUE_DRIFT_MINUTES,
        "first cottage frame after Continue differs from the frozen save clock",
    )
    clock = {
        "save": FIXTURE_CLOCK,
        "continue": restored_clock,
        "first": read_clock(first[2], "first usable frame"),
        "repeat": read_clock(first[4], "repeat usable frame"),
    }
    check(
        clock["first"]["day"] == clock["repeat"]["day"] == restored_clock["day"]
        and restored_clock["minutes"] <= clock["first"]["minutes"] <= clock["repeat"]["minutes"]
        and clock["repeat"]["minutes"] - FIXTURE_CLOCK["minutes"] <= ENTRY_DRIFT_MINUTES,
        "incomparable first/repeat scene clock for the fixed afternoon fixture",
    )
    host = launch["host_first_frame_receipt"]
    check(
        host["frame"] == first[2]["drawn"]
        and host["launch_id"] == launch["launch_id"]
        and integer(launch["host_spawn_ns"])
        and integer(host["monotonic_ns"])
        and host["monotonic_ns"] >= launch["host_spawn_ns"],
        "first eligible frame lacks a matching launch-clock receipt",
    )
    if case == "cabinet":
        check(set(full) == {2, 4}, "large preview did not appear")
        item = first[2]["item"]
        check(
            first[4]["item"] == full[2]["item"] == full[4]["item"] == item,
            "selected item drifted between open and reopen",
        )
        check(
            item not in actions[2]["cached_preview_ids"]
            and item in actions[4]["cached_preview_ids"]
            and first[2]["open_generation"] == 1
            and first[4]["open_generation"] == 2,
            "hidden cabinet prewarm, unproven warm cache or reused window",
        )
        check(
            any(event["target"] == "cabinet" for event in work[2]),
            "first cabinet access has no positive preparation witness",
        )
    else:
        check(set(cached) == {2, 4}, "terrain never reached a cached world frame")
    if case == "village" and not any(
        event["target"] == "overworld" for group in work.values() for event in group
    ):
        raise ValueError("no terrain preparation observed anywhere in the session")

    result = {
        "origin": origin,
        "case": case,
        "revision": launch["revision"],
        "first": {
            "frame": first[2]["drawn"],
            "input_to_frame_us": first[2]["us"] - actions[2]["us"],
        },
        "repeat": {
            "frame": first[4]["drawn"],
            "input_to_frame_us": first[4]["us"] - actions[4]["us"],
        },
        "startup_preparation": work[0] + work[1],
        "scene_clock": clock,
        "spawn_to_first_frame_receipt_us": (host["monotonic_ns"] - launch["host_spawn_ns"]) // 1000,
        "os_page_cache": "unmeasured",
    }
    if case == "cabinet":
        result["selected_item"] = first[2]["item"]
        for seq, name in ((2, "first"), (4, "repeat")):
            result[name]["input_to_large_preview_us"] = full[seq]["us"] - actions[seq]["us"]
    else:
        for seq, name in ((2, "first"), (4, "repeat")):
            result[name]["first_ground_mode"] = first[seq]["ground_mode"]
            result[name]["input_to_cached_world_us"] = (
                cached[seq]["us"] - actions[seq]["us"] if seq in cached else None
            )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument(
        "--launch", type=Path, required=True, help="independently pinned launch record"
    )
    args = parser.parse_args()
    report = verify(json.loads(args.trace.read_bytes()), json.loads(args.launch.read_bytes()))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
