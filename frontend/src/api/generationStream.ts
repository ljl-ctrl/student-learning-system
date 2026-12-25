export interface GenerationStream {
  signal: AbortSignal
  onEvent: (kind: string, value: string) => void
}

export async function readGeneration<T>(response: Response, stream: GenerationStream): Promise<T> {
  const reader = response.body?.getReader()
  if (!reader) throw new Error('未收到生成进度，请重试')
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) throw new Error('输出流提前中断，未收到完整报告，请重试')
      buffer += decoder.decode(value, { stream: true })
      const frames = buffer.split(/\r?\n\r?\n/)
      buffer = frames.pop() ?? ''
      for (const frame of frames) {
        const kind = /^event:\s*(\w+)/m.exec(frame)?.[1]
        if (!kind) continue
        const data = JSON.parse(frame.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5)).join('\n'))
        if (kind === 'error') throw new Error(data)
        if (kind === 'done') return data as T
        stream.onEvent(kind, data)
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
  }
}
