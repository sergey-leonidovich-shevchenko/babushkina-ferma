import type { PlanTask } from './planning.ts'
import target from '../../planning/overworld-target.json' with { type: 'json' }
import { firstLocationExtra } from './first-location.ts'
import { taskClosure as roadmapClosure } from './task-graph.ts'

export { target }

/** Порядок задан планом; зависимости идут раньше работы, общая основа считается один раз. */
export function overworldTarget(tasks: PlanTask[], pilotKeys: readonly string[], pilotIssue = '') {
  const seen = new Set<string>()
  const stages = target.stages.map((stage, index) => {
    const roots = index === 0 ? [...pilotKeys, ...firstLocationExtra, ...stage.roots] : stage.roots
    const closure = roadmapClosure(roots, tasks)
    if (index === 0 && (!pilotKeys.length || pilotIssue))
      closure.issues.push(pilotIssue || 'Нет данных очереди пилота. Полный остаток требует сверки.')
    const selected = closure.tasks.filter((task) => {
      if (seen.has(task.key)) return false
      seen.add(task.key)
      return true
    })
    const done = selected.filter((task) => task.status === 'done').length
    return {
      ...stage,
      tasks: selected,
      done,
      remaining: selected.length - done,
      issues: closure.issues,
    }
  })
  const ordered = stages.flatMap((stage) => stage.tasks)
  const issues = [...new Set(stages.flatMap((stage) => stage.issues))]
  const done = ordered.filter((task) => task.status === 'done').length
  const next = ordered.find((task) => task.status !== 'done')
  return {
    stages,
    tasks: ordered,
    done,
    total: ordered.length,
    remaining: ordered.length - done,
    issues,
    next: issues.length ? undefined : next,
    accepted: !issues.length && ordered.length > 0 && ordered.length === done,
  }
}
