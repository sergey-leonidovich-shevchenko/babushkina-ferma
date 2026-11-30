"""Replay the accepted VPERF-007 X11 ZIP and compare all published results."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tools.qa.performance.hot_path import route_commands
from tools.qa.performance.hot_path.foliage import read_trace as foliage
from tools.qa.performance.hot_path.storage import packet, read_trace

BASE = "ec0911a379805adf096840d6206f5161e8390393"
CANDIDATE = "70b28a7443171c5439e26c432c1322fef6ab3047"
CANDIDATE_TREE = "b47d5de98030e27c8f6bc559817bf37f6327abda"
MERGE = "9398f7305b9b945dc1e5deac740f895fde2323f1"
RUN = 46290240658
X11_JOB = 141431972780
ARTIFACT = 15323315391
ACCEPTANCE_REVIEW = 6104122520
ARCHIVE_SHA = "9abec3f7ab8bc7d04c7c5abe1b51a0b03ba9d95b24e9cdc03b8dd66438c55e6b"
ARCHIVE_BYTES = 19_960_487
FILE_COUNT = 156
ENGINE_SHA = "32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde"


def verify_zip(path: Path, digest: str, size: int, target: Path) -> None:
    packet.require(path.stat().st_size == size, "GitHub archive size differs")
    with path.open("rb") as stream:
        packet.require(
            hashlib.file_digest(stream, "sha256").hexdigest() == digest,
            "GitHub archive SHA differs",
        )
    seen = set()
    with ZipFile(path) as archive:
        for member in archive.infolist():
            relative = PurePosixPath(member.filename)
            mode = stat.S_IFMT(member.external_attr >> 16)
            packet.require(
                relative.parts
                and (relative.parts[0] == "evidence" or relative.parts == ("collection.log",))
                and not relative.is_absolute()
                and ".." not in relative.parts
                and "\\" not in member.filename
                and relative not in seen
                and mode in (0, stat.S_IFREG, stat.S_IFDIR),
                f"unexpected archive path or type: {member.filename}",
            )
            seen.add(relative)
        packet.require(len(seen) == FILE_COUNT, "incomplete native ZIP file set")
        packet.require(archive.testzip() is None, "corrupt ZIP entry")
        archive.extractall(target)


def replay(path: Path, digest: str, size: int, repo: Path, head: str, run_id: int) -> dict:
    packet.require(
        packet.git(repo, "rev-parse", "HEAD").decode().strip() == head,
        "check out the exact owner source",
    )
    with TemporaryDirectory() as scratch:
        root = Path(scratch).resolve()
        verify_zip(path, digest, size, root)
        evidence = root / "evidence"
        lines = (evidence / "runner.txt").read_text().splitlines()
        packet.require(len(lines) >= 4, "missing runner identity")
        base_tree = packet.git(repo, "rev-parse", f"{BASE}^{{tree}}").decode().strip()
        tree = packet.git(repo, "rev-parse", f"{head}^{{tree}}").decode().strip()
        packet.require(
            lines[:2] == [f"base={BASE} tree={base_tree}", f"candidate={head} tree={tree}"]
            and re.fullmatch(rf"runner={run_id} attempt=[1-9][0-9]*", lines[2]) is not None,
            "runner evidence is not for the selected base, candidate and GitHub run",
        )
        native = re.fullmatch(rf"engine=([^ ]+) sha256={ENGINE_SHA}", lines[3])
        packet.require(native is not None, "engine identity differs")
        if native is None:
            raise ValueError("engine identity differs")
        version = native.group(1)
        variants = packet.expected_inputs(repo, {"baseline": BASE, "candidate": head})
        storage = packet.verify(evidence / "preview", variants, ENGINE_SHA, version)
        packet.require(
            packet.read(evidence / "preview-summary.json") == storage, "storage summary differs"
        )
        foliage_raw = packet.read(evidence / "foliage" / "raw" / "foliage-counters.json")
        plants = foliage.verify(foliage_raw, head)
        packet.require(
            packet.read(evidence / "foliage" / "summary.json") == plants, "foliage summary differs"
        )
        os.environ.update(
            BASE=BASE, CANDIDATE=head, ENGINE_VERSION=version, ENGINE_SHA256=ENGINE_SHA
        )
        route = route_commands.verify(evidence / "route", route_commands.expected())
        packet.require(
            packet.read(evidence / "route-summary.json") == route, "standard route summary differs"
        )
        timings = {}
        for mode, device in packet.MATRIX:
            folder = evidence / "preview" / mode / device
            launch = packet.read(folder / "launch.json")
            config = {
                key: launch[key]
                for key in ("mode", "storage", "revision", "tree", "profile", "run_id")
            }
            measures = read_trace.validate(
                packet.read(folder / "raw.json"),
                variants[mode]["atlas"],
                launch_sha256=packet.digest(folder / "launch.json"),
                **config,
            )
            timings[f"{mode}/{device}"] = {
                row["label"]: row["from_input_us"]
                for row in measures["results"]
                if row["status"] == "measured"
            }
        return {
            "archive_sha256": digest,
            "bytes": size,
            "git_basis": {"base": BASE, "head": head, "tree": tree},
            "run_id": run_id,
            "storage": storage,
            "storage_input_to_presentation_us": timings,
            "foliage": plants,
            "route": route,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument(
        "--evidence",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "native-ci-01",
    )
    args = parser.parse_args()
    try:
        source = args.repo.resolve(strict=True)
        evidence = args.evidence.resolve(strict=True)
        receipt = packet.read(evidence / "archive.json")
        packet.require(
            receipt["candidate"]["head"] == CANDIDATE
            and receipt["candidate"]["tree"] == CANDIDATE_TREE
            and receipt["base"]["head"] == BASE
            and receipt["event"]["github_run_id"] == RUN
            and receipt["event"]["github_artifact_id"] == ARTIFACT
            and receipt["archive"]["files"] == FILE_COUNT
            and receipt["archive"]["sha256"] == ARCHIVE_SHA
            and receipt["archive"]["bytes"] == ARCHIVE_BYTES
            and receipt["archive"]["path"] == "evidence.zip"
            and receipt["summary"]["path"] == "summary.json"
            and receipt["engine_sha256"] == ENGINE_SHA
            and receipt["acceptance"]["merge"] == MERGE,
            "receipt differs from the accepted artifact identity",
        )
        packet.require(
            packet.git(source, "rev-parse", f"{MERGE}^1", f"{MERGE}^2", f"{MERGE}^{{tree}}")
            .decode()
            .splitlines()
            == [BASE, CANDIDATE, CANDIDATE_TREE],
            "accepted merge has different parents or tree",
        )
        base_tree = packet.git(source, "rev-parse", f"{BASE}^{{tree}}").decode().strip()
        packet.require(receipt["base"]["tree"] == base_tree, "base tree differs from Git source")
        packet.require(receipt["event"]["github_job_id"] == X11_JOB, "GitHub X11 job differs")
        packet.require(
            receipt["acceptance"]["review_id"] == ACCEPTANCE_REVIEW,
            "acceptance review differs",
        )
        archive = receipt["archive"]
        report = replay(
            evidence / archive["path"], archive["sha256"], archive["bytes"], source, CANDIDATE, RUN
        )
        stored = (evidence / "summary.json").read_bytes()
        packet.require(
            hashlib.sha256(stored).hexdigest() == receipt["summary"]["sha256"]
            and stored == (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(),
            "stored summary differs from recomputed raw evidence",
        )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(2, f"VPERF-007: {error}\n")
    print(f"VPERF-007: {FILE_COUNT} original ZIP entries and three matching native summaries")


if __name__ == "__main__":
    main()
