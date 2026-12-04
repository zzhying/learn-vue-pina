<script setup lang="ts">
defineProps<{
  stepInput: string
  stepInvalid: boolean
  canIncrease: boolean
  canDecrease: boolean
  isDirty: boolean
  stepMin: number
  stepMax: number
}>()

const emit = defineEmits<{
  'update:step-input': [value: string]
  commit: []
  increase: []
  decrease: []
  reset: []
}>()

function onInput(event: Event) {
  emit('update:step-input', (event.target as HTMLInputElement).value)
}
</script>

<template>
  <section class="counter-controls">
    <h2>操作</h2>

    <label class="step-field">
      <span>步长（{{ stepMin }} ~ {{ stepMax }} 的整数）</span>
      <input
        data-test="step-input"
        type="number"
        :min="stepMin"
        :max="stepMax"
        :value="stepInput"
        :aria-invalid="stepInvalid"
        @input="onInput"
        @change="emit('commit')"
        @keyup.enter="emit('commit')"
      />
    </label>

    <p v-if="stepInvalid" class="error" data-test="step-error">
      步长需为 {{ stepMin }} ~ {{ stepMax }} 的整数，已保留上一次的有效值
    </p>

    <div class="buttons">
      <button data-test="decrease" type="button" :disabled="!canDecrease" @click="emit('decrease')">
        减少
      </button>
      <button data-test="increase" type="button" :disabled="!canIncrease" @click="emit('increase')">
        增加
      </button>
      <button data-test="reset" type="button" :disabled="!isDirty" @click="emit('reset')">
        重置
      </button>
    </div>
  </section>
</template>

<style scoped>
.counter-controls {
  padding: 1.5rem;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background-color: var(--color-background-soft);
}

h2 {
  margin-bottom: 1rem;
  font-size: 1rem;
  color: var(--color-heading);
}

.step-field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  font-size: 0.9rem;
}

.step-field input {
  width: 80px;
  padding: 0.35rem 0.5rem;
  border: 1px solid var(--color-border);
  border-radius: 4px;
  color: var(--color-text);
  background-color: var(--color-background);
}

.step-field input[aria-invalid='true'] {
  border-color: #d03050;
}

.error {
  margin-top: 0.5rem;
  font-size: 0.8rem;
  color: #d03050;
}

.buttons {
  display: flex;
  gap: 0.75rem;
  margin-top: 1.25rem;
}

button {
  flex: 1;
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--color-border);
  border-radius: 4px;
  color: var(--color-text);
  background-color: var(--color-background-mute);
  cursor: pointer;
  transition:
    border-color 0.3s,
    opacity 0.3s;
}

button:hover:not(:disabled) {
  border-color: var(--color-border-hover);
}

button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
</style>
