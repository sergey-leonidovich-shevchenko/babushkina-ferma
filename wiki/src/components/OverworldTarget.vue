<script setup lang="ts">
import { computed, ref } from 'vue'
import { planning, developmentPath, taskLabels } from '../lib/planning.ts'
import { overworldTarget } from '../lib/overworld-target.ts'
import HideCompletedToggle from './HideCompletedToggle.vue'
import RoadmapTaskStatus from './RoadmapTaskStatus.vue'
import TaskProgress from './TaskProgress.vue'
import reference from '../../../docs/concepts/overworld-full-2026-11-29/v3/concept.png'

const props = defineProps<{ pilotKeys: readonly string[]; pilotIssue?: string }>()
const progress = computed(() =>
  overworldTarget(planning.value!.catalog.tasks, props.pilotKeys, props.pilotIssue)
)
const hideCompleted = ref(false)
const stages = computed(() =>
  progress.value.stages.map((stage) => ({
    ...stage,
    visibleTasks: hideCompleted.value
      ? stage.tasks.filter((task) => task.status !== 'done')
      : stage.tasks,
  }))
)
const future = computed(() =>
  ['fair', 'fisher-traders'].map((plan) => {
    const onRoute = new Set(progress.value.tasks.map((task) => task.key))
    const tasks = planning.value!.catalog.tasks.filter(
      (task) => task.plan === plan && !onRoute.has(task.key)
    )
    return {
      plan,
      total: tasks.length,
      remaining: tasks.filter((task) => task.status !== 'done').length,
    }
  })
)
</script>

<template>
  <section class="planning-panel target-board" aria-labelledby="overworld-target-title">
    <header>
      <div>
        <span class="eyebrow">ЦЕЛЬ ОБНОВЛЕНА · 30 НОЯБРЯ</span>
        <h2 id="overworld-target-title">Вся деревня — как на эталоне</h2>
        <p>Просторная площадь, шесть прилавков, живые герои и мягкий свет. Мир 2880 × 1728.</p>
      </div>
      <div class="target-count" role="status">
        <strong v-if="progress.issues.length">Нужна сверка плана</strong>
        <strong v-else-if="progress.accepted">Локация принята</strong>
        <strong v-else>Осталось {{ progress.remaining }} задач</strong>
        <span v-if="progress.issues.length">Полный остаток пока не рассчитан</span>
        <span v-else>
          До приёмки overworld · принято {{ progress.done }} из {{ progress.total }}
        </span>
      </div>
    </header>
    <a
      :href="reference"
      target="_blank"
      rel="noopener"
      class="target-image"
      aria-label="Открыть полный эталон деревни"
    >
      <img
        :src="reference"
        alt="Вся деревня с расширенной площадью, шестью новыми прилавками и двумя мостами; рыбака на берегу нет"
        width="1620"
        height="971"
      />
    </a>
    <p class="muted">
      На рисунке — развитый рынок. Новые места в начале свободны; выкладка и настоящие покупки
      доступны на существующем прилавке у магазина до приёмки overworld. Десять мест показывают
      реальные товары и освобождаются после продаж. Строительство новых прилавков идёт позже. До
      выпуска также входят дым из трубы, покачивание вывески и редкие блики. Счётчик включает общую
      основу и показывает объём задач, а не процент сходства изображения.
    </p>
    <RouterLink class="button" to="/guides/overworld-target">
      Как проверяем совпадение с эталоном →
    </RouterLink>
    <RouterLink to="/guides/stall-display">Как прилавок наполняется и пустеет →</RouterLink>
    <RouterLink to="/development/epics/idea-342--IDEA-342">
      Дым, вывеска и блики до выпуска →
    </RouterLink>
    <p v-if="progress.next" class="target-next">
      <span>Следующая незавершённая по порядку:</span>
      <RouterLink :to="developmentPath('tasks', progress.next.key)">
        <strong>{{ progress.next.id }} · {{ progress.next.title }}</strong>
      </RouterLink>
      <span class="planning-status" :class="progress.next.status">
        {{ taskLabels[progress.next.status] }}
      </span>
    </p>
    <p class="muted">
      Текущие назначения подтверждает блок работы команды. Следующую карточку назначает тимлид после
      зависимостей; список сам по себе не назначает разработчика.
    </p>
    <ul v-if="progress.issues.length" class="target-errors">
      <li v-for="issue in progress.issues" :key="issue">{{ issue }}</li>
    </ul>
    <div class="roadmap-task-controls target-task-controls">
      <HideCompletedToggle v-model="hideCompleted" controls="overworld-stages" />
      <p class="muted" role="status">
        Показано {{ hideCompleted ? progress.remaining : progress.total }} из {{ progress.total }}
      </p>
    </div>
    <ol id="overworld-stages" class="target-stages">
      <li v-for="stage in stages" :key="stage.id">
        <TaskProgress v-if="!stage.issues.length" :done="stage.done" :total="stage.tasks.length" />
        <details>
          <summary>
            <strong>{{ stage.title }}</strong>
            <span v-if="stage.issues.length">Нужна сверка</span>
            <span v-else>
              {{ stage.remaining ? `Осталось ${stage.remaining}` : 'Принято' }} ·
              {{ stage.done }}/{{ stage.tasks.length }}
            </span>
          </summary>
          <p>{{ stage.outcome }}</p>
          <p
            v-if="hideCompleted && !stage.issues.length && stage.done && !stage.visibleTasks.length"
            class="muted"
          >
            Все задачи этапа завершены.
          </p>
          <ol v-if="stage.visibleTasks.length" class="target-tasks">
            <li v-for="task in stage.visibleTasks" :key="task.key">
              <RouterLink :to="developmentPath('tasks', task.key)">
                <span class="planning-code">{{ task.id }}</span>
                {{ task.title }}
              </RouterLink>
              <RoadmapTaskStatus :task="task" />
            </li>
          </ol>
        </details>
      </li>
    </ol>
    <details class="target-later">
      <summary>Следующие выпуски: строительство и рыбаки</summary>
      <p>
        <RouterLink to="/development/epics/fair--FAIR">
          FAIR · строительство и расширения торговли
          <template v-if="!progress.issues.length">
            — осталось {{ future[0].remaining }} из {{ future[0].total }}
          </template>
        </RouterLink>
      </p>
      <p>
        <RouterLink to="/development/epics/fisher-traders--FISHER">
          FISHER · рыбаки у водоёмов, общий и особый ассортимент
          <template v-if="!progress.issues.length">
            — осталось {{ future[1].remaining }} из {{ future[1].total }}
          </template>
        </RouterLink>
      </p>
      <p class="muted">
        Здесь только последующие карточки после VMAP-003. Начальные FAIR-01…09 уже учтены в основном
        маршруте, второй раз они не считаются.
      </p>
    </details>
  </section>
</template>

<style scoped>
.target-board {
  display: grid;
  gap: 1rem;
}
.target-board header {
  display: flex;
  gap: 1.5rem;
  justify-content: space-between;
  align-items: start;
}
.target-board h2 {
  margin: 0.4rem 0;
}
.target-board p {
  margin: 0;
  line-height: 1.6;
}
.target-count {
  display: grid;
  gap: 0.4rem;
  min-width: 14rem;
  padding: 1rem;
  border-radius: 1rem;
  background: #edf3e7;
  color: #294d38;
}
.target-count strong {
  font-size: 1.3rem;
}
.target-count span {
  font-size: 0.85rem;
}
.target-image {
  display: block;
  border-radius: 1rem;
  overflow: hidden;
  background: #dae4cb;
}
.target-image img {
  display: block;
  width: 100%;
  height: auto;
  max-height: 34rem;
  object-fit: contain;
}
.target-board > .button {
  justify-self: start;
}
.target-next {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  padding-top: 0.7rem;
}
.target-task-controls {
  margin: 0;
}
.target-stages {
  list-style: none;
  display: grid;
  gap: 0.65rem;
  padding: 0;
  margin: 0;
}
.target-stages > li {
  border: 1px solid #dce1d4;
  border-radius: 0.8rem;
  overflow: hidden;
}
.target-stages summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.6rem;
  cursor: pointer;
  padding: 1rem;
  background: #f6f7ef;
}
.target-stages summary strong::before {
  content: '＋ ';
}
.target-stages details[open] summary strong::before {
  content: '− ';
}
.target-stages summary span {
  font-size: 0.85rem;
  color: #50604d;
}
.target-stages details > p {
  padding: 0.7rem 1rem;
}
.target-tasks {
  padding: 0 1rem 1rem 2.5rem;
}
.target-tasks li {
  padding: 0.55rem 0.2rem;
  line-height: 1.5;
  border-bottom: 1px solid #eceee7;
  overflow-wrap: anywhere;
}
.target-tasks .roadmap-task-status {
  display: inline-block;
  margin-left: 0.5rem;
}
.target-errors {
  color: #9a3e2e;
}
.target-later summary {
  cursor: pointer;
  font-weight: 600;
  padding: 0.5rem 0;
}
@media (max-width: 700px) {
  .target-board header {
    display: grid;
    gap: 1rem;
  }
  .target-count {
    min-width: 0;
  }
  .target-stages summary {
    display: grid;
    padding: 0.85rem;
  }
  .target-tasks {
    padding-left: 1.9rem;
  }
}
</style>
