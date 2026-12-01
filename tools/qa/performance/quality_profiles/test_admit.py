"""Exercise ZIP admission with a real Git checkout and an independent API stub."""

from __future__ import annotations

import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import call, patch
from zipfile import ZIP_DEFLATED, ZipFile

from tools.qa.performance.pass_cost import contract as shared
from tools.qa.performance.quality_profiles import admit, night, origin, verify


class AdmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        repo = self.root / "checkout"
        repo.mkdir()
        self.enterContext(patch.object(shared, "ROOT", repo))
        shared.git("init", "-q")
        for path, contents in ((shared.ROUTE, "{}\n"), (verify.CAPTURE, "# fixture\n")):
            destination = repo / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(contents)
        shared.git("add", "--", shared.ROUTE, verify.CAPTURE)
        shared.git(
            "-c",
            "user.name=VPERF-010 Test",
            "-c",
            "user.email=offline@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-qm",
            "Synthetic capture sources",
        )
        self.head = shared.git("rev-parse", "HEAD").decode().strip()
        self.assertEqual(shared.git("status", "--porcelain", "--untracked-files=all"), b"")
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        for path in verify.expected_files():
            file = self.evidence / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("0" if path.endswith("cpu-rss.json") else "fixture data\n")
        (self.evidence / "engine-version.txt").write_text("4.7.1.stable.official.fixture\n")
        self.context: dict[str, Any] = {
            "repo": "offline/synthetic",
            "head": self.head,
            "run_id": 19,
            "attempt": 2,
            "job_id": 23,
            "artifact_id": 24,
        }
        self.enterContext(patch.object(verify, "inspect", side_effect=self.route))
        self.enterContext(
            patch.object(
                night,
                "verify",
                return_value=(
                    {
                        "pid": 99,
                        "profile": "night",
                        "token": "night",
                        "host_spawn_ns": 1000,
                        "command": [
                            "godot",
                            "--rendering-method",
                            verify.METHOD,
                            "--script",
                            "res://" + night.CAPTURE,
                            "--",
                        ],
                    },
                    {"captured_stages": 7},
                ),
            )
        )

    @staticmethod
    def route(
        path: Path, run: str, profile: str, seconds: int, *_: Any
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        position = verify.schedule().index((run, profile, seconds))
        return (
            {
                "pid": position + 1,
                "profile": path.as_posix(),
                "token": str(position),
                "host_spawn_ns": position * 10,
                "host_exit_ns": position * 10 + 9,
                "adapter": "llvmpipe",
                "refresh_hz": None,
                "initial": {"vsync": 0},
            },
            {
                "simulation": {
                    "save-before.json": "same start",
                    "save-after.json": f"after {seconds}",
                    "trajectory.csv.gz": f"trajectory {seconds}",
                },
                "frame_interval_ms": dict.fromkeys(("p50", "p95", "p99", "max"), 16.0),
                "draw_calls": {"p50": 12},
                "process": {
                    "mean_cpu_cores": 1.0,
                    "rss_bytes": {"max": int((path / "cpu-rss.json").read_text())},
                },
            },
        )

    def make_zip(self, archive: Path, *, rss_marker: int) -> str:
        (self.evidence / "repeat-1/standard/cpu-rss.json").write_text(str(rss_marker))
        shared.write(
            self.evidence / "source.json",
            {
                "schema": 2,
                "task": verify.TASK,
                "head": self.head,
                "tree": shared.tree(self.head),
                "complete": True,
                "engine_sha256": origin.ENGINE_SHA256,
                "repository": self.context["repo"],
                "runner_id": str(self.context["run_id"]),
                "runner_attempt": str(self.context["attempt"]),
                "job": "compare-quality-profiles",
                "route_sha256": shared.digest(shared.ROOT / shared.ROUTE),
                "schedule": verify.schedule(),
                "host": {"fixture": "synthetic"},
                "artifacts": {
                    path: shared.digest(self.evidence / path) for path in verify.expected_files()
                },
            },
        )
        shared.write(self.evidence / "summary.json", verify.verify(self.evidence, self.head))
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
            for file in sorted(self.evidence.rglob("*")):
                if file.is_file():
                    package.write(file, "evidence/" + file.relative_to(self.evidence).as_posix())
        return shared.digest(archive)

    def api(self, archive: Path, digest: str) -> dict[str, Any]:
        repo, run_id, attempt = (self.context[key] for key in ("repo", "run_id", "attempt"))
        api = f"repos/{repo}/actions"
        path = f"{api}/runs/{run_id}/attempts/{attempt}"
        success = {"status": "completed", "conclusion": "success"}
        return {
            f"{path}/jobs?per_page=100": {
                "jobs": [
                    {
                        "id": self.context["job_id"],
                        "run_id": run_id,
                        "name": admit.JOB_NAME,
                        **success,
                    }
                ],
            },
            path: {
                "path": admit.WORKFLOW,
                "repository": {"full_name": repo, "id": 7},
                "id": run_id,
                "run_attempt": attempt,
                "head_sha": self.head,
                **success,
            },
            f"{api}/artifacts/{self.context['artifact_id']}": {
                "id": self.context["artifact_id"],
                "name": f"vperf-010-quality-profiles-{attempt}",
                "expired": False,
                "workflow_run": {"id": run_id, "head_sha": self.head, "repository_id": 7},
                "size_in_bytes": archive.stat().st_size,
                "digest": "sha256:" + digest,
            },
        }

    def test_original_zip_survives_summary_json_round_trip(self) -> None:
        archive = self.root / "original.zip"
        digest = self.make_zip(archive, rss_marker=33)
        trusted = self.api(archive, digest)
        with patch.object(admit, "gh_json", side_effect=trusted.__getitem__) as client:
            result = admit.admit(archive, **self.context)
        self.assertEqual(result["display_settings"], ["llvmpipe", None, 0])
        self.assertEqual(result["github"]["sha256"], digest)
        self.assertEqual(result["runs"]["repeat-1"]["standard"]["process"]["rss_bytes"]["max"], 33)
        self.assertEqual(client.call_args_list, [call(endpoint) for endpoint in trusted])
        with patch.object(admit, "gh_json", side_effect=trusted.__getitem__):
            with self.assertRaisesRegex(ValueError, "clean checkout"):
                (shared.ROOT / "untracked.txt").touch()
                admit.admit(archive, **self.context)

    def test_replacing_download_does_not_replace_the_admitted_bytes(self) -> None:
        original = self.root / "original.zip"
        replacement = self.root / "replacement.zip"
        admitted_digest = self.make_zip(original, rss_marker=33)
        foreign_digest = self.make_zip(replacement, rss_marker=4129)
        trusted = self.api(original, admitted_digest)
        submitted = self.root / "submitted.zip"
        shutil.copyfile(original, submitted)
        changed = False
        hash_file = hashlib.file_digest

        def replace_after_hash(*args: Any, **kwargs: Any) -> Any:
            nonlocal changed
            result = hash_file(*args, **kwargs)
            if not changed:
                replacement.replace(submitted)
                changed = True
            return result

        with patch.object(admit, "gh_json", side_effect=trusted.__getitem__):
            with patch.object(hashlib, "file_digest", side_effect=replace_after_hash):
                result = admit.admit(submitted, **self.context)
            with self.assertRaisesRegex(ValueError, "independent GitHub artifact metadata"):
                admit.admit(submitted, **self.context)
        self.assertTrue(changed)
        self.assertEqual(shared.digest(submitted), foreign_digest)
        self.assertEqual(result["github"]["sha256"], admitted_digest)
        self.assertEqual(result["runs"]["repeat-1"]["standard"]["process"]["rss_bytes"]["max"], 33)


if __name__ == "__main__":
    unittest.main()
