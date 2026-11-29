"""Export the inputs needed by the three VPERF-007 native probes."""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from tools.common.git import git_environment
from tools.qa.performance.pass_cost.contract import ROUTE

PROJECT_PATHS = (
    "project.godot",
    "VERSION",
    "main.tscn",
    "assets",
    "scripts",
    "tools/qa",
    "docs/.gdignore",
    "docs/reports/visual-overhaul/vbase-003/camera-points.json",
    ROUTE,
)


def export_project(repo: Path, revision: str, project: Path) -> None:
    """Keep Godot imports and the accepted route, excluding historical evidence."""
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("expected a full Git commit SHA")
    git = ["git", "--no-replace-objects", "-C", str(repo)]
    environment = git_environment()
    commit = subprocess.check_output([*git, "cat-file", "-t", revision], env=environment).strip()
    if commit != b"commit":
        raise ValueError("revision must identify a Git commit")
    project.mkdir()
    arguments = [*git, "archive", revision, *PROJECT_PATHS]
    with subprocess.Popen(arguments, stdout=subprocess.PIPE, env=environment) as archive:
        assert archive.stdout is not None
        try:
            unpack = subprocess.run(
                ["tar", "-xf", "-", "-C", str(project)], stdin=archive.stdout, check=False
            )
        finally:
            archive.stdout.close()
        if archive.wait() != 0 or unpack.returncode != 0:
            raise ValueError("VPERF-007 Git project export failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("revision")
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    try:
        export_project(args.repo, args.revision, args.project)
    except (ValueError, OSError, subprocess.SubprocessError) as failure:
        parser.exit(2, f"{failure}\n")


if __name__ == "__main__":
    main()
