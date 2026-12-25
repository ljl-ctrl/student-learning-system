import type { ExamMatrixRow } from '@/types/api'

export function comparableSubjects(rows: ExamMatrixRow[]) {
  const counts = new Map<string, number>()
  for (const row of rows) {
    for (const cell of Object.values(row.cells)) {
      counts.set(cell.subject, (counts.get(cell.subject) ?? 0) + cell.analysis_count)
    }
  }
  return [...counts].filter(([, count]) => count >= 2).map(([subject]) => subject)
}

export interface CoverageItem {
  number: string
  topic: string
  lesson: string
  note: string
}

export function splitQuestions(text: string): CoverageItem[] {
  const parts = [...text.matchAll(/^[\t ]*(?:第\s*(\d{1,3})\s*题[：:、.]?|(\d{1,3})[、．:：)]|(\d{1,3})\.(?!\d))[\t ]*/gm)]
  return parts.map((match, i) => ({
    number: match[1] || match[2] || match[3] || '',
    topic: text.slice(match.index! + match[0].length, parts[i + 1]?.index).trim().split('\n')[0] ?? '',
    lesson: '',
    note: '',
  }))
}

export function isPaperImageFile(file: File): boolean {
  return /\.(jpe?g|png|webp|pdf)$/i.test(file.name)
}

export function isValidPaperImage(dataUrl: string): boolean {
  const base64 = /^data:image\/(?:jpeg|jpg|png|webp);base64,([A-Za-z0-9+/]+={0,2})$/.exec(dataUrl)?.[1]
  return !!base64 && base64.length % 4 === 0
}

function jpeg(canvas: HTMLCanvasElement): string {
  const result = canvas.toDataURL('image/jpeg', 0.9)
  if (!isValidPaperImage(result)) throw new Error('图片编码无效')
  return result
}

function sizedCanvas(width: number, height: number) {
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.floor(width))
  canvas.height = Math.max(1, Math.floor(height))
  const context = canvas.getContext('2d')
  if (!context) throw new Error('当前浏览器无法处理图片')
  context.fillStyle = '#fff'
  context.fillRect(0, 0, canvas.width, canvas.height)
  return { canvas, context }
}

export async function preparePaperImages(files: File[]): Promise<{ images: string[]; messages: string[]; pdfBase64?: string }> {
  const images: string[] = []
  const messages: string[] = []
  const pdfFiles = files.filter(file => /\.pdf$/i.test(file.name))
  let pdfBase64: string | undefined
  if (pdfFiles.length && files.length !== 1) {
    return { images, messages: ['请单独上传一个 PDF，或选择多张图片'] }
  }
  for (const file of files) {
    if (!isPaperImageFile(file)) {
      messages.push(`${file.name}：仅支持 JPG、PNG、WebP、PDF`)
      continue
    }
    try {
      if (/\.pdf$/i.test(file.name)) {
        pdfBase64 = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader()
          reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '')
          reader.onerror = () => reject(new Error('PDF 读取失败'))
          reader.readAsDataURL(file)
        })
        // The API renders the original PDF with PyMuPDF and extracts its text layer once.
      } else {
        const bitmap = await createImageBitmap(file)
        try {
          const { canvas, context } = sizedCanvas(bitmap.width, bitmap.height)
          context.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
          images.push(jpeg(canvas))
        } finally {
          bitmap.close()
        }
      }
    } catch (err) {
      messages.push(`${file.name}：${err instanceof Error ? err.message : '处理失败'}`)
    }
  }
  return { images, messages, pdfBase64 }
}
