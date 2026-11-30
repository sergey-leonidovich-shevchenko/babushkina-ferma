#!/usr/bin/env python3
"""Негативные проверки плана: структура не должна ложно обещать готовность или покрытие."""

import copy
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.planning import visual_backlog as plan


class VisualBacklogTests(unittest.TestCase):
    """Проверяет испорченные копии реальных данных без записи статусов проекта."""

    def setUp(self) -> None:
        """Готовит независимый снимок каждой карточки."""
        self.data = copy.deepcopy(plan.load())

    def errors(self) -> str:
        """Возвращает ошибки того же валидатора, который запускается перед публикацией."""
        return "\n".join(plan.validate(self.data))

    def test_original_and_archive(self) -> None:
        """Сценарий: текущие данные и 31 файл архива имеют корректную структуру и хеши."""
        self.assertEqual([], plan.validate(self.data))
        self.assertEqual([], plan.validate_archive())

    def test_full_map_cannot_skip_external_rain_acceptance(self) -> None:
        """Финальная карта требует своего внешнего RAIN, незнакомый ID не пропускается."""
        task = next(t for t in self.data["tasks"] if t["id"] == "VMAP-003")
        self.assertIn("RAIN-03", task["depends_on"])
        task["status"] = "done"
        task["evidence"] = ["test-only"]
        self.assertIn("unfinished dependency: VMAP-003: RAIN-03", self.errors())
        task["depends_on"].append("RAIN-404")
        self.assertIn("unknown dependency: VMAP-003: RAIN-404", self.errors())

    def test_cycle_crossing_rain_plan_is_rejected(self) -> None:
        """RAIN-03 требует VWEATHER-009; обратная ссылка не может скрыться в другом плане."""
        task = next(t for t in self.data["tasks"] if t["id"] == "VWEATHER-009")
        task["depends_on"].append("VMAP-003")
        self.assertIn("cycle:", self.errors())

    def test_visible_trade_requires_external_fair_acceptance(self) -> None:
        """Статическая картинка не закрывает итоговую приёмку настоящей покупки."""
        task = next(t for t in self.data["tasks"] if t["id"] == "VSTALL-006")
        self.assertIn("FAIR-09", task["depends_on"])
        task["status"] = "done"
        task["evidence"] = ["test-only"]
        self.assertIn("unfinished dependency: VSTALL-006: FAIR-09", self.errors())

    def test_cycle_crossing_fair_plan_is_rejected(self) -> None:
        """FAIR-01 ждёт геометрию VSCENE-004; обратная зависимость запрещена."""
        task = next(t for t in self.data["tasks"] if t["id"] == "VSCENE-004")
        task["depends_on"].append("FAIR-09")
        self.assertIn("cycle:", self.errors())

    def test_full_map_requires_living_yard_acceptance(self) -> None:
        """Три акцента обязательны: ранний done не заменяет внешнюю приёмку двора."""
        task = next(t for t in self.data["tasks"] if t["id"] == "VSCENE-010")
        self.assertIn("IDEA-342-07", task["depends_on"])
        task["status"] = "done"
        task["evidence"] = ["test-only"]
        self.assertIn("unfinished dependency: VSCENE-010: IDEA-342-07", self.errors())

    def test_cycle_crossing_living_yard_is_rejected(self) -> None:
        """Базовый фасад не может ждать эффекты, которым нужен этот же фасад."""
        task = next(t for t in self.data["tasks"] if t["id"] == "VSCENE-003")
        task["depends_on"].append("IDEA-342-07")
        self.assertIn("cycle:", self.errors())

    def test_uppercase_fair_status_cannot_hide_unfinished_dependencies(self) -> None:
        """IN_PROGRESS читается как в Wiki и не обходит незавершённые FAIR-05…08."""
        source = plan.ROOT / "docs/epics/fair-2026-10/TASKS.md"
        original = source.read_text()
        heading = "## FAIR-09 —"
        prefix, section = original.split(heading, 1)
        changed = (
            prefix + heading + section.replace("**Статус:** backlog", "**Статус:** IN_PROGRESS", 1)
        )
        read_text = Path.read_text

        def read_fixture(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
            """Подменяет только канонический Markdown; остальные исходники настоящие."""
            if path == source:
                return changed
            return read_text(path, encoding=encoding, errors=errors)

        with patch.object(Path, "read_text", read_fixture):
            self.assertEqual(plan.fair_dependencies()["FAIR-09"]["status"], "in_progress")
            errors = self.errors()
        for number in range(5, 9):
            self.assertIn(f"unfinished dependency: FAIR-09: FAIR-{number:02}", errors)

    def test_cycle_in_blocked_cards(self) -> None:
        """Сценарий: заблокированный статус не скрывает цикл зависимостей."""
        a, b = self.data["tasks"][-2:]
        a["depends_on"] = [b["id"]]
        b["depends_on"] = [a["id"]]
        self.assertIn("cycle:", self.errors())

    def test_multiline_fair_blockers_cannot_disappear(self) -> None:
        """Список в настоящем FAIR-09 сохраняет все блокеры и границу следующего поля."""
        source = plan.ROOT / "docs/epics/fair-2026-10/TASKS.md"
        original = source.read_text()
        prefix, section = original.split("## FAIR-09 —", 1)
        section = section.replace("**Статус:** backlog", "**Статус:** IN_PROGRESS", 1)
        section = re.sub(
            r"\*\*Внутренние блокеры:\*\*[^\n]*",
            "**Внутренние блокеры:**\n\n- FAIR-05\n- `FAIR-06`\n- FAIR-07\n- FAIR-08",
            section,
            count=1,
        )
        changed = prefix + "## FAIR-09 —" + section
        read_text = Path.read_text

        def read_fixture(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
            """Меняет только формат зависимостей в независимом снимке исходной карточки."""
            if path == source:
                return changed
            return read_text(path, encoding=encoding, errors=errors)

        with patch.object(Path, "read_text", read_fixture):
            self.assertEqual(
                plan.fair_dependencies()["FAIR-09"]["dependencies"],
                ["FAIR-05", "FAIR-06", "FAIR-07", "FAIR-08"],
            )
            errors = self.errors()
        for number in range(5, 9):
            self.assertIn(f"unfinished dependency: FAIR-09: FAIR-{number:02}", errors)

    def test_browser_header_counts_the_current_catalog(self) -> None:
        """Числа в заголовке меняются вместе с реальным набором, как фильтр и JSON."""
        for data in [
            self.data,
            {**self.data, "epics": self.data["epics"][:-1], "tasks": self.data["tasks"][:-1]},
        ]:
            expected = f"{len(data['epics'])} эпиков · {len(data['tasks'])} задач"
            header = plan.browser_index(data).split('<div class="filters">', 1)[0]
            self.assertIn(expected, header)

    def test_unknown_dependency(self) -> None:
        """Сценарий: опечатка номера не становится неявным внешним блокером."""
        self.data["tasks"][0]["depends_on"] = ["VBASE-999"]
        self.assertIn("unknown dependency", self.errors())

    def test_pending_ready(self) -> None:
        """Сценарий: Ready запрещён, пока зависимость не завершена."""
        dependency = next(task for task in self.data["tasks"] if task["id"] == "VBASE-002")
        dependency["status"] = "backlog"
        self.data["tasks"][0]["status"] = "ready"
        self.data["tasks"][0]["depends_on"] = ["VBASE-002"]
        self.assertIn("unfinished dependency", self.errors())

    def test_unproven_done(self) -> None:
        """Сценарий: текст карточки не заменяет доказательство результата."""
        self.data["tasks"][0]["status"] = "done"
        self.data["tasks"][0]["evidence"] = []
        self.assertIn("unproven done", self.errors())

    def test_duplicate_id(self) -> None:
        """Сценарий: две карточки не могут разделять один ID."""
        self.data["tasks"][1]["id"] = self.data["tasks"][0]["id"]
        self.assertIn("duplicate ID", self.errors())

    def test_missing_source(self) -> None:
        """Сценарий: вымышленная сцена не считается существующим исходником."""
        self.data["tasks"][0]["existing_paths"] = ["scenes/nonexistent_visual_world.tscn"]
        self.assertIn("missing source", self.errors())

    def test_source_escape(self) -> None:
        """Сценарий: системный файл не выдаётся за исходник репозитория."""
        self.data["tasks"][0]["existing_paths"] = ["/etc/hosts"]
        self.assertIn("missing source", self.errors())

    def test_item_coverage(self) -> None:
        """Сценарий: пропавший предмет обнаруживается даже с обновлённым счётчиком."""
        task = next(t for t in self.data["tasks"] if t["epic"] == "VICON")
        self.data["tasks"].remove(task)
        self.data["task_count"] -= 1
        self.assertIn("coverage: items", self.errors())

    def test_shared_hens(self) -> None:
        """Сценарий: общий рисунок курочек обязан явно покрывать три игровые записи."""
        for task in self.data["tasks"]:
            task.pop("covers_entities", None)
        self.assertIn("coverage: characters", self.errors())

    def test_imported_mapping(self) -> None:
        """Сценарий: нельзя потерять одну из 24 карточек архива."""
        del self.data["imported_task_map"]["VFLORA-03"]
        self.assertIn("imported mapping incomplete", self.errors())

    def test_single_active(self) -> None:
        """Сценарий: одновременно разрешён только один активный пункт."""
        self.data["tasks"][0]["status"] = "in_progress"
        self.data["tasks"][1]["status"] = "in_progress"
        self.assertIn("multiple active tasks", self.errors())

    def test_unknown_parent(self) -> None:
        """Сценарий: несуществующий владелец не создаёт второй независимый план."""
        self.data["tasks"][0]["parent_owner"] = "OPT-999"
        self.assertIn("unknown parent", self.errors())

    def test_missing_acceptance(self) -> None:
        """Сценарий: карточка без критерия результата неполна."""
        self.data["tasks"][0]["acceptance"] = []
        self.assertIn("missing acceptance", self.errors())


if __name__ == "__main__":
    unittest.main()
