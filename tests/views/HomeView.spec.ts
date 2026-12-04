import { beforeEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import HomeView from '@/views/HomeView.vue'
import { COUNTER_MAX, COUNTER_STORAGE_KEY, useCounterStore } from '@/stores/counter'
import { setupCounterTest } from '../helpers/counter-test-utils'

function mountHome() {
  return mount(HomeView)
}

function readPersisted(): { count: number; history: unknown[] } {
  return JSON.parse(localStorage.getItem(COUNTER_STORAGE_KEY) ?? '{}')
}

describe('HomeView', () => {
  beforeEach(() => {
    setupCounterTest()
  })

  it('初始展示 0 与空历史', () => {
    const wrapper = mountHome()

    expect(wrapper.get('[data-test="count"]').text()).toBe('0')
    expect(wrapper.get('[data-test="double-count"]').text()).toBe('0')
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="decrease"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('点击增加后同步更新计数、双倍值与历史，并写入 localStorage', async () => {
    const wrapper = mountHome()

    await wrapper.get('[data-test="increase"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-test="count"]').text()).toBe('1')
    expect(wrapper.get('[data-test="double-count"]').text()).toBe('2')
    expect(wrapper.findAll('[data-test="history-item"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="history-item"]').text()).toBe('+1 → 1')
    expect(readPersisted()).toEqual({
      count: 1,
      history: [{ id: 1, direction: 'increase', delta: 1, value: 1 }],
    })
    wrapper.unmount()
  })

  it('重置后计数归零且历史清空', async () => {
    const wrapper = mountHome()
    await wrapper.get('[data-test="increase"]').trigger('click')
    await wrapper.get('[data-test="increase"]').trigger('click')

    await wrapper.get('[data-test="reset"]').trigger('click')

    expect(wrapper.get('[data-test="count"]').text()).toBe('0')
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('自定义步长后按新步长增减', async () => {
    const wrapper = mountHome()
    const stepInput = wrapper.get('[data-test="step-input"]')

    await stepInput.setValue('5')
    await stepInput.trigger('change')
    await wrapper.get('[data-test="increase"]').trigger('click')

    expect(wrapper.get('[data-test="count"]').text()).toBe('5')
    expect(wrapper.get('[data-test="history-item"]').text()).toBe('+5 → 5')
    wrapper.unmount()
  })

  it('到达上限后禁用增加按钮', async () => {
    localStorage.setItem(COUNTER_STORAGE_KEY, String(COUNTER_MAX - 1))
    const wrapper = mountHome()

    await wrapper.get('[data-test="increase"]').trigger('click')

    expect(wrapper.get('[data-test="count"]').text()).toBe(String(COUNTER_MAX))
    expect(wrapper.get('[data-test="increase"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="limit-hint"]').text()).toBe(`已达上限 ${COUNTER_MAX}`)
    wrapper.unmount()
  })

  it('挂载时响应快捷键，卸载后移除监听', async () => {
    const wrapper = mountHome()
    const store = useCounterStore()

    window.dispatchEvent(new KeyboardEvent('keydown', { key: '+' }))
    await nextTick()
    expect(store.count).toBe(1)

    wrapper.unmount()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '+' }))
    await nextTick()

    expect(store.count).toBe(1)
  })
})
