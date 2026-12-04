<script setup lang="ts">
import type { CounterHistoryItem } from '@/stores/counter'

defineProps<{
  items: CounterHistoryItem[]
}>()

const emit = defineEmits<{
  clear: []
}>()
</script>

<template>
  <section class="counter-history">
    <header>
      <h2>操作历史</h2>
      <button data-test="clear" type="button" :disabled="items.length === 0" @click="emit('clear')">
        清空
      </button>
    </header>

    <p v-if="items.length === 0" class="empty" data-test="empty">暂无操作记录</p>

    <ol v-else class="list" data-test="history-list">
      <li v-for="item in items" :key="item.id" data-test="history-item">{{ item.label }}</li>
    </ol>
  </section>
</template>

<style scoped>
.counter-history {
  padding: 1.5rem;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background-color: var(--color-background-soft);
}

header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

h2 {
  font-size: 1rem;
  color: var(--color-heading);
}

header button {
  padding: 0.25rem 0.75rem;
  border: 1px solid var(--color-border);
  border-radius: 4px;
  font-size: 0.8rem;
  color: var(--color-text);
  background-color: var(--color-background-mute);
  cursor: pointer;
}

header button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.empty {
  font-size: 0.9rem;
  opacity: 0.7;
}

.list {
  max-height: 220px;
  padding-left: 1.25rem;
  overflow-y: auto;
  font-size: 0.9rem;
}

.list li + li {
  margin-top: 0.25rem;
}
</style>
