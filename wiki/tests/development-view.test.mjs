import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createMemoryHistory, createRouter } from 'vue-router'
import { readPlanningCatalog } from '../scripts/planning-catalog.mjs'

// Рендерим настоящий Vue-потребитель: один done не должен скрывать текущий курс.
test('development banner and location board share full graph and pilot acceptance', async () => {
  const server = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)),
    server: { middlewareMode: true, watch: null, hmr: false, ws: false },
    appType: 'custom',
  })
  try {
    const { default: View } = await server.ssrLoadModule('/src/views/DevelopmentView.vue')
    const { planning } = await server.ssrLoadModule('/src/lib/planning.ts')
    const { catalog: game } = await server.ssrLoadModule('/src/lib/catalog.ts')
    const canonical = await readPlanningCatalog()
    const pilot = JSON.parse(
      await readFile(
        new URL('../../docs/reports/visual-overhaul/vrelease-001/queue.json', import.meta.url)
      )
    )
    const render = async (data, queues, section) => {
      planning.value = {
        catalog: data,
        readOnly: true,
        workspace: { ideas: [], groups: [], epicGroups: {} },
      }
      game.value = { rolloutQueues: queues }
      const router = createRouter({
        history: createMemoryHistory(),
        routes: [
          { path: '/development/:section', component: View },
          { path: '/:pathMatch(.*)*', component: { render: () => null } },
        ],
      })
      await router.push(`/development/${section}`)
      await router.isReady()
      return renderToString(createSSRApp(View).use(router))
    }
    const cases = [
      ['current', (data) => data, [pilot], false],
      [
        'only VMAP-003 done',
        (data) => {
          data.tasks.find((task) => task.id === 'VMAP-003').status = 'done'
          return data
        },
        [pilot],
        false,
      ],
      [
        'complete route',
        (data) => {
          for (const task of data.tasks) task.status = 'done'
          return data
        },
        [pilot],
        true,
      ],
      [
        'missing pilot',
        (data) => {
          for (const task of data.tasks) task.status = 'done'
          return data
        },
        [],
        false,
      ],
      [
        'cycle in completed route',
        (data) => {
          for (const task of data.tasks) task.status = 'done'
          data.tasks.find((task) => task.id === 'RAIN-03').dependencies.push('VMAP-003')
          return data
        },
        [pilot],
        false,
      ],
    ]
    for (const [name, mutate, queues, accepted] of cases) {
      const data = mutate(structuredClone(canonical))
      const banner = await render(data, queues, 'ideas')
      assert.equal(banner.includes('Текущий курс: первая локация целиком'), !accepted, name)
      const board = await render(data, queues, 'first-location')
      assert.equal(board.includes('<h2>Первая локация принята</h2>'), accepted, name)
    }
  } finally {
    await server.close()
  }
})
