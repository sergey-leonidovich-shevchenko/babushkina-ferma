import type { PlanTask } from './planning.ts'

export function taskGraphIndex(tasks: PlanTask[]) {
  const byKey = new Map(tasks.map((task) => [task.key, task]))
  const byId = new Map<string, PlanTask[]>()
  for (const task of tasks) byId.set(task.id, [...(byId.get(task.id) ?? []), task])
  return {
    byKey,
    dependency(plan: string, id: string) {
      const candidates = byId.get(id) ?? []
      return byKey.get(`${plan}--${id}`) ?? (candidates.length === 1 ? candidates[0] : undefined)
    },
  }
}

/** Разворачивает реальные зависимости. Пропуски, неоднозначные ID и циклы запрещают отметку готовности. */
export function taskClosure(keys: readonly string[], tasks: PlanTask[]) {
  const index = taskGraphIndex(tasks)
  const visited = new Set<string>()
  const visiting = new Set<string>()
  const issues = new Set<string>()
  const resolved: PlanTask[] = []
  function visit(key: string) {
    if (visiting.has(key)) {
      issues.add(`Цикл зависимостей: ${key}`)
      return
    }
    if (visited.has(key)) return
    const task = index.byKey.get(key)
    if (!task) {
      issues.add(`Нет карточки: ${key}`)
      return
    }
    visiting.add(key)
    for (const id of task.dependencies) {
      const dependency = index.dependency(task.plan, id)
      if (dependency) visit(dependency.key)
      else issues.add(`Не найдена однозначная зависимость ${id} для ${task.id}`)
    }
    visiting.delete(key)
    visited.add(key)
    resolved.push(task)
  }
  for (const key of keys) visit(key)
  return { tasks: resolved, issues: [...issues] }
}
