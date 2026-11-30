"""Адресные отказы экспорта и порчи настоящего пакета RAIN-01."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tools.assets.audio.rainfall import build, write_json
from tools.assets.audio.rainfall_pcm import measure, read_pcm, write_pcm
from tools.assets.audio.rainfall_review import controls
from tools.assets.audio.rainfall_verify import verify

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "docs/audio/rain-01"


class RainfallTests(unittest.TestCase):
    """Проверяет сохранённые WAV, не выдавая численные проверки за слуховую приёмку."""

    def test_delivered_packet(self) -> None:
        """Проверяет все реальные мастера, производные, встроенные маркеры и паспорта."""
        result = verify(PACKAGE, require_review=True)
        self.assertEqual(result["files_checked"], 20)
        self.assertEqual(result["audition"]["recordings_checked"], 5)

    def test_swapped_ids_are_rejected_before_review_output(self) -> None:
        """Тихая петля не может выбирать сильный дождь по подменённому id в паспорте."""
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "packet"
            shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("review", "verification"))
            manifest = json.loads((copy / "manifest.json").read_text())
            swapped = {"rain_open_light": "rain_open_heavy", "rain_open_heavy": "rain_open_light"}
            for entry in manifest["files"]:
                entry["id"] = swapped.get(entry["id"], entry["id"])
            write_json(copy / "manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "Canonical id/kind"):
                verify(copy)
            output = Path(temporary) / "review"
            with self.assertRaisesRegex(ValueError, "Canonical id/kind"):
                controls(copy, output, ROOT, Path("/missing/ffmpeg"))
            self.assertFalse(output.exists())

    def test_nonzero_one_shot_edges_are_not_hidden_by_tail_rms(self) -> None:
        """Переподписанный одиночный отсчёт отклоняется на обоих краях и во втором канале."""
        for name, frame, channel in (
            ("rain_drip_01", 0, 0),
            ("rain_drip_01", -1, 0),
            ("thunder_far_01", -1, 1),
        ):
            with (
                self.subTest(name=name, frame=frame, channel=channel),
                tempfile.TemporaryDirectory() as temporary,
            ):
                copy = Path(temporary) / "packet"
                shutil.copytree(
                    PACKAGE, copy, ignore=shutil.ignore_patterns("review", "verification")
                )
                manifest = json.loads((copy / "manifest.json").read_text())
                master = copy / "masters" / f"{name}.wav"
                samples, _, _ = read_pcm(master)
                samples[frame, channel] = 0.05
                master.unlink()
                write_pcm(master, samples, 24)
                samples, _, _ = read_pcm(master)
                derived = copy / "integration" / f"{name}.wav"
                derived.unlink()
                write_pcm(derived, samples, 16)
                for entry in manifest["files"]:
                    if entry["id"] == name:
                        entry.update(measure(copy / entry["path"], False))
                        self.assertLess(entry["tail_100ms_rms_dbfs"], -60)
                write_json(copy / "manifest.json", manifest)
                with self.assertRaisesRegex(ValueError, "Nonzero one-shot edge"):
                    verify(copy)

    def test_export_rejects_overwrite_clipping_and_invalid_data(self) -> None:
        """Сохраняет прежний файл после повторного экспорта и отклоняет опасные отсчёты."""
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "sound.wav"
            write_pcm(target, np.zeros((480, 2)), 24)
            before = hashlib.sha256(target.read_bytes()).hexdigest()
            with self.assertRaises(FileExistsError):
                write_pcm(target, np.zeros((480, 2)), 24)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), before)
            for invalid in (np.ones(480), np.full(480, np.nan)):
                with self.assertRaises(ValueError):
                    write_pcm(Path(temporary) / "bad.wav", invalid, 16)
                self.assertFalse((Path(temporary) / "bad.wav").exists())

    def test_producer_refuses_existing_and_internal_targets(self) -> None:
        """Не позволяет генератору затереть пакет или записать его внутрь checkout."""
        with self.assertRaises(FileExistsError):
            build(Path(tempfile.gettempdir()))
        target = ROOT / "assets/game/audio/rain-01-test-must-not-exist"
        with self.assertRaises(ValueError):
            build(target)
        self.assertFalse(target.exists())

    def test_changed_pcm_is_rejected_even_with_updated_measurements(self) -> None:
        """Отвергает новую подпись порчи: PCM16 обязан происходить из настоящего PCM24."""
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "packet"
            shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("review"))
            manifest = json.loads((copy / "manifest.json").read_text())
            entry = next(
                x for x in manifest["files"] if x["path"] == "integration/rain_drip_01.wav"
            )
            path = copy / entry["path"]
            samples, _, _ = read_pcm(path)
            samples[200, 0] += 1 / 32768
            path.unlink()
            write_pcm(path, samples, 16)
            entry.update(measure(path, False))
            write_json(copy / "manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "not derived directly"):
                verify(copy)

    def test_changed_loop_markers_are_not_hidden_by_rehash(self) -> None:
        """Проверяет реальный smpl-чанк, даже если подпись повреждённого WAV обновили."""
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "packet"
            shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("review"))
            manifest = json.loads((copy / "manifest.json").read_text())
            entry = next(
                x for x in manifest["files"] if x["path"] == "integration/rain_open_light.wav"
            )
            path = copy / entry["path"]
            raw = bytearray(path.read_bytes())
            raw[-12:-8] = (1234).to_bytes(4, "little")
            path.write_bytes(raw)
            entry.update(measure(path, True))
            write_json(copy / "manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "embedded loop markers"):
                verify(copy)


if __name__ == "__main__":
    unittest.main()
