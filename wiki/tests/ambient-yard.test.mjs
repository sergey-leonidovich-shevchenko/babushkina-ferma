import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { articles } from '../scripts/articles.mjs'
import { readPlanningCatalog } from '../scripts/planning-catalog.mjs'
import { renderGuides } from '../scripts/prepare.mjs'
import { roadmapClosure } from '../src/lib/release-roadmap.ts'

const catalog = await readPlanningCatalog()

// Обязательные три акцента предшествуют карте, дополнительная фауна ждёт её выпуска.
test('yard accents precede the map while wildlife keeps its later gate', () => {
  const firstStage = catalog.tasks.find((task) => task.key === 'idea-342--IDEA-342-01')
  assert.ok(firstStage)
  assert.deepEqual(firstStage.dependencies, ['IDEA-342-00', 'VSCENE-003', 'VLIGHT-010'])

  const release = roadmapClosure(['idea-342--IDEA-342-07'], catalog.tasks)
  assert.deepEqual(release.issues, [])
  for (const id of ['IDEA-342-01', 'IDEA-342-02', 'IDEA-342-03', 'IDEA-342-04'])
    assert.ok(release.tasks.some((task) => task.id === id), id)
  for (const id of ['VMAP-003', 'IDEA-342-05', 'IDEA-342-06', 'IDEA-002-144', 'IDEA-002-157'])
    assert.ok(!release.tasks.some((task) => task.id === id), id)

  const map = roadmapClosure(['visual--VMAP-003'], catalog.tasks)
  assert.deepEqual(map.issues, [])
  assert.ok(map.tasks.some((task) => task.id === 'IDEA-342-07'))
  for (const id of ['IDEA-342-05', 'IDEA-342-06'])
    assert.ok(!map.tasks.some((task) => task.id === id), id)

  const wildlife = roadmapClosure(['idea-342--IDEA-342-06'], catalog.tasks)
  assert.deepEqual(wildlife.issues, [])
  for (const id of ['VMAP-003', 'IDEA-342-05', 'IDEA-342-07', 'IDEA-002-144', 'IDEA-002-157'])
    assert.ok(wildlife.tasks.some((task) => task.id === id), id)

  const missing = roadmapClosure(
    ['visual--VMAP-003'],
    catalog.tasks.filter((task) => task.id !== 'IDEA-342-07')
  )
  assert.ok(missing.issues.some((issue) => issue.includes('IDEA-342-07')))
})

// Проверяется HTML штатного renderer, потому что ссылка на Markdown могла стать поиском.
test('yard guide renders direct epic and task destinations', async () => {
  const output = await mkdtemp(join(tmpdir(), 'wiki-ambient-yard-'))
  try {
    const entries = (await articles()).map((entry) =>
      entry.id === 'IDEA-342' ? entry : { ...entry, markdown: undefined }
    )
    await renderGuides(entries, output, catalog, [])
    const guide = entries.find((entry) => entry.id === 'IDEA-342')
    assert.ok(guide)
    assert.ok(guide.html.includes('href="#/development/epics/idea-342--IDEA-342"'))
    for (const id of ['IDEA-002-144', 'IDEA-002-157'])
      assert.ok(guide.html.includes(`href="#/development/tasks/living-world--${id}"`), id)
    for (let stage = 0; stage <= 7; stage++) {
      const id = `IDEA-342-0${stage}`
      assert.ok(guide.html.includes(`href="#/development/tasks/idea-342--${id}"`), id)
    }
    assert.doesNotMatch(guide.html, /href="#\/search\?q=(?:TASKS|15%20litter|16%20woodland)"/)
  } finally {
    await rm(output, { recursive: true, force: true })
  }
})
