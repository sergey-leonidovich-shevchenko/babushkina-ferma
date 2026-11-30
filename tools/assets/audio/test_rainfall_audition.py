"""Регрессии подмены опубликованных записей и недостоверного FLAC STREAMINFO."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.assets.audio.rainfall import write_json
from tools.assets.audio.rainfall_audition import verify_audition
from tools.assets.audio.rainfall_verify import verify

PACKAGE = Path(__file__).resolve().parents[3] / "docs/audio/rain-01"


class AuditionTests(unittest.TestCase):
    """Проверяет реальные опубликованные байты; успешный decode не означает прослушивания."""

    def copy(self, parent: str) -> Path:
        """Копирует только контрольные записи и поставочные петли, не меняя исходные файлы."""
        target = Path(parent) / "packet"
        shutil.copytree(PACKAGE / "review", target / "review")
        shutil.copytree(PACKAGE / "integration", target / "integration")
        return target

    def test_short_mix_with_original_manifest_is_rejected(self) -> None:
        """Повторяет review: вместо 600 с опубликованы 216 с, паспорт прежний."""
        with tempfile.TemporaryDirectory() as temporary:
            target = self.copy(temporary)
            shutil.copyfile(
                target / "review/rain_open_light_three_joins.flac",
                target / "review/control_mix_10min.flac",
            )
            with self.assertRaisesRegex(ValueError, "Recording SHA/bytes"):
                verify_audition(target)

    def test_forged_header_and_rehash_do_not_hide_actual_pcm_length(self) -> None:
        """Даже header600 и новая SHA не превращают декодированные 216 с в 600 с."""
        with tempfile.TemporaryDirectory() as temporary:
            target = self.copy(temporary)
            path = target / "review/control_mix_10min.flac"
            raw = bytearray((target / "review/rain_open_light_three_joins.flac").read_bytes())
            packed = int.from_bytes(raw[18:26], "big")
            raw[18:26] = ((packed & ~((1 << 36) - 1)) | (600 * 48000)).to_bytes(8, "big")
            path.write_bytes(raw)
            manifest = json.loads((target / "review/review_manifest.json").read_text())
            entry = next(item for item in manifest["records"] if item["path"] == path.name)
            entry.update(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
            write_json(target / "review/review_manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "Actual decoded PCM frames"):
                verify_audition(target)

    def test_actual_pcm_hash_is_compared_after_decode(self) -> None:
        """Правильные файл, длина и header не скрывают неверный паспорт PCM."""
        with tempfile.TemporaryDirectory() as temporary:
            target = self.copy(temporary)
            manifest = json.loads((target / "review/review_manifest.json").read_text())
            entry = next(
                item for item in manifest["records"] if item["path"] == "control_mix_10min.flac"
            )
            entry["pcm_sha256"] = "0" * 64
            write_json(target / "review/review_manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "Actual decoded PCM SHA"):
                verify_audition(target)

    def test_missing_recording_and_required_review_are_rejected(self) -> None:
        """Опубликованный пакет обязан содержать все пять имён и обязательный review."""
        with tempfile.TemporaryDirectory() as temporary:
            target = self.copy(temporary)
            (target / "review/preview.wav").unlink()
            with self.assertRaisesRegex(ValueError, "exactly five"):
                verify_audition(target)
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "packet"
            shutil.copytree(
                PACKAGE, target, ignore=shutil.ignore_patterns("review", "verification")
            )
            with self.assertRaises(FileNotFoundError):
                verify(target, require_review=True)


if __name__ == "__main__":
    unittest.main()
