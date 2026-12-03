<script setup lang="ts">
const checked = defineModel<boolean>({ required: true })
defineProps<{ controls: string }>()
</script>

<template>
  <button
    class="roadmap-completed-toggle"
    type="button"
    role="switch"
    :aria-checked="checked"
    :aria-controls="controls"
    @click="checked = !checked"
  >
    <span class="roadmap-toggle-track" aria-hidden="true" />
    Скрыть завершённые
  </button>
</template>
