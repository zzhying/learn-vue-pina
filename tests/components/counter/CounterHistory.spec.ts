import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import CounterHistory from '@/components/counter/CounterHistory.vue'
import type { CounterHistoryItem } from '@/stores/counter'

const items: CounterHistoryItem[] = [
  { id: 2, direction: 'decrease', delta: 2, value: 4, label: '-2 → 4' },
  { id: 1, direction: 'increase', delta: 4, value: 6, label: '+4 → 6' },
]

describe('CounterHistory', () => {
  it('无历史时展示空态并禁用清空', () => {
    const wrapper = mount(CounterHistory, { props: { items: [] } })

    expect(wrapper.get('[data-test="empty"]').text()).toBe('暂无操作记录')
    expect(wrapper.get('[data-test="clear"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="history-list"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('按传入顺序渲染历史条目', () => {
    const wrapper = mount(CounterHistory, { props: { items } })

    const labels = wrapper.findAll('[data-test="history-item"]').map((item) => item.text())

    expect(labels).toEqual(['-2 → 4', '+4 → 6'])
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('点击清空时上抛 clear 事件', async () => {
    const wrapper = mount(CounterHistory, { props: { items } })

    await wrapper.get('[data-test="clear"]').trigger('click')

    expect(wrapper.emitted('clear')).toHaveLength(1)
    wrapper.unmount()
  })
})
