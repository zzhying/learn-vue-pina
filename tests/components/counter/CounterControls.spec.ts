import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import CounterControls from '@/components/counter/CounterControls.vue'

const baseProps = {
  stepInput: '1',
  stepInvalid: false,
  canIncrease: true,
  canDecrease: false,
  isDirty: false,
  stepMin: 1,
  stepMax: 10,
}

describe('CounterControls', () => {
  it('根据可用状态禁用按钮', () => {
    const wrapper = mount(CounterControls, { props: baseProps })

    expect(wrapper.get('[data-test="increase"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.get('[data-test="decrease"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="reset"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('点击按钮时上抛对应事件', async () => {
    const wrapper = mount(CounterControls, {
      props: { ...baseProps, canDecrease: true, isDirty: true },
    })

    await wrapper.get('[data-test="increase"]').trigger('click')
    await wrapper.get('[data-test="decrease"]').trigger('click')
    await wrapper.get('[data-test="reset"]').trigger('click')

    expect(wrapper.emitted('increase')).toHaveLength(1)
    expect(wrapper.emitted('decrease')).toHaveLength(1)
    expect(wrapper.emitted('reset')).toHaveLength(1)
    wrapper.unmount()
  })

  it('输入步长时上抛 update:step-input', async () => {
    const wrapper = mount(CounterControls, { props: baseProps })

    await wrapper.get('[data-test="step-input"]').setValue('5')

    expect(wrapper.emitted('update:step-input')).toEqual([['5']])
    wrapper.unmount()
  })

  it('输入框 change / Enter 时上抛 commit', async () => {
    const wrapper = mount(CounterControls, { props: baseProps })
    const input = wrapper.get('[data-test="step-input"]')

    await input.trigger('change')
    await input.trigger('keyup.enter')

    expect(wrapper.emitted('commit')).toHaveLength(2)
    wrapper.unmount()
  })

  it('步长非法时展示错误提示', () => {
    const wrapper = mount(CounterControls, { props: { ...baseProps, stepInvalid: true } })

    expect(wrapper.get('[data-test="step-input"]').attributes('aria-invalid')).toBe('true')
    expect(wrapper.get('[data-test="step-error"]').text()).toContain('步长需为 1 ~ 10 的整数')
    wrapper.unmount()
  })

  it('步长合法时不展示错误提示', () => {
    const wrapper = mount(CounterControls, { props: baseProps })

    expect(wrapper.find('[data-test="step-error"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
