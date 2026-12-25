import type { StructuredLessonSummary, TimelineEvent } from '@/types/api'

export function structuredLessonExtract(event: TimelineEvent): StructuredLessonSummary | null {
  const extract = event.lesson_extract
  return extract && 'knowledge_mastery' in extract ? extract : null
}

function normalizeSubject(subject: string) {
  return subject.trim()
    .replace(/\s*[（(][^）)]*[）)]\s*$/, '')
    .replace(/^(?:小学|初中|高中|幼升小|小升初|中考|高考|[一二三四五六七八九]年级|初[一二三]|高[一二三])(?:上册|下册|全册)?(?=.+)/, '')
    .trim()
}

export function lessonSummaryConflict(event: TimelineEvent) {
  const raw = event.raw_note || event.text
  const meta = structuredLessonExtract(event)?.meta
  const heading = raw.split(/\r?\n/).filter(line => line.trim()).slice(0, 3).join('\n')
  const datePattern = /(20\d{2})\s*[年/.-]\s*(\d{1,2})\s*[月/.-]\s*(\d{1,2})/
  const linePrefix = /^[\p{P}\p{S}\p{Zs}\t\uFE0F]*/u.source
  const dateParts = raw.match(new RegExp(linePrefix + '(?:上课|授课|课堂)(?:日期|时间)[：:]\\s*' + datePattern.source, 'mu'))
    || heading.match(new RegExp(linePrefix + '(?:日期[：:]\\s*)?' + datePattern.source, 'mu'))
  let rawDate: string | undefined
  if (dateParts) {
    const [, year, month, day] = dateParts
    const isoDate = [year, month.padStart(2, '0'), day.padStart(2, '0')].join('-')
    const parsed = new Date(isoDate)
    if (Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === isoDate) rawDate = isoDate
  }
  const subjectLabel = /(?:上课科目|授课科目|授课学科|科目|学科)[：:]\s*([^\s，。,；;、]+)/u.source
  const rawSubject = raw.match(new RegExp(linePrefix + subjectLabel, 'mu'))?.[1]
  const enteredDate = event.occurred_at.slice(0, 10)
  const enteredSubject = event.subject || ''
  const date = rawDate || meta?.extracted_date || enteredDate
  const subject = normalizeSubject(rawSubject || meta?.extracted_subject || enteredSubject)
  const subjectMismatch = Boolean(subject && subject !== normalizeSubject(enteredSubject))
  if (date === enteredDate && !subjectMismatch) return null
  return {
    date,
    subject,
    message: subject
      ? '当前记录为 ' + enteredDate + ' · ' + (enteredSubject || '科目未填') + '，老师原文为 ' + date + ' · ' + subject + '。'
      : '当前录入日期为 ' + enteredDate + '，老师原文日期为 ' + date + '。',
  }
}
