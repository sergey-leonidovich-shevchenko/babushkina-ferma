"""Verify the real Git export and the entry hook's binding to the game code."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from tools.common.paths import project_root
from tools.qa.performance.entry_probe import observer, run_case

BASE = "b65a63a07c364a36284b1632f787270300e05abd"


class ExportTest(TestCase):
    def test_pins_draw_input_and_successful_save_load_in_disposable_export(self) -> None:
        repo = project_root()
        with TemporaryDirectory(prefix="entry probe test ") as scratch:
            root = Path(scratch)
            first, second = root / "first", root / "second"
            inputs = run_case.extract(repo, BASE, first, inputs_only=True)
            self.assertEqual(run_case.extract(repo, BASE, second, inputs_only=True), inputs)
            self.assertIn(run_case.FIXTURE_POINTS, inputs)
            original = subprocess.check_output(
                run_case.git(repo, "show", f"{BASE}:scripts/game_core.gd"),
                env=run_case.clean_env(),
            ).decode()
            core = (first / "scripts/game_core.gd").read_text()
            self.assertNotIn("EntryTrace", original)
            self.assertLess(
                core.index('EntryTrace.record("key"'), core.index("GameInputRouter.route")
            )
            save = (first / "scripts/systems/save_system.gd").read_text()
            primary = save.index('EntryTrace.record("primary"')
            self.assertLess(save.index("if not data.is_empty() and apply(game, data):"), primary)
            self.assertLess(primary, save.index('var backup := JsonStore.read(path + ".bak")'))
            draw = (first / "scripts/presentation/storage_grid_renderer.gd").read_text()
            self.assertLess(
                draw.index("game.draw_item_icon(item"), draw.index('EntryTrace.record("slot"')
            )
            self.assertLess(
                draw.index("game.draw_item_icon(kind"), draw.index('EntryTrace.record("detail"')
            )

            with self.assertRaisesRegex(ValueError, "observation anchor"):
                observer.apply(first)
            observer_source = second / "scripts/game_core.gd"
            observer_source.write_text(original.replace("GameInputRouter.route", "Unbound.route"))
            with self.assertRaisesRegex(ValueError, "scripts/game_core.gd observation anchor"):
                observer.apply(second)

    def test_playable_export_keeps_replay_hashes_without_historical_reports(self) -> None:
        repo = project_root()
        repository_git = run_case.git

        def narrow_archive(location: Path, *args: str) -> list[str]:
            if args[0] == "ls-tree":
                self.assertEqual(
                    args, ("ls-tree", "-z", BASE, "--", observer.STORAGE_DETAIL_RENDERER)
                )
                return repository_git(location, *args)
            self.assertEqual(args[:3], ("archive", BASE, "--"))
            self.assertLessEqual(
                {path for path in args[3:] if path == "docs" or path.startswith("docs/")},
                {
                    "docs/.gdignore",
                    "docs/reports/visual-overhaul/vbase-003/.gdignore",
                    run_case.FIXTURE_CAMERA_REGISTRY,
                },
            )
            return repository_git(location, *args)

        with TemporaryDirectory(prefix="entry runtime export ") as scratch:
            full = Path(scratch) / "game"
            replay = Path(scratch) / "replay"
            with patch.object(run_case, "git", side_effect=narrow_archive):
                self.assertEqual(
                    run_case.extract(repo, BASE, full),
                    run_case.extract(repo, BASE, replay, inputs_only=True),
                )
            for relative in ("assets/app_icon.png", run_case.FIXTURE_CAMERA_REGISTRY, "VERSION"):
                with self.subTest(relative=relative):
                    expected = subprocess.check_output(
                        repository_git(repo, "show", f"{BASE}:{relative}"),
                        env=run_case.clean_env(),
                    )
                    self.assertEqual((full / relative).read_bytes(), expected)
                    self.assertFalse((replay / relative).exists())
            self.assertFalse((full / "docs/reports/visual-overhaul/vbase-003/native").exists())
            self.assertFalse((full / "wiki").exists())
            self.assertCountEqual(
                (full / "tools/qa").iterdir(),
                [
                    full / "tools/qa/camera",
                    full / "tools/qa/performance",
                ],
            )


if __name__ == "__main__":
    main()
