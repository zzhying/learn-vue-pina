import { createPinia, setActivePinia } from 'pinia'

/**
 * 每个用例前重置测试环境：清空 localStorage 并换一个全新的 Pinia 实例，
 * 避免 count 持久化与 store 单例在用例之间互相污染。
 */
export function setupCounterTest() {
  localStorage.clear()
  setActivePinia(createPinia())
}
