"""Observe the owned X11 window and send stock keys only at observed screen boundaries."""

import io
import json
import os
import re
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageOps, ImageStat

from tools.qa.compatibility.cold_continue.projection import need, sha, write

LABELS = {
    "language": (("выберите язык",), ("choose language",)),
}
TITLE_LABELS = (("продолжить", "новая игра"), ("continue", "new game"))
TITLE_ROWS = (329, 381)
TITLE_FILLS = ((100, 116, 81), (223, 208, 167))
WORLD_LOCATIONS = {"дом бабушки", "grandma's cottage"}
HP_LETTERS = str.maketrans("нр", "hp")
HUD_FILL = (238, 225, 191)
OCR_SECONDS = 4.0
SCREEN_ATTEMPTS = 12
SCREEN_POLL_SECONDS = 0.20
PNG_LIMIT = 4 * 1024 * 1024
PNG_END = bytes.fromhex("0000000049454e44ae426082")


def screen_text(raw: str, screen: str, coins: int | None = None) -> bool:
    if screen == "world":
        rows = [" ".join(line.split()) for line in raw.splitlines() if line.strip()]
        return (
            coins is not None
            and len(rows) == 3
            # The Latin HUD glyphs HP are identical to Cyrillic НР in this font.
            and rows[0].casefold().translate(HP_LETTERS) == "hp"
            and rows[1].casefold().replace("’", "'") in WORLD_LOCATIONS
            and rows[2] == str(coins)
        )
    if screen == "title":
        lines = tuple(" ".join(re.findall(r"\w+", line.casefold())) for line in raw.splitlines())
        return tuple(line for line in lines if line) in TITLE_LABELS
    text = " ".join(re.findall(r"\w+", raw.casefold()))
    return any(all(f" {label} " in f" {text} " for label in group) for group in LABELS[screen])


def title_labels(image: Image.Image) -> Image.Image | None:
    # Match MenuRenderer.title_item_rect in the 1152x648 letterboxed viewport.
    width, height = image.size
    scale = min(width / 1152, height / 648)
    margin_x, margin_y = (width - 1152 * scale) / 2, (height - 648 * scale) / 2
    rgb = image.convert("RGB")

    def crop(left: int, top: int, right: int, bottom: int) -> Image.Image:
        return rgb.crop(
            (
                round(left * scale + margin_x),
                round(top * scale + margin_y),
                round(right * scale + margin_x),
                round(bottom * scale + margin_y),
            )
        )

    labels = []
    for index, (y, fill) in enumerate(zip(TITLE_ROWS, TITLE_FILLS, strict=True)):
        # Confirm enabled selection on Continue and ordinary fill on New Game.
        for x in (827, 1011):
            sample = ImageStat.Stat(crop(x, y + 14, x + 12, y + 29)).median
            if any(
                abs(actual - expected) > 8 for actual, expected in zip(sample, fill, strict=True)
            ):
                return None
        label = crop(842, y + 8, 1008, y + 35).convert("L")
        if index == 0:
            label = ImageOps.invert(label)
        label = ImageOps.autocontrast(label)
        labels.append(label.resize((label.width * 3, label.height * 3), Image.Resampling.LANCZOS))
    result = Image.new(
        "L",
        (max(label.width for label in labels) + 32, sum(label.height for label in labels) + 48),
        255,
    )
    y = 16
    for label in labels:
        result.paste(label, ((result.width - label.width) // 2, y))
        y += label.height + 16
    return result


def world_labels(image: Image.Image) -> Image.Image | None:
    # MoonHudRenderer paints these three fields in the 1152x648 letterboxed viewport.
    width, height = image.size
    scale = min(width / 1152, height / 648)
    margin_x, margin_y = (width - 1152 * scale) / 2, (height - 648 * scale) / 2
    rgb = image.convert("RGB")

    def crop(left: int, top: int, right: int, bottom: int) -> Image.Image:
        return rgb.crop(
            (
                round(left * scale + margin_x),
                round(top * scale + margin_y),
                round(right * scale + margin_x),
                round(bottom * scale + margin_y),
            )
        )

    for box in ((60, 23, 70, 28), (312, 24, 326, 30)):
        if tuple(ImageStat.Stat(crop(*box)).median) != HUD_FILL:
            return None

    # The name badge is centred and sizes itself to its localized text. On its
    # first interior row, use only the opaque panel run containing the centre.
    lane = crop(364, 20, 852, 39)
    left = right = lane.width // 2
    if lane.getpixel((left, 0)) != HUD_FILL:
        return None
    while left > 0 and lane.getpixel((left - 1, 0)) == HUD_FILL:
        left -= 1
    while right < lane.width and lane.getpixel((right, 0)) == HUD_FILL:
        right += 1
    margin = round(6 * scale)
    if right - left < round(48 * scale):
        return None

    labels = []
    for item in (
        crop(28, 20, 54, 39),
        lane.crop((left + margin, 0, right - margin, lane.height)),
        crop(260, 21, 339, 38),
    ):
        label = ImageOps.autocontrast(item.convert("L"))
        if label.getextrema()[0] == label.getextrema()[1]:
            return None
        labels.append(label.resize((label.width * 4, label.height * 4), Image.Resampling.LANCZOS))
    result = Image.new(
        "L",
        (max(label.width for label in labels) + 32, sum(label.height for label in labels) + 64),
        255,
    )
    y = 16
    for label in labels:
        result.paste(label, ((result.width - label.width) // 2, y))
        y += label.height + 16
    return result


def budget(deadline: float | None, cap: float, command: str | tuple[str, ...]) -> float:
    seconds = cap if deadline is None else min(cap, deadline - time.monotonic())
    if seconds <= 0:
        raise subprocess.TimeoutExpired(command, 0)
    return seconds


def recognize(
    raw: bytes, screen: str, *, deadline: float | None = None
) -> tuple[tuple[int, int], str]:
    need(len(raw) <= PNG_LIMIT and raw.endswith(PNG_END), "truncated or oversized X11 PNG")
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as png:
            width, height = size = png.size
            need(640 <= width <= 1280 and 360 <= height <= 720, "foreign X11 PNG dimensions")
            png.verify()
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as png:
            need(png.n_frames == 1, "foreign animated X11 PNG")
            png.load()
            if screen in ("title", "world"):
                prepared = title_labels(png) if screen == "title" else world_labels(png)
                if prepared is None:
                    return size, ""
                buffer = io.BytesIO()
                prepared.save(buffer, format="PNG")
                raw = buffer.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("invalid X11 PNG") from error
    result = subprocess.run(
        [
            "tesseract",
            "stdin",
            "stdout",
            "-l",
            "rus+eng",
            "--psm",
            "11" if screen == "language" else "6",
        ],
        input=raw,
        capture_output=True,
        check=True,
        timeout=budget(deadline, OCR_SECONDS, "tesseract"),
        env=os.environ | {"OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"},
    )
    return size, result.stdout.decode("utf-8").strip()


def continue_end(raw: bytes) -> bytes | None:
    if not raw.endswith(b"\n"):
        return None
    line = raw.splitlines()[-1]
    row = json.loads(line)
    if row["phase"] != "continue-end":
        return None
    need(
        row["detail"]["accepted"] is True and row["state"]["title"] is False,
        "owned Continue did not reach the world",
    )
    return line


class Operator:
    def __init__(self, folder: Path, profile: Path, coins: int) -> None:
        self.folder = folder
        folder.mkdir(mode=0o700, parents=True)
        self.profile = profile
        self.coins = coins
        self.window = ""
        self.sent: list[str] = []
        self.continue_ns: int | None = None

    @staticmethod
    def call(*words: str, seconds: float = 4, deadline: float | None = None) -> str:
        result = subprocess.run(
            words,
            capture_output=True,
            text=True,
            check=True,
            timeout=budget(deadline, seconds, words),
        )
        return result.stdout.strip()

    def owned(self, child: subprocess.Popen[bytes], deadline: float | None = None) -> None:
        need(child.poll() is None and self.window, "owned X11 child disappeared")
        need(
            int(self.call("xdotool", "getwindowpid", self.window, deadline=deadline)) == child.pid,
            "foreign X11 PID",
        )
        need(
            self.call("xdotool", "getwindowfocus", deadline=deadline) == self.window,
            "foreign X11 focus",
        )

    def find(self, child: subprocess.Popen[bytes], deadline: float) -> None:
        while child.poll() is None and time.monotonic() < deadline:
            try:
                candidates = self.call(
                    "xdotool", "search", "--onlyvisible", "--pid", str(child.pid), deadline=deadline
                )
            except subprocess.CalledProcessError:
                time.sleep(max(0.0, min(0.12, deadline - time.monotonic())))
                continue
            windows = list(dict.fromkeys(candidates.splitlines()))
            if len(windows) == 1 and windows[0].isdigit():
                self.window = windows[0]
                self.call("xdotool", "windowactivate", "--sync", self.window, deadline=deadline)
                self.owned(child, deadline)
                return
            time.sleep(max(0.0, min(0.12, deadline - time.monotonic())))
        raise ValueError("no unique owned visible X11 window")

    def screen(
        self,
        stage: str,
        expected: str,
        child: subprocess.Popen[bytes],
        deadline: float,
        boundary: dict[str, int | str] | None = None,
    ) -> None:
        attempt = 0
        ocr_timeouts = 0
        started = time.monotonic()
        # Spread the retained startup frames across the remaining shared deadline.
        # A quick OCR result on the splash must not exhaust the startup budget.
        startup_period = (deadline - started) / SCREEN_ATTEMPTS if stage == "before-one" else None
        while (
            (startup_period is not None or attempt < SCREEN_ATTEMPTS)
            and child.poll() is None
            and time.monotonic() < deadline
        ):
            if startup_period is not None and attempt:
                now = time.monotonic()
                delay = (
                    started + attempt * startup_period - now
                    if attempt < SCREEN_ATTEMPTS
                    else SCREEN_POLL_SECONDS
                )
                time.sleep(max(0.0, min(delay, deadline - now)))
                if time.monotonic() >= deadline:
                    break
            self.owned(child, deadline)
            attempt += 1
            slot = min(attempt, SCREEN_ATTEMPTS)
            png = self.folder / f"{stage}-{slot:02}.png"
            transcript = png.with_suffix(".txt")
            if attempt > SCREEN_ATTEMPTS:
                # Keep the first eleven startup captures. Reusing slot 12 cannot
                # leave an old PNG or transcript in place if the new capture fails.
                png.unlink()
                transcript.unlink()
            captured = time.monotonic_ns()
            self.call(
                "import",
                "-window",
                self.window,
                "-resize",
                "1280x720>",
                str(png),
                deadline=deadline,
            )
            with png.open("rb") as stream:
                raw = stream.read(PNG_LIMIT + 1)
            try:
                size, text = recognize(raw, expected, deadline=deadline)
            except subprocess.TimeoutExpired:
                ocr_timeouts += 1
                transcript.write_text("OCR timeout\n")
                continue
            transcript.write_text(text + "\n")
            if time.monotonic() >= deadline:
                break
            self.owned(child, deadline)
            if screen_text(text, expected, self.coins):
                observed_ns = time.monotonic_ns()
                if observed_ns >= deadline * 1_000_000_000:
                    break
                write(
                    self.folder / f"{stage}.json",
                    {
                        "label": expected,
                        "pid": child.pid,
                        "xid": self.window,
                        "capture_ns": captured,
                        "monotonic_ns": observed_ns,
                        "png": png.name,
                        "png_sha256": sha(raw),
                        "size": list(size),
                    }
                    | (boundary or {}),
                )
                return
            if startup_period is None:
                time.sleep(max(0.0, min(SCREEN_POLL_SECONDS, deadline - time.monotonic())))
        raise ValueError(
            f"could not read the {expected} screen in the owned window "
            f"({attempt} attempts, {ocr_timeouts} OCR timeouts)"
        )

    def key(self, child: subprocess.Popen[bytes], key: str) -> int:
        self.owned(child)
        need(key not in self.sent, "duplicate X11 input")
        timestamp = time.monotonic_ns()
        self.sent.append(key)
        argv = ["xdotool", "key", "--clearmodifiers", key]
        write(
            self.folder / f"key-{key}.json",
            {
                "argv": argv,
                "pid": child.pid,
                "xid": self.window,
                "monotonic_ns": timestamp,
            },
        )
        self.call(*argv)
        return timestamp

    def mark(
        self, stage: str, child: subprocess.Popen[bytes], deadline: float
    ) -> dict[str, str | bool]:
        deadline = min(deadline, time.monotonic() + 30)
        if stage == "before-one":
            self.find(child, deadline)
        expected = "language" if stage == "before-one" else "title"
        self.screen(stage, expected, child, deadline)
        return {"screen": expected, "key_one_observed": self.sent == ["1"], "enter_sent": False}

    def confirm(self, stage: str, child: subprocess.Popen[bytes]) -> None:
        if stage == "before-one":
            self.key(child, "1")
        if stage != "pre-enter":
            return
        need(self.sent == ["1"], "language input is not complete")
        self.continue_ns = self.key(child, "Return")
        deadline = time.monotonic() + 30
        trace = self.profile / "d2-433-events.jsonl"
        while child.poll() is None and time.monotonic() < deadline:
            row = None
            if trace.is_file():
                with trace.open("rb") as stream:
                    raw = stream.read(4_000_001)
                need(len(raw) <= 4_000_000, "oversized live Continue trace")
                row = continue_end(raw)
            if row is not None:
                self.screen(
                    "after-continue",
                    "world",
                    child,
                    deadline,
                    {"continue_seen_ns": time.monotonic_ns(), "continue_sha256": sha(row)},
                )
                self.owned(child)
                command = ["wmctrl", "-i", "-c", hex(int(self.window))]
                write(
                    self.folder / "close.json",
                    {
                        "argv": command,
                        "pid": child.pid,
                        "xid": self.window,
                        "monotonic_ns": time.monotonic_ns(),
                    },
                )
                self.call(*command)
                return
            time.sleep(0.12)
        raise ValueError("owned window did not complete Continue after the one Enter")
