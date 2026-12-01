"""Admit the original VPERF-010 ZIP using independent GitHub API metadata."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from tools.qa.performance.pass_cost import contract as shared
from tools.qa.performance.quality_profiles import verify

WORKFLOW = ".github/workflows/vperf-010.yml"
JOB_NAME = "Four quality profiles on one X11 route"


def gh_json(endpoint: str) -> Any:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request("https://api.github.com/" + endpoint, headers=headers)
    with urlopen(request, timeout=40) as stream:
        return json.load(stream)


def verify_github(
    run: dict[str, Any],
    job: dict[str, Any],
    artifact: dict[str, Any],
    *,
    head: str,
    repo: str,
    run_id: int,
    attempt: int,
    job_id: int,
    artifact_id: int,
) -> tuple[int, str]:
    identity = artifact["workflow_run"]
    shared.require(
        run["path"].split("@", 1)[0] == WORKFLOW
        and run["repository"]["full_name"] == repo
        and run["id"] == run_id
        and run["run_attempt"] == attempt
        and run["head_sha"] == head
        and run["status"] == "completed"
        and run["conclusion"] == "success"
        and job["id"] == job_id
        and job["run_id"] == run_id
        and job["name"] == JOB_NAME
        and job["status"] == "completed"
        and job["conclusion"] == "success"
        and artifact["id"] == artifact_id
        and artifact["name"] == f"vperf-010-quality-profiles-{attempt}"
        and artifact["expired"] is False
        and identity["id"] == run_id
        and identity["head_sha"] == head
        and identity["repository_id"] == run["repository"]["id"],
        "GitHub workflow, job, artifact or exact head differs",
    )
    size = artifact["size_in_bytes"]
    value = artifact["digest"]
    shared.require(
        type(size) is int and size > 0 and re.fullmatch(r"sha256:[0-9a-f]{64}", value),
        "GitHub artifact lacks a size or SHA-256",
    )
    return size, str(value).removeprefix("sha256:")


def extract_checked(archive: Path, output: Path, size: int, digest: str) -> None:
    with tempfile.TemporaryFile(dir=output) as snapshot:
        with archive.open("rb") as original:
            shutil.copyfileobj(original, snapshot)
        length = snapshot.tell()
        snapshot.seek(0)
        shared.require(
            length == size and hashlib.file_digest(snapshot, "sha256").hexdigest() == digest,
            "ZIP differs from independent GitHub artifact metadata",
        )
        snapshot.seek(0)
        with ZipFile(snapshot) as package:
            extract_members(package, output)


def extract_members(package: ZipFile, output: Path) -> None:
    required = {"evidence/" + name for name in verify.expected_files()} | {
        "evidence/source.json",
        "evidence/summary.json",
    }
    optional = {"collection.txt", "replay.json", "window-manager.txt"}
    files: set[str] = set()
    for member in package.infolist():
        path = PurePosixPath(member.filename)
        name = path.as_posix()
        mode = stat.S_IFMT(member.external_attr >> 16)
        shared.require(
            not path.is_absolute()
            and ".." not in path.parts
            and "\\" not in member.filename
            and mode in (0, stat.S_IFREG, stat.S_IFDIR),
            f"unsafe ZIP member: {member.filename}",
        )
        if member.is_dir():
            continue
        shared.require(
            name not in files and name in (required | optional),
            f"unexpected or duplicate ZIP file: {name}",
        )
        files.add(name)
    shared.require(required <= files, "GitHub ZIP lacks required measurement files")
    package.extractall(output)


def admit(
    archive: Path,
    *,
    repo: str,
    head: str,
    run_id: int,
    attempt: int,
    job_id: int,
    artifact_id: int,
) -> dict[str, Any]:
    shared.require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "invalid repository")
    shared.require(min(run_id, attempt, job_id, artifact_id) > 0, "positive GitHub IDs required")
    shared.require(
        shared.git("rev-parse", "HEAD").decode().strip() == head
        and not shared.git("status", "--porcelain", "--untracked-files=all"),
        "admission requires a clean checkout of the exact expected head",
    )
    prefix = f"repos/{repo}/actions"
    attempt_path = f"{prefix}/runs/{run_id}/attempts/{attempt}"
    jobs = gh_json(f"{attempt_path}/jobs?per_page=100")["jobs"]
    matched = [item for item in jobs if item["id"] == job_id]
    shared.require(len(matched) == 1, "GitHub job does not belong to the expected run attempt")
    size, digest = verify_github(
        gh_json(attempt_path),
        matched[0],
        gh_json(f"{prefix}/artifacts/{artifact_id}"),
        head=head,
        repo=repo,
        run_id=run_id,
        attempt=attempt,
        job_id=job_id,
        artifact_id=artifact_id,
    )
    with tempfile.TemporaryDirectory(prefix="vperf010-admit-") as temporary:
        output = Path(temporary).resolve()
        extract_checked(archive, output, size, digest)
        evidence = output / "evidence"
        source = shared.read(evidence / "source.json")
        shared.require(
            (source["repository"], source["runner_id"], source["runner_attempt"])
            == (repo, str(run_id), str(attempt)),
            "engine capture belongs to another GitHub workflow attempt",
        )
        replay = verify.verify(evidence, head)
        shared.require(shared.read(evidence / "summary.json") == replay, "collected report differs")
    return {
        **replay,
        "provenance": "independently verified GitHub workflow, job and original ZIP",
        "github": {
            "repo": repo,
            "run": run_id,
            "attempt": attempt,
            "job": job_id,
            "artifact": artifact_id,
            "sha256": digest,
            "bytes": size,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--expected-head", required=True)
    for option in ("run", "attempt", "job", "artifact"):
        parser.add_argument("--" + option, required=True, type=int)
    args = parser.parse_args()
    try:
        summary = admit(
            args.archive,
            repo=args.repo,
            head=args.expected_head,
            run_id=args.run,
            attempt=args.attempt,
            job_id=args.job,
            artifact_id=args.artifact,
        )
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        OSError,
        BadZipFile,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
