import { describe, expect, it } from 'vitest'
import { renderConsultationAdvice } from '../consultationAdvice'

function parse(html: string) {
  return new DOMParser().parseFromString(html, 'text/html')
}

describe('renderConsultationAdvice', () => {
  it('keeps intro paragraph full-width and renders single score item as a clean stacked card', () => {
    const md = [
      '## 六、三性检验',
      '客户已认可必要性的底子（已报名），当前卡在价值确认和价格，重点看唯一性。',
      '',
      '· **唯一性**（3/5）：缺在没让她看到“为什么非得是我们、非得是这20课时”。',
    ].join('\n')

    const doc = parse(renderConsultationAdvice(md))
    const body = doc.querySelector('.advice-section--scores .advice-section__body')
    expect(body).not.toBeNull()
    expect(body?.classList.contains('advice-score-grid')).toBe(false)

    const intro = body?.querySelector(':scope > p')
    expect(intro?.textContent?.trim()).toBe('客户已认可必要性的底子（已报名），当前卡在价值确认和价格，重点看唯一性。')

    const grid = body?.querySelector('.advice-score-grid')
    expect(grid?.classList.contains('advice-score-grid--single')).toBe(true)

    const cards = grid?.querySelectorAll('.advice-score-card')
    expect(cards?.length).toBe(1)
    expect(cards?.[0].querySelector('.advice-score-card__title')?.textContent).toBe('唯一性')
    expect(cards?.[0].querySelector('.advice-score-card__value')?.textContent).toBe('3/5')
    expect(cards?.[0].querySelector('.advice-score-card__desc')?.textContent).toBe(
      '缺在没让她看到“为什么非得是我们、非得是这20课时”。',
    )
    const meter = cards?.[0].querySelector('.advice-score-meter')
    expect(meter?.getAttribute('role')).toBe('progressbar')
    expect(meter?.getAttribute('aria-valuenow')).toBe('3')
    expect((meter?.querySelector('span') as HTMLElement | null)?.style.width).toBe('60%')
  })

  it('splits intro and score line joined by single newline and strips leading dot', () => {
    const md = [
      '## 六、三性检验',
      '先重点看唯一性。',
      '· **唯一性**（3/5）：缺差异性说明。',
    ].join('\n')

    const doc = parse(renderConsultationAdvice(md))
    const body = doc.querySelector('.advice-section--scores .advice-section__body')
    expect(body?.querySelector(':scope > p')?.textContent?.trim()).toBe('先重点看唯一性。')
    const card = body?.querySelector('.advice-score-card')
    expect(card?.querySelector('.advice-score-card__title')?.textContent).toBe('唯一性')
    expect(card?.querySelector('.advice-score-card__desc')?.textContent).toBe('缺差异性说明。')
  })

  it('renders three markdown list items cleanly and removes empty ul wrapper', () => {
    const md = [
      '## 六、三性检验',
      '- **必要性（4/5）**：已认可需要补方法。',
      '- **紧迫性** (3/5): 临近期末考试。',
      '- 唯一性 2/5：还没讲清和别家的区别。',
    ].join('\n')

    const doc = parse(renderConsultationAdvice(md))
    const body = doc.querySelector('.advice-section--scores .advice-section__body')
    expect(body?.querySelector('ul')).toBeNull()

    const grid = body?.querySelector('.advice-score-grid')
    expect(grid?.classList.contains('advice-score-grid--single')).toBe(false)
    expect(grid?.classList.contains('advice-score-grid--double')).toBe(false)

    const titles = Array.from(grid?.querySelectorAll('.advice-score-card__title') || []).map((el) => el.textContent)
    const values = Array.from(grid?.querySelectorAll('.advice-score-card__value') || []).map((el) => el.textContent)
    expect(titles).toEqual(['必要性', '紧迫性', '唯一性'])
    expect(values).toEqual(['4/5', '3/5', '2/5'])
  })

  it('preserves summary card, status badges, copy button, and sanitizes scripts', () => {
    const md = [
      '> 速览：重点补价值',
      '',
      '## 二、六层共识诊断',
      '| 共识 | 状态 |',
      '| --- | --- |',
      '| 现状 | 已达成 |',
      '',
      '> 这是一句可直接复制的话术',
      '',
      '<script>alert(1)</script>',
    ].join('\n')

    const doc = parse(renderConsultationAdvice(md))
    expect(doc.querySelector('blockquote.advice-summary-card')).not.toBeNull()
    expect(doc.querySelector('.advice-status--done')?.textContent).toBe('已达成')
    expect(doc.querySelector('.advice-copy-button')?.getAttribute('data-copy-text')).toBe('这是一句可直接复制的话术')
    expect(doc.querySelector('script')).toBeNull()
  })
})
