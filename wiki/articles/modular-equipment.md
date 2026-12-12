# Модульная экипировка героев

Герои используют общие движения. У каждого комплекта собственные слои одежды, а оружие крепится к точкам рук. В Wiki заведены **120 предметных задач** и **11 общих задач**. Каждый предмет имеет самостоятельную модель Blender, размер, посадку, игровые параметры и критерии приёмки.

| Когда | Что принимаем |
| --- | --- |
| После первой карты | Два фита, общий экспорт Blender → 2D, слоты, крепления и рабочая проба. [Технический эпик](#/development/epics/modular-equipment--EQUIP) |
| Демо | 36 предметов по три на семью, способы получения, нативная примерка на обоих героях и измеренный бюджет. [EQUIP-09](#/development/tasks/modular-equipment--EQUIP-09) |
| Полная игра | 84 дополнительных варианта, итоговые 120, баланс кампании и переход сохранений с демо. [EQUIP-10](#/development/tasks/modular-equipment--EQUIP-10) |

## Что моделируем для демо

| Семейство | Демо | После демо |
| --- | --- | --- |
| Головные уборы | [Полевая косынка](#/development/tasks/modular-equipment--EQHEAD-01), [Соломенная шляпа](#/development/tasks/modular-equipment--EQHEAD-02), [Железный шлем](#/development/tasks/modular-equipment--EQHEAD-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQHEAD) |
| Верхняя одежда и доспехи | [Льняная рабочая рубаха](#/development/tasks/modular-equipment--EQBODY-01), [Куртка ремесленника](#/development/tasks/modular-equipment--EQBODY-02), [Стёганый передник](#/development/tasks/modular-equipment--EQBODY-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQBODY) |
| Брюки и юбки | [Льняные полевые штаны](#/development/tasks/modular-equipment--EQLOWER-01), [Брюки с ремесленным поясом](#/development/tasks/modular-equipment--EQLOWER-02), [Садовые кюлоты](#/development/tasks/modular-equipment--EQLOWER-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQLOWER) |
| Обувь | [Полевые башмаки](#/development/tasks/modular-equipment--EQBOOTS-01), [Походные сапоги](#/development/tasks/modular-equipment--EQBOOTS-02), [Сапоги для грязи](#/development/tasks/modular-equipment--EQBOOTS-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQBOOTS) |
| Плащи и накидки | [Льняная накидка](#/development/tasks/modular-equipment--EQCAPE-01), [Вощёный дождевой плащ](#/development/tasks/modular-equipment--EQCAPE-02), [Дорожный плащ гильдии](#/development/tasks/modular-equipment--EQCAPE-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQCAPE) |
| Перчатки и рукавицы | [Садовые перчатки](#/development/tasks/modular-equipment--EQGLOVE-01), [Рукавицы ремесленника](#/development/tasks/modular-equipment--EQGLOVE-02), [Полуперчатки лучника](#/development/tasks/modular-equipment--EQGLOVE-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQGLOVE) |
| Мечи и сабли | [Лесной меч](#/development/tasks/modular-equipment--EQSWORD-01), [Кромка с брода](#/development/tasks/modular-equipment--EQSWORD-02), [Яблоневый клинок](#/development/tasks/modular-equipment--EQSWORD-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQSWORD) |
| Копья и пики | [Железное копьё](#/development/tasks/modular-equipment--EQSPEAR-01), [Острога переправы](#/development/tasks/modular-equipment--EQSPEAR-02), [Копьё ивовой стражи](#/development/tasks/modular-equipment--EQSPEAR-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQSPEAR) |
| Луки | [Охотничий лук](#/development/tasks/modular-equipment--EQBOW-01), [Ивовый короткий лук](#/development/tasks/modular-equipment--EQBOW-02), [Лук дозорной вышки](#/development/tasks/modular-equipment--EQBOW-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQBOW) |
| Посохи | [Дорожный посох с прорезью](#/development/tasks/modular-equipment--EQSTAFF-01), [Посох тёплой золы](#/development/tasks/modular-equipment--EQSTAFF-02), [Посох росы](#/development/tasks/modular-equipment--EQSTAFF-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQSTAFF) |
| Топоры | [Походный топор](#/development/tasks/modular-equipment--EQAXE-01), [Топор лесной просеки](#/development/tasks/modular-equipment--EQAXE-02), [Топор углежога](#/development/tasks/modular-equipment--EQAXE-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQAXE) |
| Боевые молоты | [Боевой молот](#/development/tasks/modular-equipment--EQHAMMER-01), [Каменная киянка](#/development/tasks/modular-equipment--EQHAMMER-02), [Молот воротного мастера](#/development/tasks/modular-equipment--EQHAMMER-03) | 7 вариантов · [Все 10 карточек](#/development/epics/modular-equipment--EQHAMMER) |

Четыре текущих направления входят в базу, диагонали определяет VANIM-004. При 120% масштабе игрового мира длина видимой модели измеряется от общей опоры и не определяет боевую дальность. Разные мечи используют один хват. Луки двигают тетиву, а посохи получают отдельную точку оформления выпуска. Плащи, рукава и брюки гнутся вместе с телом, головные уборы и обувь проверяются вместе с перекрывающимися деталями.

Каждый новый предмет проходит обычный способ получения. Источники демонстрационной партии проверяются в ведомости [DEMO-002](#/development/tasks/release--DEMO-002). Предварительные характеристики утверждаются на плейтесте. [Ворота героев HERO-02](#/development/tasks/hero--HERO-02)
