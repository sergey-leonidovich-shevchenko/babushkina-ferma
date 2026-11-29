"""Synthetic controls with real cleanup reader and no game runtime."""

import unittest

from tools.qa.performance.soak.read_timeline import COLUMNS, EVENTS, LOCATIONS, JsonObject
from tools.qa.performance.soak.route_check import ROUTE, plan, verify


def fixture() -> tuple[JsonObject, JsonObject]:
    run = {
        "origin": "offline-fixture",
        "run_id": "synthetic-vperf-009",
        "pid": 900,
        "process_start_ticks": 3000,
    }
    actions: JsonObject = {
        **run,
        "reference_head": ROUTE["reference_head"],
        "phases": [],
        "loop_ends": [],
    }
    timeline: JsonObject = {
        **run,
        "schema": 2,
        "overflow": False,
        "columns": COLUMNS,
        "events": EVENTS,
        "locations": LOCATIONS,
        "rows": [],
    }
    transition_id = 0

    def append(
        event: str,
        key: int,
        phase: int,
        cycle: int,
        moment: int,
        location: str,
        source: str | None = None,
    ) -> None:
        cells = dict.fromkeys(COLUMNS, -1)
        cells.update(
            event=EVENTS.index(event),
            id=key,
            phase=phase,
            cycle=cycle,
            tick=moment // 16_666,
            mono_us=moment,
            utc_us=1_800_000_000_000_000 + moment,
            clock_span_us=1,
            location=LOCATIONS.index(location),
            forced=0,
        )
        if source is not None:
            cells["from"] = LOCATIONS.index(source)
            cells["to"] = cells["location"]
        timeline["rows"].append([cells[name] for name in COLUMNS])

    for loop in plan()["cycles"]:
        cycle = loop["id"]
        start = 1_000_000 + (cycle - 1) * 135_000_100
        for phase, step in enumerate(loop["phases"]):
            moment = start + phase * 5_000_000
            name, location = step["id"], step["location"]
            raw = {
                "cycle": cycle,
                "phase": name,
                "location": location,
                "frame": moment // 16_666,
                "observed_us": moment - 50,
                "presented_us": moment,
                "data": state_for(name, cycle),
            }
            if "from" in step:
                transition_id += 1
                raw["data"]["nearest_before"] = step["context"]
                for event, offset in (("transition-begin", 700), ("transition-end", 699)):
                    append(
                        event,
                        transition_id,
                        phase - 1,
                        cycle,
                        moment - offset,
                        location,
                        step["from"],
                    )
            event, key = ("loop-begin", cycle) if phase == 0 else ("phase", phase)
            append(event, key, phase, cycle, moment, location)
            actions["phases"].append(raw)
        end = start + 135_000_000
        append("loop-end", cycle, phase, cycle, end, location)
        actions["loop_ends"].append(
            {"cycle": cycle, "presented_us": end, "data": state_for("home-checkpoint", cycle)}
        )
    return actions, timeline


def state_for(phase: str, cycle: int) -> JsonObject:
    if phase in {"home-start", "home-checkpoint"}:
        return dict(ROUTE["anchor"], held=[], visible_modal=False, route_station_count=0)
    if phase == "combat-block":
        return {
            "source": "story_slime",
            "impact_count": 1,
            "blocking_at_impact": True,
            "block_released": True,
            "enemy_hp_before": 3,
            "enemy_hp_after": 3,
            "hp_before": 100,
            "hp_after": 91,
            "energy_before": 12,
            "energy_after": 11,
        }
    if phase == "heal-consumed":
        return {
            "kind": "healing_potion",
            "nearest_context": "",
            "count_before": 21 - cycle,
            "count_after": 20 - cycle,
            "hp_before": 91,
            "hp_after": 100,
            "max_hp": 100,
        }
    if phase == "cabinet-open":
        return {
            "side": 1,
            "first_item": "wood",
            "right_item": "stone",
            "left_item": "wood",
            "all_three_previews_presented": True,
            "stock_digest": "synthetic-stock",
        }
    if phase == "cabinet-close":
        return {"active": False, "stock_digest": "synthetic-stock"}
    if phase == "blueprint-open":
        return {"tab": 0, "kind": "workbench"}
    if phase == "workbench-reserved":
        return {
            "id": cycle,
            "phase": "building",
            "kind": "workbench",
            "cell": [25, 20],
            "direction": 0,
            "level": 1,
            "cost": {"wood": 8, "stone": 6},
        }
    if phase == "workbench-ready":
        return {
            "id": cycle,
            "phase": "ready",
            "holding_observed": True,
            "work": 5,
            "energy_spent": 5,
        }
    if phase == "workbench-dismantled":
        return {
            "id": cycle,
            "tab": 2,
            "absent": True,
            "salvage": {"wood": 4, "stone": 3, "sawdust": 4, "slag": 3},
        }
    return {}


class RouteTest(unittest.TestCase):
    def test_complete_fixture(self) -> None:
        actions, timeline = fixture()
        self.assertEqual(
            verify(actions, timeline),
            {
                "status": "offline-contract-only",
                "cycles": 20,
                "phase_marks": 320,
                "transition_cleanups": 120,
            },
        )
        self.assertTrue(all(value is None for value in plan()["calibration"].values()))

    def test_missing_fight_construction_or_return(self) -> None:
        for name, key, value, message in (
            ("combat-block", "impact_count", 0, "missing blocked slime"),
            ("workbench-ready", "holding_observed", False, "held construction"),
            ("home-checkpoint", "player", [816, 514], "returning anchor"),
        ):
            with self.subTest(name=name):
                actions, timeline = fixture()
                mark = next(
                    row for row in actions["phases"] if row["cycle"] == 20 and row["phase"] == name
                )
                mark["data"][key] = value
                with self.assertRaisesRegex(ValueError, message):
                    verify(actions, timeline)

    def test_missing_boundary_and_reused_wrong_run_are_rejected(self) -> None:
        actions, timeline = fixture()
        actions["phases"].pop()
        with self.assertRaisesRegex(ValueError, "missing route action"):
            verify(actions, timeline)
        actions, timeline = fixture()
        timeline["run_id"] = "old-run"
        with self.assertRaisesRegex(ValueError, "unbound"):
            verify(actions, timeline)
        actions, timeline = fixture()
        timeline["rows"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete route loop"):
            verify(actions, timeline)


if __name__ == "__main__":
    unittest.main()
