<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  count: number
  doubleCount: number
  progress: number
  min: number
  max: number
  canIncrease: boolean
  canDecrease: boolean
}>()

const limitHint = computed(() => {
  if (!props.canIncrease) {
    return `已达上限 ${props.max}`
  }
  if (!props.canDecrease) {
    return `已达下限 ${props.min}`
  }
  return `可调区间 ${props.min} ~ ${props.max}`
})

const barWidth = computed(() => `${Math.min(100, Math.max(0, props.progress))}%`)
</script>

<template>
  <section class="counter-display">
    <h2>当前计数</h2>

    <p class="value" data-test="count">{{ count }}</p>

    <p class="meta">
      双倍值
      <strong data-test="double-count">{{ doubleCount }}</strong>
    </p>

    <div
      class="progress"
      role="progressbar"
      :aria-valuenow="count"
      :aria-valuemin="min"
      :aria-valuemax="max"
    >
      <div class="progress-bar" data-test="progress-bar" :style="{ width: barWidth }"></div>
    </div>

    <p class="hint" data-test="limit-hint">{{ limitHint }}</p>
  </section>
</template>

<style scoped>
.counter-display {
  padding: 1.5rem;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background-color: var(--color-background-soft);
}

h2 {
  font-size: 1rem;
  color: var(--color-heading);
}

.value {
  margin: 0.5rem 0;
  font-size: 4rem;
  font-weight: 600;
  line-height: 1.1;
  color: var(--color-heading);
}

.meta {
  font-size: 0.95rem;
}

.progress {
  height: 8px;
  margin: 1rem 0 0.5rem;
  border-radius: 4px;
  overflow: hidden;
  background-color: var(--color-background-mute);
}

.progress-bar {
  height: 100%;
  background-color: hsla(160, 100%, 37%, 1);
  transition: width 0.3s ease;
}

.hint {
  font-size: 0.85rem;
  color: var(--color-text);
  opacity: 0.75;
}
</style>
