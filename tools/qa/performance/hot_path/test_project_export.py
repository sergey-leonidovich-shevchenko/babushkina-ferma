"""The native export uses pinned Git bytes and retains both accepted data fixtures."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.common.git import git_environment
from tools.qa.performance.hot_path.project_export import PROJECT_PATHS, export_project


class ProjectExportTests(unittest.TestCase):
    def test_exact_source_and_deliberate_scope(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            repo = root / "repo"
            repo.mkdir()
            self.enterContext(
                patch.dict(
                    os.environ,
                    {
                        "GIT_DIR": str(root / "outer-git"),
                        "GIT_INDEX_FILE": str(root / "outer-index"),
                        "GIT_CONFIG_COUNT": "1",
                        "GIT_CONFIG_KEY_0": "core.bare",
                        "GIT_CONFIG_VALUE_0": "true",
                    },
                )
            )

            def git(*args: str) -> bytes:
                result = subprocess.run(
                    [
                        "git",
                        "-C",
                        str(repo),
                        "-c",
                        "user.name=QA",
                        "-c",
                        "user.email=qa@example.test",
                        *args,
                    ],
                    env=git_environment(),
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
                return result.stdout

            git("init", "-q")
            self.assertTrue((repo / ".git").is_dir())
            directories = {"assets", "scripts", "tools/qa"}
            names = [f"{path}/marker" if path in directories else path for path in PROJECT_PATHS]
            irrelevant = "docs/reports/visual-overhaul/archive.zip"
            for name in (*names, irrelevant):
                target = repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("accepted " + name, encoding="utf-8")
            git("add", ".")
            tree = git("write-tree").decode().strip()
            first = git("commit-tree", tree, "-m", "first").decode().strip()
            route = repo / PROJECT_PATHS[-1]
            route.write_text("new route", encoding="utf-8")
            git("add", ".")
            tree = git("write-tree").decode().strip()
            second = git("commit-tree", tree, "-m", "second", "-p", first).decode().strip()
            route.write_text("uncommitted route", encoding="utf-8")

            for index, (commit, content) in enumerate(
                ((first, "accepted " + PROJECT_PATHS[-1]), (second, "new route"))
            ):
                output = root / str(index)
                export_project(repo, commit, output)
                self.assertEqual(
                    {
                        file.relative_to(output).as_posix()
                        for file in output.rglob("*")
                        if file.is_file()
                    },
                    set(names),
                )
                self.assertEqual((output / PROJECT_PATHS[-1]).read_text(), content)
                self.assertFalse((output / irrelevant).exists())
            with self.assertRaisesRegex(ValueError, "full Git commit SHA"):
                export_project(repo, first[:8], root / "ambiguous")
            self.assertFalse((root / "ambiguous").exists())
            with self.assertRaisesRegex(ValueError, "revision must identify a Git commit"):
                export_project(repo, tree, root / "tree")
            self.assertFalse((root / "tree").exists())
            with self.assertRaises(FileExistsError):
                export_project(repo, first, root / "0")


if __name__ == "__main__":
    unittest.main()
