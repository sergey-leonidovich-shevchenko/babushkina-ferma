"""Проверяет пять опубликованных записей RAIN-01, включая реально декодированный PCM."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path
from typing import Any

from tools.assets.audio.rainfall_dsp import RATE

RECORD_FRAMES = {
    **{
        f"{name}_three_joins.flac": 216 * RATE
        for name in ("rain_open_light", "rain_open_heavy", "rain_sheltered")
    },
    "preview.wav": 36 * RATE,
    "control_mix_10min.flac": 600 * RATE,
}


def digest(path: Path) -> str:
    """Хеширует настоящие сохранённые байты, не полагаясь на имя или metadata."""
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def decoded_pcm(path: Path, frames: int, ffmpeg: Path) -> tuple[bytes, tuple[int, int, int, int]]:
    """Читает исходный формат и декодирует без resample/downmix; длина сверяется отдельно."""
    if path.suffix == ".wav":
        with wave.open(str(path), "rb") as source:
            shape = (
                source.getframerate(),
                source.getnchannels(),
                source.getsampwidth() * 8,
                source.getnframes(),
            )
            raw = source.readframes(source.getnframes())
        return raw, shape
    with path.open("rb") as stream:
        header = stream.read(42)
    if len(header) != 42 or header[:4] != b"fLaC" or header[4] & 127 or header[5:8] != b"\0\0\x22":
        raise ValueError(f"Missing FLAC STREAMINFO: {path.name}")
    info = int.from_bytes(header[18:26], "big")
    shape = (info >> 44, ((info >> 41) & 7) + 1, ((info >> 36) & 31) + 1, info & ((1 << 36) - 1))
    if shape != (RATE, 2, 16, frames):
        raise ValueError(f"Wrong source format/frames: {path.name}")
    # Лимит на секунду больше контракта ограничивает повреждённый поток, не пряча лишние кадры.
    try:
        raw = subprocess.run(
            [
                str(ffmpeg),
                "-v",
                "error",
                "-nostdin",
                "-xerror",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-t",
                str(frames / RATE + 1),
                "-c:a",
                "pcm_s16le",
                "-f",
                "s16le",
                "-",
            ],
            check=True,
            capture_output=True,
            timeout=120,
        ).stdout
    except (subprocess.SubprocessError, OSError) as error:
        raise ValueError(f"Cannot decode {path.name}: {error}") from error
    return raw, shape


def verify_audition(package: Path, ffmpeg: Path | None = None) -> dict[str, Any]:
    """Сверяет имена, SHA, формат, кадры, PCM и три настоящих стыка; слух остаётся pending."""
    if ffmpeg is None:
        import imageio_ffmpeg  # type: ignore[import-untyped]

        ffmpeg = Path(imageio_ffmpeg.get_ffmpeg_exe())
    folder = package / "review"
    manifest = json.loads((folder / "review_manifest.json").read_text())
    records = manifest["records"]
    names = [item["path"] for item in records]
    actual = {path.name for path in folder.iterdir() if path.suffix in {".wav", ".flac"}}
    if len(names) != 5 or set(names) != set(RECORD_FRAMES) or actual != set(RECORD_FRAMES):
        raise ValueError("Expected exactly five canonical audition recordings")
    checked = []
    for item in records:
        name = item["path"]
        path = folder / name
        frames = RECORD_FRAMES[name]
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or linked recording: {name}")
        if item["sha256"] != digest(path) or item["bytes"] != path.stat().st_size:
            raise ValueError(f"Recording SHA/bytes differs: {name}")
        shape = tuple(item[key] for key in ("sample_rate", "channels", "bits", "frames"))
        if shape != (RATE, 2, 16, frames):
            raise ValueError(f"Wrong declared format/frames: {name}")
        raw, source_shape = decoded_pcm(path, frames, ffmpeg)
        if source_shape != shape or len(raw) != frames * 4:
            raise ValueError(f"Actual decoded PCM frames differs: {name}")
        pcm_sha = hashlib.sha256(raw).hexdigest()
        if path.suffix == ".flac" and pcm_sha != item["pcm_sha256"]:
            raise ValueError(f"Actual decoded PCM SHA differs: {name}")
        if name.endswith("_three_joins.flac"):
            sound = name.removesuffix("_three_joins.flac")
            with wave.open(str(package / "integration" / f"{sound}.wav"), "rb") as source:
                loop = source.readframes(source.getnframes())
            expected = hashlib.sha256()
            for _ in range(4):
                expected.update(loop)
            if expected.hexdigest() != pcm_sha or item["join_samples"] != [
                54 * RATE * i for i in (1, 2, 3)
            ]:
                raise ValueError(f"Actual four-loop PCM or join markers differs: {name}")
        checked.append(
            {
                "path": name,
                "actual_frames": len(raw) // 4,
                "seconds": frames / RATE,
                "pcm_sha256": pcm_sha,
                "source_format": source_shape,
            }
        )
    return {"recordings_checked": len(checked), "records": checked, "listening_performed": False}


def main() -> None:
    """Проверяет опубликованный комплект отдельно от producer и не меняет его байты."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify_audition(args.package, args.ffmpeg), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
