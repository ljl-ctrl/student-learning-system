import DOMPurify from 'dompurify'
import { marked } from 'marked'

const SCORE_PATTERN = /([1-5])\s*\/\s*5(?:\s*分)?/
const LEADING_BULLET_PATTERN = /^\s*[·•・\-*]\s*/

export function renderConsultationAdvice(markdown: string): string {
  if (!markdown.trim()) return ''
  const clean = DOMPurify.sanitize(marked.parse(markdown, { gfm: true, breaks: true, async: false }) as string)
  if (typeof document === 'undefined') return clean

  const doc = new DOMParser().parseFromString(clean, 'text/html')
  const root = doc.body
  const headings = Array.from(root.querySelectorAll('h1, h2, h3'))
  const topHeading = headings[0]
  const topSummary = root.querySelector('blockquote')
  if (topSummary && (!topHeading || topSummary.compareDocumentPosition(topHeading) & Node.DOCUMENT_POSITION_FOLLOWING)) {
    topSummary.classList.add('advice-summary-card')
  }

  headings.forEach((heading) => {
    const title = heading.textContent?.trim() || ''
    const section = doc.createElement('section')
    section.className = 'advice-section'
    if (/六层共识|共识诊断/.test(title)) section.classList.add('advice-section--consensus')
    if (/推进动作|话术建议|天龙八步|照着说/.test(title)) section.classList.add('advice-section--steps')
    if (/异议/.test(title)) section.classList.add('advice-section--objection')
    if (/三性检验|必要性|紧迫性|唯一性/.test(title)) section.classList.add('advice-section--scores')
    heading.parentNode?.insertBefore(section, heading)
    section.appendChild(heading)
    const body = doc.createElement('div')
    body.className = 'advice-section__body'
    section.appendChild(body)
    let sibling = section.nextSibling
    while (sibling && !/^H[1-3]$/.test(sibling.nodeName)) {
      const next = sibling.nextSibling
      body.appendChild(sibling)
      sibling = next
    }
    const table = body.querySelector('table')
    if (table) {
      table.classList.add('advice-table')
      table.parentElement?.classList.add('advice-table-wrap')
      table.querySelectorAll('td, th').forEach((cell) => {
        cell.innerHTML = cell.innerHTML
          .replace(/已达成/g, '<span class="advice-status advice-status--done">已达成</span>')
          .replace(/存疑/g, '<span class="advice-status advice-status--uncertain">存疑</span>')
          .replace(/未达成/g, '<span class="advice-status advice-status--pending">未达成</span>')
      })
    }
    if (section.classList.contains('advice-section--scores')) enhanceScores(body, doc)
    if (section.classList.contains('advice-section--steps')) body.querySelectorAll('ol').forEach((list) => list.classList.add('advice-step-list'))
    if (section.classList.contains('advice-section--objection')) body.querySelectorAll('ul, ol').forEach((list) => list.classList.add('advice-objection-grid'))
  })

  root.querySelectorAll('blockquote').forEach((quote) => {
    if (quote.classList.contains('advice-summary-card')) return
    const copy = doc.createElement('button')
    copy.type = 'button'
    copy.className = 'advice-copy-button'
    copy.dataset.copyText = quote.textContent?.trim() || ''
    copy.textContent = '一键复制'
    quote.appendChild(copy)
  })
  return DOMPurify.sanitize(root.innerHTML, { ADD_ATTR: ['data-copy-text'] })
}

function splitScoreParagraphs(body: Element, doc: Document) {
  Array.from(body.querySelectorAll('p')).forEach((paragraph) => {
    if (!paragraph.querySelector('br') || !SCORE_PATTERN.test(paragraph.textContent || '')) return
    const lines: Node[][] = [[]]
    Array.from(paragraph.childNodes).forEach((node) => {
      if (node.nodeName === 'BR') {
        lines.push([])
        return
      }
      lines[lines.length - 1].push(node)
    })
    const nonEmptyLines = lines.filter((nodes) => nodes.some((n) => (n.textContent || '').trim().length > 0))
    if (nonEmptyLines.length <= 1) return
    const parent = paragraph.parentNode
    if (!parent) return
    nonEmptyLines.forEach((nodes) => {
      const nextParagraph = doc.createElement('p')
      nodes.forEach((node) => nextParagraph.appendChild(node))
      parent.insertBefore(nextParagraph, paragraph)
    })
    paragraph.remove()
  })
}

function parseScoreItem(item: Element): { label: string; score: number; desc: string } | null {
  const rawText = (item.textContent || '').replace(LEADING_BULLET_PATTERN, '').trim()
  const match = rawText.match(SCORE_PATTERN)
  if (!match) return null

  const score = Number(match[1])
  const strong = item.querySelector('strong')
  const rawTitle = strong?.textContent?.trim() || ''

  let label = rawTitle
    .replace(/[（(]\s*[1-5]\s*\/\s*5(?:\s*分)?\s*[)）]/g, '')
    .replace(SCORE_PATTERN, '')
    .replace(/[：:]\s*$/, '')
    .trim()

  let desc = rawText
  if (rawTitle && desc.startsWith(rawTitle)) {
    desc = desc.slice(rawTitle.length)
  } else if (label && desc.startsWith(label)) {
    desc = desc.slice(label.length)
  }

  if (!label) {
    const split = rawText.match(/^([^：:（(]{1,12}?)(?:\s*[（(]?\s*[1-5]\s*\/\s*5(?:\s*分)?\s*[)）]?)?\s*[：:]\s*(.*)$/)
    if (split) {
      label = split[1].replace(SCORE_PATTERN, '').trim()
      desc = split[2].trim()
    }
  }

  desc = desc
    .replace(/^\s*[（(]?\s*[1-5]\s*\/\s*5(?:\s*分)?\s*[)）]?/, '')
    .replace(/^\s*[：:—–-]\s*/, '')
    .trim()

  return {
    label: label || '评分项',
    score,
    desc,
  }
}

function enhanceScores(body: Element, doc: Document) {
  splitScoreParagraphs(body, doc)
  const scoreItems = Array.from(body.querySelectorAll('li, p')).filter((item) =>
    SCORE_PATTERN.test(item.textContent || ''),
  )
  if (!scoreItems.length) return

  const grid = doc.createElement('div')
  grid.className = 'advice-score-grid'
  if (scoreItems.length === 1) grid.classList.add('advice-score-grid--single')
  else if (scoreItems.length === 2) grid.classList.add('advice-score-grid--double')

  const parentsToCleanup = new Set<Element>()
  let inserted = false

  scoreItems.forEach((item) => {
    const parsed = parseScoreItem(item)
    if (!parsed) return

    const card = doc.createElement('div')
    card.className = 'advice-score-card'

    const head = doc.createElement('div')
    head.className = 'advice-score-card__head'
    const titleEl = doc.createElement('strong')
    titleEl.className = 'advice-score-card__title'
    titleEl.textContent = parsed.label
    const valueEl = doc.createElement('span')
    valueEl.className = 'advice-score-card__value'
    valueEl.textContent = `${parsed.score}/5`
    head.append(titleEl, valueEl)

    const meter = doc.createElement('div')
    meter.className = 'advice-score-meter'
    meter.setAttribute('role', 'progressbar')
    meter.setAttribute('aria-label', `${parsed.label}评分`)
    meter.setAttribute('aria-valuenow', String(parsed.score))
    meter.setAttribute('aria-valuemin', '0')
    meter.setAttribute('aria-valuemax', '5')
    const fill = doc.createElement('span')
    fill.style.width = `${parsed.score * 20}%`
    meter.appendChild(fill)

    card.append(head, meter)
    if (parsed.desc) {
      const descEl = doc.createElement('p')
      descEl.className = 'advice-score-card__desc'
      descEl.textContent = parsed.desc
      card.appendChild(descEl)
    }

    if (!inserted) {
      const anchor = item.parentElement && item.parentElement !== body ? item.parentElement : item
      anchor.parentNode?.insertBefore(grid, anchor)
      inserted = true
    }
    grid.appendChild(card)

    const parent = item.parentElement
    item.remove()
    if (parent && parent !== body && (parent.tagName === 'UL' || parent.tagName === 'OL') && !parent.children.length) {
      parentsToCleanup.add(parent)
    }
  })

  parentsToCleanup.forEach((el) => el.remove())
}
