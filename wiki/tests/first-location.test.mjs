import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { readPlanningCatalog } from '../scripts/planning-catalog.mjs'
import { createWikiServer, listen } from '../scripts/server.mjs'
import {
  firstLocationGroups,
  firstLocationOverview,
  firstLocationTasks,
  locationPortions,
} from '../src/lib/first-location.ts'

const catalog = await readPlanningCatalog()
const pilot = JSON.parse(
  await readFile(
    new URL('../../docs/reports/visual-overhaul/vrelease-001/queue.json', import.meta.url)
  )
)

test('location portions contain their mapped cards once and count only canonical done', () => {
  const portions = locationPortions(catalog.tasks, pilot.taskKeys)
  const [first, forest, rocky] = portions
  assert.deepEqual(
    portions.map((portion) => portion.title),
    ['Первая локация до VMAP-003', 'Обычный лес', 'Каменистая область']
  )
  const keys = portions.flatMap(({ tasks }) => tasks.map((task) => task.key))
  assert.equal(new Set(keys).size, keys.length)
  assert.deepEqual(
    forest.tasks.map((task) => task.id),
    ['VMAP-004', 'VWEATHER-010', 'VMAP-005', 'VMAP-006']
  )
  assert.deepEqual(
    rocky.tasks.map((task) => task.id),
    ['VMAP-007', 'VMAP-008', 'VMAP-009']
  )
  for (const { tasks, done, missing } of portions) {
    assert.deepEqual(missing, [])
    assert.equal(done, tasks.filter((task) => task.status === 'done').length)
    for (const task of tasks)
      assert.strictEqual(
        task,
        catalog.tasks.find((row) => row.key === task.key)
      )
  }
  const firstKeys = new Set(first.tasks.map((task) => task.key))
  for (const key of [
    ...pilot.taskKeys,
    'visual--VMAP-001',
    'visual--VMAP-002',
    'visual--VMAP-003',
    'visual--VRENDER-007',
    'visual--VCOMPAT-005',
    'visual--VSHADOW-002',
  ])
    assert.ok(firstKeys.has(key), key)
  assert.ok(
    !first.tasks.some((task) =>
      ['VMAP-004', 'VMAP-007', 'WIKI-004', 'REFACTOR-03'].includes(task.id)
    )
  )
  for (const epic of ['visual--VBUILD', 'visual--VACTOR', 'visual--VPLANT'])
    assert.ok(
      first.tasks.some((task) => task.epic === epic),
      epic
    )
})

test('next location statuses do not change first portion, and a missing card is flagged', () => {
  const tasks = structuredClone(catalog.tasks)
  const forestGate = tasks.find((task) => task.key === 'visual--VMAP-004')
  const baseline = locationPortions(tasks, pilot.taskKeys)
  forestGate.status = forestGate.status === 'done' ? 'blocked' : 'done'
  const changed = locationPortions(tasks, pilot.taskKeys)
  assert.equal(changed[0].done, baseline[0].done)
  assert.equal(changed[1].done - baseline[1].done, forestGate.status === 'done' ? 1 : -1)
  assert.equal(changed[2].done, baseline[2].done)
  assert.ok(
    locationPortions(
      tasks.filter((task) => task !== forestGate),
      pilot.taskKeys
    )[1].missing.includes(forestGate.key)
  )
})

test('history keeps the native bridge comparison alongside accepted proof', () => {
  const { history } = firstLocationOverview(catalog)
  const bridge = history.find((task) => task.key === 'visual--VRENDER-007')
  assert.equal(bridge.completion.comparison.label, 'Западный мост · ближние перила')
  assert.ok(bridge.completion.evidence.some((link) => link.url.endsWith('/pull/50')))
  assert.ok(history.some((task) => !task.completion?.comparison))
})

// Сценарий: обзор дублирует выбранные эпики без переноса их владельцев и статусов.
// Исходное состояние: действующий общий каталог, включая WATER и VIS.
// Ожидаемый результат: все 25 ссылок разрешаются в исходные эпики и исходные задачи остаются прежними.
test('first location resolves all selected epics without changing the catalog', () => {
  const before = JSON.stringify(catalog)
  const view = firstLocationOverview(catalog)
  const rows = view.groups.flatMap((group) => group.epics)
  assert.equal(firstLocationGroups.length, 5)
  assert.equal(rows.length, 25)
  assert.equal(new Set(rows.map((row) => row.key)).size, 25)
  assert.ok(rows.every((row) => row.epic && row.total > 0))
  assert.ok(rows.some((row) => row.key === 'water--WATER'))
  const yard = rows.find((row) => row.key === 'idea-342--IDEA-342')
  assert.equal(yard.total, 6)
  assert.equal(yard.scope, 'Три акцента до overworld · 6 карточек')
  assert.equal(JSON.stringify(catalog), before)
})

test('early FAIR and selected goods are first-location work, later expansion remains separate', () => {
  const data = structuredClone(catalog)
  for (const task of data.tasks) if (task.status === 'in_progress') task.status = 'backlog'
  for (const id of ['FAIR-01', 'VICON-047', 'FAIR-20'])
    data.tasks.find((task) => task.id === id).status = 'in_progress'
  const view = firstLocationOverview(data, pilot.taskKeys)
  for (const id of ['FAIR-01', 'VICON-047'])
    assert.equal(view.active.find((task) => task.id === id).context, 'Маршрут первой локации')
  assert.notEqual(
    view.active.find((task) => task.id === 'FAIR-20').context,
    'Маршрут первой локации'
  )
})

// Сценарий: завершение других карт не увеличивает прогресс первой локации.
// Исходное состояние: все VMAP/VRELEASE помечены завершёнными, а нужные первой карте открыты.
// Ожидаемый результат: счётчики ограничены 3 и 5 карточками, приёмка остаётся открытой.
test('map and release progress exclude other locations and later releases', () => {
  const data = structuredClone(catalog)
  for (const task of data.tasks) {
    if (task.epic === 'visual--VMAP' || task.epic === 'visual--VRELEASE') task.status = 'done'
    if (
      [
        'VMAP-001',
        'VMAP-002',
        'VMAP-003',
        'VRELEASE-001',
        'VRELEASE-002',
        'VRELEASE-003',
        'VRELEASE-004',
        'VRELEASE-005',
      ].includes(task.id)
    )
      task.status = 'backlog'
  }
  const view = firstLocationOverview(data)
  const rows = view.groups.flatMap((group) => group.epics)
  assert.deepEqual(
    [
      rows.find((row) => row.key === 'visual--VMAP').total,
      rows.find((row) => row.key === 'visual--VMAP').counts.done,
    ],
    [3, 0]
  )
  assert.deepEqual(
    [
      rows.find((row) => row.key === 'visual--VRELEASE').total,
      rows.find((row) => row.key === 'visual--VRELEASE').counts.done,
    ],
    [5, 0]
  )
  assert.equal(view.accepted, false)
  assert.equal(
    firstLocationTasks('visual--VMAP', data.tasks).some((task) => task.id === 'VMAP-004'),
    false
  )
})

// Сценарий: обновление источника меняет активную карточку и счётчики.
// Исходное состояние: изолированный каталог без активных задач, затем VGROUND-001 последовательно в работе и завершена.
// Ожидаемый результат: обзор показывает всю фактическую работу с контекстом, но чужая карта не меняет счётчик первой.
test('live changes update active cards and per-epic counts', () => {
  const data = structuredClone(catalog)
  for (const task of data.tasks) task.status = 'backlog'
  const task = data.tasks.find((task) => task.key === 'visual--VGROUND-001')
  task.status = 'in_progress'
  data.tasks.find((task) => task.key === 'visual--VMAP-004').status = 'in_progress'
  let view = firstLocationOverview(data)
  assert.deepEqual(
    view.active.map((task) => task.key),
    [task.key, 'visual--VMAP-004']
  )
  assert.equal(
    view.groups.flatMap((group) => group.epics).find((row) => row.key === task.epic).counts
      .in_progress,
    1
  )
  task.status = 'done'
  view = firstLocationOverview(data)
  assert.deepEqual(
    view.active.map((task) => task.key),
    ['visual--VMAP-004']
  )
  assert.match(view.active[0].context, /Другое направление/)
  assert.equal(
    view.groups.flatMap((group) => group.epics).find((row) => row.key === task.epic).counts.done,
    1
  )
})

// Реальный технический статус виден без добавления REFACTOR в25 графических эпика.
test('current technical work is visible without accepting or inflating the map', () => {
  const data = structuredClone(catalog)
  for (const task of data.tasks) if (task.status === 'in_progress') task.status = 'backlog'
  const task = data.tasks.find((task) => task.key === 'refactoring--REFACTOR-01')
  task.status = 'in_progress'
  const view = firstLocationOverview(data)
  assert.deepEqual(
    view.active.map((task) => task.key),
    [task.key]
  )
  assert.match(view.active[0].context, /Технический приоритет.*tools/)
  assert.equal(view.groups.flatMap((group) => group.epics).length, 25)
  assert.equal(view.accepted, false)
  assert.equal(
    view.history.some((entry) => entry.key === task.key),
    false
  )
  task.status = 'ready'
  assert.equal(firstLocationOverview(data).active.length, 0)
})

// ID не являются хронологией; одинаковые и отсутствующие даты сохраняют порядок источника.
test('history uses canonical done, stable dates, and bounded route/support scopes', () => {
  const sample = catalog.tasks.find((task) => task.key === 'visual--VGROUND-001')
  const row = (id, date, status = 'done', extra = {}) => ({
    ...sample,
    id,
    key: id,
    status,
    completion: { date, basis: 'fixture', evidence: [] },
    ...extra,
  })
  const tasks = [
    row('VGROUND-999', null),
    row('VGROUND-003', '2026-10-19'),
    row('VGROUND-001', '2026-10-20'),
    row('VGROUND-002', '2026-10-20'),
    row('VGROUND-998', null),
    row('VGROUND-005', '2099-01-01', 'in_progress'),
    row('VMAP-004', '2099-01-02', 'done', { epic: 'visual--VMAP' }),
    row('REFACTOR-00', '2026-10-21', 'done', {
      plan: 'refactoring',
      epic: 'refactoring--REFACTOR',
    }),
    row('WIKI-001', '2026-10-18', 'done', { plan: 'wiki', epic: 'wiki--WIKI' }),
    row('IDEA-REVIEW-20261026', '2099-01-03', 'done', { plan: 'wiki', epic: 'wiki--WIKI' }),
  ]
  const data = { ...catalog, tasks }
  const before = JSON.stringify(data)
  let view = firstLocationOverview(data)
  assert.deepEqual(
    view.history.map((task) => task.id),
    [
      'REFACTOR-00',
      'VGROUND-001',
      'VGROUND-002',
      'VGROUND-003',
      'WIKI-001',
      'VGROUND-999',
      'VGROUND-998',
    ]
  )
  assert.equal(JSON.stringify(data), before)
  tasks[5].status = 'done'
  view = firstLocationOverview(data)
  assert.equal(view.active.length, 0)
  assert.equal(view.history[0].id, 'VGROUND-005')
})

// Сценарий: подготовка и статичный показ не означают приёмку всей карты.
// Исходное состояние: пилот завершён, VMAP-003 отсутствует либо открыт, рядом есть одноимённая чужая задача.
// Ожидаемый результат: требуется настоящая VMAP-003 и её полный состав; потерянные данные видимы.
test('only the canonical final acceptance completes the first location', () => {
  const data = structuredClone(catalog)
  for (const task of data.tasks) task.status = task.id.startsWith('VRELEASE-') ? 'done' : 'backlog'
  assert.equal(firstLocationOverview(data).accepted, false)
  const gate = data.tasks.find((task) => task.key === 'visual--VMAP-003')
  data.tasks.push({ ...gate, plan: 'other', key: 'other--VMAP-003', status: 'done' })
  assert.equal(firstLocationOverview(data).accepted, false)
  gate.status = 'done'
  assert.equal(firstLocationOverview(data).accepted, false)
  for (const task of locationPortions(data.tasks, pilot.taskKeys)[0].tasks) task.status = 'done'
  assert.equal(firstLocationOverview(data, pilot.taskKeys).accepted, true)
  assert.equal(firstLocationOverview(data).accepted, false)
  assert.equal(firstLocationOverview(data, pilot.taskKeys, 'Очередь устарела').accepted, false)
  const rain = data.tasks.find((task) => task.id === 'RAIN-03')
  rain.dependencies.push('VMAP-003')
  assert.equal(firstLocationOverview(data, pilot.taskKeys).accepted, false)
  rain.dependencies.pop()
  data.tasks = data.tasks.filter((task) => task.key !== gate.key)
  const view = firstLocationOverview(data)
  assert.equal(view.accepted, false)
  assert.equal(view.milestones.find((gate) => gate.id === 'VMAP-003').task, undefined)
})

// Сценарий: полный каталог и отсутствие источника нельзя принять за объём первой карты.
// Исходное состояние: действующий каталог, затем удалён один эпик обзора.
// Ожидаемый результат: производственные эпики явно подписаны, потерянная ссылка не замещается другой карточкой.
test('catalog-wide scopes and missing epic data remain explicit', () => {
  let rows = firstLocationOverview(catalog).groups.flatMap((group) => group.epics)
  for (const id of ['VBUILD', 'VACTOR', 'VPLANT'])
    assert.match(rows.find((row) => row.key === `visual--${id}`).scope, /Весь каталог.*VMAP-001/)
  const data = { ...catalog, epics: catalog.epics.filter((epic) => epic.key !== 'visual--VGROUND') }
  rows = firstLocationOverview(data).groups.flatMap((group) => group.epics)
  assert.equal(rows.find((row) => row.key === 'visual--VGROUND').epic, undefined)
})

// Настоящий API повторно загружает один каталог: active/history меняются вместе, без старого done в истории.
test('API refresh keeps active work and completion history coherent', async (t) => {
  const data = structuredClone(catalog)
  const task = data.tasks.find((task) => task.key === 'visual--VGROUND-001')
  // Две даты после всего каталога сохраняют сценарий при новых настоящих completion-коммитах.
  const latest = Math.max(
    Date.UTC(2000, 0, 1),
    ...data.tasks
      .map((row) => Date.parse(`${row.completion?.date}T00:00:00Z`))
      .filter(Number.isFinite)
  )
  const dayAfter = (offset) => new Date(latest + offset * 86_400_000).toISOString().slice(0, 10)
  const previous = data.tasks.find((row) => row.key === 'refactoring--REFACTOR-00')
  previous.status = 'done'
  previous.completion = { date: dayAfter(1), basis: 'fixture', evidence: [] }
  const server = createWikiServer(process.cwd(), {
    planning: {
      loadCatalog: async () => structuredClone(data),
      store: { read: async () => ({ schema: 1, revision: 0, ideas: [] }) },
    },
  })
  const port = await listen(server, 0)
  t.after(() => {
    server.closeAllConnections()
    server.close()
  })
  const refresh = async () => {
    const response = await fetch(`http://127.0.0.1:${port}/__wiki/planning`)
    assert.equal(response.status, 200)
    assert.equal(response.headers.get('cache-control'), 'no-store')
    return firstLocationOverview((await response.json()).catalog)
  }
  task.status = 'in_progress'
  let view = await refresh()
  assert.ok(view.active.some((row) => row.key === task.key))
  assert.equal(view.history[0].key, previous.key)
  assert.equal(
    view.history.some((row) => row.key === task.key),
    false
  )
  task.status = 'done'
  task.completion = { date: dayAfter(2), basis: 'fixture', evidence: [] }
  view = await refresh()
  assert.equal(
    view.active.some((row) => row.key === task.key),
    false
  )
  assert.equal(view.history[0].key, task.key)
  assert.equal(view.history[0].completion.date, dayAfter(2))
  assert.equal(view.history[1].key, previous.key)
  for (const row of data.tasks) if (row.status === 'in_progress') row.status = 'backlog'
  assert.equal((await refresh()).active.length, 0)
})
