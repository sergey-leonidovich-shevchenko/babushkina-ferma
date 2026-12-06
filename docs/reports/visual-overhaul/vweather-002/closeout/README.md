# VWEATHER-002. Доказательства для учёта

Проверенный источник [PR №123](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/123) — `c25ae6779dc16c0a0336a38d0f4c03f532decb09`, дерево `ae3283359c75eaa910d452c2b5570605f3588f57`. База захвата `af0336b4c68a577218de778cbf571f0e3058488d`, дерево `d60956f7be503dc2b4bb2adec2ba9ce019afdd31`. Team Lead слил изменение в `main` 6 декабря 2026 в 09:29:36 по Алматы. Родители принятого merge совпадают с исходной базой и проверенным head. [Коммит слияния](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/commit/cd226544710ddd5d640e2c5b6690f86dad3c2467). Дерево совпало с проверенным head. Версия 0.0.543. Прошли 9 проверок заявки и отдельный push CI. Все восемь замечаний закрыты. [Итоговое независимое ревью](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/123#pullrequestreview-6208386471).

| Доказательство | Фактический результат | Исходный архив |
| --- | --- | --- |
| R01/R02, неподвижная калибровка и маршрут | 68 неподвижных PNG на двух размерах, четыре маршрута по 900 тиков и 311 видимых кадров каждый. Читатель подтвердил оба моста, продвижение камеры и zoom. | [Калибровка](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47489057436), [расширенный архив](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47489522355/artifacts/15920674958) |
| R05, переходы и загрузка | На 1152×648 и 1280×720 по 50 штатных переходов и сохранение с загрузкой той же карты. Отдельные процессы, профили и снимки первого draw. У загрузки фазы 0 → 0,08 → 0 → 0,02, шесть наблюдаемых полей совпали со слотом. | [Архив R05](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47601452382/artifacts/15967408057) |
| R05/R06, штатные проверки | Свежий gate VWEATHER-001 проверил паузу, возврат, два viewport и снег. Изолированный Game набрал 54 260 проверок без ошибок, два Redraw по 90, Wiki 185. Совпадение сохранений проверяли также на замерах. | [Свежий gate VWEATHER-001](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47489057387), [техническая сводка](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/pull/123#issuecomment-7434282017) |
| R08, штатное время кадра | Три повтора 30 с и один 600 с для каждого Off/Standard/Low. p95 полного кадра в 600 с: 21,618 / 22,861 / 22,277 мс соответственно. | [Расширенный архив](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47489522355/artifacts/15920674958) |
| R08, CPU вызывающего потока | Off 0,008440 мс, Standard 0,304408 мс, Low 0,111520 мс, no-op с реальной нагрузкой 0,001517 мс. Добавка Standard к Off 0,295968 мс при ориентире 0,5 мс. Штатный проход и контроль сохранили фиксированный RGBA и p95 draw calls 242. | [Архив R08](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47599802053/artifacts/15966269305) |

Замеры получены на Linux/X11 с llvmpipe. CPU-таймер охватывает вызов отрисовки дождя и работу наблюдателя маски, до ожидания GPU. GPU-время отсутствует. Штатное время кадра и отдельная диагностика измерены разными процессами. Первые два R05-запуска сохранили сырые результаты при отказе проверочного флага, приёмочный материал — новый зелёный запуск на обоих разрешениях.

| Архив | Размер, байт | SHA-256 ZIP | SHA-256 сводки после повторного чтения |
| --- | ---: | --- | --- |
| 15920674958 | 1554482805 | `8a39c73dd1ec80769bcc3e887fb9485137093531016a08b016e5bb2117a999a2` | `9d58a0a988e7ed0558ccfa9b18fc2174b131ba782ab363921b05ecc077d2844e` |
| 15967408057 | 7906706 | `d5f197988c9a4efeee733ee902c84ec4353204f3f2c2d8f76fcd2c4dee1fe4bd` | `61cfc6e2bc82a1b71c02e9a69bc688f6ae56b1e67b0de5cbf759987a6350e326` |
| 15966269305 | 12673201 | `4d5ea749cb7b3ce980af201c65ee3a473578262d0a96972625f775469e1111ff` | `c27da84f9c2c4418ade680990e8650a7731fe1bc7980de0d66c9c3b4a44f9068` |

В точном checkout измеренного источника штатные команды проверяют уже распакованные файлы. `evidence_dir` указывает на корень расширенного ZIP.

```sh
rain_base=af0336b4c68a577218de778cbf571f0e3058488d
rain_head=c25ae6779dc16c0a0336a38d0f4c03f532decb09
python3 tools/run.py qa.world.weather.rainfall.snapshots verify \
  --output "$evidence_dir/snapshots" --expected-base "$rain_base" \
  --expected-head "$rain_head" --with-motion
python3 tools/run.py qa.world.weather.rainfall.performance verify \
  --output "$evidence_dir/timed" --expected-base "$rain_base" \
  --expected-head "$rain_head" > "$replay_dir/timed-summary.json"
cmp "$replay_dir/timed-summary.json" "$evidence_dir/timed-summary.json"
```

Распаковать два исходных архива и их читатели рядом с каталогом повтора. Команды ниже запускаются из точного checkout. `report_dir` указывает на каталог этого отчёта, `replay_dir` на новый рабочий каталог. Python использует зависимости из Linux workflow.

```sh
rain_tree=ae3283359c75eaa910d452c2b5570605f3588f57
for package in r05-native r05-reader r08-native r08-reader; do
  unzip -q "$report_dir/$package.zip" -d "$replay_dir/$package"
done
for width in 1152 1280; do
  python3 "$replay_dir/r05-reader/verify_probe.py" lifecycle \
    "$replay_dir/r05-native/evidence/native/$width" "$rain_head" "$rain_tree" \
    --width "$width" > "$replay_dir/r05-$width.json"
done
PYTHONPATH="$PWD" python3 "$replay_dir/r08-reader/verify_probe.py" draw \
  "$replay_dir/r08-native/evidence/native" "$rain_head" "$rain_tree" \
  --clock-lock-sha256 c2bff0e185f25bc4be463efeed9fadb7f7d92a58afea00c3220373b644be2aa7 \
  --expected-library-sha256 8df32df5cd2cc01b1e3679a71a33656c185417836d5db5b228a8d4016d01e438 \
  --launch-root /home/runner/work/_temp/vweather002-diagnostic/draw-projects \
  > "$replay_dir/r08-summary.json"
cmp "$replay_dir/r08-summary.json" "$replay_dir/r08-native/evidence/native/verified.json"
python3 - "$replay_dir" <<'PYTHON'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
summary = {
    width: json.loads((root / f"r05-{width}.json").read_bytes())
    for width in ("1152", "1280")
}
actual = (json.dumps(summary, indent=2) + "\n").encode()
assert actual == (root / "r05-native/evidence/native/verified.json").read_bytes()
PYTHON
```

Внешние хеши build lock и библиотеки сверены с [первичным журналом R08](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47599802053/job/145925165339).

Полный ZIP VWEATHER-002 хранится в GitHub Actions до **19 декабря 2026, 12:24 по Алматы**. Локальный экземпляр `tmp/vweather002-recovery-20261203.Gq8xc45I/x11-47489522355/native.zip` повторно сверён с исходным размером и SHA-256. После получения ZIP сверить размер, SHA-256 и CRC (`unzip -t`), затем распаковать в новый каталог и выполнить команды выше. Полный ZIP содержит оригинальные неподвижные кадры и все исходные кадры видео. Постоянное внешнее размещение полного ZIP остаётся открытым. [Архив и срок хранения](https://github.com/sergey-leonidovich-shevchenko/babushkina-ferma/actions/runs/47489522355/artifacts/15920674958).

В репозитории сохранён [компактный архив замеров](timed-evidence.zip) с 134 файлами `timed/` и штатной сводкой из исходного ZIP. Распаковать его в отдельный каталог, выполнить команду проверки `performance` и сравнить сводку через `cmp`. R05 и R08 воспроизводятся из сохранённых исходных архивов и пакетов читателей. [Размеры и SHA-256](archive.json).
