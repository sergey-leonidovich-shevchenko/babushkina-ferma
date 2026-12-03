<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'

const { total } = defineProps<{ done: number; total: number }>()
const scale = useTemplateRef<HTMLElement>('scale')
const width = ref(0)
const tasksPerDivision = computed(() =>
  width.value && total ? Math.min(total, Math.ceil((2 * total) / width.value)) : 1
)
const divisions = computed(() => (width.value ? Math.ceil(total / tasksPerDivision.value) : 1))

watch(scale, (element, _, onCleanup) => {
  if (!element) return
  const observer = new ResizeObserver(([entry]) => {
    width.value = entry.contentRect.width
  })
  observer.observe(element)
  onCleanup(() => observer.disconnect())
})
</script>

<template>
  <span v-if="total" class="task-progress">
    <span ref="scale" class="task-progress-scale" aria-hidden="true">
      <progress
        class="task-progress-track"
        :value="done"
        :max="total"
        :style="{ '--task-fill': `${(done / total) * 100}%` }"
      />
      <span
        v-for="boundary in divisions - 1"
        :key="boundary"
        class="task-progress-tick"
        :style="{ left: `${((boundary * tasksPerDivision) / total) * 100}%` }"
      />
    </span>
    <small v-if="tasksPerDivision > 1" class="task-progress-step">
      Задач на деление · {{ tasksPerDivision }}
    </small>
  </span>
</template>

<style scoped>
.task-progress {
  display: block;
  width: 100%;
}
.task-progress-scale {
  position: relative;
  display: block;
  height: 4px;
  border-radius: inherit;
  overflow: hidden;
}
.task-progress-track {
  appearance: none;
  display: block;
  width: 100%;
  height: 100%;
  margin: 0;
  border: 0;
  background:
    linear-gradient(to right, transparent var(--task-fill), #e7ebdf var(--task-fill)),
    linear-gradient(to right, #c44236, #d6a21e, #2e8052);
}
.task-progress-track::-webkit-progress-bar,
.task-progress-track::-webkit-progress-value {
  background: transparent;
}
.task-progress-track::-moz-progress-bar {
  background: transparent;
}
.task-progress-tick {
  position: absolute;
  inset-block: 0;
  width: 1px;
  background: #4d5a4577;
}
.task-progress-step {
  display: block;
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.3;
}
</style>
