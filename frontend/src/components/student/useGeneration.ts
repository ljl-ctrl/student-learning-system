import { onBeforeUnmount, reactive } from 'vue'
import type { GenerationStream } from '@/api/generationStream'

const initial = () => ({
  running: false, elapsed: 0, stage: '', reasoning: '', raw: '', error: '', idle: 0,
})
export type GenerationState = ReturnType<typeof initial>

export function useGeneration() {
  const state = reactive(initial())
  let controller: AbortController | undefined
  function stop() {
    controller?.abort()
  }
  function reset() {
    stop()
    controller = undefined
    Object.assign(state, initial())
  }
  onBeforeUnmount(reset)

  async function run<T>(request: (stream: GenerationStream) => Promise<T>) {
    reset()
    const active = new AbortController()
    controller = active
    const started = Date.now()
    let last = started
    state.running = true
    state.stage = '正在提交试卷…'
    const timer = window.setInterval(() => {
      if (active !== controller) return
      state.elapsed = Math.floor((Date.now() - started) / 1000)
      state.idle = Math.floor((Date.now() - last) / 1000)
    }, 1000)
    try {
      const result = await request({
        signal: active.signal,
        onEvent(kind, value) {
          if (active !== controller || active.signal.aborted) return
          last = Date.now()
          state.idle = 0
          if (kind === 'delta') state.raw += value
          if (kind === 'reasoning') state.reasoning += value
          if (kind === 'stage' || kind === 'progress') state.stage = value
        },
      })
      if (active !== controller || active.signal.aborted) return
      state.stage = '报告已生成'
      return result
    } catch (error) {
      if (active !== controller) return
      state.error = active.signal.aborted ? '已停止生成' : error instanceof Error ? error.message : '生成失败，请重试'
    } finally {
      clearInterval(timer)
      if (active === controller) state.running = false
    }
  }
  return { state, run, stop, reset }
}
