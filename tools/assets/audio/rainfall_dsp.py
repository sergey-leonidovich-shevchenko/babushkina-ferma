"""Оригинальный нерегулярный дождь: периодические шумовые поля и облака капель."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

Audio = NDArray[np.float64]
RATE = 48000
SEED = 20261130
LOOP_SECONDS = 54


def rms(signal: Audio) -> float:
    """Измеряет среднеквадратичную амплитуду без утверждений о LUFS."""
    return float(np.sqrt(np.mean(signal * signal)))


def normalize(signal: Audio, db: float) -> Audio:
    """Выставляет RMS тихого слоя, сохраняя его естественные случайные пики."""
    return signal * (10 ** (db / 20) / max(rms(signal), 1e-12))


def field(rng: np.random.Generator, count: int, low: float, high: float) -> Audio:
    """Даёт круговое полосовое поле: хвост непрерывно продолжается через границу петли."""
    frequencies = np.fft.rfftfreq(count, 1 / RATE)
    spectrum = np.fft.rfft(rng.standard_normal(count))
    safe = np.maximum(frequencies, 1e-9)
    shape = (1 - np.exp(-((safe / low) ** 4))) / np.sqrt(1 + (safe / high) ** 8)
    shape *= (1 + safe / 850) ** -0.28
    shape[0] = 0
    return np.fft.irfft(spectrum * shape, n=count)


def smooth_envelope(rng: np.random.Generator, count: int) -> Audio:
    """Медленно меняет плотность без метрического LFO и скачка на границе круга."""
    frequencies = np.fft.rfftfreq(count, 1 / RATE)
    spectrum = np.zeros(len(frequencies), dtype=np.complex128)
    selected = (frequencies >= 0.045) & (frequencies < 0.65)
    spectrum[selected] = rng.normal(size=int(selected.sum())) + 1j * rng.normal(
        size=int(selected.sum())
    )
    movement = np.fft.irfft(spectrum, n=count)
    return 1 + 0.16 * np.tanh(movement / max(rms(movement), 1e-12))


def grain(rng: np.random.Generator, seconds: float, low: float, high: float) -> Audio:
    """Строит мягкий шумовой контакт с короткой атакой и затухающим хвостом."""
    count = round(seconds * RATE)
    time = np.arange(count) / RATE
    signal = field(rng, count, low, high)
    envelope = (1 - np.exp(-time / 0.0018)) * np.exp(-time / (seconds / 7))
    envelope *= np.minimum((seconds - time) / 0.008, 1).clip(0, 1)
    return normalize(signal * envelope, -18)


def drop_cloud(rng: np.random.Generator, count: int, density: float, roof: bool) -> Audio:
    """Размещает независимые пуассоновские контакты и сворачивает их по кругу."""
    result = np.zeros(count)
    for _ in range(5):
        events = int(rng.poisson(density * count / RATE / 5))
        excitation = np.zeros(count)
        locations = rng.integers(0, count, events)
        strengths = np.clip(rng.lognormal(-0.25, 0.4, events), 0.25, 1.7)
        np.add.at(excitation, locations, strengths)
        kernel = grain(rng, float(rng.uniform(0.012, 0.045)), 180, 2400 if roof else 6400)
        padded = np.zeros(count)
        padded[: len(kernel)] = kernel
        result += np.fft.irfft(np.fft.rfft(excitation) * np.fft.rfft(padded), n=count)
    return result - np.mean(result)


def rain(kind: str) -> Audio:
    """Собирает мягкий открытый, плотный или приглушённый стереодождь без общего fade."""
    index = ("light", "heavy", "sheltered").index(kind)
    rng = np.random.default_rng(SEED + index)
    count = RATE * LOOP_SECONDS
    roof = kind == "sheltered"
    low, high = (90, 2200) if roof else ((130, 6500) if index == 1 else (210, 5700))
    common = normalize(field(rng, count, low, high), -15)
    signal = np.empty((count, 2))
    for channel in range(2):
        diffuse = normalize(field(rng, count, low, high), -15)
        drops = normalize(drop_cloud(rng, count, 260 if index == 1 else 110, roof), -15)
        signal[:, channel] = (
            0.60 * common + (0.35 if roof else 0.60) * diffuse + 0.55 * drops
        ) * smooth_envelope(rng, count)
    signal -= np.mean(signal, axis=0)
    return normalize(signal, (-25.0, -23.5, -26.0)[index])


def remove_dc_with_edges(signal: Audio, envelope: Audio) -> Audio:
    """Убирает DC с сохранением нулевых краёв одноразового звука."""
    return np.asarray(
        signal - envelope * np.sum(signal, axis=0) / np.sum(envelope, axis=0), dtype=np.float64
    )


def drip(index: int) -> Audio:
    """Даёт четыре негромких варианта контакта, без ритмической последовательности."""
    rng = np.random.default_rng(SEED + 100 + index)
    seconds = (0.32, 0.43, 0.56, 0.69)[index]
    count = round(RATE * seconds)
    time = np.arange(count) / RATE
    envelope = (1 - np.exp(-time / 0.002)) * np.exp(-time / (0.021 + index * 0.009))
    envelope *= np.minimum((seconds - time) / 0.035, 1).clip(0, 1)
    envelope[-1] = 0
    signal = field(rng, count, 170, (3300, 4100, 2400, 2900)[index])
    body = np.sin(2 * np.pi * (630 + 150 * index) * time) * np.exp(-time / 0.009)
    signal = remove_dc_with_edges((signal + 0.23 * body) * envelope, envelope)
    return signal * (10 ** (-27 / 20) / float(np.max(np.abs(signal))))


def thunder(index: int) -> Audio:
    """Синтезирует дальний мягкий раскат с нарастающей атакой и естественным хвостом."""
    rng = np.random.default_rng(SEED + 200 + index)
    seconds = (5.8, 6.7, 7.6)[index]
    count = round(RATE * seconds)
    time = np.arange(count) / RATE
    attack = 1 - np.exp(-time / 0.12)
    envelope = attack * np.exp(-time / (0.85 + index * 0.12))
    envelope *= np.minimum((seconds - time) / 0.65, 1).clip(0, 1)
    envelope[-1] = 0
    common = field(rng, count, 38, 1250)
    signal = np.empty((count, 2))
    for channel in range(2):
        detail = field(rng, count, 75, 1700)
        movement = 1 + 0.20 * np.sin(2 * np.pi * (0.63 + 0.11 * index) * time + channel)
        signal[:, channel] = (common + 0.24 * detail) * envelope * movement
    signal = remove_dc_with_edges(signal, envelope[:, None])
    return signal * (10 ** (-13.5 / 20) / float(np.max(np.abs(signal))))
