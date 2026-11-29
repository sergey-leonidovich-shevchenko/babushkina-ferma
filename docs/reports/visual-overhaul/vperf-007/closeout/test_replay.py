"""Run from the exact source checkout used by the closeout README."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "native-ci-01"


class ReplayReceiptTest(unittest.TestCase):
    def run_replay(self, evidence: Path) -> subprocess.CompletedProcess[str]:
        source = Path.cwd()
        return subprocess.run(
            [
                sys.executable,
                str(HERE / "replay.py"),
                "--repo",
                str(source),
                "--evidence",
                str(evidence),
            ],
            env=os.environ | {"PYTHONPATH": str(source), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_original_receipt_replays(self) -> None:
        result = self.run_replay(EVIDENCE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("156 original ZIP entries and three matching native summaries", result.stdout)

    def test_changed_source_receipts_are_rejected(self) -> None:
        cases = (
            ("base", "tree", "0" * 40, "base tree differs from Git source"),
            ("event", "github_job_id", 141431972781, "GitHub X11 job differs"),
            ("acceptance", "review_id", 6104122521, "acceptance review differs"),
        )
        for group, key, replacement, message in cases:
            with self.subTest(field=f"{group}.{key}"), tempfile.TemporaryDirectory() as folder:
                scratch = Path(folder)
                for name in ("evidence.zip", "summary.json"):
                    shutil.copyfile(EVIDENCE / name, scratch / name)
                receipt = json.loads((EVIDENCE / "archive.json").read_text())
                receipt[group][key] = replacement
                (scratch / "archive.json").write_text(json.dumps(receipt))
                result = self.run_replay(scratch)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
