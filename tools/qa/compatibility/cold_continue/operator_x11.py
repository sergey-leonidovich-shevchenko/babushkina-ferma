"""Observe the owned X11 window and send stock keys only at observed screen boundaries."""

import re
import subprocess
import time
from pathlib import Path

from tools.qa.compatibility.cold_continue.projection import need, sha, write

LABELS = {
    "language": (("выберите язык",), ("choose language",)),
    "title": (("продолжить", "новая игра"), ("continue", "new game")),
}


def screen_text(raw: str, screen: str) -> bool:
    text = " ".join(re.findall(r"\w+", raw.casefold()))
    return any(all(label in text for label in group) for group in LABELS[screen])


class Operator:
    def __init__(self, folder: Path, profile: Path) -> None:
        self.folder = folder
        folder.mkdir(mode=0o700, parents=True)
        self.profile = profile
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
        self, stage: str, expected: str, child: subprocess.Popen[bytes], deadline: float
    ) -> None:
        attempt = 0
        while attempt < 12 and child.poll() is None and time.monotonic() < deadline:
            self.owned(child)
            attempt += 1
            png = self.folder / f"{stage}-{attempt:02}.png"
            self.call("import", "-window", self.window, "-resize", "1280x720>", str(png))
            need(
                png.stat().st_size <= 4 * 1024 * 1024
                and png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),
                "missing or oversized X11 screenshot",
            )
            text = self.call("tesseract", str(png), "stdout", "-l", "rus+eng", "--psm", "11")
            (self.folder / f"{stage}-{attempt:02}.txt").write_text(text + "\n")
            self.owned(child)
            if screen_text(text, expected):
                write(
                    self.folder / f"{stage}.json",
                    {
                        "label": expected,
                        "pid": child.pid,
                        "xid": self.window,
                        "monotonic_ns": time.monotonic_ns(),
                        "png": png.name,
                        "png_sha256": sha(png.read_bytes()),
                    },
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
            if trace.is_file() and b'"continue-end"' in trace.read_bytes()[-262144:]:
                self.owned(child)
                self.call(
                    "import",
                    "-window",
                    self.window,
                    "-resize",
                    "1280x720>",
                    str(self.folder / "after-continue.png"),
                )
                self.owned(child)
                command = ["wmctrl", "-i", "-c", hex(int(self.window))]
                write(
                    self.folder / "close.json",
                    {
                        "argv": command,
                        "pid": child.pid,
                        "monotonic_ns": time.monotonic_ns(),
                    },
                )
                self.call(*command)
                return
            time.sleep(0.12)
        raise ValueError("owned window did not complete Continue after the one Enter")
