"""Run one exact ordinary-entry role on the isolated Linux/X11 runner."""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
from collections.abc import Callable, Sequence
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from typing import Any, cast
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPOSITORY = "sergey-leonidovich-shevchenko/babushkina-ferma"
REMOTE = f"https://github.com/{REPOSITORY}.git"
LEAF = "tools/qa/compatibility/ordinary_entry"
TARGET = f"{LEAF}/witness.gd"
ENGINE_NAME = "Godot_v4.7.1-stable_linux.x86_64"
STAGE_IMAGES = ("language", "title", "hero", "day-one", "door", "inside", "outside")
ENGINE_ERRORS = (b"SCRIPT ERROR:", b"ERROR:", b"Parse Error", b"Compile Error")
PRIVATE_CONTENT = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|github_pat_[a-zA-Z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{30,}"
)
SHA = re.compile(r"[0-9a-f]{64}")
GIB = 1024**3
MIB = 1024**2
IMPORT_RESERVE = 1 * GIB
EVIDENCE_RESERVE = 640 * MIB
BEFORE_FETCH = 24 * GIB
BASE_COMMANDS = (
    "bash",
    "git",
    "ldd",
    "xvfb-run",
    "Xvfb",
    "xauth",
    "openbox",
    "xdotool",
    "wmctrl",
    "import",
)
PHASES = ("prepare", "quality", "import", "x11", "verify")

Json = dict[str, Any]
Step = tuple[str, Callable[[], None]]


def need(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def json_read(path: Path) -> Json:
    return cast(Json, json.loads(path.read_bytes()))


def json_write(path: Path, data: Json) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def decode_overlay(encoded: Path, digest: str) -> bytes:
    data = base64.b64decode(encoded.read_bytes().strip(), validate=True)
    need(hashlib.sha256(data).hexdigest() == digest, "foreign decoded runtime overlay")
    return data


def plain_environment(home: Path) -> dict[str, str]:
    names = (
        "HOME",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
    )
    home.mkdir(mode=0o700)
    paths = {name: str(home / name.lower()) for name in names}
    for directory in paths.values():
        Path(directory).mkdir(mode=0o700)
    return paths | {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }


def git(
    root: Path, *args: str, raw: bytes | None = None, env: dict[str, str] | None = None
) -> bytes:
    environment = (
        env
        if env is not None
        else {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    )
    return subprocess.check_output(
        ("git", "-C", str(root), *args), input=raw, env=environment, timeout=120
    )


def expect_event(event: Json, qa_head: str, base: str) -> None:
    pull = event["pull_request"]
    need(
        pull["draft"] is True
        and pull["head"]["repo"]["full_name"] == REPOSITORY
        and pull["head"]["sha"] == qa_head
        and pull["base"]["ref"] == "main"
        and pull["base"]["repo"]["full_name"] == REPOSITORY
        and pull["base"]["sha"] == base
        and re.fullmatch(r"[0-9a-f]{40}", qa_head),
        "requires exact same-repository draft on pinned main",
    )


def check_context(workspace: Path, qa_head: str, base: str) -> None:
    need(
        sys.platform == "linux"
        and sys.version_info[:2] == (3, 11)
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
        and os.environ.get("GITHUB_EVENT_NAME") == "pull_request",
        "requires GitHub-hosted Linux Python 3.11 pull request",
    )
    need(workspace == Path(os.environ["GITHUB_WORKSPACE"]).resolve(), "wrong checkout root")
    expect_event(json_read(Path(os.environ["GITHUB_EVENT_PATH"])), qa_head, base)
    need(git(workspace, "rev-parse", "HEAD").decode().strip() == qa_head, "wrong checkout HEAD")
    need(not git(workspace, "status", "--porcelain", "--untracked-files=all"), "dirty QA checkout")
    local = git(workspace, "config", "--local", "--name-only", "--list").decode().splitlines()
    need(
        not any("extraheader" in key or key.startswith("credential.") for key in local),
        "checkout contains credential configuration",
    )


def disk(path: Path, output: Path, minimum: int, inodes: int) -> None:
    volume = os.statvfs(path)
    space = volume.f_frsize * volume.f_bavail
    json_write(
        output,
        {
            "free_bytes": space,
            "free_inodes": volume.f_favail,
            "minimum_bytes": minimum,
            "minimum_inodes": inodes,
            "fragment_bytes": volume.f_frsize,
        },
    )
    need(space >= minimum and volume.f_favail >= inodes, "insufficient free disk capacity")


def inventory(raw: bytes, fragment: int) -> Json:
    entries = raw.rstrip(b"\0").split(b"\0")
    size, blocks = 0, 0
    directories: set[Path] = set()
    for entry in entries:
        meta, name = entry.split(b"\t", 1)
        mode, kind, _, count = meta.split()
        path = Path(os.fsdecode(name))
        need(
            kind == b"blob"
            and mode in (b"100644", b"100755")
            and not path.is_absolute()
            and ".." not in path.parts,
            "unsafe stock inventory",
        )
        length = int(count)
        size += length
        blocks += (length + fragment - 1) // fragment * fragment
        directories.update(path.parents)
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "files": len(entries),
        "blob_bytes": size,
        "allocated": blocks + (len(entries) + len(directories)) * 16384,
    }


def command(
    args: Sequence[str],
    cwd: Path,
    timeout: int,
    folder: Path,
    env: dict[str, str],
    engine_log: Path | None = None,
) -> int:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if engine_log is not None:
        need(not engine_log.exists(), "stale engine log")
    timed_out = False
    with (folder / "stdout.log").open("xb") as stdout, (folder / "stderr.log").open("xb") as stderr:
        with subprocess.Popen(
            args, cwd=cwd, env=env, stdout=stdout, stderr=stderr, start_new_session=True
        ) as child:
            try:
                child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            code = child.returncode
    accepted = code == 0 and not timed_out
    if engine_log is not None:
        if engine_log.is_file() and not engine_log.is_symlink():
            engine_log.rename(folder / "engine.log")
            logs = [
                bounded_bytes(folder / name, 4 * MIB)
                for name in ("stdout.log", "stderr.log", "engine.log")
            ]
            accepted = (
                accepted
                and bool(logs[-1])
                and not any(mark in raw for raw in logs for mark in ENGINE_ERRORS)
            )
        else:
            accepted = False
    json_write(
        folder / "invocation.json",
        {
            "argv": list(args),
            "cwd": str(cwd),
            "exit": code,
            "timeout": timeout,
            "timed_out": timed_out,
            "accepted": accepted,
        },
    )
    return 0 if accepted else 1


def conduct(phases: list[Step], evidence: Path) -> None:
    need(tuple(name for name, _ in phases) == PHASES, "wrong route order")
    for name, run in phases:
        try:
            run()
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
            json_write(evidence / f"{name}.result.json", {"accepted": False, "issue": str(error)})
            raise
        json_write(evidence / f"{name}.result.json", {"accepted": True})


def verify_elf(path: Path, digest: str) -> None:
    need(
        path.resolve(strict=True) == path and path.is_file() and os.access(path, os.X_OK),
        "foreign Godot executable path",
    )
    with path.open("rb") as stream:
        header = stream.read(20)
    need(
        header[:6] == b"\x7fELF\x02\x01" and header[18:20] == b"\x3e\x00" and sha(path) == digest,
        "foreign exact Linux x86-64 ELF",
    )


def checked_quality_module(runtime: Path, name: str, pins: Json) -> ModuleType:
    module = importlib.import_module(name.removesuffix(".py").replace("/", "."))
    expected = runtime / name
    need(
        module.__file__ == str(expected) and sha(expected) == pins[name],
        "foreign stock Quality module",
    )
    return module


class Runner:
    def __init__(self, work: Path, pins: Json) -> None:
        self.work = work
        self.raw = work / "raw"
        self.private = work / "private"
        self.runtime = self.private / "runtime"
        self.kit = self.private / "kit"
        self.bare = self.private / "stock.git"
        self.engine = self.private / ENGINE_NAME
        self.capture = self.private / "capture"
        self.pins = pins
        self.env = plain_environment(self.private / "host-profile") | {
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
        }
        self.minimum_inodes = 0
        self.minimum_projection = 0

    def prepare(self) -> None:
        from PIL import __version__ as pillow_version

        need(pillow_version == "11.3.0", "wrong Pillow")
        tools = {name: shutil.which(name, path=self.env["PATH"]) for name in BASE_COMMANDS}
        need(all(tools.values()), "required Linux/X11 executables absent")
        verify_elf(self.engine, self.pins["elf"])
        linked = subprocess.check_output(("ldd", str(self.engine)), env=self.env, timeout=20)
        need(b"not found" not in linked, "Godot ELF has missing system libraries")
        version = subprocess.check_output((str(self.engine), "--version"), env=self.env, timeout=20)
        need(version.strip() == b"4.7.1.stable.official.a13da4feb", "foreign Godot version")
        json_write(
            self.raw / "setup/dependencies.json",
            {
                "executables": tools,
                "pillow": pillow_version,
                "engine": version.decode().strip(),
                "ldd": linked.decode(),
                "elf_sha256": self.pins["elf"],
            },
        )
        for name, digest in self.pins["kit"].items():
            need(sha(HERE / name) == digest, "foreign exact ordinary-entry kit")
        kit = json_read(HERE / "plan.json")
        need(
            (kit["head"], kit["base_tree"], kit["tree"])
            == (self.pins["head"], self.pins["tree"], self.pins["runtime_tree"]),
            "foreign exact ordinary-entry plan",
        )
        live = git(
            self.private, "ls-remote", "--exit-code", REMOTE, "refs/heads/main", env=self.env
        )
        need(
            live.split() == [self.pins["head"].encode(), b"refs/heads/main"], "published main moved"
        )
        self.bare.mkdir()
        git(self.bare, "init", "--bare", "-q", env=self.env)
        ensure = command(
            [
                "git",
                "fetch",
                "--no-tags",
                "--depth=1",
                REMOTE,
                f"{kit['head']}:refs/heads/stock",
                f"{kit['support_head']}:refs/heads/support",
            ],
            self.bare,
            600,
            self.raw / "setup/fetch",
            self.env,
        )
        need(ensure == 0, "exact public fetch failed")
        need(
            git(self.bare, "rev-parse", "refs/heads/stock^{tree}", env=self.env).decode().strip()
            == kit["base_tree"]
            and git(self.bare, "rev-parse", "refs/heads/stock", env=self.env).decode().strip()
            == kit["head"]
            and git(self.bare, "rev-parse", "refs/heads/support", env=self.env).decode().strip()
            == kit["support_head"],
            "exact Git refs changed",
        )
        stock = git(self.bare, "ls-tree", "-rlz", kit["base_tree"], env=self.env)
        totals = inventory(stock, os.statvfs(self.work).f_frsize)
        need(
            all(
                totals[key] == self.pins["inventory"][key]
                for key in ("sha256", "files", "blob_bytes")
            ),
            "stock Git inventory differs",
        )
        self.minimum_inodes = totals["files"] * 2 + 8192
        self.minimum_projection = totals["allocated"] + 32 * MIB
        disk(
            self.work,
            self.raw / "setup/before-checkout.space.json",
            2 * self.minimum_projection + IMPORT_RESERVE + EVIDENCE_RESERVE,
            self.minimum_inodes,
        )
        self.kit.mkdir()
        shutil.copyfile(HERE / "ordinary.py.in", self.kit / "ordinary.py")
        shutil.copyfile(HERE / "plan.json", self.kit / "plan.json")
        (self.kit / "ordinary-entry.patch").write_bytes(
            decode_overlay(HERE / "ordinary-entry.patch.b64", kit["patch_sha256"])
        )
        for name, digest in kit["support_files"].items():
            data = git(self.bare, "show", f"{kit['support_head']}:{name}", env=self.env)
            need(hashlib.sha256(data).hexdigest() == digest, "foreign support blob")
            path = self.kit / "support" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.runtime.mkdir()
        git(self.runtime, "init", "-q", env=self.env)
        (self.runtime / ".git/objects/info/alternates").write_text(
            str(self.bare / "objects") + "\n"
        )
        git(self.runtime, "checkout", "--detach", "-q", kit["head"], env=self.env)
        git(
            self.runtime,
            "apply",
            "--index",
            "--check",
            str(self.kit / "ordinary-entry.patch"),
            env=self.env,
        )
        git(self.runtime, "apply", "--index", str(self.kit / "ordinary-entry.patch"), env=self.env)
        need(
            git(self.runtime, "write-tree", env=self.env).decode().strip() == kit["tree"],
            "wrong staged runtime tree",
        )
        need(
            not git(self.runtime, "diff", "--name-only", env=self.env)
            and not (self.runtime / "override.cfg").exists(),
            "runtime source changed or contains override",
        )
        for name, digest in self.pins["quality"].items():
            need(sha(self.runtime / name) == digest, "foreign Quality input bytes")
        json_write(
            self.raw / "setup/runtime.json",
            {
                "head": kit["head"],
                "tree": kit["tree"],
                "support": kit["support_head"],
                "inventory": totals,
                "kit": self.pins["kit"],
                "quality": self.pins["quality"],
            },
        )

    def quality(self) -> None:
        stock_quality(
            self.runtime,
            self.engine,
            self.private,
            self.raw / "quality",
            self.pins["quality"],
            self.minimum_projection,
            self.minimum_inodes,
        )

    def runtime_import(self) -> None:
        disk(
            self.work,
            self.raw / "runtime/before-import.space.json",
            IMPORT_RESERVE + EVIDENCE_RESERVE,
            8192,
        )
        log = self.private / "runtime-import.log"
        args = [
            str(self.engine),
            "--headless",
            "--path",
            str(self.runtime),
            "--log-file",
            str(log),
            "--editor",
            "--quit",
        ]
        need(
            command(
                args,
                self.runtime,
                180,
                self.raw / "runtime/import",
                plain_environment(self.private / "import-profile"),
                log,
            )
            == 0,
            "isolated runtime import refused",
        )

    def x11(self) -> None:
        disk(self.work, self.raw / "window/before-x11.space.json", EVIDENCE_RESERVE, 8192)
        script = (
            'openbox --sm-disable > "$5" 2>&1 &\n'
            'wm=$!\ntrap "kill $wm 2>/dev/null || true; wait $wm 2>/dev/null || true" EXIT\n'
            '"$1" -B "$2/ordinary.py" capture --runtime "$3" --engine "$4" --output "$6"'
        )
        args = [
            "xvfb-run",
            "-a",
            "-s",
            "-screen 0 1280x720x24",
            "bash",
            "-eu",
            "-c",
            script,
            "ordinary-entry",
            sys.executable,
            str(self.kit),
            str(self.runtime),
            str(self.engine),
            str(self.raw / "window/wm.log"),
            str(self.capture),
        ]
        need(
            command(
                args,
                self.kit,
                480,
                self.raw / "window/capture",
                plain_environment(self.private / "x11-profile"),
            )
            == 0,
            "single X11 role refused",
        )

    def verify(self) -> None:
        text = bounded_bytes(self.raw / "window/capture/stdout.log", 64 * 1024).decode()
        token = text.strip()
        need(SHA.fullmatch(token), "capture did not emit exactly one seal SHA")
        target = self.raw / "window/seal.sha256"
        target.write_text(token + "\n", encoding="ascii")
        args = [
            sys.executable,
            "-B",
            str(self.kit / "ordinary.py"),
            "verify",
            "--evidence",
            str(self.capture / "evidence"),
            "--seal-sha",
            token,
            "--mode",
            "native",
        ]
        out = self.raw / "window/verify"
        need(command(args, self.kit, 30, out, self.env) == 0, "public native verify refused")
        need(
            bounded_bytes(out / "stdout.log", 1 * MIB)
            == bounded_bytes(self.capture / "readback.json", 1 * MIB)
            and json_read(out / "stdout.log")["native"] is True,
            "independent readback differs",
        )


def stock_quality(
    runtime: Path,
    engine: Path,
    private: Path,
    output: Path,
    pins: Json,
    projection: int,
    inodes: int,
) -> None:
    disk(
        private,
        output / "before-mirror.space.json",
        projection + IMPORT_RESERVE + EVIDENCE_RESERVE,
        inodes,
    )
    sys.path.insert(0, str(runtime))
    try:
        godot, selection = (
            checked_quality_module(runtime, name, pins)
            for name in ("tools/quality/godot.py", "tools/quality/selection.py")
        )
        for name in ("tools/quality/process.py", "tools/common/git.py"):
            checked_quality_module(runtime, name, pins)
        legacy = selection.baseline(runtime)
        with TemporaryDirectory(dir=private, prefix="quality-mirror-") as folder:
            mirror = Path(folder).resolve()
            godot.mirror(runtime, mirror, [TARGET], legacy)
            need(
                sha(mirror / TARGET) == sha(runtime / TARGET) and TARGET not in legacy,
                "addressed observer must stay strict",
            )
            disk(
                private,
                output / "before-import.space.json",
                IMPORT_RESERVE + EVIDENCE_RESERVE,
                8192,
            )
            env = plain_environment(private / "quality-profile")
            json_write(
                output / "mirror.json",
                {
                    "target": TARGET,
                    "observer_sha256": sha(mirror / TARGET),
                    "override_sha256": sha(mirror / "override.cfg"),
                },
            )
            calls = iter(
                (
                    ("import", 180, ["--editor", "--quit"], "quality-import.log"),
                    (
                        "check",
                        90,
                        ["--check-only", "--script", f"res://{TARGET}"],
                        "quality-check.log",
                    ),
                )
            )

            def record(argv: list[str], cwd: Path, timeout: int) -> int:
                phase, expected_timeout, tail, filename = next(calls)
                log = mirror / filename
                expected = [
                    str(engine),
                    "--headless",
                    "--path",
                    str(mirror),
                    "--log-file",
                    str(log),
                    *tail,
                ]
                need(
                    argv == expected and cwd == mirror and timeout == expected_timeout,
                    "foreign Quality argv",
                )
                return command(argv, cwd, timeout, output / phase, env, log)

            with patch.object(godot, "run", record):
                result = godot.analyze_project(mirror, [TARGET], str(engine))
            need(result == 0 and next(calls, None) is None, "addressed stock Quality refused")
    finally:
        sys.path.pop(0)


def bounded_bytes(path: Path, limit: int) -> bytes:
    info = path.lstat()
    need(
        path == path.resolve(strict=True)
        and stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_size <= limit,
        "unsafe or oversized artifact file",
    )
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        opened = os.fstat(stream.fileno())
        need(
            stat.S_ISREG(opened.st_mode)
            and (opened.st_dev, opened.st_ino, opened.st_size, opened.st_nlink)
            == (info.st_dev, info.st_ino, info.st_size, info.st_nlink),
            "artifact changed before opening",
        )
        data = stream.read(limit + 1)
    need(len(data) == info.st_size and len(data) <= limit, "artifact file changed while reading")
    return data


def safe_walk(root: Path, allowed: set[str]) -> dict[str, bytes]:
    need(root == root.resolve(strict=True) and root.is_dir(), "unsafe artifact root")
    allowed_dirs = {str(p) for name in allowed for p in Path(name).parents}
    data = {}
    for entry in sorted(root.rglob("*")):
        name = entry.relative_to(root).as_posix()
        need(not entry.is_symlink(), "symlink in artifact")
        if entry.is_dir():
            need(name in allowed_dirs, "foreign directory in artifact: " + name)
            continue
        need(name in allowed, "foreign file in artifact: " + name)
        limit = 8 * MIB if entry.name in ("graph.json", "partial.json") else 4 * MIB
        raw = bounded_bytes(entry, limit)
        if entry.suffix == ".png":
            need(raw.startswith(b"\x89PNG\r\n\x1a\n"), "foreign image bytes")
        else:
            need(
                not PRIVATE_CONTENT.search(raw) and b"\x00" not in raw, "unsafe content in artifact"
            )
        data[name] = raw
    return data


def stage_upload(work: Path, destination: Path) -> str:
    logs = ("stdout.log", "stderr.log", "engine.log", "invocation.json")
    allowed = {f"{phase}.result.json" for phase in PHASES}
    allowed |= {
        f"{folder}/{name}"
        for folder in (
            "setup/fetch",
            "quality/import",
            "quality/check",
            "runtime/import",
            "window/capture",
            "window/verify",
        )
        for name in logs
    }
    allowed |= {
        "setup/qa.json",
        "setup/before-fetch.space.json",
        "setup/before-checkout.space.json",
        "setup/apt.log",
        "setup/engine-zip.txt",
        "setup/pillow.log",
        "setup/dependencies.json",
        "setup/runtime.json",
        "quality/mirror.json",
        "quality/before-mirror.space.json",
        "quality/before-import.space.json",
        "runtime/before-import.space.json",
        "window/before-x11.space.json",
        "window/wm.log",
        "window/seal.sha256",
    }
    data = safe_walk(work / "raw", allowed)
    capture = work / "private/capture"
    if capture.exists() or capture.is_symlink():
        need(capture == capture.resolve(strict=True) and capture.is_dir(), "unsafe capture root")
        top = {"partial.json", "readback.json", "seal.json"}
        evidence = {"engine.log", "stdout.log", "stderr.log", "graph.json"} | {
            name + ".png" for name in STAGE_IMAGES
        }
        for node in capture.iterdir():
            need(not node.is_symlink(), "symlink under capture")
            if node.name in ("identity", "mailbox", "x11-session"):
                need(node.is_dir(), "unsafe private capture folder")
            elif node.name == "evidence":
                data |= {
                    f"capture/evidence/{name}": raw
                    for name, raw in safe_walk(node, evidence).items()
                }
            else:
                need(node.name in top, "foreign file under capture")
                raw = bounded_bytes(node, 8 * MIB)
                need(
                    not PRIVATE_CONTENT.search(raw) and b"\x00" not in raw, "unsafe capture receipt"
                )
                data[f"capture/{node.name}"] = raw
    need(
        "setup/qa.json" in data and sum(map(len, data.values())) <= 64 * MIB,
        "missing or oversized evidence set",
    )
    need(
        not destination.exists() and not destination.is_symlink(), "upload destination must be new"
    )
    with TemporaryDirectory(dir=destination.parent, prefix="ordinary-upload-") as temporary:
        local = Path(temporary) / "payload"
        local.mkdir(mode=0o700)
        rows = []
        for name, raw in sorted(data.items()):
            target = local / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            rows.append(f"{hashlib.sha256(raw).hexdigest()}  {name}\n")
        (local / "SHA256SUMS").write_text("".join(rows), encoding="ascii")
        local.rename(destination)
    return sha(destination / "SHA256SUMS")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=("preflight", "run", "upload"))
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--qa-head")
    ap.add_argument("--upload", type=Path)
    ns = ap.parse_args()
    try:
        work = ns.work.absolute()
        root = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        need(work == root / "ordinary-x11-work", "foreign scratch path")
        if ns.phase == "upload":
            need(ns.upload == root / "ordinary-x11-upload", "foreign upload path")
            print(stage_upload(work, ns.upload))
            return
        pins = json_read(HERE / "hosted-pins.json")
        workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        check_context(workspace, ns.qa_head, pins["head"])
        need(HERE == workspace / LEAF, "foreign hosted runner source")
        if ns.phase == "preflight":
            work.mkdir(mode=0o700)
            for name in ("setup", "quality", "runtime", "window"):
                (work / "raw" / name).mkdir(mode=0o700, parents=True)
            (work / "private").mkdir(mode=0o700)
            json_write(
                work / "raw/setup/qa.json", {"qa_head": ns.qa_head, "base_head": pins["head"]}
            )
            disk(work, work / "raw/setup/before-fetch.space.json", BEFORE_FETCH, 100_000)
            return
        need(
            work.resolve(strict=True) == work
            and json_read(work / "raw/setup/qa.json")["qa_head"] == ns.qa_head,
            "missing exact preflight",
        )
        runner = Runner(work, pins)
        conduct(
            list(
                zip(
                    PHASES,
                    (
                        runner.prepare,
                        runner.quality,
                        runner.runtime_import,
                        runner.x11,
                        runner.verify,
                    ),
                    strict=True,
                )
            ),
            runner.raw,
        )
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        ap.exit(2, f"ordinary-hosted: {error}\n")


if __name__ == "__main__":
    main()
