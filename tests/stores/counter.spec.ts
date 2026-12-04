import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import {
  COUNTER_HISTORY_LIMIT,
  COUNTER_MAX,
  COUNTER_MIN,
  COUNTER_STEP_MAX,
  COUNTER_STEP_MIN,
  COUNTER_STORAGE_KEY,
  useCounterStore,
} from '@/stores/counter'
import { setupCounterTest } from '../helpers/counter-test-utils'

interface PersistedSnapshot {
  count: number
  history: Array<{ id: number; direction: string; delta: number; value: number }>
}

function seedPersistedCount(value: string) {
  localStorage.setItem(COUNTER_STORAGE_KEY, value)
}

function seedPersistedState(state: unknown) {
  localStorage.setItem(COUNTER_STORAGE_KEY, JSON.stringify(state))
}

function readPersistedState(): PersistedSnapshot {
  return JSON.parse(localStorage.getItem(COUNTER_STORAGE_KEY) ?? '{}')
}

describe('useCounterStore', () => {
  beforeEach(() => {
    setupCounterTest()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  describe('初始状态', () => {
    it('默认从 0 开始，步长为 1，无历史', () => {
      const store = useCounterStore()

      expect(store.count).toBe(0)
      expect(store.step).toBe(COUNTER_STEP_MIN)
      expect(store.history).toEqual([])
      expect(store.doubleCount).toBe(0)
      expect(store.progress).toBe(0)
      expect(store.canIncrease).toBe(true)
      expect(store.canDecrease).toBe(false)
    })

    it('从 localStorage 还原计数', () => {
      seedPersistedCount('42')

      expect(useCounterStore().count).toBe(42)
    })

    it.each([
      ['abc', COUNTER_MIN],
      ['', COUNTER_MIN],
      ['999', COUNTER_MAX],
      ['-5', COUNTER_MIN],
      ['12.6', 13],
    ])('localStorage 中的脏数据 %s 回落为 %i', (raw, expected) => {
      seedPersistedCount(raw)

      expect(useCounterStore().count).toBe(expected)
    })
  })

  describe('increase', () => {
    it('按步长累加并记录历史', () => {
      const store = useCounterStore()
      store.setStep(3)

      store.increase()
      store.increase()

      expect(store.count).toBe(6)
      expect(store.doubleCount).toBe(12)
      expect(store.history.map((item) => item.label)).toEqual(['+3 → 6', '+3 → 3'])
    })

    it('超出上限时截断，历史记录实际增量', () => {
      seedPersistedCount('98')
      const store = useCounterStore()
      store.setStep(5)

      store.increase()

      expect(store.count).toBe(COUNTER_MAX)
      expect(store.canIncrease).toBe(false)
      expect(store.history[0]?.label).toBe('+2 → 100')
    })

    it('已达上限后继续增加不生效', () => {
      seedPersistedCount(String(COUNTER_MAX))
      const store = useCounterStore()

      store.increase()

      expect(store.count).toBe(COUNTER_MAX)
      expect(store.history).toEqual([])
    })
  })

  describe('decrease', () => {
    it('按步长递减并记录历史', () => {
      seedPersistedCount('10')
      const store = useCounterStore()

      store.decrease()

      expect(store.count).toBe(9)
      expect(store.history[0]).toEqual({
        id: 1,
        direction: 'decrease',
        delta: 1,
        value: 9,
        label: '-1 → 9',
      })
    })

    it('低于下限时截断到 0，且不再继续减少', () => {
      seedPersistedCount('2')
      const store = useCounterStore()
      store.setStep(5)

      store.decrease()
      store.decrease()

      expect(store.count).toBe(COUNTER_MIN)
      expect(store.canDecrease).toBe(false)
      expect(store.history).toHaveLength(1)
      expect(store.history[0]?.label).toBe('-2 → 0')
    })
  })

  describe('reset / clearHistory', () => {
    it('reset 归零并清空历史', () => {
      const store = useCounterStore()
      store.increase()
      store.increase()

      store.reset()

      expect(store.count).toBe(0)
      expect(store.history).toEqual([])
      expect(store.canDecrease).toBe(false)
    })

    it('clearHistory 只清历史，不影响计数', () => {
      const store = useCounterStore()
      store.increase()

      store.clearHistory()

      expect(store.count).toBe(1)
      expect(store.history).toEqual([])
    })
  })

  describe('setStep', () => {
    it.each([
      [0, COUNTER_STEP_MIN],
      [-3, COUNTER_STEP_MIN],
      [99, COUNTER_STEP_MAX],
      [4.7, 4],
      [7, 7],
    ])('输入 %s 时步长钳制为 %i', (input, expected) => {
      const store = useCounterStore()

      store.setStep(input)

      expect(store.step).toBe(expected)
    })

    it('非法数字保持原步长', () => {
      const store = useCounterStore()
      store.setStep(6)

      store.setStep(Number.NaN)

      expect(store.step).toBe(6)
    })
  })

  describe('历史记录', () => {
    it(`最多保留 ${COUNTER_HISTORY_LIMIT} 条且新的在前`, () => {
      const store = useCounterStore()

      for (let index = 0; index < 12; index += 1) {
        store.increase()
      }

      expect(store.count).toBe(12)
      expect(store.history).toHaveLength(COUNTER_HISTORY_LIMIT)
      expect(store.history[0]?.label).toBe('+1 → 12')
      expect(store.history[store.history.length - 1]?.label).toBe('+1 → 3')
    })

    it('历史 id 唯一，可安全用于列表 key', () => {
      const store = useCounterStore()
      store.increase()
      store.increase()
      store.increase()

      expect(new Set(store.history.map((item) => item.id)).size).toBe(3)
    })
  })

  describe('持久化', () => {
    it('计数与历史写入同一 key', async () => {
      const store = useCounterStore()
      store.setStep(3)

      store.increase()
      await nextTick()

      expect(readPersistedState()).toEqual({
        count: 3,
        history: [{ id: 1, direction: 'increase', delta: 3, value: 3 }],
      })
    })

    it('reset 后写回归零且清空历史', async () => {
      const store = useCounterStore()
      store.increase()
      await nextTick()

      store.reset()
      await nextTick()

      expect(readPersistedState()).toEqual({ count: 0, history: [] })
    })

    it('清空历史时同步更新持久化数据', async () => {
      const store = useCounterStore()
      store.increase()
      await nextTick()

      store.clearHistory()
      await nextTick()

      expect(readPersistedState()).toEqual({ count: 1, history: [] })
    })

    it('刷新后还原计数与历史，并重建 label', () => {
      seedPersistedState({
        count: 6,
        history: [
          { id: 2, direction: 'increase', delta: 3, value: 6 },
          { id: 1, direction: 'increase', delta: 3, value: 3 },
        ],
      })

      const store = useCounterStore()

      expect(store.count).toBe(6)
      expect(store.history.map((item) => item.label)).toEqual(['+3 → 6', '+3 → 3'])
    })

    it('还原后新的历史 id 不与旧 id 冲突', () => {
      seedPersistedState({
        count: 2,
        history: [{ id: 7, direction: 'increase', delta: 2, value: 2 }],
      })
      const store = useCounterStore()

      store.increase()

      expect(store.history.map((item) => item.id)).toEqual([8, 7])
    })

    it('过滤掉脏的历史数据', () => {
      seedPersistedState({
        count: 5,
        history: [
          { id: 1, direction: 'increase', delta: 1, value: 5 },
          { id: 'x', direction: 'increase', delta: 1, value: 5 },
          { id: 2, direction: 'jump', delta: 1, value: 5 },
          { id: 3, direction: 'decrease', delta: 0, value: 5 },
          null,
        ],
      })

      const store = useCounterStore()

      expect(store.history).toHaveLength(1)
      expect(store.history[0]?.id).toBe(1)
    })

    it('存储不可读取时回落为初始值', () => {
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
        throw new Error('SecurityError')
      })

      expect(useCounterStore().count).toBe(COUNTER_MIN)
    })

    it('存储写入失败时不影响计数', async () => {
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new Error('QuotaExceededError')
      })
      const store = useCounterStore()

      expect(() => store.increase()).not.toThrow()
      await nextTick()

      expect(store.count).toBe(1)
    })
  })
})
