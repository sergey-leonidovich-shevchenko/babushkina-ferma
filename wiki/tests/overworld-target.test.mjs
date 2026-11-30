import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile, mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { markdownTasks, readPlanningCatalog } from '../scripts/planning-catalog.mjs'
import { renderGuides } from '../scripts/prepare.mjs'
import { articles } from '../scripts/articles.mjs'
import { overworldTarget, target } from '../src/lib/overworld-target.ts'
import { locationPortions } from '../src/lib/first-location.ts'
import { releaseRoadmap } from '../src/lib/release-roadmap.ts'

const catalog = await readPlanningCatalog()
const pilot = JSON.parse(
  await readFile(
    new URL('../../docs/reports/visual-overhaul/vrelease-001/queue.json', import.meta.url)
  )
)

test('whole-map scope includes every visible production family once, and agrees with release totals', () => {
  const view = overworldTarget(catalog.tasks, pilot.taskKeys)
  assert.deepEqual(view.issues, [])
  assert.equal(view.stages.length, 6)
  const keys = view.tasks.map((task) => task.key)
  assert.equal(keys.length, new Set(keys).size)
  const first = locationPortions(catalog.tasks, pilot.taskKeys)[0]
  assert.deepEqual([...keys].sort(), first.tasks.map((task) => task.key).sort())
  assert.equal(view.done, first.done)
  assert.equal(view.total, releaseRoadmap(catalog.tasks, pilot.taskKeys)[0].tasks.length)
  assert.equal(view.remaining, view.tasks.filter((task) => task.status !== 'done').length)
  for (const id of [
    'VBUILD-003',
    'VBUILD-006',
    'VBUILD-009',
    'VACTOR-004',
    'VACTOR-008',
    'VACTOR-128',
    'VACTOR-132',
    'VACTOR-136',
    'VPLANT-009',
    'VSCENE-004',
    'VSCENE-010',
    'RAIN-03',
    'VMAP-003',
    'VSTALL-006',
    'FAIR-09',
    'IDEA-342-00',
    'IDEA-342-04',
    'IDEA-342-07',
  ])
    assert.ok(
      view.tasks.some((task) => task.id === id),
      id
    )
  for (const id of [
    'HERO-01',
    'FAIR-10',
    'FAIR-18',
    'FAIR-19',
    'FAIR-20',
    'FISHER-01',
    'VWEATHER-006',
    'VWEATHER-010',
    'VMAP-004',
    'IDEA-342-05',
    'IDEA-342-06',
  ])
    assert.ok(!view.tasks.some((task) => task.id === id), id)
})

test('full target sequence keeps every dependency ahead and waits instead of skipping a blocked task', () => {
  const tasks = structuredClone(catalog.tasks)
  const view = overworldTarget(tasks, pilot.taskKeys)
  const positions = new Map(view.tasks.map((task, index) => [task.id, index]))
  for (const task of view.tasks)
    for (const dep of task.dependencies)
      assert.ok(positions.get(dep) < positions.get(task.id), `${task.id} → ${dep}`)
  for (const [before, after] of [
    ['VMAP-002', 'RAIN-03'],
    ['RAIN-03', 'VSCENE-010'],
    ['VSCENE-010', 'VMAP-003'],
    ['VSCENE-003', 'IDEA-342-01'],
    ['IDEA-342-04', 'IDEA-342-07'],
    ['VSTALL-006', 'IDEA-342-07'],
    ['RAIN-03', 'IDEA-342-07'],
    ['IDEA-342-07', 'VSCENE-010'],
  ])
    assert.ok(positions.get(before) < positions.get(after), `${before} before ${after}`)
  assert.ok(positions.get('VPERF-009') < positions.get('VPERF-008'))
  const firstOpen = view.tasks.find((task) => task.status !== 'done')
  firstOpen.status = 'blocked'
  tasks.find((task) => task.id === 'VSCENE-010').status = 'ready'
  assert.equal(overworldTarget(tasks, pilot.taskKeys).next.key, firstOpen.key)
})

test('remaining tasks refresh from canonical statuses; final done alone never accepts the scene', () => {
  const tasks = structuredClone(catalog.tasks)
  const baseline = overworldTarget(tasks, pilot.taskKeys)
  tasks.find((task) => task.id === 'VMAP-003').status = 'done'
  const partial = overworldTarget(tasks, pilot.taskKeys)
  assert.equal(partial.remaining, baseline.remaining - 1)
  assert.equal(partial.accepted, false)
  for (const task of tasks) task.status = 'done'
  assert.equal(overworldTarget(tasks, pilot.taskKeys).accepted, true)
  tasks.find((task) => task.id === 'FISHER-01').status = 'blocked'
  assert.equal(overworldTarget(tasks, pilot.taskKeys).accepted, true)
})

test('missing production and cross-plan cycles disable recommendation and acceptance', () => {
  const missing = catalog.tasks.filter((task) => task.id !== 'VACTOR-132')
  const view = overworldTarget(missing, pilot.taskKeys)
  assert.ok(view.issues.some((issue) => issue.includes('VACTOR-132')))
  assert.equal(view.next, undefined)
  assert.equal(view.accepted, false)
  const tasks = structuredClone(catalog.tasks)
  tasks.find((task) => task.id === 'RAIN-03').dependencies.push('VMAP-003')
  const cyclic = overworldTarget(tasks, pilot.taskKeys)
  assert.ok(cyclic.issues.some((issue) => issue.includes('Цикл')))
  assert.equal(cyclic.next, undefined)
})

test('absent or stale historical pilot never silently shrinks the complete task count', () => {
  for (const view of [
    overworldTarget(catalog.tasks, []),
    overworldTarget(catalog.tasks, pilot.taskKeys, 'Очередь устарела'),
  ]) {
    assert.ok(view.issues.length)
    assert.equal(view.next, undefined)
    assert.equal(view.accepted, false)
    assert.ok(view.stages[0].issues.length)
  }
})

test('reference bytes and future shop/fisher ownership stay explicit', async () => {
  const image = await readFile(new URL(`../../${target.reference}`, import.meta.url))
  assert.equal(createHash('sha256').update(image).digest('hex'), target.referenceSha256)
  assert.deepEqual(target.worldSize, [2880, 1728])
  assert.deepEqual(catalog.tasks.find((task) => task.id === 'FAIR-20').dependencies, ['FAIR-19'])
  assert.ok(catalog.tasks.find((task) => task.id === 'FAIR-05').dependencies.includes('VSTALL-003'))
  assert.ok(!catalog.tasks.find((task) => task.id === 'FAIR-05').dependencies.includes('FAIR-20'))
  assert.ok(catalog.tasks.find((task) => task.id === 'FISHER-01').dependencies.includes('VMAP-003'))
})

test('published target articles retain real images and navigable task/acceptance links', async () => {
  const destination = await mkdtemp(join(tmpdir(), 'overworld-guide-'))
  try {
    const registry = (await articles()).map((entry) =>
      ['overworld-target', 'overworld-acceptance', 'stall-display'].includes(entry.id)
        ? entry
        : { ...entry, markdown: undefined }
    )
    const entries = registry.filter((entry) => entry.markdown)
    await renderGuides(registry, destination, catalog, [pilot])
    assert.equal(entries.length, 3)
    for (const entry of entries) {
      assert.ok(!entry.html.includes('#/search?q='), entry.id)
      if (entry.id === 'stall-display') continue
      const path = entry.html.match(/src="generated\/([^\"]+)"/)?.[1]
      assert.ok(path, entry.id)
      assert.ok((await readFile(join(destination, path))).length > 1000)
    }
    assert.match(
      entries.find((entry) => entry.id === 'overworld-target').html,
      /#\/guides\/overworld-acceptance/
    )
  } finally {
    await rm(destination, { recursive: true, force: true })
  }
})

test('real stall trade and its nine item owners gate overworld; later construction stays outside', () => {
  const view = overworldTarget(catalog.tasks, pilot.taskKeys)
  const first = new Set(view.tasks.map((task) => task.id))
  assert.deepEqual(
    view.tasks.filter((task) => task.plan === 'fair').map((task) => task.id),
    Array.from({ length: 9 }, (_, index) => `FAIR-${String(index + 1).padStart(2, '0')}`)
  )
  for (const id of [
    'VICON-005',
    'VICON-022',
    'VICON-041',
    'VICON-047',
    'VICON-113',
    'VICON-157',
    'VICON-212',
    'VICON-274',
    'VICON-374',
  ])
    assert.ok(first.has(id), id)
  assert.equal(
    catalog.tasks.filter((task) => task.plan === 'fair' && !first.has(task.id)).length,
    11
  )
  const positions = new Map(view.tasks.map((task, index) => [task.id, index]))
  for (const [before, after] of [
    ['VSCENE-004', 'FAIR-01'],
    ['VSTALL-003', 'FAIR-05'],
    ['FAIR-09', 'VSTALL-006'],
    ['RAIN-03', 'VSTALL-006'],
    ['VSTALL-006', 'VSCENE-010'],
  ])
    assert.ok(positions.get(before) < positions.get(after), `${before} before ${after}`)
  const tasks = structuredClone(catalog.tasks)
  tasks.find((task) => task.id === 'FAIR-01').dependencies.push('VMAP-003')
  assert.ok(overworldTarget(tasks, pilot.taskKeys).issues.some((issue) => issue.includes('Цикл')))
  assert.ok(
    overworldTarget(
      catalog.tasks.filter((task) => task.id !== 'FAIR-09'),
      pilot.taskKeys
    ).issues.length
  )
  for (const task of tasks) {
    task.status = 'done'
    if (task.id === 'FAIR-01') task.dependencies = ['VSCENE-004']
  }
  tasks.find((task) => task.id === 'FAIR-09').status = 'blocked'
  assert.equal(overworldTarget(tasks, pilot.taskKeys).accepted, false)
})

test('Python visual validation and Wiki read the same canonical FAIR dependencies', () => {
  const root = new URL('../../', import.meta.url)
  const parsed = JSON.parse(
    execFileSync(
      'python3',
      [
        '-c',
        'import json; from tools.planning.visual_backlog import fair_dependencies; print(json.dumps(fair_dependencies()))',
      ],
      { cwd: root, encoding: 'utf8' }
    )
  )
  const tasks = catalog.tasks.filter((task) => task.plan === 'fair')
  assert.equal(Object.keys(parsed).length, tasks.length)
  for (const task of tasks) {
    assert.equal(parsed[task.id].status, task.status, task.id)
    assert.deepEqual(parsed[task.id].dependencies, task.dependencies, task.id)
  }
})

for (const format of ['inline', 'multiline'])
  test(`uppercase FAIR-09 with ${format} blockers cannot skip unfinished FAIR-05…08 in either parser`, async () => {
    const root = new URL('../../', import.meta.url)
    const source = await readFile(new URL('docs/epics/fair-2026-10/TASKS.md', root), 'utf8')
    const heading = source.indexOf('## FAIR-09 —')
    let changed =
      source.slice(0, heading) +
      source.slice(heading).replace('**Статус:** backlog', '**Статус:** IN_PROGRESS')
    if (format === 'multiline')
      changed =
        changed.slice(0, heading) +
        changed
          .slice(heading)
          .replace(
            /\*\*Внутренние блокеры:\*\*[^\n]*/,
            '**Внутренние блокеры:**\n\n- FAIR-05\n- `FAIR-06`\n- FAIR-07\n- FAIR-08'
          )
    const temporary = await mkdtemp(join(tmpdir(), 'fair-uppercase-'))
    try {
      await mkdir(join(temporary, 'docs/epics/fair-2026-10'), { recursive: true })
      await writeFile(join(temporary, 'docs/epics/fair-2026-10/TASKS.md'), changed)
      const wiki = markdownTasks(changed, { key: 'fair--FAIR' }, { id: 'fair' })
      const script = [
        'import json, sys',
        'from pathlib import Path',
        'from unittest.mock import patch',
        'from tools.planning import visual_backlog as plan',
        'parsed = plan.fair_dependencies(Path(sys.argv[1]))',
        "with patch.object(plan, 'fair_dependencies', return_value=parsed):",
        "    print(json.dumps({'tasks': parsed, 'errors': plan.validate(plan.load())}))",
      ].join('\n')
      const python = JSON.parse(
        execFileSync('python3', ['-c', script, temporary], { cwd: root, encoding: 'utf8' })
      )
      assert.equal(wiki.find((task) => task.id === 'FAIR-09').status, 'in_progress')
      assert.equal(python.tasks['FAIR-09'].status, 'in_progress')
      const expected = ['FAIR-05', 'FAIR-06', 'FAIR-07', 'FAIR-08']
      assert.deepEqual(wiki.find((task) => task.id === 'FAIR-09').dependencies, expected)
      assert.deepEqual(python.tasks['FAIR-09'].dependencies, expected)
      for (const id of ['FAIR-05', 'FAIR-06', 'FAIR-07', 'FAIR-08']) {
        assert.notEqual(wiki.find((task) => task.id === id).status, 'done')
        assert.ok(python.errors.includes(`unfinished dependency: FAIR-09: ${id}`), id)
      }
    } finally {
      await rm(temporary, { recursive: true, force: true })
    }
  })

test('three yard accents gate overworld without pulling later wildlife; missing cards and cycles fail closed', () => {
  const view = overworldTarget(catalog.tasks, pilot.taskKeys)
  assert.deepEqual(
    view.tasks.filter((task) => task.plan === 'idea-342').map((task) => task.id),
    ['IDEA-342-00', 'IDEA-342-01', 'IDEA-342-02', 'IDEA-342-03', 'IDEA-342-04', 'IDEA-342-07']
  )
  const incomplete = structuredClone(catalog.tasks)
  for (const task of incomplete) task.status = 'done'
  incomplete.find((task) => task.id === 'IDEA-342-07').status = 'blocked'
  assert.equal(overworldTarget(incomplete, pilot.taskKeys).accepted, false)
  incomplete.find((task) => task.id === 'IDEA-342-07').status = 'done'
  for (const id of ['IDEA-342-05', 'IDEA-342-06'])
    incomplete.find((task) => task.id === id).status = 'backlog'
  assert.equal(overworldTarget(incomplete, pilot.taskKeys).accepted, true)
  for (const id of ['IDEA-342-00', 'IDEA-342-02', 'IDEA-342-07']) {
    const missing = overworldTarget(
      catalog.tasks.filter((task) => task.id !== id),
      pilot.taskKeys
    )
    assert.ok(
      missing.issues.some((issue) => issue.includes(id)),
      id
    )
    assert.equal(missing.accepted, false)
    assert.equal(missing.next, undefined)
  }
  const cyclic = structuredClone(catalog.tasks)
  cyclic.find((task) => task.id === 'IDEA-342-01').dependencies.push('VMAP-003')
  assert.ok(overworldTarget(cyclic, pilot.taskKeys).issues.some((issue) => issue.includes('Цикл')))
})

test('Python and Wiki agree on original multi-part IDEA-342 IDs and dependencies', () => {
  const parsed = JSON.parse(
    execFileSync(
      'python3',
      [
        '-c',
        'import json; from tools.planning.visual_backlog import yard_dependencies; print(json.dumps(yard_dependencies()))',
      ],
      { cwd: new URL('../../', import.meta.url), encoding: 'utf8' }
    )
  )
  const tasks = catalog.tasks.filter((task) => task.plan === 'idea-342')
  assert.equal(Object.keys(parsed).length, 8)
  assert.equal(tasks.length, 8)
  for (const task of tasks) {
    assert.equal(parsed[task.id].status, task.status, task.id)
    assert.deepEqual(parsed[task.id].dependencies, task.dependencies, task.id)
  }
})
