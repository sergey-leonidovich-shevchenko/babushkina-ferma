"""Orchestrate and verify independent cold/repeat process pairs and PNG witnesses."""

import argparse
import json
import os
import re
import subprocess
from argparse import Namespace
from collections.abc import Iterator
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from typing import Any

from tools.qa.performance.entry_probe import run_case
from tools.qa.performance.entry_probe.entry_reader import NATIVE
from tools.qa.performance.entry_probe.receipt import ENTRY_VSYNC_MODE, check, read

Record = dict[str, Any]

SLOTS = ("timed-1", "timed-2", "timed-3", "witness")


def load_fixtures(args: Namespace) -> dict[str, Record]:
    fixtures = {}
    tree = run_case.expected_tree(args.repo, args.fixture_base)
    for case, pose in run_case.POSE.items():
        folder = args.fixtures / case
        fixture = read(folder / "fixture.json")
        check(
            fixture["kind"] == "qa-save-draft"
            and fixture["case"] == case
            and fixture["revision"] == args.fixture_base
            and fixture["tree"] == tree
            and fixture["location"] == "cottage_interior"
            and fixture["position"] == pose["expected_action_player"]
            and re.fullmatch(r"Codex-VPERF-008-save-[a-f0-9]{32}", fixture["profile"]),
            f"{case}: unexpected fixture provenance or approach",
        )
        check(
            fixture["save_sha256"] == run_case.digest(folder / "farm-save.json")
            and fixture["settings_sha256"] == run_case.digest(folder / "farm-settings.cfg"),
            f"{case}: frozen fixture bytes differ",
        )
        run_case.check_fixture_clock(folder / "farm-save.json", fixture)
        fixtures[case] = fixture
    check(
        len({fixture["profile"] for fixture in fixtures.values()}) == len(fixtures),
        "fixture generator profile was reused",
    )
    check(
        len({fixture["settings_sha256"] for fixture in fixtures.values()}) == 1,
        "settings differ between the frozen scenarios",
    )
    return fixtures


def cases(args: Namespace, fixtures: dict[str, Record]) -> Iterator[tuple[str, Namespace]]:
    for case, fixture in fixtures.items():
        folder = args.fixtures / case
        for slot in SLOTS:
            yield (
                slot,
                Namespace(
                    repo=args.repo,
                    head=args.head,
                    case=case,
                    engine=args.engine,
                    engine_sha256=run_case.ENGINE_SHA,
                    output=args.output / case / slot,
                    mode="witness" if slot == "witness" else "timed",
                    save=folder / "farm-save.json",
                    settings=folder / "farm-settings.cfg",
                    save_sha256=fixture["save_sha256"],
                    settings_sha256=fixture["settings_sha256"],
                    fixture_receipt=folder / "fixture.json",
                ),
            )


def collect(args: Namespace, fixtures: dict[str, Record]) -> None:
    args.output.mkdir(exist_ok=False)
    for case in fixtures:
        (args.output / case).mkdir()
    for _, run in cases(args, fixtures):
        run_case.collect(run)


def require_complete_matrix(args: Namespace, fixtures: dict[str, Record]) -> None:
    check(
        {path.name for path in args.output.iterdir() if path.is_dir()} == set(fixtures),
        "missing or unexpected scenario",
    )
    for case in fixtures:
        folder = args.output / case
        check(
            not folder.is_symlink()
            and {path.name for path in folder.iterdir() if path.is_dir()} == set(SLOTS),
            f"{case}: missing or unexpected repeat/witness directory",
        )


def verify(args: Namespace, fixtures: dict[str, Record], *, origin: str = NATIVE) -> Record:
    require_complete_matrix(args, fixtures)
    tree = run_case.expected_tree(args.repo, args.head)
    used_profiles, used_ids, used_pids = set(), set(), set()
    environment = None
    previous_exit = 0
    results: dict[str, Record] = {case: {"timed": []} for case in fixtures}
    for slot, run in cases(args, fixtures):
        check(not run.output.is_symlink(), f"{run.case}/{slot}: redirected run directory")
        launch = read(run.output / "launch.json")
        check(launch["profile"] not in used_profiles, "profile reused across the matrix")
        check(
            launch["launch_id"] not in used_ids and launch["pid"] not in used_pids,
            "process or launch ID reused across the matrix",
        )
        used_profiles.add(launch["profile"])
        used_ids.add(launch["launch_id"])
        used_pids.add(launch["pid"])
        check(
            launch["fixture_receipt"] == fixtures[run.case]
            and all(launch[key] == value for key, value in run_case.POSE[run.case].items()),
            f"{run.case}/{slot}: fixture or camera contract differs",
        )
        markers = read(run.output / "host-markers.json")
        title = markers["title"]
        setup = [
            launch[key] for key in ("runner", "engine", "engine_sha256", "display", "renderer")
        ]
        setup += [title["adapter"], title["vsync"]]
        if environment is None:
            environment = setup
        check(setup == environment, "renderer, VSync or runner changed across the matrix")
        if run.mode == "timed":
            check(
                not any(
                    file.suffix.lower() == ".png"
                    for file in run.output.rglob("*")
                    if file.is_file()
                ),
                "PNG present in timed run",
            )
        report = run_case.replay(run, run.output, emit=False, origin=origin)
        lifetime = report["host_lifetime"]
        check(
            previous_exit <= lifetime["host_spawn_ns"],
            "native process lifetimes overlap or are out of order",
        )
        previous_exit = lifetime["host_exit_ns"]
        if (run.output / "summary.json").is_file():
            check(
                report == read(run.output / "summary.json"),
                "case summary differs from raw evidence",
            )
        entry = {"slot": slot, "profile": launch["profile"], "pid": launch["pid"], "report": report}
        if run.mode == "timed":
            results[run.case]["timed"].append(entry)
        else:
            results[run.case]["witness"] = entry
    for case, result in results.items():
        pairs = [row["report"] for row in result["timed"]]
        if case == "cabinet":
            selected = result["witness"]["report"]["selected_item"]
            check(
                all(pair["selected_item"] == selected for pair in pairs),
                "cabinet selected item differs across timed runs and PNG witness for the same save",
            )
            result["selected_item"] = selected
        result["median_input_to_frame_us"] = {
            phase: median(pair[phase]["input_to_frame_us"] for pair in pairs)
            for phase in ("first", "repeat")
        }
    assert environment is not None
    return {
        "origin": origin,
        "head": args.head,
        "tree": tree,
        "fixture_base": args.fixture_base,
        "environment": environment,
        "entry_vsync": {"requested": ENTRY_VSYNC_MODE, "godot_readback": environment[-1]},
        "cases": results,
    }


def preflight(repo: Path, fixture_base: str, head: str) -> Record:
    accepted = run_case.expected_tree(repo, fixture_base)
    candidate = run_case.expected_tree(repo, head)
    subprocess.run(
        run_case.git(repo, "merge-base", "--is-ancestor", fixture_base, head),
        env=run_case.clean_env(),
        check=True,
    )
    with TemporaryDirectory(prefix="vperf008-preflight-") as folder:
        root = Path(folder)
        return {
            "fixture_base": fixture_base,
            "fixture_tree": accepted,
            "fixture_inputs": run_case.extract(
                repo, fixture_base, root / "fixture", inputs_only=True
            ),
            "head": head,
            "tree": candidate,
            "capture_inputs": run_case.extract(repo, head, root / "capture", inputs_only=True),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "collect", "verify"))
    for name in ("repo", "fixtures", "output", "engine"):
        parser.add_argument("--" + name, type=Path, required=name == "repo")
    parser.add_argument("--head", required=True)
    parser.add_argument("--fixture-base", required=True)
    args = parser.parse_args()
    args.repo = args.repo.resolve(strict=True)
    if args.action == "preflight":
        print(
            json.dumps(
                preflight(args.repo, args.fixture_base, args.head), ensure_ascii=False, indent=2
            )
        )
        return
    if not (args.fixtures and args.output):
        parser.error("collect and verify require --fixtures and --output")
    for name in ("fixtures", "output"):
        setattr(args, name, getattr(args, name).resolve())
    check(
        args.repo not in args.output.parents and args.output != args.repo,
        "external matrix output required",
    )
    if args.action == "collect":
        check(args.engine and not args.output.exists(), "engine and fresh output required")
        args.engine = args.engine.resolve(strict=True)
        if not args.fixtures.exists():
            subprocess.run(
                ["bash", str(run_case.PACKAGE / "make-fixtures.sh")],
                cwd=args.repo,
                env=os.environ
                | {
                    "BASE": args.fixture_base,
                    "FIXTURES": str(args.fixtures),
                    "FARM_GODOT_BIN": str(args.engine),
                },
                check=True,
            )
    fixtures = load_fixtures(args)
    if args.action == "collect":
        collect(args, fixtures)
    report = verify(args, fixtures)
    summary = args.output / "matrix-summary.json"
    if args.action == "collect":
        run_case.write(summary, report)
    else:
        check(read(summary) == report, "matrix summary differs from raw evidence")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
