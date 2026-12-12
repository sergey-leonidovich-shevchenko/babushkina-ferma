"""Bind fresh D2-04 traces to an exact source, owned Linux processes and external pins."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from tools.qa.compatibility.cold_continue import projection as p
from tools.qa.compatibility.cold_continue import semantics as sem
from tools.qa.compatibility.cold_continue.operator_x11 import (
    PNG_LIMIT,
    Operator,
    continue_end,
    recognize,
    screen_text,
)

SLOT, BACKUP, CFG, TRACE = sem.SLOT, sem.BACKUP, "farm-settings.cfg", sem.TRACE
PROFILE = "tools/qa/world/rollback/profile.gd"
SETTINGS = (
    b'[meta]\n\nschema_version=6\n\n[language]\n\nlocale="ru"\n\n'
    b'[gameplay]\n\npause_on_focus_loss=true\n\n[controls]\n\npreset="standard"\n'
)
XDG = (
    "HOME",
    "XDG_DATA_HOME",
    "XDG_CONFIG_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
    "XDG_RUNTIME_DIR",
)
LOGS = ("stdout.log", "stderr.log", "engine.log")
MARKS = ("before-one", "after-one", "pre-enter")
SCREENS = dict(zip(MARKS, ("language", "title", "title"), strict=True))
POST_SCREEN = "after-continue"
SCOPE, SEAL_SCOPE = "d204-fresh-v3", "d204-fresh-seal-v3"
WINDOW_AUDIO_DRIVER = "Dummy"
BANNER = b"Godot Engine v4.7.1.stable.official.a13da4feb"
ERROR = re.compile(rb"SCRIPT ERROR:|ERROR:|Parse Error|Compile Error")
FIXTURE = "tests/fixtures/saves/v1-core.json"
PINS = {
    "legacy_core": "c19f575e2991da5ab45380b00e1a550fd26d182f037a2bd19f1c03bdcd99c9a8",
    "invalid_primary_with_backup": "5a1429b111f3529b00f6af3d539305ffe99aa3183cbc632b3eb6a564ee8cf417",
    "backup": "81f6a8ae07d0fa7b608f904d4ca4888e1ea16f090e498c3e8ebe63befbe0180a",
}
SOURCE = {
    "head": p.HEAD,
    "base_tree": p.BASE,
    "tree": p.TREE,
    "patch": p.PATCH,
    "plan": p.PLAN,
    "elf": p.ELF,
}
FILE_LIMIT = 32 * 1024 * 1024


def encode(doc: object) -> bytes:
    return (
        json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    ).encode()


def inputs(stock: Path, role: str) -> tuple[dict[str, bytes], p.JsonObject]:
    p.need(role in p.ROLES, "foreign role")
    legacy = p.git(stock, "show", f"{p.BASE}:{FIXTURE}")
    p.need(
        p.sha(legacy) == PINS["legacy_core"] and p.sha(SETTINGS) == sem.SETTINGS,
        "foreign Git fixture or settings",
    )
    old = sem.parse(legacy)
    fallback = role == p.ROLES[1]
    common = old | {
        "version": 2,
        "state_schema": "aggregate-v2",
        "contracts": {"day": old["day"], "statuses": {"farmer": "active", "miner": "stale"}},
    }
    invalid = encode(
        common
        | {
            "coins": 999,
            "counts": {"wood": 99, "apple": 88},
            "contracts": {"day": old["day"], "statuses": {"farmer": 7}},
        }
    )
    backup = encode(common | {"coins": 71, "counts": {"wood": 9, "apple": 1}})
    p.need(
        p.sha(invalid) == PINS[p.ROLES[1]] and p.sha(backup) == PINS["backup"],
        "fixture construction differs",
    )
    raw = {SLOT: invalid if fallback else legacy, CFG: SETTINGS}
    if fallback:
        raw[BACKUP] = backup
    chosen = BACKUP if fallback else SLOT
    expected = {
        "chosen_path": "user://" + chosen,
        "chosen_sha256": p.sha(raw[chosen]),
        "attempts": [
            {"path": "user://" + name, "sha256": p.sha(raw[name]), "apply_accepted": name == chosen}
            for name in (SLOT, BACKUP)
            if name in raw
        ],
        "snapshot_projection": {
            "coins": 71 if fallback else 41,
            "counts": {"wood": 9 if fallback else 14, "apple": 1 if fallback else 2, "axe": 1},
            "contracts": {
                "day": old["day"] if fallback else 0,
                "completed": 0,
                "statuses": {
                    "farmer": "active" if fallback else "available",
                    "hunter": "available",
                    "miner": "available",
                },
            },
        },
    }
    return raw, expected


def engine_pin(file: Path) -> None:
    p.need(file == file.resolve(strict=True) and os.access(file, os.X_OK), "foreign ELF path")
    with file.open("rb") as stream:
        header = stream.read(20)
    p.need(
        header[:6] == b"\x7fELF\x02\x01"
        and header[18:20] == b"\x3e\x00"
        and p.digest(file) == p.ELF,
        "foreign pinned Linux x86-64 ELF",
    )


def put(path: Path, raw: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)


def get(path: Path, limit: int = FILE_LIMIT) -> bytes:
    p.need(path == path.resolve() and path.is_file(), f"missing or redirected {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    p.need(len(raw) <= limit, f"oversized {path.name}")
    return raw


def layout(intent: p.JsonObject) -> tuple[Path, dict[str, p.JsonObject]]:
    namespace = Path(intent["runtime"]).parent / "private"
    env = {key: str(namespace / key.lower()) for key in XDG} | {
        "DISPLAY": intent["display"],
        "D2_433_ROLE": intent["role"],
        "D2_433_NONCE": intent["nonce"],
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }
    basename = f"Codex-D2-433-{intent['role']}-{intent['nonce']}"
    private = Path(env["XDG_DATA_HOME"])
    profile = private / basename
    runtime = intent["runtime"]
    specs = {}
    for stage in ("probe", "window"):
        place = Path(intent["evidence"]) / stage
        argv = [intent["engine"]]
        if stage == "probe":
            argv += ["--headless"]
        argv += ["--path", runtime, "--log-file", str(place / "engine.log")]
        if stage == "probe":
            argv += ["--script", "res://" + PROFILE, "--", basename]
        else:
            argv += [
                "--display-driver",
                "x11",
                "--rendering-method",
                "gl_compatibility",
                "--audio-driver",
                intent["window_audio_driver"],
            ]
        specs[stage] = {"argv": argv, "cwd": runtime, "env": env}
    return profile, specs


def capture_proc(child: subprocess.Popen[bytes], spec: p.JsonObject) -> p.JsonObject:
    folder = Path("/proc") / str(child.pid)

    def identity() -> tuple[int, int]:
        fields = (folder / "stat").read_text().rsplit(") ", 1)[1].split()
        return int(fields[1]), int(fields[19])

    first = identity()
    raw = (folder / "environ").read_bytes().split(b"\0")
    observed = {}
    for key in spec["env"]:
        mark = key.encode() + b"="
        values = [os.fsdecode(item[len(mark) :]) for item in raw if item.startswith(mark)]
        p.need(len(values) == 1, "foreign observed environment")
        observed[key] = values[0]
    record = {
        "origin": "kernel-proc",
        "pid": child.pid,
        "ppid": first[0],
        "ticks": first[1],
        "argv": [
            os.fsdecode(item)
            for item in (folder / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        ],
        "cwd": str((folder / "cwd").resolve(strict=True)),
        "elf": str((folder / "exe").resolve(strict=True)),
        "env": observed,
    }
    with (folder / "exe").open("rb") as executable:
        p.need(
            identity() == first and child.poll() is None and first[0] == os.getpid(),
            "owned PID changed during sampling",
        )
        record["sha256"] = hashlib.file_digest(executable, "sha256").hexdigest()
    return record


def process_expected(
    spec: p.JsonObject, row: p.JsonObject, intent: p.JsonObject, mode: str
) -> None:
    proc = row["proc"]
    p.need(
        row["spec"] == spec
        and row["exit"] == 0
        and row["issue"] is None
        and row["boot"] == intent["boot"]
        and 0 < row["begin_ns"] < row["end_ns"],
        "foreign process invocation or exit",
    )
    p.need(
        type(row["pid"]) is int
        and row["pid"] > 0
        and type(proc["ticks"]) is int
        and proc["ticks"] > 0
        and proc
        == {
            "origin": "kernel-proc" if mode == "native" else "model-proc",
            "pid": row["pid"],
            "ppid": intent["ppid"],
            "ticks": proc["ticks"],
            "argv": spec["argv"],
            "cwd": spec["cwd"],
            "elf": intent["engine"],
            "sha256": p.ELF,
            "env": spec["env"],
        },
        "foreign process PID, nonce, argv, cwd or ELF",
    )


def invoke(
    run: Path,
    stage: str,
    spec: p.JsonObject,
    intent: p.JsonObject,
    observer: Callable[[subprocess.Popen[bytes], p.JsonObject], None],
) -> p.JsonObject:
    place = run / "evidence" / stage
    place.mkdir(mode=0o700)
    for key in XDG:
        path = Path(spec["env"][key])
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.need(
            path == path.resolve()
            and path.stat().st_uid == os.getuid()
            and stat.S_IMODE(path.stat().st_mode) == 0o700,
            "foreign XDG",
        )
    env = spec["env"] | {"LANG": "C.UTF-8", "PATH": os.defpath}
    if os.environ.get("XAUTHORITY"):
        env["XAUTHORITY"] = str(Path(os.environ["XAUTHORITY"]).resolve(strict=True))
    pid = proc = code = issue = None
    begin = time.monotonic_ns()
    try:
        with (place / "stdout.log").open("xb") as out, (place / "stderr.log").open("xb") as err:
            with subprocess.Popen(
                spec["argv"], cwd=spec["cwd"], env=env, stdout=out, stderr=err
            ) as child:
                pid = child.pid
                try:
                    proc = capture_proc(child, spec)
                    observer(child, proc)
                    deadline = begin + (40 if stage == "probe" else 900) * 10**9
                    code = child.wait(timeout=max(0, (deadline - time.monotonic_ns()) / 10**9))
                finally:
                    if child.poll() is None:
                        child.kill()
                    code = child.wait()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        issue = str(error)
    row = {
        "spec": spec,
        "pid": pid,
        "proc": proc,
        "exit": code,
        "issue": issue,
        "boot": intent["boot"],
        "begin_ns": begin,
        "end_ns": time.monotonic_ns(),
    }
    p.write(place / "invocation.json", row)
    process_expected(spec, row, intent, "native")
    return row


def member(fd: int, name: str) -> bytes:
    with os.fdopen(
        os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd), "rb"
    ) as stream:
        old = os.fstat(stream.fileno())
        p.need(stat.S_ISREG(old.st_mode) and old.st_uid == os.getuid(), "foreign profile member")
        raw = stream.read(4_000_001)
        new = os.stat(name, dir_fd=fd, follow_symlinks=False)
        fields = ("st_dev", "st_ino", "st_mode", "st_uid", "st_size", "st_mtime_ns", "st_ctime_ns")
        p.need(
            all(getattr(old, key) == getattr(new, key) for key in fields)
            and len(raw) == new.st_size <= 4_000_000,
            "profile member changed",
        )
        return raw


def inventory(evidence: Path, raw: dict[str, bytes]) -> dict[str, str]:
    static = {
        f"{stage}/{name}" for stage in ("probe", "window") for name in (*LOGS, "invocation.json")
    }
    static |= {f"seed/{name}" for name in raw}
    static |= {f"raw/{name}" for name in raw} | {f"raw/{TRACE}", "raw/d2-433-read-01.json"}
    if BACKUP in raw:
        static.add("raw/d2-433-read-02.json")
    static |= {f"marks/{stage}.{ext}" for stage in MARKS for ext in ("cfg", "json")}
    static |= {f"x11/{key}.json" for key in (*MARKS, POST_SCREEN, "key-1", "key-Return", "close")}
    static |= {"seed/installed.json", "post.json"}
    dynamic = re.compile(
        rf"x11/(?:{'|'.join((*MARKS, POST_SCREEN))})-(?:0[1-9]|1[0-2])\.(?:png|txt)"
    )
    found = {}
    for path in sorted(evidence.rglob("*")):
        rel = path.relative_to(evidence).as_posix()
        p.need(not path.is_symlink(), "foreign evidence symlink")
        if path.is_dir():
            p.need(
                rel in {"probe", "window", "seed", "raw", "marks", "x11"},
                "foreign evidence directory",
            )
            continue
        p.need(rel in static or dynamic.fullmatch(rel), "foreign evidence file")
        found[rel] = p.sha(get(path))
    p.need(static <= found.keys(), "missing evidence file")
    return found


def verify_screen(
    evidence: Path, stage: str, pid: int, xid: str, coins: int | None = None
) -> p.JsonObject:
    folder = evidence / "x11"
    hit: p.JsonObject = sem.parse(get(folder / f"{stage}.json"))
    label = "world" if stage == POST_SCREEN else SCREENS[stage]
    fields = {"pid", "xid", "label", "capture_ns", "monotonic_ns", "png", "png_sha256", "size"}
    if stage == POST_SCREEN:
        fields |= {"continue_seen_ns", "continue_sha256"}
    p.need(
        set(hit) == fields
        and hit["pid"] == pid
        and hit["label"] == label
        and re.fullmatch(r"[1-9][0-9]*", hit["xid"])
        and xid in ("", hit["xid"])
        and re.fullmatch(stage + r"-(?:0[1-9]|1[0-2])\.png", hit["png"])
        and 0 < hit["capture_ns"] < hit["monotonic_ns"],
        "foreign screenshot or window PID",
    )
    png = folder / hit["png"]
    raw = get(png, PNG_LIMIT)
    p.need(p.sha(raw) == hit["png_sha256"], "foreign screenshot SHA")
    size, text = recognize(raw, label)
    p.need(
        list(size) == hit["size"] and get(png.with_suffix(".txt")) == (text + "\n").encode(),
        "foreign frame dimensions or OCR transcript",
    )
    p.need(screen_text(text, label, coins), f"foreign {label} screen content")
    return hit


def verify(
    run: Path, stock: Path, role: str, mode: str, intent_sha: str, seal_sha: str
) -> p.JsonObject:
    p.reference()
    p.observer_patch()
    evidence = run / "evidence"
    authority = run / "authority"
    p.need(
        {"evidence", "authority"}
        <= {path.name for path in run.iterdir()}
        <= {"evidence", "authority", "readback.json"}
        and not evidence.is_symlink()
        and not authority.is_symlink()
        and {path.name for path in authority.iterdir()}
        <= {"intent.json", "intent.sha256", "seal.json", "seal.sha256"},
        "foreign evidence envelope",
    )
    intent_raw, seal_raw = (get(authority / name) for name in ("intent.json", "seal.json"))
    p.need(p.sha(intent_raw) == intent_sha and p.sha(seal_raw) == seal_sha, "foreign external SHA")
    intent, seal = map(sem.parse, (intent_raw, seal_raw))
    p.need(
        set(intent)
        == {
            "scope",
            "source",
            "role",
            "mode",
            "nonce",
            "boot",
            "display",
            "ppid",
            "engine",
            "window_audio_driver",
            "runtime",
            "evidence",
        }
        and (intent["scope"], intent["source"], intent["role"], intent["mode"])
        == (SCOPE, SOURCE, role, mode)
        and intent["window_audio_driver"] == WINDOW_AUDIO_DRIVER
        and re.fullmatch("[a-f0-9]{32}", intent["nonce"])
        and str(uuid.UUID(intent["boot"])) == intent["boot"]
        and re.fullmatch(r":[0-9]+(?:\.[0-9]+)?", intent["display"])
        and type(intent["ppid"]) is int
        and intent["ppid"] > 0
        and all(
            Path(intent[key]).is_absolute()
            and str(Path(intent[key])) == intent[key]
            and ".." not in Path(intent[key]).parts
            for key in ("engine", "runtime", "evidence")
        )
        and all(
            not Path(intent[a]).is_relative_to(Path(intent[b]))
            for a in ("engine", "runtime", "evidence")
            for b in ("engine", "runtime", "evidence")
            if a != b
        ),
        "foreign intent or model offered as native",
    )
    raw, expected = inputs(stock, role)
    profile, specs = layout(intent)
    current = inventory(evidence, raw)
    # The caller supplies these pins externally. A producer-generated file is not its own trust root.
    p.need(
        seal == {"scope": SEAL_SCOPE, "intent": intent_sha, "files": current},
        "foreign fresh seal or changed raw",
    )
    phases = {}
    for stage, spec in specs.items():
        root = evidence / stage
        row = sem.parse(get(root / "invocation.json"))
        process_expected(spec, row, intent, mode)
        for name in LOGS:
            data = get(root / name)
            p.need(
                not ERROR.search(data) and (name != "engine.log" or BANNER in data),
                "engine log is missing the pinned banner or contains errors",
            )
        phases[stage] = row
    probe, window = (phases[stage] for stage in ("probe", "window"))
    reported = [
        line
        for line in get(evidence / "probe/stdout.log").decode().splitlines()
        if line.startswith("/")
    ]
    p.need(
        reported == [str(profile)]
        and probe["pid"] != window["pid"]
        and probe["end_ns"] < window["begin_ns"],
        "foreign probed profile or reused PID",
    )
    seed = sem.parse(get(evidence / "seed/installed.json"))
    post = sem.parse(get(evidence / "post.json"))
    p.need(
        seed == {"pid": probe["pid"], "profile": str(profile), "ns": seed["ns"]}
        and post == {"pid": window["pid"], "profile": str(profile), "ns": post["ns"]}
        and probe["end_ns"] < seed["ns"] < window["begin_ns"] < window["end_ns"] < post["ns"],
        "profile observation was outside install/wait boundaries",
    )
    for name, content in raw.items():
        p.need(
            get(evidence / "seed" / name) == get(evidence / "raw" / name) == content,
            f"foreign installed or post-wait {name}",
        )
    stamps = []
    frames = []
    xid = ""
    for stage in MARKS:
        hit = verify_screen(evidence, stage, window["pid"], xid)
        mark = sem.parse(get(evidence / "marks" / f"{stage}.json"))
        p.need(
            mark == {"pid": window["pid"], "monotonic_ns": mark["monotonic_ns"]}
            and get(evidence / "marks" / f"{stage}.cfg") == SETTINGS,
            "foreign settings milestone",
        )
        xid = hit["xid"]
        p.need(hit["monotonic_ns"] < mark["monotonic_ns"], "foreign screen milestone time")
        stamps.append(mark["monotonic_ns"])
        frames.append(hit)
    key_stamps = []
    for key in ("1", "Return"):
        pressed = sem.parse(get(evidence / "x11" / f"key-{key}.json"))
        p.need(
            pressed
            == {
                "pid": window["pid"],
                "xid": xid,
                "monotonic_ns": pressed["monotonic_ns"],
                "argv": ["xdotool", "key", "--clearmodifiers", key],
            },
            "foreign key delivery",
        )
        key_stamps.append(pressed["monotonic_ns"])
    frame = verify_screen(
        evidence, POST_SCREEN, window["pid"], xid, expected["snapshot_projection"]["coins"]
    )
    terminal = evidence / "raw"
    trace = get(terminal / TRACE)
    end = continue_end(trace)
    p.need(
        end is not None
        and p.sha(end) == frame["continue_sha256"]
        and all(hit["size"] == frame["size"] for hit in frames),
        "foreign post-Continue trace or window dimensions",
    )
    close = sem.parse(get(evidence / "x11/close.json"))
    p.need(
        close
        == {
            "pid": window["pid"],
            "xid": xid,
            "monotonic_ns": close["monotonic_ns"],
            "argv": ["wmctrl", "-i", "-c", hex(int(xid))],
        },
        "foreign window close",
    )
    p.need(
        window["begin_ns"]
        < frames[0]["capture_ns"]
        < stamps[0]
        < key_stamps[0]
        < frames[1]["capture_ns"]
        < stamps[1]
        < frames[2]["capture_ns"]
        < stamps[2]
        < key_stamps[1]
        < frame["continue_seen_ns"]
        < frame["capture_ns"]
        < frame["monotonic_ns"]
        < close["monotonic_ns"]
        < window["end_ns"],
        "foreign input order",
    )
    origin = sem.parse(trace.splitlines()[0])["detail"]
    p.need(
        origin["pid"] == window["pid"]
        and origin["profile"] == profile.name
        and origin["role"] == role
        and origin["nonce"] == intent["nonce"],
        "foreign observer PID, profile, role or nonce",
    )
    state = sem.check(
        terminal,
        role,
        current["raw/" + TRACE],
        "observer" if mode == "native" else "model",
        raw,
        expected,
    )
    return {
        "scope": SCOPE,
        "native": mode == "native",
        "role": role,
        "source": SOURCE,
        "intent_sha256": intent_sha,
        "seal_sha256": seal_sha,
        "rendered_world": frame,
        "result": state,
    }


def seal_run(run: Path, raw: dict[str, bytes]) -> tuple[str, str]:
    authority = run / "authority"
    intent_sha = p.digest(authority / "intent.json")
    seal = {
        "scope": SEAL_SCOPE,
        "intent": intent_sha,
        "files": inventory(run / "evidence", raw),
    }
    p.write(authority / "seal.json", seal)
    seal_sha = p.digest(authority / "seal.json")
    put(authority / "seal.sha256", (seal_sha + "\n").encode())
    return intent_sha, seal_sha


def capture(runtime: Path, engine: Path, role: str, run: Path, stock: Path) -> None:
    p.need(sys.platform == "linux", "native Linux/X11 required")
    engine_pin(engine)
    ref = p.reference()
    for name, pin in ref["projection_sha256"].items():
        p.need(p.digest(runtime / name) == pin, f"foreign runtime file: {name}")
    run = run.resolve()
    evidence = run / "evidence"
    evidence.mkdir(mode=0o700, parents=True)
    raw, projection = inputs(stock, role)
    intent = {
        "scope": SCOPE,
        "source": SOURCE,
        "role": role,
        "mode": "native",
        "nonce": os.urandom(16).hex(),
        "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "display": os.environ["DISPLAY"],
        "ppid": os.getpid(),
        "engine": str(engine),
        "window_audio_driver": WINDOW_AUDIO_DRIVER,
        "runtime": str(runtime),
        "evidence": str(evidence),
    }
    p.write(run / "authority/intent.json", intent)
    intent_sha = p.digest(run / "authority/intent.json")
    put(run / "authority/intent.sha256", (intent_sha + "\n").encode())
    profile, specs = layout(intent)
    override = (
        f"[application]\nconfig/use_custom_user_dir=true\n"
        f'config/custom_user_dir_name="{profile.name}"\n'
    ).encode()
    put(runtime / "override.cfg", override)
    descriptor = None
    expected = set(raw) | {TRACE, "d2-433-read-01.json"}
    if BACKUP in raw:
        expected.add("d2-433-read-02.json")

    def reserved_names() -> set[str]:
        return {
            name
            for name in os.listdir(descriptor)
            if name.startswith(("farm-save", "farm-settings", "d2-433-"))
        }

    try:
        probe = invoke(run, "probe", specs["probe"], intent, lambda *_: None)
        reported = [
            line
            for line in get(evidence / "probe/stdout.log").decode().splitlines()
            if line.startswith("/")
        ]
        p.need(reported == [str(profile)] and profile.resolve() == profile, "foreign stock profile")
        profile.mkdir(mode=0o700, exist_ok=True)
        descriptor = os.open(profile, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        alive = os.fstat(descriptor)
        p.need(
            alive.st_uid == os.getuid() and not alive.st_mode & 0o077 and not reserved_names(),
            "profile is not clean and private",
        )
        for name, content in raw.items():
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(name, flags, 0o600, dir_fd=descriptor), "wb") as output:
                output.write(content)
            put(evidence / "seed" / name, content)
        p.write(
            evidence / "seed/installed.json",
            {"pid": probe["pid"], "profile": str(profile), "ns": time.monotonic_ns()},
        )
        operator = Operator(evidence / "x11", profile, projection["snapshot_projection"]["coins"])

        def drive(child: subprocess.Popen[bytes], proc: p.JsonObject) -> None:
            for step in MARKS:
                operator.mark(step, child, time.monotonic() + 30)
                p.need(
                    capture_proc(child, specs["window"]) == proc, "foreign live process at input"
                )
                stamp = time.monotonic_ns()
                current = member(descriptor, CFG)
                put(evidence / "marks" / f"{step}.cfg", current)
                p.write(
                    evidence / "marks" / f"{step}.json", {"pid": child.pid, "monotonic_ns": stamp}
                )
                p.need(current == SETTINGS, "settings changed before ordinary input")
                operator.confirm(step, child)

        window = invoke(run, "window", specs["window"], intent, drive)
        p.need(reserved_names() == expected, "foreign post-exit profile inventory")
        p.need(
            os.path.samestat(alive, profile.stat(follow_symlinks=False)), "profile inode changed"
        )
        for name in sorted(expected):
            put(evidence / "raw" / name, member(descriptor, name))
        p.write(
            evidence / "post.json",
            {"pid": window["pid"], "profile": str(profile), "ns": time.monotonic_ns()},
        )
        engine_pin(engine)
        pinned = seal_run(run, raw)
        p.need(pinned[0] == intent_sha, "pre-window intent changed")
        p.write(run / "readback.json", verify(run, stock, role, "native", *pinned))
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        if descriptor is not None:
            issues = {}
            for name in sorted(expected & reserved_names()):
                target = evidence / "raw" / name
                if not target.exists():
                    try:
                        put(target, member(descriptor, name))
                    except (OSError, ValueError) as error:
                        issues[name] = str(error)
            if issues:
                p.write(run / "retention.json", issues)
        raise
    finally:
        if descriptor is not None:
            os.close(descriptor)
        p.need(get(runtime / "override.cfg") == override, "owned override changed")
        (runtime / "override.cfg").unlink()


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("run", "stock"):
        cli.add_argument("--" + field, type=Path, required=True)
    for field in ("role", "intent-sha", "seal-sha"):
        cli.add_argument("--" + field, required=True)
    cli.add_argument("--mode", choices=("native", "model"), required=True)
    options = cli.parse_args()
    try:
        verdict = verify(
            options.run.resolve(),
            options.stock.resolve(),
            options.role,
            options.mode,
            options.intent_sha,
            options.seal_sha,
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        subprocess.SubprocessError,
    ) as error:
        cli.exit(2, f"D2-04 fresh: {error}\n")
    print(encode(verdict).decode(), end="")


if __name__ == "__main__":
    main()
