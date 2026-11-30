"""Read Linux RSS and process identity together in an external sampler."""

import time
from pathlib import Path


def sample(pid: int, proc: Path = Path("/proc")) -> dict[str, int]:
    mono_start = time.monotonic_ns() // 1000
    utc_start = time.time_ns() // 1000
    raw = (proc / str(pid) / "stat").read_text()
    utc_end = time.time_ns() // 1000
    mono_end = time.monotonic_ns() // 1000
    prefix, fields = raw.rsplit(") ", 1)
    counters = fields.split()
    observed_pid = int(prefix.partition(" ")[0])
    start_ticks = int(counters[19])
    if observed_pid != pid or start_ticks <= 0:
        raise ValueError("Linux proc stat does not identify the launched process")
    return {
        "pid": observed_pid,
        "start_ticks": start_ticks,
        "mono_start_us": mono_start,
        "mono_end_us": mono_end,
        "utc_start_us": utc_start,
        "utc_end_us": utc_end,
        "resident_pages": int(counters[21]),
    }
