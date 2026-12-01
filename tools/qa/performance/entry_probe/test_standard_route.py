"""Exercise exact-source and scheduled-file admission without native measurement."""

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from tools.common.git import git_environment
from tools.qa.performance.entry_probe import run_case
from tools.qa.performance.entry_probe import standard_route as series
from tools.qa.performance.entry_probe.entry_reader import NATIVE
from tools.qa.performance.pass_cost import contract as route


class StandardRouteTest(TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.repo = self.root / "fixture-repo"
        self.repo.mkdir()
        for name in (
            route.ROUTE,
            route.CAPTURE,
            run_case.FIXTURE_POINTS,
            run_case.FIXTURE_CAMERA_REGISTRY,
        ):
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"synthetic source for {name}\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "dry contract inputs",
        )
        self.head = self.git("rev-parse", "HEAD")
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        self.addCleanup(patch.stopall)
        patch.object(route, "ROOT", self.repo).start()
        self.entry = self.root / "entry.json"
        route.write(
            self.entry,
            {
                "head": self.head,
                "tree": self.tree,
                "origin": NATIVE,
                "environment": [
                    ["25", "1"],
                    "4.7.1-stable (official)",
                    run_case.ENGINE_SHA,
                    "X11",
                    "gl_compatibility",
                    "llvmpipe",
                    1,
                ],
                "cases": {name: {} for name in run_case.POSE},
            },
        )
        self.expected = series.source_contract(self.repo, self.head, self.entry)
        self.output = self.root / "output"
        self.output.mkdir()
        files = {}
        for name in series.raw_names():
            target = self.output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"synthetic file placeholder {name}\n")
            files[name] = route.digest(target)
        self.source = self.expected | {"complete": True, "artifacts": files}
        route.write(self.output / "source.json", self.source)

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args], env=git_environment(), text=True
        ).strip()

    def test_baseline_only_and_independent_lengths(self) -> None:
        self.assertEqual(
            series.SCHEDULE,
            (
                ("repeat-1", "baseline", 30),
                ("repeat-2", "baseline", 30),
                ("repeat-3", "baseline", 30),
                ("long-cycle", "baseline", 600),
            ),
        )
        self.assertEqual(self.source, series.validate_receipt(self.output, self.expected))

    def test_foreign_entry_head_rejected_even_with_same_tree(self) -> None:
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--allow-empty",
            "-qm",
            "different head",
        )
        self.assertEqual(self.tree, self.git("rev-parse", "HEAD^{tree}"))
        entry = route.read(self.entry)
        entry["head"] = self.git("rev-parse", "HEAD")
        route.write(self.entry, entry)
        with self.assertRaisesRegex(ValueError, "same exact Git source"):
            series.source_contract(self.repo, self.head, self.entry)

    def test_foreign_capture_tree_and_source_rejected(self) -> None:
        for key in ("tree", "head", "entry_replay_sha256"):
            with self.subTest(key=key):
                route.write(self.output / "source.json", self.source | {key: "f" * 40})
                with self.assertRaisesRegex(ValueError, "exact complete standard route"):
                    series.validate_receipt(self.output, self.expected)

    def test_missing_long_cycle_rejected_with_rewritten_manifest(self) -> None:
        shutil.rmtree(self.output / "long-cycle")
        self.source["artifacts"] = {
            name: sha
            for name, sha in self.source["artifacts"].items()
            if not name.startswith("long-cycle/")
        }
        route.write(self.output / "source.json", self.source)
        with self.assertRaisesRegex(ValueError, "600-second cycle"):
            series.validate_receipt(self.output, self.expected)

    def test_one_missing_raw_file_rejected_even_when_list_unchanged(self) -> None:
        (self.output / "long-cycle/baseline/frames.csv.gz").unlink()
        with self.assertRaisesRegex(ValueError, "missing or redirected file"):
            series.validate_receipt(self.output, self.expected)


if __name__ == "__main__":
    main()
