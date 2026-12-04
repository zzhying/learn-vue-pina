<script setup lang="ts">
import CounterControls from '@/components/counter/CounterControls.vue'
import CounterDisplay from '@/components/counter/CounterDisplay.vue'
import CounterHistory from '@/components/counter/CounterHistory.vue'
import { useCounterPanel } from '@/composables/useCounterPanel'

const {
  count,
  doubleCount,
  progress,
  canIncrease,
  canDecrease,
  history,
  stepInput,
  stepInvalid,
  isDirty,
  min,
  max,
  stepMin,
  stepMax,
  shortcutHint,
  applyStepInput,
  handleIncrease,
  handleDecrease,
  handleReset,
  handleClearHistory,
} = useCounterPanel()
</script>

<template>
  <main class="home">
    <header class="intro">
      <h1>Pinia 计数器面板</h1>
      <p>
        计数状态由 Pinia 统一管理，支持自定义步长、边界保护、操作历史与本地持久化。 快捷键：{{
          shortcutHint
        }}。
      </p>
    </header>

    <div class="panels">
      <CounterDisplay
        :count="count"
        :double-count="doubleCount"
        :progress="progress"
        :min="min"
        :max="max"
        :can-increase="canIncrease"
        :can-decrease="canDecrease"
      />

      <div class="panel-column">
        <CounterControls
          :step-input="stepInput"
          :step-invalid="stepInvalid"
          :can-increase="canIncrease"
          :can-decrease="canDecrease"
          :is-dirty="isDirty"
          :step-min="stepMin"
          :step-max="stepMax"
          @update:step-input="stepInput = $event"
          @commit="applyStepInput"
          @increase="handleIncrease"
          @decrease="handleDecrease"
          @reset="handleReset"
        />

        <CounterHistory :items="history" @clear="handleClearHistory" />
      </div>
    </div>
  </main>
</template>

<style scoped>
.home {
  width: 100%;
  padding: 1rem 0 3rem;
}

.intro h1 {
  font-size: 1.6rem;
  font-weight: 600;
  color: var(--color-heading);
}

.intro p {
  max-width: 40rem;
  margin-top: 0.5rem;
  font-size: 0.9rem;
  opacity: 0.8;
}

.panels {
  display: grid;
  gap: 1.5rem;
  margin-top: 1.5rem;
}

.panel-column {
  display: grid;
  gap: 1.5rem;
  align-content: start;
}

@media (min-width: 1024px) {
  .panels {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    align-items: start;
  }
}
</style>
