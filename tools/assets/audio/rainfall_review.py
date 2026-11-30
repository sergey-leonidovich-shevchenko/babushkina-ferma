"""Готовит действительные записи трёх стыков и десятиминутного микса для прослушивания."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from tools.assets.audio.rainfall import BASE, write_json
from tools.assets.audio.rainfall_dsp import RATE, Audio
from tools.assets.audio.rainfall_pcm import db, read_pcm, write_pcm
from tools.assets.audio.rainfall_verify import verify
from tools.common.history import read_git_blob

AUDIT_SHA = "cf3b7d6bcb3dfc843b23e9c55139e95c0b17c74dc4c331f147721f848e8b3bf5"


def retain_flac(path: Path, ffmpeg: Path) -> dict[str, Any]:
    """Хранит контрольную запись без потерь и подтверждает равенство декодированных PCM-байтов."""
    target = path.with_suffix(".flac")
    subprocess.run(
        [
            str(ffmpeg),
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-i",
            str(path),
            "-threads",
            "1",
            "-c:a",
            "flac",
            "-compression_level",
            "8",
            str(target),
        ],
        check=True,
    )
    restored = subprocess.run(
        [
            str(ffmpeg),
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(target),
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout
    data, _, _ = read_pcm(path)
    original = np.rint(data * 32768).astype("<i2").tobytes()
    if restored != original:
        raise ValueError(f"FLAC roundtrip differs: {target}")
    receipt = {
        "path": target.name,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "bytes": target.stat().st_size,
        "frames": len(data),
        "sample_rate": RATE,
        "channels": data.shape[1],
        "bits": 16,
        "pcm_sha256": hashlib.sha256(original).hexdigest(),
        "lossless_roundtrip_verified": True,
    }
    receipt["sample_peak_dbfs"] = db(float(np.max(np.abs(data))))
    receipt["rms_dbfs"] = db(float(np.sqrt(np.mean(data * data))))
    path.unlink()  # Только собственный новый промежуточный WAV после побайтовой проверки.
    return receipt


def reference(root: Path, name: str) -> tuple[Audio, str]:
    """Берёт принятый звук из закреплённого Git, без чтения изменённой игры и её настроек."""
    relative = f"assets/game/audio/{name}.wav"
    audit = json.loads(
        read_git_blob(root, "docs/reports/audio_quality_audit.json", BASE, AUDIT_SHA)
    )
    pins = {entry["path"]: entry["sha256"] for entry in audit["files"]}
    raw = read_git_blob(root, relative, BASE, pins[relative])
    # Разбор BytesIO сохраняет исходник; временный файл не требуется.
    import io
    import wave

    with wave.open(io.BytesIO(raw), "rb") as source:
        if source.getsampwidth() != 2 or source.getframerate() != 24000:
            raise ValueError(f"Unexpected accepted reference: {name}")
        data = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
        data = data.astype(np.float64).reshape(-1, source.getnchannels()) / 32768
    # Круговая sinc-интерполяция 24→48 кГц, без lossy-кодека и нового исходника.
    expanded = np.fft.irfft(np.fft.rfft(data, axis=0), n=len(data) * 2, axis=0) * 2
    if expanded.shape[1] == 1:
        expanded = np.repeat(expanded, 2, axis=1)
    return expanded, hashlib.sha256(raw).hexdigest()


def controls(package: Path, output: Path, root: Path, ffmpeg: Path) -> None:
    """Рендерит полный контрольный маршрут; его уровни являются предложением для RAIN-02."""
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError("Review output must be outside the source checkout")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    # Паспорт не может переназначить тихому дождю чужой WAV через подмену id.
    verify(package, ffmpeg=ffmpeg)
    output.mkdir(parents=True)
    manifest = json.loads((package / "manifest.json").read_text())
    entries = {x["id"]: x for x in manifest["files"] if x["path"].startswith("integration/")}
    records = []
    for name in ("rain_open_light", "rain_open_heavy", "rain_sheltered"):
        audio, _, _ = read_pcm(package / entries[name]["path"])
        path = output / f"{name}_three_joins.wav"
        write_pcm(path, np.tile(audio, (4, 1)), 16)
        entry = retain_flac(path, ffmpeg)
        entry["join_samples"] = [len(audio) * i for i in (1, 2, 3)]
        records.append(entry)
    length = 600 * RATE
    mix = np.zeros((length, 2), dtype=np.float32)
    references: dict[str, str] = {}
    for name, begin, end in (("village", 0, 300), ("danger", 300, 365), ("village", 365, 600)):
        audio, sha = reference(root, "music/" + name)
        references["music/" + name] = sha
        start, stop = max(0, round((begin - 1.2) * RATE)), min(length, round((end + 1.2) * RATE))
        times = np.arange(start, stop) / RATE
        envelope = np.ones(stop - start)
        if begin > 0:
            envelope *= np.sin(np.clip((times - begin + 1.2) / 2.4, 0, 1) * np.pi / 2)
        if end < 600:
            envelope *= np.cos(np.clip((times - end + 1.2) / 2.4, 0, 1) * np.pi / 2)
        indices = np.arange(start, stop) % len(audio)
        mix[start:stop] += audio[indices] * envelope[:, None] * (0.7 * 10 ** (-6 / 20))
    segments = [
        (0, 90, "rain_open_light"),
        (90, 130, "rain_sheltered"),
        (130, 210, "rain_open_heavy"),
        (210, 260, "rain_open_light"),
        (260, 300, "rain_sheltered"),
        (300, 420, "rain_open_heavy"),
        (420, 475, "rain_open_light"),
        (475, 520, "rain_sheltered"),
        (520, 600, "rain_open_light"),
    ]
    # Смена погодных слоёв плавная; отсчёты петель продолжают общий ход времени.
    weather_gain = 0.9 * 10 ** (-13 / 20)
    for begin, end, name in segments:
        audio, _, _ = read_pcm(package / entries[name]["path"])
        start, stop = max(0, round((begin - 1.5) * RATE)), min(length, round((end + 1.5) * RATE))
        times = np.arange(start, stop) / RATE
        envelope = np.ones(stop - start)
        if begin > 0:
            envelope *= np.sin(np.clip((times - begin + 1.5) / 3, 0, 1) * np.pi / 2)
        if end < 600:
            envelope *= np.cos(np.clip((times - end + 1.5) / 3, 0, 1) * np.pi / 2)
        mix[start:stop] += (
            audio[np.arange(start, stop) % len(audio)] * envelope[:, None] * weather_gain
        )
    events = [
        (12, "hoe"),
        (24, "plant"),
        (40, "water"),
        (70, "harvest"),
        (90, "door_open"),
        (101, "ui_open"),
        (105, "coin"),
        (111, "coin"),
        (130, "door_close"),
        (220, "fish_cast"),
        (230, "fish_bite"),
        (240, "fish_catch"),
        (260, "door_open"),
        (300, "door_close"),
        (314, "attack"),
        (315, "hit"),
        (325, "attack"),
        (326, "defeat"),
        (390, "water"),
        (440, "pickup"),
        (475, "door_open"),
        (490, "coin"),
        (520, "door_close"),
        (550, "harvest"),
        (570, "quest_complete"),
    ]
    for seconds, name in events:
        audio, sha = reference(root, "sfx/" + name)
        references["sfx/" + name] = sha
        gain_db = -5 - (3 if name.startswith(("door_", "ui_")) else 0)
        start = seconds * RATE
        mix[start : start + len(audio)] += audio * (0.9 * 10 ** (gain_db / 20))
    weather_events = [
        (154, "thunder_far_01"),
        (179, "thunder_far_02"),
        (204, "thunder_far_03"),
        (342, "thunder_far_02"),
        (381, "thunder_far_03"),
        (405, "thunder_far_01"),
        (91, "rain_drip_01"),
        (118, "rain_drip_02"),
        (272, "rain_drip_03"),
        (485, "rain_drip_04"),
    ]
    for seconds, name in weather_events:
        audio, _, _ = read_pcm(package / entries[name]["path"])
        if audio.shape[1] == 1:
            audio = np.repeat(audio, 2, axis=1)
        gain_db = -12 if name.startswith("thunder") else -5
        start = seconds * RATE
        mix[start : start + len(audio)] += audio * (0.9 * 10 ** (gain_db / 20))
    preview = output / "preview.wav"
    excerpts = []
    for a, b in ((30, 42), (95, 107), (172, 184)):
        excerpt = mix[a * RATE : b * RATE].copy()
        ramp = np.linspace(0, 1, 240)
        excerpt[:240] *= ramp[:, None]
        excerpt[-240:] *= ramp[::-1, None]
        excerpts.append(excerpt)
    montage = np.concatenate(excerpts)
    write_pcm(preview, montage, 16)
    from tools.assets.audio.rainfall_pcm import measure

    preview_record = measure(preview, False)
    preview_record["path"] = preview.name
    records.append(preview_record)
    full = output / "control_mix_10min.wav"
    write_pcm(full, mix, 16)
    entry = retain_flac(full, ffmpeg)
    records.append(entry)
    write_json(
        output / "review_manifest.json",
        {
            "task": "RAIN-01",
            "base_commit": BASE,
            "records": records,
            "ffmpeg": subprocess.run(
                [str(ffmpeg), "-version"], check=True, capture_output=True, text=True
            ).stdout.splitlines()[0],
            "review_generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "accepted_reference_sha256": references,
            "weather_segments": segments,
            "action_events": events,
            "weather_events": weather_events,
            "levels": {
                "music": "master=1 music=0.7 base=-6dB",
                "actions": "master=1 sfx=0.9 base=-5dB; UI/doors=-3dB",
                "rain_loops": "sfx=0.9 gain=-13dB",
                "thunder": "sfx=0.9 gain=-12dB",
                "drips": "sfx=0.9 gain=-5dB",
            },
            "listening": {
                "status": "pending",
                "listener": None,
                "ten_minute_mix_completed": False,
                "three_joins_per_loop_completed": False,
            },
            "scope": "Offline audition only; levels are proposed, no runtime/pause/mute integration claim.",
        },
    )


def main() -> None:
    """Принимает явные пути пакета, исходного Git, кодека и нового внешнего вывода."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    args = parser.parse_args()
    controls(args.package, args.output, args.root, args.ffmpeg)


if __name__ == "__main__":
    main()
