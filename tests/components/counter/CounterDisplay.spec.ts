import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import CounterDisplay from '@/components/counter/CounterDisplay.vue'

const baseProps = {
  count: 50,
  doubleCount: 100,
  progress: 50,
  min: 0,
  max: 100,
  canIncrease: true,
  canDecrease: true,
}

describe('CounterDisplay', () => {
  it('渲染计数、双倍值与区间提示', () => {
    const wrapper = mount(CounterDisplay, { props: baseProps })

    expect(wrapper.get('[data-test="count"]').text()).toBe('50')
    expect(wrapper.get('[data-test="double-count"]').text()).toBe('100')
    expect(wrapper.get('[data-test="limit-hint"]').text()).toBe('可调区间 0 ~ 100')
    wrapper.unmount()
  })

  it('进度条宽度跟随 progress', () => {
    const wrapper = mount(CounterDisplay, { props: baseProps })

    expect(wrapper.get('[data-test="progress-bar"]').attributes('style')).toContain('width: 50%')
    wrapper.unmount()
  })

  it('progress 越界时进度条宽度收敛到 0% ~ 100%', () => {
    const overflow = mount(CounterDisplay, { props: { ...baseProps, progress: 150 } })
    expect(overflow.get('[data-test="progress-bar"]').attributes('style')).toContain('width: 100%')
    overflow.unmount()

    const underflow = mount(CounterDisplay, { props: { ...baseProps, progress: -20 } })
    expect(underflow.get('[data-test="progress-bar"]').attributes('style')).toContain('width: 0%')
    underflow.unmount()
  })

  it('到达上限时提示上限', () => {
    const wrapper = mount(CounterDisplay, {
      props: { ...baseProps, count: 100, progress: 100, canIncrease: false },
    })

    expect(wrapper.get('[data-test="limit-hint"]').text()).toBe('已达上限 100')
    wrapper.unmount()
  })

  it('到达下限时提示下限', () => {
    const wrapper = mount(CounterDisplay, {
      props: { ...baseProps, count: 0, doubleCount: 0, progress: 0, canDecrease: false },
    })

    expect(wrapper.get('[data-test="limit-hint"]').text()).toBe('已达下限 0')
    wrapper.unmount()
  })
})
