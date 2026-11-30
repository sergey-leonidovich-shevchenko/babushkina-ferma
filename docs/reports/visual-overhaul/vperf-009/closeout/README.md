# VPERF-009 · Длительный игровой маршрут

Независимое ревью одобрило коммит `e82e9e1d816f364e43da68a5478104181cbc0b9a` с деревом `38ece806ec9d3c6b1cd17b49d48e6deed1e39457`, версия 0.0.528. Прошли 11 проверок GitHub, включая калибровку и длительный X11. Локальный штатный hook прошёл 54 148 игровых проверок и два Redraw по 90. Wiki прошла 168 проверок. Снимки обычного профиля совпали, временный override удалён. [PR №106](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/106) · [Независимое ревью](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/106#pullrequestreview-6107573007) · [Проверки](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/106/checks).

Реализация принята 30 ноября 2026 года. Коммит слияния `e5c573fbe879ebfa764b018ca1a44246fa509a4e` записан в 11:12:41 по Алматы с деревом `70abffd0d56722ff843e696a1ea778e647a2093d`. Его родители — принятая база `17bf9d74eea52cba86ad9ff27354c527e284d6b9` и одобренный коммит `e82e9e1d816f364e43da68a5478104181cbc0b9a`. GitHub отметил PR слитым в 11:12:42. Длительный замер относится к одобренному коммиту. [Коммит слияния](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/commit/e5c573fbe879ebfa764b018ca1a44246fa509a4e).

## Маршрут и память

Драйвер проходил штатными действиями смены локаций, бой с блоком и лечением, выбор в шкафу, строительство и демонтаж верстака. Калибровка, три повтора по кругу и длинный замер прошли в пяти разных процессах и профилях с одинаковым слотом, камерой на каждой карте и конфигурацией. Длинный замер записал 20 кругов за 2703,314 с, 320 фаз, 120 переходных и 89 периодических очисток. Внешний сборщик получил 10 816 отсчётов RSS, из которых 10 815 пригодны. [Протокол](../offline/README.md) · [Сводка](../native-ci-01/summary.json).

| Ряд RSS после прогрева | Кругов | Сдвиг хвостовых медиан | Медианный попарный наклон |
| --- | ---: | ---: | ---: |
| Тихое окно у домашнего якоря | 16 | +4,625 МиБ | +0,138 МиБ/мин |
| Пик внутри круга | 18 | +4,625 МиБ | +0,121 МиБ/мин |

Первые два круга сохранены как прогрев. Фильтр по очистке применяется к тихим окнам у домашнего якоря. Очистка пересекла три таких окна. Круг 2 уже входил в прогрев, а окна кругов 4 и 6 исключены из ряда якоря. Пик каждого круга — максимальный допустимый отсчёт RSS за весь круг, включая отсчёты, пересёкшие очистку. Оба ряда совместимы с плато в пределах порогов маршрута +16 МиБ и +0,30 МиБ/мин. После прогрева RSS проходил ступени около 1029,848 → 1032,973 → 1034,473 МиБ.

Движковый счётчик `Performance.MEMORY_STATIC` на концах кругов последовательно вырос с 149 602 485 до 150 483 489 байт (+881 004 байта, 0,84 МиБ). Число ресурсов и узлов на концах кругов составило 1163 и 24. Этот рост относится к статической памяти Godot и зафиксирован отдельно от RSS.

Длительный прогон дал p50/p95/p99/максимум интервала отрисовки 20,375/28,934/33,173/92,339 мс и медиану 106 draw calls. p95 коротких повторов — 25,582/26,332/26,217 мс. Использовались Godot 4.7.1, Linux/X11, llvmpipe LLVM 20.1.2, окно 1152×648 и VSync 0. Вывод о памяти относится к этому маршруту на программном рендерере. Время аппаратного GPU в этой серии недоступно.

## Воспроизведение

Сохранены 44 исходные записи ZIP GitHub без перепаковки. Размер 5 469 012 байт. [Исходный ZIP](../native-ci-01/evidence.zip) · [Паспорт и хеши](../native-ci-01/archive.json) · [Идентичность исходников и слота](../native-ci-01/source.json) · [Архив GitHub](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/46356375266/artifacts/15350702786).

Запустите из отдельной копии репозитория на точном одобренном коммите. Нужны Python 3.11+ и Pillow. В переменной `VPERF009_REPORT_DIR` укажите абсолютный путь к каталогу `native-ci-01` из копии с этим отчётом. Читатель проверяет пять наборов сырых данных и вычисляет сводку без запуска Godot.

```sh
set -eu
expected_head=e82e9e1d816f364e43da68a5478104181cbc0b9a
test "$(git rev-parse HEAD)" = "$expected_head"
report="${VPERF009_REPORT_DIR:?absolute path to native-ci-01 required}"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/vperf009-replay.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT

test "$(wc -c < "$report/evidence.zip" | tr -d '[:space:]')" = 5469012
(cd "$report" && printf '%s  evidence.zip\n' \
  67767bc5061695a2d18e7e499b332a27ca3f511189ed063c6f8ca48a3b795bef | shasum -a 256 -c)
unzip -tq "$report/evidence.zip"
python3 -m zipfile -e "$report/evidence.zip" "$scratch/files"
cmp "$report/source.json" "$scratch/files/evidence/source.json"
PYTHONDONTWRITEBYTECODE=1 python3 tools/run.py qa.performance.soak.native_suite \
  --output "$scratch/files/evidence" --expected-head "$expected_head" --measure \
  > "$scratch/recomputed.json"
cmp "$scratch/files/suite-summary.json" "$scratch/recomputed.json"
cmp "$report/summary.json" "$scratch/recomputed.json"
```
