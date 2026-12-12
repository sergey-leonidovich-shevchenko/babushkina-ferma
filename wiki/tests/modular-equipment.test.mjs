import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { articles } from '../scripts/articles.mjs'
import { readPlanningCatalog } from '../scripts/planning-catalog.mjs'
import { renderGuides } from '../scripts/prepare.mjs'
import { releaseRoadmap, roadmapClosure } from '../src/lib/release-roadmap.ts'

const plan = 'modular-equipment'
const catalog = await readPlanningCatalog()
const design = JSON.parse(
  await readFile(new URL('../../docs/epics/modular-equipment/backlog.json', import.meta.url), 'utf8')
)
const pilot = JSON.parse(
  await readFile(new URL('../../docs/reports/visual-overhaul/vrelease-001/queue.json', import.meta.url))
)
const items = design.tasks.filter((task) => task.item_id)
const demo = items.filter((task) => task.wave === 'demo')
const late = items.filter((task) => task.wave === 'full')
const itemIds = new Set(items.map((task) => task.id))
const onlyItems = (tasks) =>
  tasks.filter((task) => task.plan === plan && itemIds.has(task.id)).map((task) => task.id).sort()

test('each equipment family has ten distinct production cards, including three demo items', () => {
  assert.equal(catalog.epics.filter((epic) => epic.plan === plan).length, 13)
  assert.equal(catalog.tasks.filter((task) => task.plan === plan).length, 131)
  assert.equal(items.length, 120)
  assert.equal(demo.length, 36)
  assert.equal(late.length, 84)
  assert.equal(new Set(items.map((task) => task.item_id)).size, items.length)
  const published = new Map(catalog.tasks.map((task) => [task.key, task]))
  for (const epic of design.epics.filter(({ id }) => id !== 'EQUIP')) {
    const family = items.filter((task) => task.epic === epic.id)
    assert.equal(family.length, 10, epic.id)
    assert.deepEqual(family.map((task) => task.wave), [
      'demo', 'demo', 'demo', 'full', 'full', 'full', 'full', 'full', 'full', 'full',
    ])
    for (const task of family) {
      const card = published.get(plan + '--' + task.id)
      assert.ok(card, task.id)
      assert.ok(card.goal.includes(task.item_id), task.id)
      const scope = card.sections.find(({ title }) => title === 'Объём')?.text
      for (const field of ['Blender.', 'Посадка и глубина.', 'Характеристики.', 'Эффект.', 'Выдача.']) {
        assert.ok(scope?.includes(field), task.id + ' ' + field)
      }
      assert.ok(card.acceptance.length >= 4, task.id)
      assert.equal(task.dependencies.includes('DEMO-006'), task.wave === 'full', task.id)
    }
  }
})

test('release roadmap gates equipment in the right version and leaves the first map independent', () => {
  const map = roadmapClosure(['visual--VMAP-003'], catalog.tasks)
  const chapter = roadmapClosure(['release--DEMO-006'], catalog.tasks)
  const full = roadmapClosure(['release--RELEASE-004'], catalog.tasks)
  for (const result of [map, chapter, full]) assert.deepEqual(result.issues, [])
  assert.equal(map.tasks.some((task) => task.plan === plan), false)
  assert.deepEqual(onlyItems(chapter.tasks), demo.map(({ id }) => id).sort())
  assert.deepEqual(onlyItems(full.tasks), items.map(({ id }) => id).sort())
  const stages = releaseRoadmap(catalog.tasks, pilot.taskKeys)
  const demoCard = stages[1].cards.find(({ id }) => id === 'demo-equipment')
  const fullCard = stages[3].cards.find(({ id }) => id === 'full-equipment')
  assert.equal(demoCard.ownTotal, 37)
  assert.equal(fullCard.ownTotal, 85)
  assert.deepEqual(demoCard.keys.slice(0, -1), demo.map(({ id }) => plan + '--' + id))
  assert.deepEqual(fullCard.keys.slice(0, -1), late.map(({ id }) => plan + '--' + id))
  assert.deepEqual(onlyItems(demoCard.tasks), onlyItems(chapter.tasks))
  assert.deepEqual(onlyItems(fullCard.tasks), onlyItems(full.tasks))
  const missing = (task) => catalog.tasks.filter(({ id }) => id !== task.id)
  assert.ok(roadmapClosure(['release--DEMO-006'], missing(demo[0])).issues.length)
  assert.deepEqual(roadmapClosure(['release--DEMO-006'], missing(late[0])).issues, [])
  assert.ok(roadmapClosure(['release--RELEASE-004'], missing(late[0])).issues.length)
})

test('the equipment guide links directly to all 36 demo items and to all twelve family epics', async () => {
  const output = await mkdtemp(join(tmpdir(), 'wiki-modular-equipment-'))
  try {
    const entries = (await articles()).filter(({ source }) => source.endsWith('/modular-equipment.md'))
    await renderGuides(entries, output, catalog, [])
    const guide = entries.find(({ id }) => id === plan)
    assert.ok(guide)
    const href = (type, key) =>
      entries.some(({ html }) => html?.includes('href="#/development/' + type + '/' + key + '"'))
    for (const task of demo) assert.ok(href('tasks', plan + '--' + task.id), task.id)
    for (const epic of design.epics) assert.ok(href('epics', plan + '--' + epic.id), epic.id)
    for (const id of ['EQUIP-09', 'EQUIP-10']) assert.ok(href('tasks', plan + '--' + id), id)
  } finally {
    await rm(output, { recursive: true, force: true })
  }
})
