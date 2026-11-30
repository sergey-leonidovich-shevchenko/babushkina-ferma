"""Export an exact Git tree and run the isolated VPERF-009 X11 calibration."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from tools.common.git import git_environment
from tools.qa.performance.soak.route_check import verify
from tools.qa.performance.soak.rss_sample import sample

ROOT = Path(__file__).resolve().parents[4]
PLAN = "tools/qa/performance/soak/route.json"
PATCH = "docs/reports/visual-overhaul/vperf-009/offline/cleanup-observer.patch"
EXPORT = ("project.godot", "main.tscn", "VERSION", "assets", "scripts", "tools/qa", PATCH)
SLOT_NAMES = ("farm-save.json", "farm-settings.cfg")
SCRIPT = "res://tools/qa/performance/soak/"
PROFILE = "Codex-VPERF-009-"
GODOT_SHA256 = "32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde"
GODOT_VERSION = "4.7.1-stable (official)"
JsonObject = dict[str, Any]


def git(*args: str) -> bytes:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(ROOT), *args], env=git_environment()
    )


def atomic_json(path: Path, value: JsonObject) -> None:
    pending = path.with_suffix(".new")
    pending.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pending.replace(path)


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def accepted_stock_blob(reference: str, head: str, path: str, update: JsonObject) -> str:
    """Bind an allowed source change to its accepted ancestor and exact bytes."""
    revision = update.get("head")
    blob = update.get("blob")
    if (
        not isinstance(revision, str)
        or not re.fullmatch(r"[0-9a-f]{40}", revision)
        or not isinstance(blob, str)
        or not re.fullmatch(r"[0-9a-f]{40}", blob)
        or git("merge-base", reference, revision).decode().strip() != reference
        or git("merge-base", revision, head).decode().strip() != revision
        or git("rev-parse", f"{revision}:{path}").decode().strip() != blob
    ):
        raise ValueError(f"accepted stock source binding differs: {path}")
    return blob


def checked_revision(head: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", head) or git("rev-parse", "HEAD").decode().strip() != head:
        raise ValueError("run the collector from the exact requested Git checkout")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("exact Git checkout has modified tracked files")
    plan = json.loads(git("show", f"{head}:{PLAN}"))
    reference = plan["reference_head"]
    if git("merge-base", reference, head).decode().strip() != reference:
        raise ValueError("driver checkout doesn't contain its accepted reference")
    if git("rev-parse", f"{reference}^{{tree}}").decode().strip() != plan["reference_tree"]:
        raise ValueError("reference commit differs from the pinned Git tree")
    updates = plan.get("accepted_source_updates", {})
    if "project.godot" in updates or not updates.keys() <= plan["reference_source_blobs"].keys():
        raise ValueError("accepted source updates must target pinned scripts")
    for path, blob in plan["reference_source_blobs"].items():
        if git("rev-parse", f"{reference}:{path}").decode().strip() != blob:
            raise ValueError(f"reference source binding differs: {path}")
        if path == "project.godot":
            before = git("show", f"{reference}:{path}").splitlines()
            after = git("show", f"{head}:{path}").splitlines()
            ad_hoc = b"config/version="
            if [line for line in before if not line.startswith(ad_hoc)] != [
                line for line in after if not line.startswith(ad_hoc)
            ]:
                raise ValueError("project settings differ beyond the version")
        else:
            expected = (
                accepted_stock_blob(reference, head, path, updates[path])
                if path in updates
                else blob
            )
            if git("rev-parse", f"{head}:{path}").decode().strip() != expected:
                raise ValueError(f"stock route input changed: {path}")
    return git("rev-parse", f"{head}^{{tree}}").decode().strip()


def export(head: str, project: Path) -> str:
    project.mkdir()
    with tempfile.TemporaryFile() as archive:
        subprocess.run(
            ["git", "--no-replace-objects", "-C", str(ROOT), "archive", head, *EXPORT],
            stdout=archive,
            env=git_environment(),
            check=True,
        )
        archive.seek(0)
        subprocess.run(["tar", "-xf", "-", "-C", str(project)], stdin=archive, check=True)
    expected = git("show", f"{head}:{PATCH}")
    patch = project / PATCH
    if patch.read_bytes() != expected:
        raise ValueError("exported QA observer patch differs from selected Git revision")
    subprocess.run(
        ["git", "--no-replace-objects", "apply", "--unidiff-zero", str(patch)],
        cwd=project,
        env=git_environment(),
        stdout=subprocess.DEVNULL,
        check=True,
    )
    return hashlib.sha256(git("ls-tree", "-rz", head, "--", *EXPORT)).hexdigest()


def settings(project: Path, profile: str) -> None:
    (project / "override.cfg").write_text(
        "[application]\nconfig/use_custom_user_dir=true\n"
        f'config/custom_user_dir_name="{profile}"\n',
        encoding="utf-8",
    )


def engine_command(project: Path, engine: Path) -> list[str]:
    return [str(engine), "--path", str(project)]


def command_log(command: list[str], path: Path, env: dict[str, str], timeout: int) -> str:
    with path.open("w", encoding="utf-8") as out:
        result = subprocess.run(
            command, env=env, stdout=out, stderr=subprocess.STDOUT, timeout=timeout
        )
    log = path.read_text(encoding="utf-8")
    if result.returncode or re.search(r"(?m)^(SCRIPT ERROR|ERROR:)", log):
        raise ValueError(f"Godot command failed, see {path}")
    return log


def seeds(
    project: Path, engine: Path, env: dict[str, str], userdata: Path, output: Path
) -> JsonObject:
    profile = PROFILE + uuid.uuid4().hex
    settings(project, profile)
    command = engine_command(project, engine) + [
        "--headless",
        "--script",
        SCRIPT + "native_fixture.gd",
        "--",
        profile,
    ]
    log = command_log(command, output / "fixture.log", env, 150)
    lines = [line for line in log.splitlines() if line.startswith("VPERF-009 FIXTURE ")]
    if len(lines) != 1:
        raise ValueError("fixture producer did not emit exactly one receipt")
    receipt = json.loads(lines[0].removeprefix("VPERF-009 FIXTURE "))
    directory = userdata / profile
    if receipt["profile"] != profile or Path(receipt["directory"]).resolve() != directory:
        raise ValueError("fixture did not use the reserved QA directory")
    stored = output / "fixture"
    stored.mkdir()
    for name, key in zip(SLOT_NAMES, ("save_sha256", "settings_sha256"), strict=True):
        shutil.copyfile(directory / name, stored / name)
        if sha256(stored / name) != receipt[key]:
            raise ValueError("fixture file differs from Godot's receipt")
    return {"save_sha256": receipt["save_sha256"], "settings_sha256": receipt["settings_sha256"]}


def launch(
    output: Path,
    project: Path,
    engine: Path,
    env: dict[str, str],
    userdata: Path,
    fixture: Path,
    inputs: JsonObject,
    mode: str,
    paths: JsonObject,
) -> JsonObject:
    output.mkdir()
    profile = PROFILE + uuid.uuid4().hex
    directory = userdata / profile
    directory.mkdir()
    settings(project, profile)
    for name in SLOT_NAMES:
        shutil.copyfile(fixture / name, directory / name)
    run_id = uuid.uuid4().hex
    request: JsonObject = {
        **inputs,
        "run_id": run_id,
        "profile": profile,
        "mode": mode,
        "paths": paths,
        "pid": 0,
        "process_start_ticks": 0,
    }
    atomic_json(output / "request.json", request)
    command = engine_command(project, engine) + [
        "--display-driver",
        "x11",
        "--rendering-method",
        "gl_compatibility",
        "--audio-driver",
        "Dummy",
        "--script",
        SCRIPT + "native_capture.gd",
        "--",
        str(output),
    ]
    raw: list[JsonObject] = []
    timeout = 3_030 if mode == "measurement" else 300
    with (output / "game.log").open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(command, env=env, stdout=out, stderr=subprocess.STDOUT)
        try:
            first = sample(proc.pid)
            request["pid"] = proc.pid
            request["process_start_ticks"] = first["start_ticks"]
            atomic_json(output / "request.json", request)
            raw.append(first)
            deadline = time.monotonic() + timeout
            while proc.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("native route process exceeded its bounded duration")
                time.sleep(0.25)
                if proc.poll() is None:
                    try:
                        raw.append(sample(proc.pid))
                    except FileNotFoundError:
                        if proc.poll() is None:
                            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            atomic_json(
                output / "rss.json",
                {
                    "pid": proc.pid,
                    "process_start_ticks": request["process_start_ticks"],
                    "run_id": run_id,
                    "page_size": os.sysconf("SC_PAGE_SIZE"),
                    "samples": raw,
                },
            )
    log = (output / "game.log").read_text(encoding="utf-8")
    if proc.returncode or re.search(r"(?m)^(SCRIPT ERROR|ERROR:)", log):
        raise ValueError(f"calibration or route failed, see {output / 'game.log'}")
    return request


def collect(folder: Path, head: str, engine: Path, measure: bool) -> None:
    tree = checked_revision(head)
    folder.mkdir()
    if not os.environ.get("DISPLAY") or not Path("/proc/self/stat").is_file():
        raise ValueError("requires a Linux X11 runner")
    engine_digest = sha256(engine)
    if engine_digest != GODOT_SHA256:
        raise ValueError("Godot binary differs from the pinned Linux X11 engine")
    with tempfile.TemporaryDirectory(prefix="vperf-009-") as temporary:
        scratch = Path(temporary).resolve()
        project = scratch / "project"
        userdata = scratch / "data"
        userdata.mkdir()
        env = {
            **os.environ,
            "XDG_DATA_HOME": str(userdata),
            "XDG_CONFIG_HOME": str(scratch / "config"),
        }
        listing = export(head, project)
        command_log(
            engine_command(project, engine) + ["--headless", "--editor", "--quit"],
            folder / "import.log",
            env,
            480,
        )
        fixture_receipt = seeds(project, engine, env, userdata, folder)
        inputs = {
            "head": head,
            "tree": tree,
            "engine_sha256": engine_digest,
            "export_git_blobs_sha256": listing,
            "observer_patch_sha256": sha256(project / PATCH),
            **fixture_receipt,
        }
        atomic_json(folder / "source.json", inputs)
        result = launch(
            folder / "calibration",
            project,
            engine,
            env,
            userdata,
            folder / "fixture",
            inputs,
            "calibration",
            {},
        )
        if measure:
            actions = json.loads((folder / "calibration" / "actions.json").read_bytes())
            timeline = json.loads((folder / "calibration" / "timeline.json").read_bytes())
            if actions["run_id"] != result["run_id"]:
                raise ValueError("calibration does not belong to the launched process")
            verify(actions, timeline, "calibration", head)
            measured_inputs = {**inputs, "calibration_run_id": result["run_id"]}
            for repeat in range(1, 4):
                launch(
                    folder / f"replay-{repeat}",
                    project,
                    engine,
                    env,
                    userdata,
                    folder / "fixture",
                    measured_inputs,
                    "replay",
                    actions["paths"],
                )
            launch(
                folder / "measurement",
                project,
                engine,
                env,
                userdata,
                folder / "fixture",
                measured_inputs,
                "measurement",
                actions["paths"],
            )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--expected-head", required=True)
    cli.add_argument("--godot", type=Path, required=True)
    cli.add_argument("--measure", action="store_true")
    args = cli.parse_args()
    collect(
        args.output.resolve(), args.expected_head, args.godot.resolve(strict=True), args.measure
    )


if __name__ == "__main__":
    main()
