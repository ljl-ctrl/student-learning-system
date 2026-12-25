import { defineStore } from 'pinia'
import { ref } from 'vue'

export type ToastTone = 'info' | 'success' | 'warning' | 'danger'

export interface ToastItem {
  id: number
  tone: ToastTone
  message: string
}

let seq = 1

export const useToastStore = defineStore('toast', () => {
  const items = ref<ToastItem[]>([])

  function push(message: string, tone: ToastTone = 'info', duration = 3400) {
    const id = seq++
    items.value.push({ id, tone, message })
    if (duration > 0) {
      window.setTimeout(() => remove(id), duration)
    }
    return id
  }

  function remove(id: number) {
    items.value = items.value.filter((item) => item.id !== id)
  }

  function info(message: string, duration?: number) {
    return push(message, 'info', duration)
  }

  function success(message: string, duration?: number) {
    return push(message, 'success', duration)
  }

  function warning(message: string, duration?: number) {
    return push(message, 'warning', duration)
  }

  function danger(message: string, duration = 4500) {
    return push(message, 'danger', duration)
  }

  return { items, push, remove, info, success, warning, danger }
})
