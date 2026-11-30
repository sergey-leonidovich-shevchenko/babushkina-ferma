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
from tools.assets.audio.rainfall_verify import verify

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "docs/audio/rain-01"


class RainfallTests(unittest.TestCase):
    """Проверяет сохранённые WAV, не выдавая численные проверки за слуховую приёмку."""

    def test_delivered_packet(self) -> None:
        """Проверяет все реальные мастера, производные, встроенные маркеры и паспорта."""
        self.assertEqual(verify(PACKAGE)["files_checked"], 20)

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
