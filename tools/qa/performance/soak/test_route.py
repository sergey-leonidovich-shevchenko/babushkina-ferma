"""Synthetic controls with real cleanup reader and no game runtime."""

import json
import re
import unittest
from collections.abc import Iterator
from itertools import pairwise
from math import ceil, dist, hypot
from pathlib import Path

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
                if step.get("activation") == "automatic":
                    raw["data"].update(activation="automatic", reentry_disarmed=True)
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


class RouteGeometryTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[4]
    SOAK = Path(__file__).resolve().parent
    SYSTEMS = ROOT / "scripts" / "systems"

    def vector(self, path: Path, name: str) -> tuple[float, float]:
        match = re.search(
            rf"(?m)^(?:const|var) {name} := Vector2\((\d+),\s*(\d+)\)", path.read_text()
        )
        assert match is not None, (path, name)
        return float(match[1]), float(match[2])

    def scalar(self, path: Path, name: str) -> float:
        match = re.search(rf"(?m)^const {name} := (\d+(?:\.\d+)?)$", path.read_text())
        assert match is not None, (path, name)
        return float(match[1])

    def test_healing_approach_leaves_bridge_context_and_slime_reach(self) -> None:
        approach = self.vector(self.SOAK / "stock_overworld.gd", "HEALING_APPROACH")
        tolerance = self.scalar(self.SOAK / "native_input.gd", "POSITION_TOLERANCE")
        bridge = self.vector(self.SYSTEMS / "village_map_data.gd", "REPAIR")
        slime = self.vector(self.ROOT / "scripts" / "game_context.gd", "slime_position")
        use_radius = self.scalar(
            self.ROOT / "scripts" / "core" / "game_interaction_router.gd", "DEFAULT_RADIUS"
        )
        self.assertGreater(dist(approach, bridge) - tolerance, use_radius)
        self.assertGreater(dist(approach, slime) - tolerance, 72.0)

    def test_market_approach_clears_captured_trash_and_resolves_passage(self) -> None:
        approach = self.vector(self.SOAK / "stock_overworld.gd", "MARKET_APPROACH")
        tolerance = self.scalar(self.SOAK / "native_input.gd", "POSITION_TOLERANCE")
        auto_radius = self.scalar(self.SYSTEMS / "location_transition_system.gd", "TRIGGER_RADIUS")
        body_radius = self.scalar(self.ROOT / "scripts" / "game_context.gd", "PLAYER_RADIUS")
        use_radius = self.scalar(
            self.ROOT / "scripts" / "core" / "game_interaction_router.gd", "DEFAULT_RADIUS"
        )
        # The d7d2e894 fixture has a 72×24 trash footprint centered at this spawn.
        trash = (2160.0, 672.0)
        port = (2232.0, 672.0)
        clearance = hypot(
            max(abs(approach[0] - trash[0]) - 36.0, 0.0),
            max(abs(approach[1] - trash[1]) - 12.0, 0.0),
        )
        self.assertGreater(clearance - tolerance, body_radius)
        self.assertGreater(dist(approach, port) - tolerance, auto_radius + 6.0)
        self.assertLess(dist(approach, port) + tolerance, use_radius)
        self.assertLess(dist(approach, port) + tolerance, dist(approach, trash) - tolerance)

    def test_market_legs_keep_clearance_after_reproduced_narrow_segment(self) -> None:
        layout = self.SOAK / "stock_overworld.gd"
        tolerance = self.scalar(self.SOAK / "native_input.gd", "POSITION_TOLERANCE")
        context = self.ROOT / "scripts" / "game_context.gd"
        radius = self.scalar(context, "PLAYER_RADIUS")
        slime = self.vector(context, "slime_position")
        self.assertIn(
            "position.distance_to(game.slime_position) < game.PLAYER_RADIUS + 28.0",
            (self.SYSTEMS / "navigation_system.gd").read_text(),
        )
        # Both positions come from the full 42366171 artifact at cycle 17.
        after_heal = (1669.5078125, 745.5135498046875)
        old_target = (1944.0, 648.0)

        def segment(
            start: tuple[float, float],
            end: tuple[float, float],
        ) -> Iterator[tuple[float, float]]:
            steps = max(1, ceil(dist(start, end)))
            for index in range(steps + 1):
                yield (
                    start[0] + (end[0] - start[0]) * index / steps,
                    start[1] + (end[1] - start[1]) * index / steps,
                )

        old_clearance = min(dist(point, slime) for point in segment(after_heal, old_target))
        self.assertGreater(old_clearance, radius + 28.0)
        self.assertLess(old_clearance, radius + 28.0 + tolerance)

        route = (
            after_heal,
            self.vector(layout, "MARKET_NORTH_TURN"),
            self.vector(layout, "MARKET_SOUTH_LANE"),
            self.vector(layout, "MARKET_APPROACH"),
        )
        # The lamp uses its 24 × 24 production collision profile. The trash footprint
        # comes from the same isolated save used by the failed full run.
        for start, end in pairwise(route):
            for point in segment(start, end):
                self.assertGreater(dist(point, slime), radius + 28.0 + tolerance)
                for left, top, right, bottom in ((1716, 672, 1740, 696), (2124, 660, 2196, 684)):
                    nearest = (
                        max(left, min(right, point[0])),
                        max(top, min(bottom, point[1])),
                    )
                    self.assertGreater(dist(point, nearest), radius + tolerance)

    def test_fixture_calendar_avoids_raid_through_measurement_deadline(self) -> None:
        fixture = self.SOAK / "native_fixture.gd"
        start_day = int(self.scalar(fixture, "START_DAY"))
        start_minutes = self.scalar(fixture, "START_MINUTES")
        estate = (self.SYSTEMS / "estate_system.gd").read_text()
        result = re.search(
            r"game\.state\.world\.estate\.event = (\[.+?\])\[posmod\(game\.day - 1, 4\)\]",
            estate,
        )
        assert result is not None
        events = json.loads(result[1])
        # One game minute per simulated second, including the collector's 70 s deadline margin.
        budget = ROUTE["cycles"] * ROUTE["nominal_cycle_seconds"] + 70
        last_offset = int((start_minutes + budget) // 1440)
        expected = {events[(start_day - 1 + day) % 4] for day in range(last_offset + 1)}
        previous = {events[(6 - 1 + day) % 4] for day in range(last_offset + 1)}
        self.assertIn("raid", previous)
        self.assertNotIn("raid", expected)

    def test_cabinet_e_context_beats_eclipse_portal_within_movement_tolerance(self) -> None:
        driver = self.SOAK / "stock_cabinet.gd"
        approach = self.vector(driver, "CABINET_APPROACH")
        tolerance = self.scalar(self.SOAK / "native_input.gd", "POSITION_TOLERANCE")
        cabinet = self.vector(self.SYSTEMS / "house_furniture_data.gd", "CABINET_POINT")
        portal = self.vector(self.SYSTEMS / "world_event_system.gd", "RETURN_PORTAL_POSITION")
        stock = (self.SYSTEMS / "dev_cabinet_system.gd").read_text()
        limit = re.search(r"game\.player\.distance_to\(POSITION\)<=(\d+)", stock)
        assert limit is not None
        # The old target is from the failing run before the stock E key was sent.
        old = (204.0, 453.0)
        self.assertLess(dist(old, portal) + 2 * tolerance, dist(old, cabinet))
        self.assertLess(dist(approach, cabinet) + 2 * tolerance, dist(approach, portal))
        self.assertLess(dist(approach, cabinet) + tolerance, float(limit[1]))
        step = next(row for row in plan()["cycles"][0]["phases"] if row["id"] == "cabinet-open")
        self.assertEqual(step["point_candidate"], list(approach))

    def test_cellar_approach_resolves_stairs_ahead_of_alchemy_within_tolerance(self) -> None:
        approach = self.vector(self.SOAK / "stock_workshop.gd", "CELLAR_APPROACH")
        tolerance = self.scalar(self.SOAK / "native_input.gd", "POSITION_TOLERANCE")
        stairs = self.vector(self.SYSTEMS / "basement_data.gd", "HOUSE_ENTRY")
        alchemy = self.vector(self.SYSTEMS / "house_furniture_data.gd", "ALCHEMY_POINT")
        trigger = self.scalar(self.SYSTEMS / "location_transition_system.gd", "TRIGGER_RADIUS")
        self.assertGreater(dist(approach, stairs) - tolerance, trigger)
        self.assertLess(dist(approach, stairs) + tolerance, 92.0)
        self.assertLess(dist(approach, stairs) + tolerance, dist(approach, alchemy) - tolerance)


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

    def test_cellar_exit_requires_automatic_reentry_guard(self) -> None:
        actions, timeline = fixture()
        exit_phase = next(row for row in actions["phases"] if row["phase"] == "cellar-exit")
        exit_phase["data"].update(activation="manual", reentry_disarmed=False)
        with self.assertRaisesRegex(ValueError, "stair exit must disarm automatic re-entry"):
            verify(actions, timeline)

    def test_cellar_exit_rejects_a_second_transition_in_the_same_tick(self) -> None:
        actions, timeline = fixture()
        fields = {key: index for index, key in enumerate(COLUMNS)}
        rows = timeline["rows"]
        cellar = LOCATIONS.index("cellar_workshop")
        home = LOCATIONS.index("cottage_interior")
        begin = next(
            index
            for index, row in enumerate(rows)
            if row[fields["event"]] == EVENTS.index("transition-begin")
            and row[fields["from"]] == cellar
            and row[fields["to"]] == home
        )

        # Reproduce the reverse cellar entry recorded in tick 2627 of run 46227680462.
        for edge, previous in enumerate(rows[begin : begin + 2], 1):
            rebound = previous.copy()
            for name, value in {
                "id": 1000,
                "from": home,
                "to": cellar,
                "location": cellar,
                "mono_us": previous[fields["mono_us"]] + 2,
                "utc_us": previous[fields["utc_us"]] + 2,
            }.items():
                rebound[fields[name]] = value
            rows.insert(begin + 1 + edge, rebound)
        with self.assertRaisesRegex(ValueError, "missing or unexpected location cleanup"):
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
