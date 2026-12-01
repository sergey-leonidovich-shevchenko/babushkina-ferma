"""Replay both frozen X11 artifacts with the exact accepted VPERF-008 readers."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZipFile

HEAD = "0211ece0e28e60f8dba893ba363803c1dc7c647a"
TREE = "0e6044453bbdaadef134cc5491e2b28959574da8"
BASE = "a349fb4341a93de30028fd2e977a42cec401658f"
MERGE = "688313f0d5b19603345e79ded927b564611b12f0"
FIXTURE_BASE = "b65a63a07c364a36284b1632f787270300e05abd"
DEFAULT_EVIDENCE = Path(__file__).resolve().parent.parent / "native-ci-01"
ARTIFACTS = {
    "entry": {
        "artifact_id": 15405213258,
        "entry_count": 84,
        "size_bytes": 2840614,
        "sha256": "dd3a10ad7757f0237a3db901c2f838fdf77023a09f20c74940f7683b8f09f0e8",
        "summary_sha256": "043099e82c842f062abd34a0956dfdee1f660caf8e725fdfc2ade49cfd74c70d",
    },
    "route": {
        "artifact_id": 15406199999,
        "entry_count": 51,
        "size_bytes": 8243824,
        "sha256": "443458242b937dca5619124b48cda9d5c398b8ae7e00076817d4421f74755f6f",
        "summary_sha256": "1420c413a0bf13c3bc3e74bb56fd92d1f043a02a37df22a1042f5c62a42ba7f4",
    },
}
GIT_ENV = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(repo), *args], env=GIT_ENV, text=True
    ).strip()


def unpack(evidence: Path, folder: Path, label: str, row: dict[str, Any]) -> bytes:
    expected = ARTIFACTS[label]
    archive_name, summary_name = f"{label}.zip", f"{label}-summary.json"
    require(
        row == expected | {"zip": archive_name, "summary": summary_name},
        f"{label}: archive metadata differs from the accepted GitHub artifact",
    )
    archive_path, summary_path = evidence / archive_name, evidence / summary_name
    require(
        archive_path.stat().st_size == expected["size_bytes"]
        and digest(archive_path) == expected["sha256"],
        f"{label}: original ZIP bytes differ",
    )
    require(digest(summary_path) == expected["summary_sha256"], f"{label}: summary SHA differs")
    with ZipFile(archive_path) as archive:
        count = sum(not item.is_dir() for item in archive.infolist())
        require(count == expected["entry_count"] and archive.testzip() is None, f"{label}: ZIP CRC")
        archive.extractall(folder)
    return summary_path.read_bytes()


def replay(repo: Path, evidence: Path) -> dict[str, Any]:
    require(
        git(repo, "rev-parse", "HEAD", "HEAD^{tree}").splitlines() == [HEAD, TREE]
        and not git(repo, "status", "--porcelain", "--untracked-files=no")
        and git(repo, "show", "-s", "--format=%T%n%P", MERGE).splitlines()
        == [TREE, f"{BASE} {HEAD}"],
        "expected the checked implementation and its accepted merge",
    )
    manifest = json.loads((evidence / "archive.json").read_bytes())
    require(
        manifest["task"] == "VPERF-008"
        and manifest["status"] == "accepted_implementation"
        and manifest["producer"]
        == {
            "head": HEAD,
            "tree": TREE,
            "base": BASE,
            "version": "0.0.530",
            "pr": 111,
            "run_id": 46476143523,
            "job_id": 142050719227,
        }
        and manifest["acceptance"]
        == {
            "merge": MERGE,
            "review": 6117994095,
            "verified_checks": 10,
            "merged_at_utc": "2026-11-30T18:25:43Z",
        }
        and manifest["hardware_gpu_measured"] is False
        and set(manifest["artifacts"]) == set(ARTIFACTS),
        "acceptance metadata differs",
    )
    cmd = [sys.executable, str(repo / "tools/run.py")]
    with TemporaryDirectory(prefix="vperf008-closeout-replay-") as temp:
        root = Path(temp).resolve()
        entry, route = root / "entry", root / "route"
        expected_entry = unpack(evidence, entry, "entry", manifest["artifacts"]["entry"])
        expected_route = unpack(evidence, route, "route", manifest["artifacts"]["route"])
        observed_entry = subprocess.check_output(
            [
                *cmd,
                "qa.performance.entry_probe.run_matrix",
                "verify",
                "--repo",
                str(repo),
                "--head",
                HEAD,
                "--fixture-base",
                FIXTURE_BASE,
                "--fixtures",
                str(entry / "fixtures"),
                "--output",
                str(entry / "evidence"),
            ],
            cwd=repo,
            env=GIT_ENV,
        )
        require(
            expected_entry
            == observed_entry
            == (entry / "replay.json").read_bytes()
            == (route / "replay.json").read_bytes(),
            "entry summaries differ across the rerun and archives",
        )
        observed_route = subprocess.check_output(
            [
                *cmd,
                "qa.performance.entry_probe.standard_route",
                "verify",
                "--head",
                HEAD,
                "--entry-replay",
                str(route / "replay.json"),
                "--output",
                str(route / "standard-route"),
            ],
            cwd=repo,
            env=GIT_ENV,
        )
        require(
            expected_route
            == observed_route
            == (route / "standard-route-summary.json").read_bytes(),
            "standard route summary differs from the rerun",
        )
    return {"head": HEAD, "entry_and_route_replayed": True, "artifacts": ARTIFACTS}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    args = parser.parse_args()
    try:
        print(json.dumps(replay(args.repo.resolve(), args.evidence.resolve()), indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
