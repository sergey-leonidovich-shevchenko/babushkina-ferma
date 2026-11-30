"""Exercise the real readers with a synthetic set of independent runs."""

import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from PIL import Image

from tools.qa.performance.soak.native_launch import (
    EXPORT,
    GODOT_SHA256,
    GODOT_VERSION,
    PATCH,
    PLAN,
    PROFILE,
    SLOT_NAMES,
    checked_revision,
    git,
    sha256,
)
from tools.qa.performance.soak.native_suite import MEASUREMENT_RUNS, inspect_suite
from tools.qa.performance.soak.native_verify import FRAME_FIELDS, inspect, read
from tools.qa.performance.soak.read_timeline import COLUMNS, EVENTS, JsonObject
from tools.qa.performance.soak.route_check import ROUTE
from tools.qa.performance.soak.test_route import fixture

BASE_UTC = 1_800_000_000_000_000
PATHS = {"first-overworld": [[576.0, 500.0]], "home-return": [[576.0, 500.0]]}


def write(path: Path, value: JsonObject) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


class StockSourceBindingTests(TestCase):
    def test_source_update_requires_accepted_ancestry_and_exact_blob(self) -> None:
        with (
            TemporaryDirectory() as folder,
            patch("tools.qa.performance.soak.native_launch.ROOT", Path(folder)),
        ):
            root = Path(folder)
            source = "scripts/game_core.gd"
            other = "scripts/route_input.gd"
            (root / "scripts").mkdir()
            (root / source).write_text("original source\n", encoding="utf-8")
            (root / other).write_text("original input\n", encoding="utf-8")
            (root / PLAN).parent.mkdir(parents=True)
            git("init", "-q")
            git("config", "user.name", "QA Fixture")
            git("config", "user.email", "qa@example.invalid")

            def commit(label: str) -> str:
                git("add", "--", ".")
                git("commit", "-qm", label)
                return git("rev-parse", "HEAD").decode().strip()

            reference = commit("Reference")
            plan = {
                "reference_head": reference,
                "reference_tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
                "reference_source_blobs": {
                    path: git("rev-parse", f"{reference}:{path}").decode().strip()
                    for path in (source, other)
                },
            }
            (root / source).write_text("accepted source\n", encoding="utf-8")
            accepted = commit("Accepted stock change")
            plan["accepted_source_updates"] = {
                source: {
                    "head": accepted,
                    "blob": git("rev-parse", f"{accepted}:{source}").decode().strip(),
                }
            }
            write(root / PLAN, plan)
            candidate = commit("Bound new source")
            self.assertEqual(
                checked_revision(candidate),
                git("rev-parse", "HEAD^{tree}").decode().strip(),
            )

            (root / other).write_text("unaccepted input\n", encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "stock route input changed: scripts/route_input.gd"
            ):
                checked_revision(commit("Changed unrelated route input"))

            git("switch", "--quiet", "--detach", candidate)
            (root / source).write_text("unaccepted source\n", encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "stock route input changed: scripts/game_core.gd"
            ):
                checked_revision(commit("Changed source after acceptance"))

            git("switch", "--quiet", "--detach", reference)
            (root / source).write_text("accepted source\n", encoding="utf-8")
            (root / PLAN).parent.mkdir(parents=True, exist_ok=True)
            write(root / PLAN, plan)
            with self.assertRaisesRegex(ValueError, "accepted stock source binding differs"):
                checked_revision(commit("Copied source without accepted ancestry"))


def source_receipt(root: Path, folder: Path) -> JsonObject:
    patch_file = root / PATCH
    patch_file.parent.mkdir(parents=True)
    patch_file.write_text("synthetic observer bytes\n", encoding="utf-8")
    (root / "project.godot").write_text("synthetic project bytes\n", encoding="utf-8")
    git("init", "-q")
    git("add", "--", PATCH, "project.godot")
    git("-c", "user.name=QA Fixture", "-c", "user.email=qa@example.invalid", "commit", "-qm", "QA")
    head = git("rev-parse", "HEAD").decode().strip()
    stored = folder / "fixture"
    stored.mkdir()
    for filename in SLOT_NAMES:
        (stored / filename).write_text(filename + "\n", encoding="utf-8")
    source = {
        "head": head,
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "engine_sha256": GODOT_SHA256,
        "export_git_blobs_sha256": hashlib.sha256(
            git("ls-tree", "-rz", head, "--", *EXPORT)
        ).hexdigest(),
        "observer_patch_sha256": sha256(patch_file),
        "save_sha256": sha256(stored / SLOT_NAMES[0]),
        "settings_sha256": sha256(stored / SLOT_NAMES[1]),
    }
    write(folder / "source.json", source)
    return source


def route_data(
    mode: str, identity: JsonObject, head: str, short_dwell: bool
) -> tuple[JsonObject, JsonObject]:
    actions, timeline = fixture()
    if mode != "measurement":
        actions["phases"] = actions["phases"][: len(ROUTE["phases"])]
        actions["loop_ends"] = actions["loop_ends"][:1]
        timeline["rows"] = [row for row in timeline["rows"] if row[COLUMNS.index("cycle")] == 1]
    actions.update(
        identity,
        schema=1,
        origin="native-stock-route",
        mode=mode,
        head=head,
        complete=True,
        window=ROUTE["window"],
        paths=PATHS,
        renderer="llvmpipe synthetic fixture",
        engine=GODOT_VERSION,
        vsync=1,
    )
    timeline.update(identity, origin="godot-soak-timeline")
    for row in actions["phases"]:
        row.update(
            zoom=1.2 if row["location"] == "overworld" else 1.0,
            camera=[0.0, 6.0],
            player=[576.0, 500.0],
        )
        if row["phase"] == "cabinet-open":
            row["data"]["selection_frames"] = [
                {"presented_us": row["presented_us"] - offset} for offset in (3000, 2000, 1000)
            ]
    timeline_rows = timeline["rows"]
    if short_dwell:
        checkpoint = actions["phases"][-1]
        assert checkpoint["phase"] == "home-checkpoint"
        end = actions["loop_ends"][-1]["presented_us"]
        stamp = end - 100_000
        checkpoint.update(presented_us=stamp, observed_us=stamp - 50)
        mark = timeline_rows[-2]
        assert mark[COLUMNS.index("event")] == EVENTS.index("phase")
        mark[COLUMNS.index("mono_us")] = stamp
        mark[COLUMNS.index("utc_us")] = BASE_UTC + stamp
        mark[COLUMNS.index("tick")] = stamp // 16_666
    phase_index = next(
        index
        for index, row in enumerate(timeline_rows)
        if row[COLUMNS.index("event")] == EVENTS.index("phase") and row[COLUMNS.index("phase")] == 2
    )
    current = dict(zip(COLUMNS, timeline_rows[phase_index], strict=True))
    for position, (name, offset, completed) in enumerate(
        (("timer-begin", 2000, 0), ("timer-end", 2010, 1)), phase_index + 1
    ):
        event = current | {
            "event": EVENTS.index(name),
            "id": 1,
            "mono_us": current["mono_us"] + offset,
            "utc_us": current["utc_us"] + offset,
            "scanned": 1,
            "removed": 0,
            "completed_cycles": completed,
            "last_slice_us": 0,
        }
        timeline_rows.insert(position, [event[key] for key in COLUMNS])
    return actions, timeline


def render_trace(path: Path, actions: JsonObject) -> None:
    witnessed = actions["phases"] + actions["loop_ends"]
    for row in actions["phases"]:
        if row["phase"] == "cabinet-open":
            witnessed += row["data"]["selection_frames"]
    start = min(row["presented_us"] for row in witnessed)
    end = max(row["presented_us"] for row in witnessed)
    stamps = sorted(
        set(range(start - 250_000, end + 250_001, 250_000))
        | {row["presented_us"] for row in witnessed}
    )
    frame_ids = {stamp: 40 + index for index, stamp in enumerate(stamps)}
    for row in witnessed:
        row["frame"] = frame_ids[row["presented_us"]]
    previous = stamps[0]
    with (path / "frames.csv").open("w", encoding="utf-8") as out:
        out.write(",".join(FRAME_FIELDS) + "\n")
        for stamp in stamps:
            row = [stamp, stamp // 16_666, stamp - previous, 200, 1024, 512]
            if FRAME_FIELDS[0] == "frame":
                row.insert(0, frame_ids[stamp])
            elif stamp == stamps[0]:
                row[2] = 250_000
            out.write(",".join(map(str, row)) + "\n")
            previous = stamp


def cabinet_images(path: Path, actions: JsonObject) -> None:
    event = next(row for row in actions["phases"] if row["phase"] == "cabinet-open")
    for frame, color in zip(
        event["data"]["selection_frames"], ("#004422", "#880011", "#004422"), strict=True
    ):
        image = Image.new("RGBA", tuple(ROUTE["window"]), color)
        filename = f"frame-{frame['frame']}.png"
        image.save(path / filename)
        frame["png"] = filename
        frame["icon_sha256"] = hashlib.sha256(
            image.crop((446, 262, 566, 366)).tobytes()
        ).hexdigest()


def write_run(
    folder: Path, source: JsonObject, label: str, index: int, *, short_dwell: bool = False
) -> None:
    path = folder / label
    path.mkdir()
    mode = "replay" if label.startswith("replay-") else label
    identity = {"run_id": f"{index:032x}", "pid": 510 + index, "process_start_ticks": 1000 + index}
    request = (
        source
        | identity
        | {
            "profile": PROFILE + f"{100 + index:032x}",
            "mode": mode,
            "paths": {} if mode == "calibration" else PATHS,
        }
    )
    if mode != "calibration":
        request["calibration_run_id"] = f"{1:032x}"
    write(path / "request.json", request)
    actions, timeline = route_data(mode, identity, source["head"], short_dwell)
    render_trace(path, actions)
    if mode == "calibration":
        cabinet_images(path, actions)
    write(path / "actions.json", actions)
    write(path / "timeline.json", timeline)
    end = actions["loop_ends"][-1]["presented_us"]
    rss = identity | {
        "page_size": 4096,
        "samples": [
            {
                "pid": identity["pid"],
                "start_ticks": identity["process_start_ticks"],
                "mono_start_us": stamp + 40,
                "mono_end_us": stamp + 50,
                "utc_start_us": BASE_UTC + stamp,
                "utc_end_us": BASE_UTC + stamp + 10,
                "resident_pages": 150_000,
            }
            for stamp in range(750_000, end + 250_000, 250_000)
        ],
    }
    write(path / "rss.json", rss)


class NativeSuiteTest(TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / "git"
        root.mkdir()
        self.enterContext(patch("tools.qa.performance.soak.native_launch.ROOT", root))
        self.folder = Path(temporary.name) / "evidence"
        self.folder.mkdir()
        self.source = source_receipt(root, self.folder)
        self.head = str(self.source["head"])

    def write_runs(self, labels: tuple[str, ...]) -> None:
        for index, label in enumerate(labels, 1):
            write_run(self.folder, self.source, label, index)

    def assert_old_ci_passes(self) -> None:
        for label in MEASUREMENT_RUNS:
            self.assertGreater(inspect(self.folder, self.head, label)["route"]["cycles"], 0)

    def test_independent_full_package_and_standalone_calibration(self) -> None:
        self.write_runs(("calibration",))
        result = inspect_suite(self.folder, self.head, False)
        self.assertEqual(list(result["runs"]), ["calibration"])
        with self.assertRaisesRegex(ValueError, "missing run directories"):
            inspect_suite(self.folder, self.head, True)
        for index, label in enumerate(MEASUREMENT_RUNS[1:], 2):
            write_run(self.folder, self.source, label, index)
        result = inspect_suite(self.folder, self.head, True)
        self.assertEqual(list(result["runs"]), list(MEASUREMENT_RUNS))
        self.assertEqual(result["runs"]["measurement"]["summary"]["route"]["cycles"], 20)
        (self.folder / "replay-4").mkdir()
        with self.assertRaisesRegex(ValueError, "unexpected or missing"):
            inspect_suite(self.folder, self.head, True)

    def test_entire_replay_replaced_by_copy_of_another_run(self) -> None:
        self.write_runs(MEASUREMENT_RUNS)
        replacement = self.folder / "replay-2"
        shutil.rmtree(replacement)
        shutil.copytree(self.folder / "replay-1", replacement)
        self.assert_old_ci_passes()
        with self.assertRaisesRegex(ValueError, "duplicate run ID: replay-2"):
            inspect_suite(self.folder, self.head, True)

    def test_calibration_swap_with_the_same_paths(self) -> None:
        self.write_runs(MEASUREMENT_RUNS)
        calibration = self.folder / "calibration"
        for filename in ("request.json", "actions.json", "timeline.json", "rss.json"):
            path = calibration / filename
            write(path, read(path) | {"run_id": "f" * 32})
        self.assert_old_ci_passes()
        with self.assertRaisesRegex(ValueError, "does not belong to this calibration: replay-1"):
            inspect_suite(self.folder, self.head, True)

    def test_effective_configuration_stays_fixed(self) -> None:
        self.write_runs(MEASUREMENT_RUNS)
        path = self.folder / "measurement" / "actions.json"
        valid = read(path)
        for field, replacement, error in (
            ("vsync", 0, "differs from calibration"),
            ("renderer", "llvmpipe other adapter", "differs from calibration"),
            ("engine", "4.6.0-stable (official)", "wrong pinned Godot version"),
        ):
            with self.subTest(field=field):
                write(path, valid | {field: replacement})
                with self.assertRaisesRegex(ValueError, error):
                    inspect_suite(self.folder, self.head, True)

    def test_pinned_binary_identity_is_required(self) -> None:
        self.write_runs(("calibration",))
        for path in (self.folder / "source.json", self.folder / "calibration/request.json"):
            write(path, read(path) | {"engine_sha256": "a" * 64})
        with self.assertRaisesRegex(ValueError, "binary differs from the pinned"):
            inspect_suite(self.folder, self.head, False)

    def test_late_presented_checkpoint_cannot_qualify_home_dwell(self) -> None:
        self.write_runs(MEASUREMENT_RUNS[:-1])
        write_run(self.folder, self.source, "measurement", 5, short_dwell=True)
        with self.assertRaisesRegex(ValueError, "home anchor dwell shorter.*cycle 20"):
            inspect_suite(self.folder, self.head, True)

    def test_unique_profiles_and_process_starts(self) -> None:
        self.write_runs(MEASUREMENT_RUNS)
        path = self.folder / "replay-2" / "request.json"
        original = read(path)
        replay = read(self.folder / "replay-1" / "request.json")
        for fields, message in (
            (("profile",), "duplicate QA profile"),
            (("pid", "process_start_ticks"), "duplicate process start"),
        ):
            with self.subTest(fields=fields):
                write(path, original | {key: replay[key] for key in fields})
                with self.assertRaisesRegex(ValueError, message + ": replay-2"):
                    inspect_suite(self.folder, self.head, True)


if __name__ == "__main__":
    main()
