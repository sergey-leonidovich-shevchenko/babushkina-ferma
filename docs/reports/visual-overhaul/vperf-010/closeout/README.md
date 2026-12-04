# VPERF-010 · Профили качества первой деревни

Реализация принята 3 декабря 2026 года в 12:31:35 по Алматы. Одобренный коммит `b53edcf18dde6814314e94a078e4e45a30d77da9`, версия `0.0.536`, дерево `00a842db955e5b980efc324b39986a5c9a99614f`. Обычный merge `3a6eeb023a2cea0e8474a1b83132e55bcbbb0ec6` имеет то же дерево и родителей `df8bdb344cadc79c0d056837eb4cfd5ba29d498b` и `b53edcf18dde6814314e94a078e4e45a30d77da9`. Все 14 заданий в восьми workflow прошли. Локальные проверки прошли на одобренном head: штатный hook 54 200/0, Redraw 90/0 ×2, свежая Wiki 185/185. Оба Git config и обычный профиль совпали по SHA-256 и метаданным, временные override удалены. [PR №118](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/118) · [Независимое ревью](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/118#pullrequestreview-6165387936) · [Проверки](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/118/checks)

## Профили и замер

Standard сохраняет обычный свет, воду и ветер. Low отключает декоративные ореолы и ветер и снижает детализацию воды. High использует 48 секторов ореола вместо 24 у Standard при той же силе света, а при недоступной сетке использует Standard. Fallback отключает декоративные ореолы и использует статичную воду. Существующий визуальный откат VRELEASE-003 имеет приоритет над профилем. «Меньше движения» задаёт статичную воду и отключённый ветер. [План](../PLAN.md)

В пакет вошли 12 коротких и четыре длинных запуска на одном движущемся маршруте VBASE-001, с одной камерой и framebuffer 1152×648. Отдельные процессы читались при согласованных снимках состояния и траекториях. Независимый `admit` побайтно воспроизвёл сводку. Ночная серия подтвердила семь стадий, тёплый кеш, переход High к Standard и откат. Изменились 733 пикселя внутри западного ореола и 0 снаружи. Оба VLIGHT прошли 132 точных RGBA-сравнения и 24 проверки восстановленных кадров Low lighting. Соседний VPERF-003 прошёл 24 маршрутные серии. [VPERF-010 X11](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47045678660/job/144044733554) · [VLIGHT-003](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47045678539) · [VLIGHT-010](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47045678784) · [VPERF-003](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47045678554)

| Профиль | p95 коротких, медиана, мс | Длинный p50 / p95 / p99 / max, мс | Пиковый RSS, байт | Медиана draw calls |
| --- | ---: | ---: | ---: | ---: |
| Standard | 36,7096 | 32,451 / 35,1624 / 38,15252 / 125,001 | 1 071 845 376 | 177 |
| Low | 33,7888 | 30,8285 / 33,194 / 35,49345 / 122,539 | 1 087 434 752 | 171 |
| High | 36,4645 | 33,156 / 36,38295 / 39,44393 / 125,052 | 1 090 785 280 | 177 |
| Fallback | 29,746 | 25,759 / 29,260 / 31,11061 / 96,238 | 1 087 705 088 | 170 |

Интервалы измерены на Linux/X11 с Mesa llvmpipe (LLVM 20.1.2, 256 бит). Время GPU недоступно, `gpu_time_ms=null`. Аппаратный бюджет Radeon Pro 5300M остаётся открытым, `hardware_budget_accepted=false`. Физические пороги и паспорт устройства описаны в [VPERF-002](../../vperf-002/README.md). [Сводка](../native-ci-01/summary.json)

## Исходный архив и повторение

Оригинальный Actions ZIP сохранён без перепаковки. Архив содержит 197 файлов, 41 886 752 байта, SHA-256 `f132ffe25e317616615e667c7d09226f572eee0ad259ccae54af64019a71138e`. Сводка хранит исходные байты члена `replay.json`. [Исходный ZIP](../native-ci-01/evidence.zip) · [Паспорт и контрольные суммы](../native-ci-01/archive.json) · [Архив GitHub](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47045678660/artifacts/15693726685)

Для повтора нужен отдельный чистый checkout на одобренном `b53edcf1`, Python 3.11 и Pillow. `VPERF010_REPORT` указывает на абсолютный путь к `native-ci-01` из учётного checkout. Сначала сверить ZIP, затем извлечь его в собственный новый временный каталог и вызвать штатный reader. [Описание читателя](../PLAN.md)

```sh
set -eu
test "$(git rev-parse HEAD)" = b53edcf18dde6814314e94a078e4e45a30d77da9
report="${VPERF010_REPORT:?absolute path to native-ci-01 required}"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/vperf010-replay.XXXXXXXX")"
test "$(wc -c < "$report/evidence.zip" | tr -d '[:space:]')" = 41886752
(cd "$report" && printf '%s  evidence.zip\n' \
  f132ffe25e317616615e667c7d09226f572eee0ad259ccae54af64019a71138e | shasum -a 256 -c)
unzip -tq "$report/evidence.zip"
python3 -m zipfile -e "$report/evidence.zip" "$scratch"
PYTHONDONTWRITEBYTECODE=1 python3 tools/run.py qa.performance.quality_profiles.verify \
  --output "$scratch/evidence" --expected-head b53edcf18dde6814314e94a078e4e45a30d77da9 \
  > "$scratch/recomputed.json"
cmp "$report/summary.json" "$scratch/recomputed.json"
```
