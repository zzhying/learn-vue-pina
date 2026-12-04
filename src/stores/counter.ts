import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'

export const COUNTER_MIN = 0
export const COUNTER_MAX = 100
export const COUNTER_STEP_MIN = 1
export const COUNTER_STEP_MAX = 10
export const COUNTER_HISTORY_LIMIT = 10
export const COUNTER_STORAGE_KEY = 'learn-vue:counter'

export type CounterDirection = 'increase' | 'decrease'

export interface CounterHistoryItem {
  id: number
  direction: CounterDirection
  delta: number
  value: number
  label: string
}

interface PersistedHistoryItem {
  id: number
  direction: CounterDirection
  delta: number
  value: number
}

interface PersistedCounterState {
  count: number
  history: CounterHistoryItem[]
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value))
}

function getStorage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    // 禁用站点数据等场景下访问 localStorage 会抛 SecurityError
    return null
  }
}

function readPersistedItem(key: string): string | null {
  try {
    return getStorage()?.getItem(key) ?? null
  } catch {
    return null
  }
}

function writePersistedItem(key: string, value: string) {
  try {
    getStorage()?.setItem(key, value)
  } catch {
    // 配额耗尽或存储不可用时静默降级，计数仍可正常使用
  }
}

function normalizeCount(value: unknown): number {
  const parsed = typeof value === 'string' ? Number(value) : value
  if (typeof parsed !== 'number' || !Number.isFinite(parsed)) {
    return COUNTER_MIN
  }
  return clamp(Math.round(parsed), COUNTER_MIN, COUNTER_MAX)
}

function toHistoryItem(value: unknown): CounterHistoryItem | null {
  if (typeof value !== 'object' || value === null) {
    return null
  }
  const { id, direction, delta, value: result } = value as Record<string, unknown>
  if (typeof id !== 'number' || !Number.isFinite(id)) {
    return null
  }
  if (direction !== 'increase' && direction !== 'decrease') {
    return null
  }
  if (typeof delta !== 'number' || !Number.isFinite(delta) || Math.round(delta) <= 0) {
    return null
  }
  if (typeof result !== 'number' || !Number.isFinite(result)) {
    return null
  }
  const itemDelta = Math.round(delta)
  const itemValue = clamp(Math.round(result), COUNTER_MIN, COUNTER_MAX)
  const sign = direction === 'increase' ? '+' : '-'

  return {
    id,
    direction,
    delta: itemDelta,
    value: itemValue,
    label: `${sign}${itemDelta} → ${itemValue}`,
  }
}

function parsePersisted(raw: string): unknown {
  try {
    return JSON.parse(raw)
  } catch {
    // 旧版本直接把计数存成纯数字字符串
    return raw
  }
}

function readPersistedState(): PersistedCounterState {
  const raw = readPersistedItem(COUNTER_STORAGE_KEY)
  if (!raw || raw.trim() === '') {
    return { count: COUNTER_MIN, history: [] }
  }

  const parsed = parsePersisted(raw)
  if (typeof parsed !== 'object' || parsed === null) {
    return { count: normalizeCount(parsed), history: [] }
  }

  const { count: storedCount, history: storedHistory } = parsed as Record<string, unknown>
  const history: CounterHistoryItem[] = []
  if (Array.isArray(storedHistory)) {
    for (const entry of storedHistory) {
      const item = toHistoryItem(entry)
      if (item) {
        history.push(item)
      }
      if (history.length >= COUNTER_HISTORY_LIMIT) {
        break
      }
    }
  }

  return { count: normalizeCount(storedCount), history }
}

function serializePersistedState(count: number, history: CounterHistoryItem[]): string {
  const items: PersistedHistoryItem[] = history.map(({ id, direction, delta, value }) => ({
    id,
    direction,
    delta,
    value,
  }))

  return JSON.stringify({ count, history: items })
}

export const useCounterStore = defineStore('counter', () => {
  const persisted = readPersistedState()
  const count = ref(persisted.count)
  const step = ref(COUNTER_STEP_MIN)
  const history = ref<CounterHistoryItem[]>(persisted.history)
  let historySeed = persisted.history.reduce((max, item) => Math.max(max, item.id), 0)

  const doubleCount = computed(() => count.value * 2)
  const progress = computed(() => ((count.value - COUNTER_MIN) / (COUNTER_MAX - COUNTER_MIN)) * 100)
  const canIncrease = computed(() => count.value < COUNTER_MAX)
  const canDecrease = computed(() => count.value > COUNTER_MIN)

  function recordHistory(direction: CounterDirection, delta: number) {
    historySeed += 1
    const sign = direction === 'increase' ? '+' : '-'
    history.value.unshift({
      id: historySeed,
      direction,
      delta,
      value: count.value,
      label: `${sign}${delta} → ${count.value}`,
    })
    if (history.value.length > COUNTER_HISTORY_LIMIT) {
      history.value.length = COUNTER_HISTORY_LIMIT
    }
  }

  function increase() {
    if (!canIncrease.value) {
      return
    }
    const next = clamp(count.value + step.value, COUNTER_MIN, COUNTER_MAX)
    const delta = next - count.value
    if (delta === 0) {
      return
    }
    count.value = next
    recordHistory('increase', delta)
  }

  function decrease() {
    if (!canDecrease.value) {
      return
    }
    const next = clamp(count.value - step.value, COUNTER_MIN, COUNTER_MAX)
    const delta = count.value - next
    if (delta === 0) {
      return
    }
    count.value = next
    recordHistory('decrease', delta)
  }

  function clearHistory() {
    history.value = []
  }

  function reset() {
    count.value = COUNTER_MIN
    clearHistory()
  }

  function setStep(next: number) {
    if (!Number.isFinite(next)) {
      return
    }
    step.value = clamp(Math.trunc(next), COUNTER_STEP_MIN, COUNTER_STEP_MAX)
  }

  watch(
    [count, history],
    ([nextCount, nextHistory]) => {
      writePersistedItem(COUNTER_STORAGE_KEY, serializePersistedState(nextCount, nextHistory))
    },
    { deep: true },
  )

  return {
    count,
    step,
    history,
    doubleCount,
    progress,
    canIncrease,
    canDecrease,
    increase,
    decrease,
    reset,
    setStep,
    clearHistory,
  }
})
