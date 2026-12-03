"""Offline controls for native/launcher evidence and independent ZIP admission."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools.qa.performance.pass_cost import contract as shared
from tools.qa.performance.quality_profiles import admit, origin


class OriginTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)
        self.head = "a" * 40
        self.source = {
            "head": self.head,
            "tree": "b" * 40,
            "repository": "example/game",
            "runner_id": "123",
            "runner_attempt": "1",
            "job": "compare-quality-profiles",
            "engine_sha256": origin.ENGINE_SHA256,
        }
        self.expected = origin.case_origin(self.source, "repeat-1", "high", 30, "c" * 64, "d" * 32)
        self.runtime = {"pid": 12, "profile": "Codex-VPERF-010-" + "e" * 32}
        self.command = ["/tmp/godot", "--", "--pass=high"]
        self.launch: dict[str, Any] = {
            **self.runtime,
            "origin": self.expected,
            "process_identity": {
                "pid": 12,
                "exe": self.command[0],
                "exe_sha256": origin.ENGINE_SHA256,
                "argv": self.command,
                "start_ticks": 45124,
            },
            "command": self.command,
            "exit_code": 0,
            "timeout": False,
            "host_spawn_ns": 100,
            "host_exit_ns": 200,
        }
        file = self.path / "before.png"
        file.write_bytes(b"synthetic capture")
        self.native: dict[str, Any] = {
            "pid": 12,
            "userdata": self.runtime["profile"],
            "origin": self.expected,
            "files": {"before.png": shared.digest(file)},
        }
        self.write_launch_and_logs()

    def write_launch_and_logs(self) -> None:
        shared.write(self.path / "launch.json", self.launch)
        for name in ("stdout.txt", "engine.log"):
            (self.path / name).write_text(origin.MARK + json.dumps(self.native) + "\n")

    def replay(self, expected: dict[str, str] | None = None) -> None:
        origin.prove_case(
            self.path, self.native, expected or self.expected, ("before.png",), self.runtime
        )

    def test_same_process_and_bytes_positive(self) -> None:
        self.replay()

    def test_historical_stdout_and_engine_log_cannot_back_a_new_manifest(self) -> None:
        for name in ("stdout.txt", "engine.log"):
            (self.path / name).write_text("VPERF-003 baseline 1800 ticks / 920 intervals\n")
        with self.assertRaisesRegex(ValueError, "native process marker"):
            self.replay()

    def test_donor_from_another_head_or_repeat_rejected(self) -> None:
        for key, value in (("head", "f" * 40), ("tree", "f" * 40), ("run", "repeat-2")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "native Git source"):
                self.replay({**self.expected, key: value})

    def test_pid_kernel_argv_and_engine_belong_to_the_same_launch(self) -> None:
        saved = copy.deepcopy(self.launch["process_identity"])
        for key, value in (("pid", 13), ("argv", ["other"]), ("exe_sha256", "0" * 64)):
            self.launch["process_identity"] = {**saved, key: value}
            self.write_launch_and_logs()
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "kernel process"):
                self.replay()

    def test_raw_png_rehash_without_original_process_rejected(self) -> None:
        (self.path / "before.png").write_bytes(b"foreign image")
        with self.assertRaisesRegex(ValueError, "raw capture bytes"):
            self.replay()

    def test_observation_outside_process_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "outside the observed process"):
            origin.prove_case(
                self.path,
                self.native,
                self.expected,
                ("before.png",),
                {**self.runtime, "utc_started": 120 / 1e9, "utc_ended": 201 / 1e9},
            )


class GitHubAdmissionTests(unittest.TestCase):
    def test_github_identity_and_archive_digest_are_independent(self) -> None:
        head = "a" * 40
        repo = "example/game"
        run = {
            "path": admit.WORKFLOW + "@refs/pull/17/merge",
            "repository": {"full_name": repo, "id": 99},
            "id": 1,
            "run_attempt": 2,
            "head_sha": head,
            "status": "completed",
            "conclusion": "success",
        }
        job = {
            "id": 3,
            "run_id": 1,
            "head_sha": head,
            "name": admit.JOB_NAME,
            "status": "completed",
            "conclusion": "success",
        }
        artifact: dict[str, Any] = {
            "id": 4,
            "name": "vperf-010-quality-profiles-2",
            "expired": False,
            "workflow_run": {"id": 1, "head_sha": head, "repository_id": 99},
            "size_in_bytes": 1024,
            "digest": "sha256:" + "b" * 64,
        }
        selected: dict[str, Any] = dict(
            head=head, repo=repo, run_id=1, attempt=2, job_id=3, artifact_id=4
        )
        self.assertEqual(admit.verify_github(run, job, artifact, **selected), (1024, "b" * 64))
        for key in ("job_id", "artifact_id", "attempt"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "GitHub workflow"):
                admit.verify_github(run, job, artifact, **{**selected, key: 6})
        foreign = {**artifact, "workflow_run": {**artifact["workflow_run"], "head_sha": "c" * 40}}
        with self.assertRaisesRegex(ValueError, "exact head differs"):
            admit.verify_github(run, job, foreign, **selected)
        with tempfile.TemporaryDirectory() as temporary:
            local = Path(temporary) / "local.zip"
            local.write_bytes(b"x" * 1024)
            with self.assertRaisesRegex(ValueError, "independent GitHub artifact"):
                admit.extract_checked(local, Path(temporary), 1024, "b" * 64)


if __name__ == "__main__":
    unittest.main()
