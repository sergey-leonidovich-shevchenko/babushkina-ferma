"""Schedule stock Quality and the two independent D2-434 Linux/X11 roles."""

import argparse
import json
import os
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import tools
from tools.qa.compatibility.cold_continue import projection as p
from tools.qa.compatibility.cold_continue.fresh import capture, engine_pin

LOG_ERRORS = (b"SCRIPT ERROR:", b"ERROR:", b"Parse Error", b"Compile Error")
FAILURES = (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError)


def isolated_env(base: Path) -> dict[str, str]:
    env = {}
    for key in (
        "HOME",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
    ):
        directory = base / key.lower()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        env[key] = str(directory)
    return env | {"LANG": "C.UTF-8", "PATH": os.defpath, "LIBGL_ALWAYS_SOFTWARE": "1"}


def command_logs(
    argv: list[str], cwd: Path, env: dict[str, str], timeout: int, folder: Path
) -> int:
    folder.mkdir(mode=0o700, parents=True)
    engine_log = Path(argv[argv.index("--log-file") + 1])
    p.need(not engine_log.exists(), "stale engine log")
    out, err, exit_code, issue = b"", b"", None, None
    try:
        result = subprocess.run(
            argv, cwd=cwd, env=env, capture_output=True, check=False, timeout=timeout
        )
        out, err, exit_code = result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired as error:
        out, err, issue = error.stdout or b"", error.stderr or b"", "timeout"
    except OSError as error:
        issue = str(error)
    (folder / "stdout.log").write_bytes(out)
    (folder / "stderr.log").write_bytes(err)
    native = engine_log.read_bytes() if engine_log.is_file() else b""
    if engine_log.is_file():
        engine_log.replace(folder / "engine.log")
    accepted = (
        exit_code == 0
        and bool(native)
        and not any(token in out or token in err or token in native for token in LOG_ERRORS)
    )
    p.write(
        folder / "invocation.json",
        {
            "argv": argv,
            "cwd": str(cwd),
            "exit": exit_code,
            "timeout": timeout,
            "issue": issue,
            "accepted": accepted,
        },
    )
    return 0 if accepted else 1


def make_quality(
    objects: Path,
    runtime: Path,
    mirror: Path,
    entries: p.Inventory,
    ref: p.JsonObject,
    engine: Path,
    output: Path,
) -> Callable[[], None]:
    # Stock mirror transforms only GDScript and creates new config files. Other tracked
    # files can share temporary inodes until the source is removed, before Godot starts.
    # The sparse QA entry point has already loaded the tools package from checkout.
    with patch.object(tools, "__path__", [str(runtime / "tools")]):
        from tools.common import git
        from tools.quality import godot, process, selection

        p.need(
            all(
                module.__file__ == str(runtime / name)
                and p.digest(runtime / name) == ref["projection_sha256"][name]
                for module, name in (
                    (git, "tools/common/git.py"),
                    (godot, "tools/quality/godot.py"),
                    (process, "tools/quality/process.py"),
                    (selection, "tools/quality/selection.py"),
                )
            ),
            "foreign Quality Python imports or source bytes",
        )
        legacy = selection.baseline(runtime)
        legacy_dependencies = ref["quality_legacy_dependencies"]
        targets = ref["targets"]
        strict_sources = [name for name in targets if name not in legacy_dependencies]
        # Classify these three dependencies on exact stock bytes using the existing baseline.
        # Reinstall only the pinned observation overlay before import and all six check-only calls.
        legacy_sources: dict[str, tuple[bytes, bytes]] = {}
        for name, pin in legacy_dependencies.items():
            stock = p.git(objects, "show", f"{p.BASE}:{name}")
            source = runtime / name
            observed = source.read_bytes()
            p.need(
                name in targets
                and p.sha(stock) == pin == legacy.get(name)
                and p.sha(observed) == ref["projection_sha256"][name],
                f"foreign stock dependency or observer overlay: {name}",
            )
            legacy_sources[name] = (stock, observed)
            source.write_bytes(stock)
        mirror.mkdir(mode=0o700)
        with (
            patch.object(godot, "git_paths", return_value=[rel.as_posix() for rel in entries]),
            patch.object(godot, "shutil", SimpleNamespace(copyfile=os.link)),
        ):
            godot.mirror(runtime, mirror, strict_sources, legacy)
        prefix = godot.IGNORE.encode()
        for name, (stock, observed) in legacy_sources.items():
            target = mirror / name
            p.need(
                target.read_bytes() == prefix + stock, f"stock Quality treatment differs: {name}"
            )
            target.write_bytes(prefix + observed)
        p.need(
            all(
                (mirror / name).read_bytes() == prefix + legacy_sources[name][1]
                if name in legacy_sources
                else p.digest(mirror / name) == ref["projection_sha256"][name]
                for name in ref["quality_mirror"]
            ),
            "strict targets or projection bytes changed",
        )
        p.need(
            p.digest(mirror / "override.cfg") == ref["quality_override_sha256"],
            "foreign Quality settings",
        )
        p.write(
            output / "mirror.json",
            {
                "check_only": targets,
                "strict_sources": strict_sources,
                "stock_legacy_dependencies": legacy_dependencies,
                "mirror_sha256": {name: p.digest(mirror / name) for name in ref["quality_mirror"]},
            },
        )

    def analyze() -> None:
        env = isolated_env(output / "profile")
        calls = iter(enumerate(ref["quality"]))

        def record(argv: list[str], cwd: Path, timeout: int) -> int:
            index, expected = next(calls)
            actual = expected["argv"].copy()
            actual[0], actual[3], actual[5] = (
                str(engine),
                str(mirror),
                str(mirror / Path(actual[5]).name),
            )
            p.need(
                actual == argv and cwd == mirror and timeout == expected["timeout"],
                "foreign Quality argv",
            )
            return command_logs(argv, cwd, env, timeout, output / f"{index:02}")

        with patch.object(godot, "run", record):
            result = godot.analyze_project(mirror, ref["targets"], str(engine))
        p.need(result == 0 and next(calls, None) is None, "strict Quality refused or incomplete")
        p.write(output / "passed.json", {"plan": p.PLAN, "elf": p.ELF, "tree": p.TREE, "checks": 7})

    return analyze


def quality(
    objects: Path, entries: p.Inventory, root: Path, engine: Path, output: Path, ref: p.JsonObject
) -> None:
    # One materialization plus the reserve for a second directory tree and rewritten GDScripts.
    mirror_extra = (len(entries) + ref["directories"]) * 16384
    for name, (_, _, size) in entries.items():
        if name.suffix == ".gd":
            mirror_extra += ((size + 4095) // 4096 + 1) * 4096
    p.gate(root, output, "before-quality", p.SPACE + mirror_extra)
    with tempfile.TemporaryDirectory(dir=root, prefix="d204-quality-") as temp:
        owner = Path(temp)
        source, mirror = owner / "source", owner / "Quality mirror"
        p.stream(objects, source, entries)
        analyze = make_quality(objects, source, mirror, entries, ref, engine, output)
        p.cleanup(source, owner)
        estimate = ref["space"]
        p.gate(
            root,
            output,
            "before-quality-import",
            estimate["import_reserve"]
            + estimate["role_evidence_and_import_and_window_profiles_reserve"],
        )
        analyze()


def import_runtime(engine: Path, runtime: Path, out: Path, ref: p.JsonObject) -> None:
    spec = ref["import"]
    argv = spec["argv"].copy()
    argv[0], argv[3], argv[5] = str(engine), str(runtime), str(out / "runtime-import.log")
    result = command_logs(
        argv, runtime, isolated_env(out / "import-profile"), spec["timeout"], out / "import"
    )
    p.need(result == 0, "stock runtime import refused")


def role_window(
    objects: Path,
    entries: p.Inventory,
    root: Path,
    out: Path,
    engine: Path,
    role: str,
    stock: Path,
    ref: p.JsonObject,
) -> None:
    p.gate(root, out, "before-role", p.SPACE)
    with tempfile.TemporaryDirectory(dir=root, prefix=f"d204-{role}-") as temp:
        runtime = Path(temp) / "runtime"
        p.stream(objects, runtime, entries)
        space = ref["space"]
        p.gate(
            root,
            out,
            "before-runtime-import",
            space["import_reserve"] + space["role_evidence_and_import_and_window_profiles_reserve"],
        )
        import_runtime(engine, runtime, out, ref)
        capture(runtime, engine, role, out / "capture", stock)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "quality", *p.ROLES))
    for name in ("work", "out", "engine"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--stock", type=Path)
    args = parser.parse_args()
    if args.stage != "quality" and args.stock is None:
        parser.error("--stock is required outside Quality")
    os.umask(0o077)
    root, output, engine = (p_.resolve() for p_ in (args.work, args.out, args.engine))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    objects = root / "qa.git"
    ref = p.reference()
    engine_pin(engine)
    if args.stage == "prepare":
        entries = p.exact_index(args.stock.resolve(strict=True), objects)
        p.write(
            output / "prepared.json",
            {"head": p.HEAD, "tree": p.TREE, "elf": p.ELF, "files": len(entries)},
        )
    else:
        entries = p.inventory(objects)
        if args.stage == "quality":
            quality(objects, entries, root, engine, output, ref)
        else:
            proof = json.loads((output.parent / "quality/passed.json").read_bytes())
            p.need(
                proof == {"plan": p.PLAN, "elf": p.ELF, "tree": p.TREE, "checks": 7},
                "native strict missing",
            )
            role_window(
                objects,
                entries,
                root,
                output,
                engine,
                args.stage,
                args.stock.resolve(strict=True),
                ref,
            )


if __name__ == "__main__":
    try:
        main()
    except FAILURES as error:
        raise SystemExit(str(error)) from error
