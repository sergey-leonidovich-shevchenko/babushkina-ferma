<script setup lang="ts">
import { computed, onBeforeUnmount, useId, useTemplateRef, watch } from 'vue'
import { catalog } from '../lib/catalog.ts'
import { planningTaskIndex, taskLabels, type PlanTask } from '../lib/planning.ts'

const { task } = defineProps<{ task: PlanTask }>()
const tipId = useId()
const trigger = useTemplateRef<HTMLButtonElement>('trigger')
const tip = useTemplateRef<HTMLElement>('tip')
const pending = computed(() => {
  const index = planningTaskIndex.value
  const direct = task.dependencies.map((id) => ({ id, task: index.dependency(task.plan, id) }))
  const pilot = catalog.value?.rolloutQueues?.find((queue) => queue.id === 'village-pilot')
  const extra = (pilot?.extraDependencies[task.key] ?? []).map((key) => ({
    id: key.split('--').at(-1)!,
    task: index.byKey.get(key),
  }))
  return [
    ...new Map([...direct, ...extra].map((item) => [item.task?.key ?? item.id, item])).values(),
  ].filter((item) => item.task?.status !== 'done')
})

function open() {
  const button = trigger.value
  const popup = tip.value
  if (!popup || !button || popup.matches(':popover-open')) return
  popup.showPopover()
  const anchor = button.getBoundingClientRect()
  const bounds = popup.getBoundingClientRect()
  const { clientWidth, clientHeight } = document.documentElement
  const above = anchor.bottom + bounds.height > clientHeight - 8
  popup.style.left = `${Math.max(8, Math.min(anchor.left, clientWidth - bounds.width - 8))}px`
  popup.style.top = `${Math.max(8, above ? anchor.top - bounds.height : anchor.bottom)}px`
}

function close() {
  if (tip.value?.matches(':popover-open')) tip.value.hidePopover()
}

function leave(event: PointerEvent) {
  if (event.relatedTarget instanceof Node && tip.value?.contains(event.relatedTarget)) return
  if (!trigger.value?.matches(':focus-visible')) close()
}

function dismiss(event: KeyboardEvent) {
  if (!tip.value?.matches(':popover-open')) return
  event.preventDefault()
  event.stopPropagation()
  close()
}

function closeOnViewportChange(event: Event) {
  if (event.target !== tip.value) close()
}

function removeViewportListeners() {
  window.removeEventListener('scroll', closeOnViewportChange, true)
  window.removeEventListener('resize', closeOnViewportChange)
}

function syncViewportListeners() {
  if (tip.value?.matches(':popover-open')) {
    window.addEventListener('scroll', closeOnViewportChange, true)
    window.addEventListener('resize', closeOnViewportChange)
  } else removeViewportListeners()
}

onBeforeUnmount(removeViewportListeners)
watch(tip, (popup) => {
  if (!popup) removeViewportListeners()
})
</script>

<template>
  <span class="roadmap-task-status">
    <button
      v-if="task.status === 'blocked'"
      ref="trigger"
      type="button"
      class="planning-status blocked blocker-trigger"
      :aria-describedby="tipId"
      @pointerenter="$event.pointerType !== 'touch' && open()"
      @pointerleave="leave"
      @focus="open"
      @blur="close"
      @click="open"
      @keydown.esc="dismiss"
    >
      {{ taskLabels.blocked }}
    </button>
    <span v-else class="planning-status" :class="task.status">{{ taskLabels[task.status] }}</span>
    <span
      v-if="task.status === 'blocked'"
      :id="tipId"
      ref="tip"
      role="tooltip"
      popover="auto"
      class="blocker-tip"
      @pointerleave="leave"
      @toggle="syncViewportListeners"
    >
      <template v-if="pending.length">
        <strong>Ждём завершения</strong>
        <span v-for="item in pending" :key="item.task?.key ?? item.id">
          <b class="planning-code">{{ item.id }}</b>
          {{ item.task ? ` · ${item.task.title}` : ' · карточку нужно уточнить' }}
        </span>
      </template>
      <template v-else>
        Открытых зависимостей в каталоге нет. Подробности — в карточке задачи.
      </template>
    </span>
  </span>
</template>

<style scoped>
.blocker-trigger {
  cursor: help;
  font-family: inherit;
}
.blocker-tip {
  position: fixed;
  inset: auto;
  box-sizing: border-box;
  width: max-content;
  max-width: min(24rem, calc(100vw - 16px));
  max-height: min(50dvh, 18rem);
  margin: 0;
  padding: 0.65rem 0.8rem;
  overflow: auto;
  overflow-wrap: anywhere;
  border: 1px solid var(--line);
  border-radius: 0.65rem;
  background: var(--paper);
  color: var(--ink);
  box-shadow: 0 5px 18px #463c2b33;
  font-size: 0.85rem;
  line-height: 1.45;
}
.blocker-tip > span {
  display: block;
  margin-top: 0.3rem;
}
</style>
