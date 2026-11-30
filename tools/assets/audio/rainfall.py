"""Создаёт самостоятельный пакет RAIN-01 в новом внешнем каталоге, без подключения к игре."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from pathlib import Path
from typing import Any

import numpy as np

from tools.assets.audio import rainfall_dsp as dsp
from tools.assets.audio.rainfall_pcm import measure, read_pcm, write_pcm

BASE = "0ccafadffd24f987577d9dd759830f1bd139f9e0"
NAMES = (
    ("rain_open_light", "rain_open_heavy", "rain_sheltered")
    + tuple(f"rain_drip_{i:02d}" for i in range(1, 5))
    + tuple(f"thunder_far_{i:02d}" for i in range(1, 4))
)
SOUND_KINDS = {name: "loop" if name in NAMES[:3] else "one_shot" for name in NAMES}


def write_json(path: Path, value: Any) -> None:
    """Сохраняет читаемые метаданные нового пакета без изменения старых файлов."""
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build(output: Path) -> dict[str, Any]:
    """Генерирует десять оригиналов и их прямые PCM16-производные с точными паспортами."""
    output = output.absolute()
    if output.resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        raise ValueError("Generate outside the source checkout; review before copying the packet")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output must be new: {output}")
    output.mkdir(parents=True)
    sources = {}
    for name in ("rainfall.py", "rainfall_dsp.py", "rainfall_pcm.py"):
        p = Path(__file__).with_name(name)
        sources[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    manifest: dict[str, Any] = {
        "schema": 1,
        "task": "RAIN-01",
        "base_commit": BASE,
        "author": "Music Agent for Babushkina ferma",
        "license": "CC0-1.0",
        "third_party_audio": [],
        "provenance": "Original offline procedural synthesis; no recordings, samples or trained audio model used.",
        "seed": dsp.SEED,
        "numpy": np.__version__,
        "python": platform.python_version(),
        "generator_sha256": sources,
        "scope": "Standalone audio package; RAIN-02 integration is not implemented.",
        "listening": {
            "status": "pending",
            "ten_minute_mix": "pending",
            "three_joins_per_loop": "pending",
        },
        "files": [],
    }
    for name in NAMES:
        loop = SOUND_KINDS[name] == "loop"
        if loop:
            data = dsp.rain(
                name.removeprefix("rain_open_") if name != "rain_sheltered" else "sheltered"
            )
        elif name.startswith("rain_drip"):
            data = dsp.drip(int(name[-2:]) - 1)
        else:
            data = dsp.thunder(int(name[-2:]) - 1)
        master = output / "masters" / f"{name}.wav"
        write_pcm(master, data, 24, loop)
        # Производная читается из фактического PCM24, а не из несохранённого float-буфера.
        quantized, _, _ = read_pcm(master)
        integration = output / "integration" / f"{name}.wav"
        write_pcm(integration, quantized, 16, loop)
        for path in (master, integration):
            entry = {
                "id": name,
                "path": path.relative_to(output).as_posix(),
                "kind": "loop" if loop else "one_shot",
            }
            entry.update(measure(path, loop))
            manifest["files"].append(entry)
        print(f"Created {name}", flush=True)
    write_json(output / "manifest.json", manifest)
    return manifest


def main() -> None:
    """Запускает настоящий producer с явным новым каталогом назначения."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.output)


if __name__ == "__main__":
    main()
