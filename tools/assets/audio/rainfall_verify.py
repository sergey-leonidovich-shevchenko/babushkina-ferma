"""Проверяет реальный пакет RAIN-01 и прямое происхождение PCM16 из мастеров."""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

from tools.assets.audio.rainfall import NAMES, SOUND_KINDS
from tools.assets.audio.rainfall_audition import verify_audition
from tools.assets.audio.rainfall_pcm import measure, read_pcm


def wave_loop(path: Path) -> tuple[int, int] | None:
    """Читает настоящие smpl-маркеры RIFF; JSON не подменяет содержимое WAV."""
    raw = path.read_bytes()
    position = 12
    while position + 8 <= len(raw):
        kind, size = struct.unpack_from("<4sI", raw, position)
        begin = position + 8
        if begin + size > len(raw):
            raise ValueError(f"Truncated RIFF: {path}")
        if kind == b"smpl":
            if size != 60:
                raise ValueError(f"Unexpected smpl: {path}")
            values = struct.unpack_from("<15I", raw, begin)
            if values[7] != 1 or values[10] != 0:
                raise ValueError(f"Invalid loop: {path}")
            return values[11], values[12] + 1
        position = begin + size + size % 2
    return None


def verify(
    package: Path, *, require_review: bool = False, ffmpeg: Path | None = None
) -> dict[str, Any]:
    """Сверяет инвентарь, хеши, формат, уровень, края, петли и квантование настоящих файлов."""
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    expected = {f"{folder}/{name}.wav" for folder in ("masters", "integration") for name in NAMES}
    errors: list[str] = []
    entries = manifest.get("files", [])
    paths = [entry["path"] for entry in entries]
    if set(paths) != expected or len(paths) != len(expected):
        errors.append("Expected exactly ten masters and ten integration WAVs")
    actual = {
        p.relative_to(package).as_posix()
        for folder in ("masters", "integration")
        for p in (package / folder).glob("*.wav")
    }
    if actual != expected:
        errors.append("Actual WAV inventory differs from the contract")
    if manifest.get("third_party_audio") != [] or manifest.get("license") != "CC0-1.0":
        errors.append("Missing original-audio provenance or license")
    for entry in entries:
        relative = Path(entry["path"])
        if relative.is_absolute() or ".." in relative.parts or relative.as_posix() not in expected:
            errors.append(f"Unsafe/unexpected path: {relative}")
            continue
        path = package / relative
        if not path.is_file() or path.is_symlink():
            errors.append(f"Missing or linked file: {relative}")
            continue
        name = relative.stem
        kind = SOUND_KINDS[name]
        if entry.get("id") != name or entry.get("kind") != kind:
            errors.append(f"Canonical id/kind differs from path: {relative}")
        loop = kind == "loop"
        measurement = measure(path, loop)
        for key, value in measurement.items():
            if entry.get(key) != value:
                errors.append(f"Changed {key}: {relative}")
        bits = 24 if relative.parts[0] == "masters" else 16
        if measurement["sample_rate"] != 48000 or measurement["bits"] != bits:
            errors.append(f"Wrong PCM format: {relative}")
        if measurement["clipped_samples"] or measurement["sample_peak_dbfs"] > -3:
            errors.append(f"Insufficient headroom: {relative}")
        if measurement["dc_absolute_max"] > 2e-5:
            errors.append(f"DC offset: {relative}")
        seconds = measurement["seconds"]
        if measurement["channels"] != (1 if name.startswith("rain_drip") else 2):
            errors.append(f"Wrong canonical channels: {relative}")
        if loop:
            if not 45 <= seconds <= 60 or measurement["channels"] != 2:
                errors.append(f"Wrong loop shape: {relative}")
            if not -26.05 <= measurement["rms_dbfs"] <= -22:
                errors.append(f"Loop outside preparation RMS target: {relative}")
            if wave_loop(path) != (0, measurement["frames"]):
                errors.append(f"Incorrect embedded loop markers: {relative}")
            if measurement["boundary_step"] > measurement["maximum_adjacent_step"] * 1.1:
                errors.append(f"Boundary exceeds ordinary adjacent steps: {relative}")
        else:
            is_drip = name.startswith("rain_drip")
            low, high = (0.2, 0.8) if is_drip else (4, 8)
            if not low <= seconds <= high or (is_drip and measurement["channels"] != 1):
                errors.append(f"Wrong one-shot shape: {relative}")
            if wave_loop(path) is not None or measurement["tail_100ms_rms_dbfs"] > -60:
                errors.append(f"Looped or abruptly cut one-shot: {relative}")
            samples, _, _ = read_pcm(path)
            if np.any(samples[[0, -1]] != 0):
                errors.append(f"Nonzero one-shot edge: {relative}")
    for name in NAMES:
        master, _, _ = read_pcm(package / "masters" / f"{name}.wav")
        derived, _, _ = read_pcm(package / "integration" / f"{name}.wav")
        expected_pcm = np.clip(np.rint(master * 32768), -32768, 32767).astype("<i2")
        actual_pcm = np.rint(derived * 32768).astype("<i2")
        if not np.array_equal(expected_pcm, actual_pcm):
            errors.append(f"PCM16 was not derived directly from PCM24: {name}")
    result = {
        "schema": 1,
        "task": "RAIN-01",
        "files_checked": len(entries),
        "errors": errors,
        "listening_performed": False,
    }
    if errors:
        raise ValueError(json.dumps(result, ensure_ascii=False, indent=2))
    if require_review or (package / "review").exists():
        result["audition"] = verify_audition(package, ffmpeg)
    return result


def main() -> None:
    """Запускает проверку без исправления файлов или пересохранения их паспортов."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--require-review", action="store_true")
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            verify(args.package, require_review=args.require_review, ffmpeg=args.ffmpeg),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
