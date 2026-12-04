import { storeToRefs } from 'pinia'
import { computed, getCurrentInstance, onMounted, onUnmounted, ref } from 'vue'
import {
  COUNTER_MAX,
  COUNTER_MIN,
  COUNTER_STEP_MAX,
  COUNTER_STEP_MIN,
  useCounterStore,
} from '@/stores/counter'

const SHORTCUT_HINT = '按 + 增加、- 减少、0 重置'
const INTERACTIVE_TAGS = ['INPUT', 'TEXTAREA', 'SELECT']

function parseStepInput(value: string): number | null {
  const trimmed = value.trim()
  if (trimmed === '') {
    return null
  }
  const parsed = Number(trimmed)
  if (!Number.isInteger(parsed) || parsed < COUNTER_STEP_MIN || parsed > COUNTER_STEP_MAX) {
    return null
  }
  return parsed
}

export function useCounterPanel() {
  const store = useCounterStore()
  const { count, step, history, doubleCount, progress, canIncrease, canDecrease } =
    storeToRefs(store)

  const stepInput = ref(String(store.step))
  const stepInvalid = computed(() => parseStepInput(stepInput.value) === null)
  const isDirty = computed(() => store.count !== COUNTER_MIN || store.history.length > 0)

  function handleIncrease() {
    store.increase()
  }

  function handleDecrease() {
    store.decrease()
  }

  function handleReset() {
    store.reset()
  }

  function handleClearHistory() {
    store.clearHistory()
  }

  function applyStepInput() {
    const parsed = parseStepInput(stepInput.value)
    if (parsed === null) {
      stepInput.value = String(store.step)
      return false
    }
    store.setStep(parsed)
    stepInput.value = String(store.step)
    return true
  }

  function handleKeydown(event: KeyboardEvent) {
    if (event.metaKey || event.ctrlKey || event.altKey) {
      return
    }
    const target = event.target as HTMLElement | null
    if (target && INTERACTIVE_TAGS.includes(target.tagName)) {
      return
    }
    switch (event.key) {
      case '+':
      case '=':
        store.increase()
        break
      case '-':
      case '_':
        store.decrease()
        break
      case '0':
        store.reset()
        break
    }
  }

  // 在组件内使用时自动绑定全局快捷键，脱离组件调用（如单测直接调用）时跳过
  if (getCurrentInstance()) {
    onMounted(() => window.addEventListener('keydown', handleKeydown))
    onUnmounted(() => window.removeEventListener('keydown', handleKeydown))
  }

  return {
    count,
    step,
    history,
    doubleCount,
    progress,
    canIncrease,
    canDecrease,
    stepInput,
    stepInvalid,
    isDirty,
    min: COUNTER_MIN,
    max: COUNTER_MAX,
    stepMin: COUNTER_STEP_MIN,
    stepMax: COUNTER_STEP_MAX,
    shortcutHint: SHORTCUT_HINT,
    handleIncrease,
    handleDecrease,
    handleReset,
    handleClearHistory,
    applyStepInput,
    handleKeydown,
  }
}
