"""Observe the owned X11 window and send stock keys only at observed screen boundaries."""

import io
import json
import re
import subprocess
import time
from pathlib import Path

from PIL import Image

from tools.qa.compatibility.cold_continue.projection import need, sha, write

LABELS = {
    "language": (("выберите язык",), ("choose language",)),
    "title": (("продолжить", "новая игра"), ("continue", "new game")),
    "world": (("hp", "дом бабушки"), ("hp", "grandma s cottage")),
}
PNG_LIMIT = 4 * 1024 * 1024
PNG_END = bytes.fromhex("0000000049454e44ae426082")


def screen_text(raw: str, screen: str, coins: int | None = None) -> bool:
    text = " ".join(re.findall(r"\w+", raw.casefold()))
    if screen == "world" and str(coins) not in text.split():
        return False
    return any(all(f" {label} " in f" {text} " for label in group) for group in LABELS[screen])


def recognize(raw: bytes, screen: str) -> tuple[tuple[int, int], str]:
    need(len(raw) <= PNG_LIMIT and raw.endswith(PNG_END), "truncated or oversized X11 PNG")
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as png:
            width, height = size = png.size
            need(640 <= width <= 1280 and 360 <= height <= 720, "foreign X11 PNG dimensions")
            png.verify()
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as png:
            need(png.n_frames == 1, "foreign animated X11 PNG")
            png.load()
            if screen == "world":
                # The stock HUD puts HP and the localized loaded location at the top.
                image = png.crop((0, 0, width, height // 5)).convert("RGB")
                image = image.resize((width * 2, height // 5 * 2), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                raw = buffer.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("invalid X11 PNG") from error
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "rus+eng", "--psm", "11"],
        input=raw,
        capture_output=True,
        check=True,
        timeout=4,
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
    def call(*words: str, seconds: float = 4) -> str:
        result = subprocess.run(words, capture_output=True, text=True, check=True, timeout=seconds)
        return result.stdout.strip()

    def owned(self, child: subprocess.Popen[bytes]) -> None:
        need(child.poll() is None and self.window, "owned X11 child disappeared")
        need(int(self.call("xdotool", "getwindowpid", self.window)) == child.pid, "foreign X11 PID")
        need(self.call("xdotool", "getwindowfocus") == self.window, "foreign X11 focus")

    def find(self, child: subprocess.Popen[bytes], deadline: float) -> None:
        while child.poll() is None and time.monotonic() < deadline:
            try:
                candidates = self.call(
                    "xdotool", "search", "--onlyvisible", "--pid", str(child.pid)
                )
            except subprocess.CalledProcessError:
                time.sleep(0.12)
                continue
            windows = list(dict.fromkeys(candidates.splitlines()))
            if len(windows) == 1 and windows[0].isdigit():
                self.window = windows[0]
                self.call("xdotool", "windowactivate", "--sync", self.window)
                self.owned(child)
                return
            time.sleep(0.12)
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
        while attempt < 12 and child.poll() is None and time.monotonic() < deadline:
            self.owned(child)
            attempt += 1
            png = self.folder / f"{stage}-{attempt:02}.png"
            captured = time.monotonic_ns()
            self.call("import", "-window", self.window, "-resize", "1280x720>", str(png))
            with png.open("rb") as stream:
                raw = stream.read(PNG_LIMIT + 1)
            size, text = recognize(raw, expected)
            (self.folder / f"{stage}-{attempt:02}.txt").write_text(text + "\n")
            self.owned(child)
            if screen_text(text, expected, self.coins):
                write(
                    self.folder / f"{stage}.json",
                    {
                        "label": expected,
                        "pid": child.pid,
                        "xid": self.window,
                        "capture_ns": captured,
                        "monotonic_ns": time.monotonic_ns(),
                        "png": png.name,
                        "png_sha256": sha(raw),
                        "size": list(size),
                    }
                    | (boundary or {}),
                )
                return
            time.sleep(0.20)
        raise ValueError(f"could not read the {expected} screen in the owned window")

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
