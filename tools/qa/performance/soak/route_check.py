"""Generate the VPERF-009 plan and validate the route against presented phases."""

import argparse
import json
from math import dist
from pathlib import Path

from tools.qa.performance.soak.read_timeline import EVENTS, LOCATIONS, JsonObject, read_boundaries

HERE = Path(__file__).parent
ROUTE = json.loads((HERE / "route.json").read_bytes())
ACTIONS = json.loads((HERE / "action-map.json").read_bytes())


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def plan() -> JsonObject:
    require([step["id"] for step in ACTIONS["phases"]] == ROUTE["phases"], "changed phase map")
    return {
        "status": ACTIONS["status"],
        "reference_head": ROUTE["reference_head"],
        "reference_tree": ROUTE["reference_tree"],
        "nominal_cycle_seconds": ROUTE["nominal_cycle_seconds"],
        "calibration": ACTIONS["calibration"],
        "preflight": ACTIONS["preflight"],
        "cycles": [
            {"id": cycle, "phases": ACTIONS["phases"]} for cycle in range(1, ROUTE["cycles"] + 1)
        ],
    }


def anchor(value: JsonObject, tolerance: float = 0.0) -> bool:
    expected = ROUTE["anchor"]
    return (
        all(value[key] == expected[key] for key in ("location", "camera", "zoom"))
        and dist(value["player"], expected["player"]) <= tolerance
        and value["held"] == []
        and value["visible_modal"] is False
        and value["route_station_count"] == 0
    )


def verify_actions(by_id: dict[str, JsonObject], previous_built: int) -> int:
    fight = by_id["combat-block"]["data"]
    require(
        fight["source"] == "story_slime"
        and fight["impact_count"] == 1
        and fight["blocking_at_impact"] is True
        and fight["block_released"] is True
        and fight["enemy_hp_before"] == fight["enemy_hp_after"] > 0
        and fight["hp_before"] > fight["hp_after"] > 0
        and fight["energy_before"] - fight["energy_after"] == 1,
        "missing blocked slime impact",
    )
    heal = by_id["heal-consumed"]["data"]
    require(
        heal["kind"] == "healing_potion"
        and heal["nearest_context"] == ""
        and heal["count_before"] - heal["count_after"] == 1
        and heal["count_after"] >= 0
        and heal["hp_before"] == fight["hp_after"]
        and heal["hp_after"] == min(heal["max_hp"], heal["hp_before"] + 60),
        "missing healing potion use",
    )
    opened = by_id["cabinet-open"]["data"]
    closed = by_id["cabinet-close"]["data"]
    require(
        opened["side"] == 1
        and opened["first_item"] != opened["right_item"]
        and opened["first_item"] == opened["left_item"]
        and opened["all_three_previews_presented"] is True
        and closed["active"] is False
        and opened["stock_digest"] == closed["stock_digest"],
        "cabinet focus route or stock is inconsistent",
    )
    require(
        by_id["blueprint-open"]["data"] == {"tab": 0, "kind": "workbench"},
        "missing build tab or wrong blueprint",
    )
    reserve = by_id["workbench-reserved"]["data"]
    built = by_id["workbench-ready"]["data"]
    removed = by_id["workbench-dismantled"]["data"]
    station = ACTIONS["stations"]
    require(
        reserve["id"] > previous_built
        and reserve["phase"] == "building"
        and reserve["kind"] == "workbench"
        and reserve["cell"] == station["cell"]
        and reserve["direction"] == station["direction"]
        and reserve["level"] == station["level"]
        and reserve["cost"] == station["reserve"],
        "missing reserved workbench",
    )
    require(
        built["id"] == reserve["id"]
        and built["phase"] == "ready"
        and built["holding_observed"] is True
        and built["work"] == station["duration"]
        and built["energy_spent"] == station["energy"],
        "workbench was not completed through held construction",
    )
    require(
        removed["id"] == built["id"]
        and removed["tab"] == 2
        and removed["absent"] is True
        and removed["salvage"] == station["salvage"],
        "the completed workbench was not dismantled",
    )
    return int(built["id"])


def verify(
    actions: JsonObject, timeline: JsonObject, mode: str = "offline", head: str = ""
) -> JsonObject:
    native = mode in {"calibration", "replay", "measurement"}
    identity = ("run_id", "pid", "process_start_ticks")
    require(all(actions[key] == timeline[key] for key in identity), "unbound action trace")
    if native:
        require(
            actions["origin"] == "native-stock-route"
            and timeline["origin"] == "godot-soak-timeline"
            and actions["schema"] == 1
            and actions["mode"] == mode
            and actions["head"] == head
            and actions["complete"] is True
            and actions["window"] == ROUTE["window"],
            "wrong native route, head, window, or incomplete result",
        )
    else:
        require(
            mode == "offline"
            and actions["origin"] == timeline["origin"] == "offline-fixture"
            and actions["reference_head"] == ROUTE["reference_head"],
            "non-synthetic input supplied to offline route check",
        )
    pairs, marks, _, loops = read_boundaries(timeline)
    require(
        loops == (1 if mode in {"calibration", "replay"} else ROUTE["cycles"]),
        "wrong completed loop count",
    )
    expected = [(loop["id"], step) for loop in plan()["cycles"][:loops] for step in loop["phases"]]
    phase_marks = [row for row in marks if EVENTS[row["event"]] != "loop-end"]
    require(len(actions["phases"]) == len(expected) == len(phase_marks), "missing route action")
    frames = actions["phases"]
    previous_frame = 0
    previous_time = -1
    by_cycle: dict[int, dict[str, JsonObject]] = {}
    expected_transitions = []
    for (cycle, step), raw, mark in zip(expected, frames, phase_marks, strict=True):
        name = step["id"]
        require(
            (raw["cycle"], raw["phase"]) == (cycle, name), f"missing route action {cycle}/{name}"
        )
        require(
            raw["location"] == LOCATIONS[mark["location"]] == step["location"]
            and mark["cycle"] == cycle
            and previous_time < raw["observed_us"] <= raw["presented_us"] <= mark["mono_us"]
            and previous_frame < raw["frame"],
            f"unbound or stale presented state {cycle}/{name}",
        )
        if native:
            require(
                raw["zoom"] == (1.2 if raw["location"] == "overworld" else 1.0)
                and len(raw["camera"]) == 2
                and len(raw["player"]) == 2
                and mark["mono_us"] - raw["presented_us"] <= 100_000,
                f"effective scale or frame receipt differs for {cycle}/{name}",
            )
        if "from" in step:
            expected_transitions.append((cycle, mark["phase"] - 1, step["from"], step["location"]))
            require(raw["data"]["nearest_before"] == step["context"], f"wrong context {name}")
            if step.get("activation") == "automatic":
                require(
                    raw["data"].get("activation") == "automatic"
                    and raw["data"].get("reentry_disarmed") is True,
                    "stair exit must disarm automatic re-entry",
                )
        by_cycle.setdefault(cycle, {})[name] = raw
        previous_frame, previous_time = raw["frame"], mark["mono_us"]

    actual_transitions = [
        (start["cycle"], start["phase"], LOCATIONS[start["from"]], LOCATIONS[start["to"]])
        for kind, start, _ in pairs
        if kind == "transition" and not start["forced"]
    ]
    require(actual_transitions == expected_transitions, "missing or unexpected location cleanup")

    end_marks = [row for row in marks if EVENTS[row["event"]] == "loop-end"]
    require(len(actions["loop_ends"]) == len(end_marks) == loops, "missing loop-end observation")
    last_id = 0
    nominal_us = ROUTE["nominal_cycle_seconds"] * 1_000_000
    tolerance_us = ROUTE["cycle_tolerance_seconds"] * 1_000_000
    minimum_dwell_us = ROUTE["minimum_home_dwell_ms"] * 1_000
    for end, observed in zip(end_marks, actions["loop_ends"], strict=True):
        cycle = end["cycle"]
        state = by_cycle[cycle]
        start_us = state["home-start"]["presented_us"]
        require(
            observed["cycle"] == cycle
            and 0 <= end["mono_us"] - observed["presented_us"] <= (100_000 if native else 0)
            and LOCATIONS[end["location"]] == ROUTE["anchor"]["location"]
            and anchor(observed["data"], 4.0 if native else 0.0)
            and state["home-checkpoint"]["presented_us"] < end["mono_us"]
            and abs(end["mono_us"] - start_us - nominal_us) <= tolerance_us,
            f"invalid completed home interval {cycle}",
        )
        require(
            observed["presented_us"] - state["home-checkpoint"]["presented_us"] >= minimum_dwell_us,
            f"home anchor dwell shorter than the measured protocol in cycle {cycle}",
        )
        require(
            anchor(state["home-start"]["data"], 4.0 if native else 0.0),
            f"invalid starting anchor {cycle}",
        )
        require(
            anchor(state["home-checkpoint"]["data"], 4.0 if native else 0.0),
            f"invalid returning anchor {cycle}",
        )
        last_id = verify_actions(state, last_id)
    if native:
        require(
            any(kind == "timer" and not start["forced"] for kind, start, _ in pairs),
            "real periodic cleanup was not observed",
        )
    return {
        "status": mode if native else "offline-contract-only",
        "cycles": loops,
        "phase_marks": len(phase_marks),
        "transition_cleanups": len(actual_transitions),
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    replay = commands.add_parser("replay")
    replay.add_argument("actions", type=Path)
    replay.add_argument("timeline", type=Path)
    args = cli.parse_args()
    if args.command == "plan":
        result = plan()
    else:
        result = verify(
            json.loads(args.actions.read_bytes()), json.loads(args.timeline.read_bytes())
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
