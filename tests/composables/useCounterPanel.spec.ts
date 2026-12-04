import { beforeEach, describe, expect, it } from 'vitest'
import { useCounterPanel } from '@/composables/useCounterPanel'
import { useCounterStore } from '@/stores/counter'
import { setupCounterTest } from '../helpers/counter-test-utils'

function pressKey(key: string, init: KeyboardEventInit = {}) {
  return new KeyboardEvent('keydown', { key, ...init })
}

describe('useCounterPanel', () => {
  beforeEach(() => {
    setupCounterTest()
  })

  describe('步长输入', () => {
    it('初始值来自 store 的步长', () => {
      expect(useCounterPanel().stepInput.value).toBe('1')
    })

    it('合法输入提交后写入 store', () => {
      const panel = useCounterPanel()

      panel.stepInput.value = '5'

      expect(panel.stepInvalid.value).toBe(false)
      expect(panel.applyStepInput()).toBe(true)
      expect(useCounterStore().step).toBe(5)
      expect(panel.stepInput.value).toBe('5')
    })

    it.each(['', 'abc', '0', '11', '2.5', '-1'])('非法输入 %s 不改步长并回填原值', (input) => {
      const panel = useCounterPanel()
      panel.stepInput.value = '4'
      panel.applyStepInput()

      panel.stepInput.value = input

      expect(panel.stepInvalid.value).toBe(true)
      expect(panel.applyStepInput()).toBe(false)
      expect(useCounterStore().step).toBe(4)
      expect(panel.stepInput.value).toBe('4')
    })
  })

  describe('按钮编排', () => {
    it('handleIncrease / handleDecrease / handleReset 透传到 store', () => {
      const panel = useCounterPanel()

      panel.handleIncrease()
      panel.handleIncrease()
      expect(panel.count.value).toBe(2)

      panel.handleDecrease()
      expect(panel.count.value).toBe(1)

      panel.handleReset()
      expect(panel.count.value).toBe(0)
      expect(panel.history.value).toEqual([])
    })

    it('isDirty 随计数与历史变化', () => {
      const panel = useCounterPanel()
      expect(panel.isDirty.value).toBe(false)

      panel.handleIncrease()
      expect(panel.isDirty.value).toBe(true)

      panel.handleReset()
      expect(panel.isDirty.value).toBe(false)
    })

    it('handleClearHistory 只清历史', () => {
      const panel = useCounterPanel()
      panel.handleIncrease()

      panel.handleClearHistory()

      expect(panel.count.value).toBe(1)
      expect(panel.history.value).toEqual([])
    })
  })

  describe('快捷键', () => {
    it.each(['+', '='])('按键 %s 让计数加 1', (key) => {
      const panel = useCounterPanel()

      panel.handleKeydown(pressKey(key))

      expect(panel.count.value).toBe(1)
    })

    it.each(['-', '_'])('按键 %s 让计数减 1', (key) => {
      const panel = useCounterPanel()
      panel.handleIncrease()

      panel.handleKeydown(pressKey(key))

      expect(panel.count.value).toBe(0)
    })

    it('按 0 重置计数与历史', () => {
      const panel = useCounterPanel()
      panel.handleIncrease()

      panel.handleKeydown(pressKey('0'))

      expect(panel.count.value).toBe(0)
      expect(panel.history.value).toEqual([])
    })

    it('带修饰键或焦点在输入框时不触发', () => {
      const panel = useCounterPanel()

      panel.handleKeydown(pressKey('+', { ctrlKey: true }))
      panel.handleKeydown(pressKey('+', { metaKey: true }))
      expect(panel.count.value).toBe(0)

      const input = document.createElement('input')
      input.addEventListener('keydown', (event) => panel.handleKeydown(event))
      document.body.appendChild(input)

      input.dispatchEvent(pressKey('+'))

      expect(panel.count.value).toBe(0)
      input.remove()
    })

    it('无关按键不改变计数', () => {
      const panel = useCounterPanel()

      panel.handleKeydown(pressKey('a'))

      expect(panel.count.value).toBe(0)
    })
  })
})
