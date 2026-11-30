"""Чтение, точный PCM-экспорт и измерения пакета RAIN-01, без lossy-кодека."""

from __future__ import annotations

import hashlib
import math
import struct
import wave
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from tools.assets.audio.rainfall_dsp import RATE, Audio


def read_pcm(path: Path) -> tuple[Audio, int, int]:
    """Читает настоящие PCM16/24 и возвращает нормированные отсчёты и формат."""
    with wave.open(str(path), "rb") as source:
        width, channels, rate = source.getsampwidth(), source.getnchannels(), source.getframerate()
        raw = source.readframes(source.getnframes())
        if source.getcomptype() != "NONE" or width not in (2, 3):
            raise ValueError(f"Unsupported PCM: {path}")
    if width == 2:
        values = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768
    else:
        octets = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        integers = octets[:, 0] | (octets[:, 1] << 8) | (octets[:, 2] << 16)
        integers = (integers ^ 0x800000) - 0x800000
        values = integers.astype(np.float64) / 8388608
    return values.reshape(-1, channels), rate, width * 8


def write_pcm(path: Path, signal: NDArray[np.floating[Any]], bits: int, loop: bool = False) -> None:
    """Пишет PCM и smpl-маркеры; отказывается перезаписывать файл или экспортировать клиппинг."""
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    if bits not in (16, 24) or not np.isfinite(signal).all():
        raise ValueError("Invalid PCM request")
    if float(np.max(np.abs(signal))) >= 1:
        raise ValueError("Clipping before PCM export")
    data = signal[:, None] if signal.ndim == 1 else signal
    channels = data.shape[1]
    scale = 2 ** (bits - 1)
    integers = np.clip(np.rint(data * scale), -scale, scale - 1).astype(np.int32)
    if bits == 16:
        raw = integers.astype("<i2").tobytes()
    else:
        flat = integers.ravel()
        octets = np.empty((len(flat), 3), dtype=np.uint8)
        for offset in range(3):
            octets[:, offset] = (flat >> (8 * offset)) & 255
        raw = octets.tobytes()
    alignment = channels * bits // 8
    fmt = struct.pack("<HHIIHH", 1, channels, RATE, RATE * alignment, alignment, bits)
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt
    chunks += b"data" + struct.pack("<I", len(raw)) + raw + b"\0" * (len(raw) % 2)
    if loop:
        markers = struct.pack(
            "<15I", 0, 0, round(1e9 / RATE), 60, 0, 0, 0, 1, 0, 0, 0, 0, len(data) - 1, 0, 0
        )
        chunks += b"smpl" + struct.pack("<I", len(markers)) + markers
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as destination:
        destination.write(b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks)


def db(value: float) -> float:
    """Представляет амплитудное измерение в dBFS с конечным порогом для тишины."""
    return round(20 * math.log10(max(value, 1e-12)), 6)


def measure(path: Path, loop: bool) -> dict[str, Any]:
    """Измеряет поставленные байты, включая DC, стык и хвост; не оценивает приятность на слух."""
    data, rate, bits = read_pcm(path)
    differences = np.diff(data, axis=0)
    seam = float(np.max(np.abs(data[0] - data[-1])))
    return {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "bytes": path.stat().st_size,
        "frames": len(data),
        "seconds": len(data) / rate,
        "sample_rate": rate,
        "channels": data.shape[1],
        "bits": bits,
        "sample_peak_dbfs": db(float(np.max(np.abs(data)))),
        "rms_dbfs": db(float(np.sqrt(np.mean(data * data)))),
        "dc_absolute_max": float(np.max(np.abs(np.mean(data, axis=0)))),
        "clipped_samples": int(np.sum(np.abs(data) >= 1 - 1 / (2 ** (bits - 1)))),
        "maximum_adjacent_step": float(np.max(np.abs(differences))),
        "boundary_step": seam,
        "tail_100ms_rms_dbfs": db(float(np.sqrt(np.mean(data[-rate // 10 :] ** 2)))),
        "loop_start_sample": 0 if loop else None,
        "loop_end_sample_exclusive": len(data) if loop else None,
        "wav_smpl_end_inclusive": len(data) - 1 if loop else None,
    }
