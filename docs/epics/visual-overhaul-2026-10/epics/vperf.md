# VPERF · Бюджеты и длительные сессии

[Все эпики](../TASKS.md) · [Аудит](../AUDIT.md)

<a id="vperf-001"></a>

## VPERF-001 — Уточнить измерительный контракт

Статус: `done` · P0 · этап `foundation` · `engineering`

CPU, frame interval и GPU не смешиваются; mismatched host window отдельно отмечен; VSync и фокус записаны

Ветка: `codex/vperf-001-measurement-contract`.

Зависимости: VBASE-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-001/`.

Критерии:

- CPU, frame interval и GPU не смешиваются; mismatched host window отдельно отмечен; VSync и фокус записаны
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-001/README.md, docs/reports/visual-overhaul/vperf-001/summary.json, docs/reports/visual-overhaul/vperf-001/native/source.json, docs/reports/visual-overhaul/vperf-001/controls/source.json, docs/reports/visual-overhaul/vperf-001/browser-review.json.

<a id="vperf-002"></a>

## VPERF-002 — Зафиксировать бюджет эталона

Статус: `done` · P0 · этап `foundation` · `engineering`

16.7 мс для цели 60 FPS рассматривается только после выбора машины и разрешения; p95 и выбросы обязательны

Ветка: `codex/vperf-002-reference-budget`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-002/`.

Критерии:

- 16.7 мс для цели 60 FPS рассматривается только после выбора машины и разрешения; p95 и выбросы обязательны
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-002/README.md, docs/reports/visual-overhaul/vperf-002/budget.json, docs/reports/visual-overhaul/vperf-002/historical-replay.json, docs/reports/visual-overhaul/vperf-002/closeout/README.md.

<a id="vperf-003"></a>

## VPERF-003 — Измерить стоимость каждого прохода

Статус: `done` · P0 · этап `foundation` · `engineering`

Вода, трава, тени, свет и UI отключаются независимо; есть baseline и дельта на одном маршруте

Ветка: `codex/vperf-003-visual-task`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-003/`.

Критерии:

- Вода, трава, тени, свет и UI отключаются независимо; есть baseline и дельта на одном маршруте
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-003/README.md, docs/reports/visual-overhaul/vperf-003/closeout/README.md, docs/reports/visual-overhaul/vperf-003/native-ci-01/archive.json, docs/reports/visual-overhaul/vperf-003/native-ci-01/summary.json.

<a id="vperf-004"></a>

## VPERF-004 — Ограничить overdraw

Статус: `done` · P0 · этап `foundation` · `engineering`

Плотная трава и вода проверены по площади прозрачных слоёв, а не только числу draw calls

Ветка: `codex/vperf-004-visual-task`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-004/`.

Критерии:

- Плотная трава и вода проверены по площади прозрачных слоёв, а не только числу draw calls
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-004/README.md, docs/reports/visual-overhaul/vperf-004/closeout/README.md, docs/reports/visual-overhaul/vperf-004/native-ci-01/archive.json, docs/reports/visual-overhaul/vperf-004/native-ci-01/summary.json.

<a id="vperf-005"></a>

## VPERF-005 — Ограничить текстурную память

Статус: `done` · P0 · этап `foundation` · `engineering`

Размеры и форматы новых мастеров сопоставлены с текущими ~719 MiB текстур; память не равна размеру PNG на диске

Ветка: `codex/vperf-005-visual-task`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-005/`.

Критерии:

- Размеры и форматы новых мастеров сопоставлены с текущими ~719 MiB текстур; память не равна размеру PNG на диске
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-005/README.md — инвентарь старта и протокол парного X11-замера, https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/101, docs/reports/visual-overhaul/vperf-005/closeout/README.md, docs/reports/visual-overhaul/vperf-005/native-ci-02/summary.json, docs/reports/visual-overhaul/vperf-005/native-ci-02/archive.json.

<a id="vperf-006"></a>

## VPERF-006 — Сравнить пакетирование декора

Статус: `done` · P0 · этап `foundation` · `engineering`

MultiMesh применяется только после сравнения; группировка учитывает culling и невозможность свободного Y-sort отдельных экземпляров

Ветка: `codex/vperf-006-decor-batching`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-006/`.

Критерии:

- MultiMesh применяется только после сравнения; группировка учитывает culling и невозможность свободного Y-sort отдельных экземпляров
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-006/PLAN.md, docs/reports/visual-overhaul/vperf-006/geometry-control.json, docs/reports/visual-overhaul/vperf-006/closeout/README.md, docs/reports/visual-overhaul/vperf-006/native-ci-01/summary.json, docs/reports/visual-overhaul/vperf-006/native-ci-01/archive.json.

<a id="vperf-007"></a>

## VPERF-007 — Убрать загрузки с горячего пути

Статус: `done` · P0 · этап `foundation` · `engineering`

Ни get_image, ни декодирование, ни создание материала не происходят для каждой иконки или травинки в draw

Ветка: `codex/vperf-007-visual-task`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-007/`.

Критерии:

- Ни get_image, ни декодирование, ни создание материала не происходят для каждой иконки или травинки в draw
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-007/PLAN.md, docs/reports/visual-overhaul/vperf-007/closeout/README.md, docs/reports/visual-overhaul/vperf-007/native-ci-01/summary.json, docs/reports/visual-overhaul/vperf-007/native-ci-01/archive.json.

<a id="vperf-008"></a>

## VPERF-008 — Проверить тёплый и холодный вход

Статус: `done` · P0 · этап `foundation` · `engineering`

Первый вход в локацию и повторный показ шкафа измеряются отдельно; предварительный прогрев не скрывает цену старта

Ветка: `codex/vperf-008-visual-task`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-008/`.

Критерии:

- Первый вход в локацию и повторный показ шкафа измеряются отдельно; предварительный прогрев не скрывает цену старта
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-008/PLAN.md, docs/reports/visual-overhaul/vperf-008/closeout/README.md, docs/reports/visual-overhaul/vperf-008/native-ci-01/archive.json, docs/reports/visual-overhaul/vperf-008/native-ci-01/entry-summary.json, docs/reports/visual-overhaul/vperf-008/native-ci-01/route-summary.json.

<a id="vperf-009"></a>

## VPERF-009 — Провести длительный цикл

Статус: `done` · P0 · этап `foundation` · `engineering`

30–60 минут смены карт, боя, шкафов и стройки показывают плато памяти; таймер очистки не маскирует утечку

Ветка: `codex/vperf-009-visual-task`.

Зависимости: VPERF-001.

Единый владелец пересечения: **OPT-11**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-009/`.

Критерии:

- 30–60 минут смены карт, боя, шкафов и стройки показывают плато памяти; таймер очистки не маскирует утечку
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-009/closeout/README.md, docs/reports/visual-overhaul/vperf-009/native-ci-01/summary.json, docs/reports/visual-overhaul/vperf-009/native-ci-01/archive.json, https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/106.

<a id="vperf-010"></a>

## VPERF-010 — Принять профили качества

Статус: `done` · P0 · этап `foundation` · `engineering`

Low, standard и high имеют документированные пределы и fallback; ухудшение графики не меняет симуляцию

Ветка: `codex/vperf-010-visual-task`.

Зависимости: VPERF-001, VPERF-002, VPERF-003, VPERF-004, VPERF-005, VPERF-006, VPERF-007, VPERF-008, VPERF-009.

Единый владелец пересечения: **OPT-01**. Эта карточка уточняет работу владельца, не закрывает его автоматически.

Исходники:

- [scripts/systems/runtime_maintenance_system.gd](../../../../scripts/systems/runtime_maintenance_system.gd)
- [scripts/systems/render_pacing_system.gd](../../../../scripts/systems/render_pacing_system.gd)
- [tools/water_audit.gd](../../../../tools/water_audit.gd)

Результаты: `docs/reports/visual-overhaul/vperf-010/`.

Критерии:

- Low, standard и high имеют документированные пределы и fallback; ухудшение графики не меняет симуляцию
- Сравнение выполнено при одинаковой камере; подтверждение связано с commit и конфигурацией, не только с зелёным автотестом.
- Профили принимаются после VPERF-002…009; ни один полный замер не заменяется подготовкой VPERF-001.

Проверка:

- Сохранить raw интервалы, p50/p95/p99/max, память, draw calls и настройки; сравнить три повтора и длинный цикл, без заявления GPU времени по CPU.
- Перед commit/push выполнить TESTING.md; для runtime дополнительно нативный кадр/видео и профильные тесты.

Риск: Несогласованные масштаб, порядок слоёв или стоимость могут ухудшить соседние объекты; оценивать в игровой сцене.

Откат: Отдельный commit; предыдущий ресурс/профиль сохранить до приёмки, откатить ссылку или выключить флаг эффекта без изменения сохранений.

Оценка: [1, 3] рабочих дней, уверенность low. Рабочая гипотеза на одну карточку; уточнить по пилоту. Не календарное обещание.

Доказательства: docs/reports/visual-overhaul/vperf-010/PLAN.md, docs/reports/visual-overhaul/vperf-010/closeout/README.md, docs/reports/visual-overhaul/vperf-010/native-ci-01/archive.json, docs/reports/visual-overhaul/vperf-010/native-ci-01/summary.json.
