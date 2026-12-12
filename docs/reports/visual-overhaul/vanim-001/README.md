# VANIM-001 · Ведомость клипов Wiki

В экспорте **42 ID и 40 художественных единиц** по карточке. Три экземпляра `hen`, `hen_2` и `hen_3` имеют один `kind=hen` и полностью одинаковые записи анимации. Остальные ID остаются отдельными единицами учёта, даже если используют один атлас и разные tint. В ведомости **118 клипов, 535 пар «клип × направление», 1 396 позиций кадров и 179 PNG**. Позиции включают одинаковые позы, перевороты и повторное использование кадров. [Карточка VANIM-001](../../../epics/visual-overhaul-2026-10/epics/vanim.md#vanim-001) · [Аудит](../../../epics/visual-overhaul-2026-10/AUDIT.md#инвентарь-и-масштаб-переделки) · [Реестр животных](../../../../scripts/systems/livestock_data.gd#L3-L10)

База сверки — `4b6ce2a66a7df08c136748b17408c5675783409d`, дерево `7f58b5e11f87ddc793e8677765c3ce8826431fda`, версия `0.0.548`. Сохранённый Wiki-экспорт `0.0.545` получен на `8fe3b300279a5b2cedf5b9a74f3191e1d390ff8b` с деревом `5ca656b0f2fc34da57a12c1f82ea4967f762c77e`. Это же дерево принято в `main` коммитом `c02d8650449624607846a66d3f52f6a13720e038`. В `scripts`, `assets`, `data` и `wiki/scripts` между деревьями изменены только четыре скрипта маршрутизации действия, перехода и восстановления. Их изменения не затронули выбор поз или кадров. В обоих сохранённых выходах Wiki каталог побайтно совпал. [Принятая база](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/commit/4b6ce2a66a7df08c136748b17408c5675783409d) · [Квитанция](receipt.json)

## Клипы и пробелы

`число кадров @ fps` дано для одного указанного направления. **4** означает юг, запад, восток и север, **8** включает диагонали. Перечень в колонке «Клипы Wiki» полный для каждой строки. Пробелы относятся к отдельным клипам. Состояние, процедурная реакция или запасной рисунок в игре могут существовать и без отдельного клипа Wiki. [Сборщик персонажей Wiki](../../../../wiki/scripts/export_actors.gd#L32-L183)

| Экспортные ID | Направления | Клипы Wiki | Отсутствующие клипы и границы |
| --- | --- | --- | --- |
| `hero` | 4 | `idle` 1@1, `walk` 4@8, `hoe`, `pickaxe`, `axe`, `watering`, `fishing`, `hammer`, `staff`, `blade`, `spear`, `bow` по 4@6 | Нет отдельных старта, стопа, поворота, получения урона и поражения. Экспорт содержит один ID героя. [Герой](../../../../scripts/systems/hero_visual_system.gd#L56-L93) · [Инструменты](../../../../scripts/systems/hero_action_visual_system.gd#L29) · [Бой](../../../../scripts/systems/hero_combat_visual_system.gd#L36) |
| `grandmother`, `dunya`, `elizar`, `tikhon` | 4 | `idle` 1@1, `walk` 4@8 | Нет работы, жестов и боя. Три жителя со `sprite=0` используют библиотеку бабушки. [Жители и направления](../../../../wiki/scripts/export_actors.gd#L61-L87) · [Текстуры](../../../../scripts/systems/directional_character_system.gd#L18-L29) |
| `miron`, `agafya`, `varvara`, `gavrila`, `saveliy`, `zlata`, `radomir`, `lada`, `elena` | 8 | `idle` 1@1, `walk` 4@8 | Нет ремесла, жестов и боя. [Владелец поз](../../../../scripts/systems/resident_visual_system.gd#L24) · [Персонажи](../../../../scripts/systems/quest_system.gd) |
| `mila`, `borislav`, `luna` | 8 | `idle` 1@1, `walk` 4@8 | `idle` берёт первый кадр ходьбы с `moving=true`. Нет экспорта отдельной стоячей позы, помощи в бою, `hurt` и `death`. [Экспорт напарников](../../../../wiki/scripts/export_actors.gd#L89-L98) · [Отрисовка напарника](../../../../scripts/systems/directional_character_system.gd#L59-L63) |
| `plant`, `cave_guardian` | юг | `idle` 1@1 | Нет экспорта ходьбы, атаки, урона и поражения. `plant` показывает первую ячейку рангового атласа, `cave_guardian` — временную цельную позу. [Выбор Wiki](../../../../wiki/scripts/export_actors.gd#L109-L116) · [Игровой ранг](../../../../scripts/systems/animation_renderer.gd#L74-L92) |
| `orc`, `skeleton`, `undead`, `pirate`, `zombie_pirate`, `sea_ghost`, `drowned_captain` | 8 | `idle` 1@1, `walk` 3@7, `attack` 3@6 | `idle` — средний кадр ходьбы. Удар у `orc` и `zombie_pirate`, выстрел у `skeleton`, `pirate` и `drowned_captain`, заклинание у `undead` и `sea_ghost`. Отдельных `hurt`/`death` нет. Игра применяет тонирование, смещение и затухание. [Типы атак](../../../../scripts/systems/enemy_animation_library.gd#L14-L27) · [Боевой рендер](../../../../scripts/systems/enemy_animation_library.gd#L189-L204) |
| `deer`, `fox`, `boar`, `bat`, `lizard` | 4 | `idle` 1@1, `walk` 4@6 | `idle` берёт первый отсчёт движущейся позы. Нет отдельных `flee`, `attack`, `hurt` и `death`. Четыре отсчёта могут повторять столбцы. Например, восток кабана получается зеркальным отражением старого ряда. [Сборка Wiki](../../../../wiki/scripts/export_actors.gd#L124-L137) · [Выбор фазы и зеркальности](../../../../scripts/systems/wildlife_visual_system.gd#L22-L58) |
| `hen`, `hen_2`, `hen_3`, `cow`, `sheep`, `pig` | запад, восток | `idle` 1@1, `walk` 2@3 | Восток зеркальный. Wiki берёт кадр 0 для покоя и 0, 1 для прогулки. В игре прогулка использует 1, 2, сытость — 3, сон — 4. Эта часть runtime отсутствует в экспорте. Кадр 5 есть в каталоге ресурсов, его использования в `pose` нет. [Экспорт](../../../../wiki/scripts/export_actors.gd#L139-L147) · [Каталог кадров](../../../../assets/game/farmyard/v1/frames.json) · [Поза в игре](../../../../scripts/systems/livestock_system.gd#L33-L44) |
| `deep_guardian` | юг | `idle` 1@1. По 4@4 для `slam`, `fan`, `charge`, `fissure`, `rockfall`, `burst`, `sweep`, `prison`, `cross`, `spiral`, `triple_charge`, `pulse` | Нет отдельного `walk`, `hurt`, `death` или другого направления. Атаки относятся к трём стадиям. [Данные стадий](../../../../scripts/systems/cave_boss_data.gd) · [Экспорт](../../../../wiki/scripts/export_actors.gd#L149-L167) |
| `summon-skeleton`, `summon-zombie`, `summon-vampire` | юг | `action-0` появление, `action-1` движение, `action-2` атака, `action-3` поражение. По 4@7 | Нет отдельных `idle` и `hurt` и других направлений. Обычный `skeleton` имеет другой паспорт. [Области и опоры](../../../../scripts/systems/cave_boss_art_system.gd#L18-L41) · [Экспорт призывов](../../../../wiki/scripts/export_actors.gd#L168-L172) |
| `slime` | юг | `idle` 6@11, `attack` 8@11, `hurt` **5@11**, `death` 10@11 | Нет отдельной ходьбы и поворота. Код запрашивает для `hurt` шесть кадров в игре, а Wiki ограничивает число шириной атласа 320 px, то есть пятью ячейками по 64 px. В нативной QA-пробе индекс 4 рисует слизня, а индекс 5 запрашивает область за краем атласа. [Кадры и повтор](native/README.md#край-атласа-slime-hurt) [Запрос runtime](../../../../scripts/systems/animation_renderer.gd#L59-L70) · [Ограничение Wiki](../../../../wiki/scripts/export_actors.gd#L174-L183) |

## Границы и опоры

[Покадровая таблица TSV](inventory.tsv) задаёт ID, художественную единицу, источник записи, клип, fps, направление, номер с нуля, имя и размер PNG, `x/y/w/h`, локальный `pivot_x/pivot_y`, scale и flip. `rect` проверяется на принадлежность PNG. Pivot измерен от левого верхнего угла вырезки. Допустимые значения по краям включены. **1 038 кадров** используют опору на нижней границе `pivot_y=h`. Проверка включает полный декод всех PNG и соответствие размеров их записям Wiki, SHA-256 из имени файла, положительный масштаб и попадание всех опор внутрь вырезки или на её край. [Формат, вычисляемый Wiki](../../../../wiki/scripts/export_catalog.gd#L59-L84) · [Профиль мировых рамок существ](../../../../scripts/systems/creature_visual_profile_system.gd#L3-L27)

Для фермерских животных 36 позиций сверены с игровым JSON по области, pivot и отражению. У исходных и экспортных PNG совпала альфа, а RGB различается по слабопрозрачным краям. В параметрах импорта включён `fix_alpha_border`. У призывов все 48 областей и опор сверены с авторским каталогом. [Кадры фермы](../../../../assets/game/farmyard/v1/frames.json) · [Пример импорта PNG](../../../../assets/game/farmyard/v1/frames/hen-0.png.import) · [Кадры призывов](../../../../assets/game/enemies/cave_boss/v1/frames.json)

Координаты и масштабы здесь принадлежат экспорту. Для ряда существ игровой рендер добавляет смещение, тень, окрашивание или другой опорный прямоугольник. Нативная серия сопоставляет каталог с маршрутом героя и четырёх жителей, пятью фазами кур и реакцией слизня на удар. Отдельная пара связывает видимый разворот героя и Мирона с draw и игровой опорой. [Сравнение исходных ролей](native/README.md) · [Пара разворота и контакта](native/turn-live.md)

Квитанция Wiki фиксирует первый этап ведомости. Хеши нативных материалов доступны в двух сводках. [Исходные роли](native/evidence.json) · [Пара разворота](native/turn-live.json)

**UX-09** — общий владелец пересечения по миграции жителей. Ведомость фиксирует существующие наборы. Приёмка выбранного первого NPC, согласование рисунка и сравнение рядом с героем остаются отдельной работой UX-09. [Карточка UX-09](../../../backlog/2026-10/README.md#ux-09)

## Повтор без Godot

Сохранённый `wiki-actor-export.zip` содержит неизменный `generated/catalog.json` и 179 исходных PNG, на которые ссылаются персонажи. Полный SHA-256 каталога `035298042e47140642377ac465c1d795a90a6578e30977ab1fcc27d79070b2f9`. SHA-256 ZIP `85fc2aeb8ec5da7777effff53e566988ccfd2fdd8f7817c8bd36f6fda2107569`. Архив хранится отдельно от дерева Git. Команда работает из произвольного каталога с Python 3 и Pillow. Для данного повтора использован Pillow 11.3.0.

```sh
report=docs/reports/visual-overhaul/vanim-001
out=$(mktemp -d)
shasum -a 256 "$VANIM_WIKI_EXPORT"
python3 "$report/replay.py" "$VANIM_WIKI_EXPORT" "$out/inventory.tsv"
cmp "$report/inventory.tsv" "$out/inventory.tsv"
```

Для запуска из другого каталога задайте `report` абсолютным путём. `VANIM_WIKI_EXPORT` указывает на сохранённый ZIP. Точные хеши, проверки источников, команды и результат двух повторов записаны в [квитанции](receipt.json).
