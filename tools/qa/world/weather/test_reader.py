"""Проверяет исторический архив и синтетические входы читателя дождя."""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any
from unittest.mock import patch

from PIL import Image

from tools.common.git import git_environment
from tools.qa.world.weather import contract as c
from tools.qa.world.weather.archive import unpack
from tools.qa.world.weather.collect import write
from tools.qa.world.weather.rainfall import performance, receipts, snapshots
from tools.qa.world.weather.verify import Evidence, check_run, verify

FIXTURE = c.ROOT / "docs/reports/visual-overhaul/vweather-001/failures/ci-01-artifact.zip"


class ReaderTests(unittest.TestCase):
    """Диагностический CI1 сохраняет статус failure; здесь проверяется исправленный reader."""

    def setUp(self) -> None:
        """Каждый сценарий получает отдельную извлечённую копию подлинного архива."""
        self.temporary = tempfile.TemporaryDirectory(prefix="weather-real-reader-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        with unpack(FIXTURE) as source:
            self.folder = self.root / "copy"
            shutil.copytree(source, self.folder)
        self.source: dict[str, Any] = json.loads((self.folder / "source.json").read_text())

    def write_document(self, name: str, value: Any) -> None:
        """Обновляет hash испорченного документа, чтобы semantic отказ не сводился к checksum."""
        raw = (json.dumps(value, ensure_ascii=False) + "\n").encode()
        (self.folder / name).write_bytes(raw)
        self.source["artifacts"][name] = c.digest(raw)
        (self.folder / "source.json").write_text(json.dumps(self.source) + "\n")

    def replace_image(self, target: str, source: str) -> None:
        """Переносит только уже снятые настоящие пиксели; исходный ZIP остаётся неизменным."""
        raw = (self.folder / source).read_bytes()
        (self.folder / target).write_bytes(raw)
        self.source["artifacts"][target] = c.digest(raw)
        (self.folder / "source.json").write_text(json.dumps(self.source) + "\n")

    def candidate(self) -> dict[str, Any]:
        """Читает одну действительную оконную серию для адресной порчи копии."""
        document: dict[str, Any] = json.loads(
            (self.folder / "candidate/1152/capture.json").read_text()
        )
        return document

    def test_real_archive_has_complete_corrected_semantics(self) -> None:
        """Положительный контроль использует все 160 фактических PNG и настоящие Git-входы."""
        result = verify(self.folder, self.source["head"])
        self.assertEqual(result["native_png"], 160)
        self.assertFalse(result["hardware_fps_acceptance"])

    def test_same_real_bundle_reproduces_old_camera_policy_refusal(self) -> None:
        """Запускает настоящий прежний CLI из captured Git; ошибка не моделируется mock."""
        old = self.root / "old-reader.py"
        old.write_bytes(c.git("show", self.source["head"] + ":" + c.PREFIX + "verify.py"))
        environment = git_environment()
        environment["PYTHONPATH"] = str(c.ROOT)
        result = subprocess.run(
            [
                sys.executable,
                str(old),
                "--output",
                str(self.folder),
                "--expected-head",
                self.source["head"],
            ],
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("actual accepted 120% camera differs", result.stderr)
        self.assertEqual(verify(self.folder)["native_png"], 160)

    def test_overworld_cannot_use_interior_zoom(self) -> None:
        """100% вне дома остаётся нарушением; исправление не отключает контроль камеры."""
        document = self.candidate()
        for phase in ("before", "after"):
            document["frames"]["rain-pause-a"][phase]["zoom"] = 1.0
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "actual location camera differs"):
            verify(self.folder)

    def test_interior_cannot_use_overworld_zoom(self) -> None:
        """120% внутри дома отвергается по сохранённой политике исходного renderer."""
        document = self.candidate()
        for phase in ("before", "after"):
            document["frames"]["rain-interior"][phase]["zoom"] = 1.2
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "actual location camera differs"):
            verify(self.folder)

    def test_paused_metadata_does_not_hide_moving_pixels(self) -> None:
        """Подставляет настоящий resumed PNG при прежней paused phase и корректном hash."""
        self.replace_image("candidate/1152/rain-pause-b.png", "candidate/1152/rain-resume.png")
        with self.assertRaisesRegex(ValueError, "weather pixels moved while paused"):
            verify(self.folder)

    def test_empty_weather_is_not_a_successful_freeze(self) -> None:
        """Пустые cold/return совпадают, но отсутствие самого дождя всё равно даёт отказ."""
        for target in ("rain-cold", "rain-return"):
            self.replace_image("candidate/1152/" + target + ".png", "candidate/1152/clear-cold.png")
        with self.assertRaisesRegex(ValueError, "precipitation draw is empty"):
            verify(self.folder)

    def matched_camera_fixture(self) -> dict[str, Any]:
        """Model schema 2 using historical PNGs as offline reader inputs."""
        document = self.candidate()
        document["schema"] = 2
        for weather in c.WEATHERS:
            cold = document["frames"][f"{weather}-cold"]
            returned = document["frames"][f"{weather}-return"]["before"]
            for side in ("before", "after"):
                cold[side]["camera"] = returned["camera"]
        self.write_document("candidate/1152/capture.json", document)
        return document

    def test_matched_camera_phase_zero_accepts_unchanged_nonempty_pixels(self) -> None:
        self.matched_camera_fixture()
        result = check_run(Evidence(self.folder), "candidate/1152/", True, 1152, 2)
        self.assertEqual(result["frames"], len(c.FRAME_IDS))

    def test_matched_camera_rejects_different_camera_despite_equal_pixels(self) -> None:
        document = self.matched_camera_fixture()
        for side in ("before", "after"):
            document["frames"]["rain-return"][side]["camera"] = [123, 456]
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "cold and return need the same camera"):
            check_run(Evidence(self.folder), "candidate/1152/", True, 1152, 2)

    def test_matched_camera_rejects_old_return_phase_despite_equal_pixels(self) -> None:
        document = self.matched_camera_fixture()
        for side in ("before", "after"):
            document["frames"]["rain-return"][side]["phase"] = 0.04
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "return revived old weather visit"):
            check_run(Evidence(self.folder), "candidate/1152/", True, 1152, 2)

    def test_matched_camera_rejects_equal_but_empty_weather(self) -> None:
        self.matched_camera_fixture()
        for target in ("rain-cold", "rain-return"):
            self.replace_image("candidate/1152/" + target + ".png", "candidate/1152/clear-cold.png")
        with self.assertRaisesRegex(ValueError, "precipitation draw is empty"):
            check_run(Evidence(self.folder), "candidate/1152/", True, 1152, 2)

    def test_capture_schema_must_match_the_producer(self) -> None:
        with self.assertRaisesRegex(ValueError, "capture schema differs from producer"):
            check_run(Evidence(self.folder), "candidate/1152/", True, 1152, 2)

    def test_resume_cannot_accumulate_wall_time(self) -> None:
        """Сохранённая PNG не позволяет объявить скачок фазы после меню корректным."""
        document = self.candidate()
        for phase in ("before", "after"):
            document["frames"]["rain-resume"][phase]["phase"] = 12.06
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "resume accumulated wall-time debt"):
            verify(self.folder)

    def test_viewport_cannot_receive_neighbours_clock(self) -> None:
        """Реальным раздельным PNG подставляет чужую фазу; reader проверяет оба контракта."""
        document = self.candidate()
        for phase in ("before", "after"):
            document["twins"]["0"][0][phase]["phase"] = 0.04
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "viewport clock leaked"):
            verify(self.folder)

    def test_native_viewport_owners_are_distinct(self) -> None:
        """Одинаковые владельцы не проходят даже при различных кадрах и верных фазах."""
        document = self.candidate()
        for phase in ("before", "after"):
            document["twins"]["0"][0][phase]["owner"] = document["twins"]["0"][1][phase]["owner"]
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "viewport owners are shared"):
            verify(self.folder)

    def test_draw_cannot_change_snapshot(self) -> None:
        """Добавляет поле только в after-save; checksum пересчитан, но draw остаётся грязным."""
        document = self.candidate()
        document["frames"]["rain-pause-a"]["after"]["save"]["unexpected_draw_field"] = 1
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "draw mutated"):
            verify(self.folder)

    def test_declared_window_matches_actual_contract(self) -> None:
        """Ложное физическое разрешение не заменяет размер снятого viewport."""
        document = self.candidate()
        document["window"] = [1920, 1080]
        self.write_document("candidate/1152/capture.json", document)
        with self.assertRaisesRegex(ValueError, "physical window differs"):
            verify(self.folder)

    def test_zip_parent_path_is_rejected(self) -> None:
        """Настоящая вредная запись не может выйти из собственной временной папки."""
        archive = self.root / "parent.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("../escape.json", "{}")
        with self.assertRaisesRegex(ValueError, "unsafe archive path"):
            with unpack(archive):
                self.fail("unsafe ZIP was accepted")

    def test_zip_symlink_is_rejected(self) -> None:
        """Symlink из ZIP не превращается в доступ к данным за пределами evidence."""
        archive = self.root / "symlink.zip"
        entry = zipfile.ZipInfo("linked")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr(entry, "/outside")
        with self.assertRaisesRegex(ValueError, "symlink or special"):
            with unpack(archive):
                self.fail("symlink ZIP was accepted")

    def test_zip_duplicate_is_rejected(self) -> None:
        """Дубликат manifest не позволяет выбрать другой source после проверки."""
        archive = self.root / "duplicate.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("source.json", "{}")
                bundle.writestr("source.json", "{}")
        with self.assertRaisesRegex(ValueError, "duplicate archive entry"):
            with unpack(archive):
                self.fail("duplicate ZIP was accepted")


class RainfallSnapshotsTests(unittest.TestCase):
    """Минимальный комплект из синтетических PNG и журналов для штатного reader."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="rainfall-reader-")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.profiles: dict[str, str] = {}
        for serial, (role, keys) in enumerate(
            (("baseline", snapshots.COMMON), ("candidate", snapshots.CANDIDATE)), start=1
        ):
            (self.folder / role).mkdir()
            self.write_probe(role, "import-profile", serial * 3)
            self.write_launch(role, "import", ["--headless", "--editor", "--quit"], "")
            for offset, width in enumerate(snapshots.WIDTHS, start=1):
                name = self.write_probe(role, f"{width}-profile", serial * 3 + offset)
                self.profiles[f"{role}/{width}"] = name
                target = PurePosixPath(f"/fixture/output/{role}/{width}")
                self.write_launch(
                    role,
                    str(width),
                    receipts.static_arguments(target, width, role, name),
                    f"RAIN STREAKS SNAPSHOTS: {len(keys)} frames; 0 failures",
                )
                self.write_capture(role, width, keys, name)

    def write_launch(self, role: str, label: str, args: list[str], log: str) -> None:
        target = self.folder / role
        write(
            target / f"{label}.launch.json",
            {
                "command": ["/fixture/Godot", "--path", f"/fixture/projects/{role}", *args],
                "complete": True,
                "exit_code": 0,
            },
        )
        (target / f"{label}.txt").write_text(receipts.ENGINE_BANNER + "\n" + log + "\n")

    def write_probe(self, role: str, label: str, serial: int) -> str:
        name = f"Codex-VWEATHER-002-{serial:032x}"
        self.write_launch(
            role,
            label,
            ["--headless", "--script", f"res://{receipts.PROBE}", "--", name],
            "/fixture/userdata/" + name,
        )
        return name

    def write_capture(self, role: str, width: int, keys: set[str], profile: str) -> None:
        target = self.folder / role / str(width)
        target.mkdir()
        size = (width, width * 9 // 16)
        pngs = []
        for rgb in ((0, 0, 0), (48, 80, 120)):
            with Image.new("RGBA", size, (*rgb, 255)) as image, BytesIO() as stream:
                image.save(stream, format="PNG")
                pngs.append((stream.getvalue(), c.digest(image.tobytes())))
        frames = {}
        for key in keys:
            player, minutes, day, mode = snapshots.capture_fixture(key)
            state = {
                "reduced": mode == "reduced",
                "player": player,
                "save": {"minutes": minutes, "day": day},
                "paused": False,
                "owner": role,
                "phase": 1.83,
                "zoom": 1.2,
                "world": "overworld",
                "camera": [840.0, 420.0],
                "weather": "storm" if day == 6 else "rain",
            }
            png, readback = pngs[int(key == "weather-only-standard")]
            image_name = key + ".png"
            (target / image_name).write_bytes(png)
            frames[key] = {
                "image": image_name,
                "readback_rgba_sha256": readback,
                "mode": mode,
                "before": state,
                "after": state,
                "draws": 1,
                "window": size,
                "framebuffer": size,
                "logical_viewport": [1152, 648],
            }
        write(
            target / "capture.json",
            {
                "task": "VWEATHER-002",
                "pass": "static-comparison",
                "schema": 2,
                "variant": role,
                "profile": profile,
                "display": "X11",
                "errors": [],
                "frames": frames,
                "engine": snapshots.ENGINE,
                "renderer": "gl_compatibility",
                "adapter": "llvmpipe (fixture)",
            },
        )

    def verify_matrix(self) -> None:
        """Перехеширует изменённый комплект, оставляя проверки самих кадров и логов настоящими."""
        source = self.folder / "source.json"
        provenance = {"task": "VWEATHER-002", "pass": "static-comparison"}
        write(
            source,
            {
                **provenance,
                "complete": True,
                "motion": False,
                "profiles": self.profiles,
                "hashes": {
                    file.relative_to(self.folder).as_posix(): c.digest(file.read_bytes())
                    for file in self.folder.rglob("*")
                    if file.is_file() and file != source
                },
            },
        )
        with patch.object(snapshots, "source", return_value=provenance):
            snapshots.verify(self.folder, "synthetic-base", "synthetic-head")

    def test_valid_static_matrix(self) -> None:
        self.verify_matrix()

    def test_missing_camera_is_rejected(self) -> None:
        target = self.folder / "candidate/1152/capture.json"
        capture = snapshots.read(target)
        frame = capture["frames"]["water-dusk-storm-standard"]
        del frame["before"]["camera"], frame["after"]["camera"]
        write(target, capture)
        with self.assertRaisesRegex(ValueError, "missing or invalid camera"):
            self.verify_matrix()

    def test_missing_native_log_is_rejected(self) -> None:
        (self.folder / "candidate/1152.txt").unlink()
        with self.assertRaisesRegex(ValueError, "missing launch/profile evidence: candidate/1152"):
            self.verify_matrix()

    def test_one_pixel_logical_viewport_is_rejected(self) -> None:
        target = self.folder / "candidate/1152/capture.json"
        capture = snapshots.read(target)
        capture["frames"]["water-dusk-storm-standard"]["logical_viewport"] = [1, 1]
        write(target, capture)
        with self.assertRaisesRegex(ValueError, "wrong logical viewport"):
            self.verify_matrix()


class RainfallTimedClockTests(unittest.TestCase):
    def test_campaign_time_distinguishes_rain_day_and_clock_drift(self) -> None:
        route = {"route_start": [480, 270], "route_targets": [[800, 270]] * 16}
        data = {"seconds": 1, "tick_count": 60, "checkpoints": [], "route_start_end": 0}
        trajectory: list[tuple[float, ...]] = [
            (tick, 0, 480 + tick, 270, tick, 0, 3540 + tick / 60) for tick in range(1, 61)
        ]
        performance.check_timed_trajectory(trajectory, data, route)

        another_day = [(*row[:-1], row[-1] - 2880) for row in trajectory]
        drift = trajectory.copy()
        drift[29] = (*drift[29][:-1], drift[29][-1] + 0.1)
        for name, rows in (("another day", another_day), ("mid-route drift", drift)):
            with self.subTest(control=name):
                with self.assertRaisesRegex(ValueError, "world time stopped or drifted"):
                    performance.check_timed_trajectory(rows, data, route)


if __name__ == "__main__":
    unittest.main()
