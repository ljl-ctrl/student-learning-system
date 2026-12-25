import type { MeetingRecord, ParentMeetingGoal, ParentMeetingRecord } from '@/types/api'

export function meetingGoalLabel(goal: ParentMeetingGoal): string {
  if (goal === 'routine_care') return '日常维系'
  if (goal === 'post_exam_recovery') return '考后止损'
  return '续费铺垫'
}

export function formatParentReportMarkdown(
  report: ParentMeetingRecord,
  studentName: string,
  studentId: string,
  reportPeriod: string,
): string {
  const parent = report.parent_report
  const displayName = studentName || studentId
  const grade = report.request.student_grade || '学段未记录'
  const lines: string[] = [
    `# ${displayName} · ${report.subject}阶段学情诊断与提分规划书`,
    '',
    `- **复盘周期**：${reportPeriod || `${report.source_summary.period_start} 至 ${report.source_summary.period_end}`}`,
    `- **学生年级**：${grade} · ${report.subject}`,
    `- **报告日期**：${report.meeting_date}`,
  ]

  const metaParts: string[] = []
  if (parent.exam_score !== null && parent.exam_score !== undefined && parent.full_score) {
    metaParts.push(`最近已选成绩 ${parent.exam_score} / ${parent.full_score} 分`)
  }
  if (parent.lesson_count != null) {
    metaParts.push(`专项课堂 ${parent.lesson_count} 次`)
  }
  if (parent.completed_sessions != null && parent.planned_sessions != null) {
    metaParts.push(`计划进度 ${parent.completed_sessions} / ${parent.planned_sessions} 课次`)
  }
  if (metaParts.length) {
    lines.push(`- **阶段概览**：${metaParts.join(' · ')}`)
  }

  if (parent.stage_summary) {
    lines.push('', '## 阶段总评', '', `> ${parent.stage_summary}`)
  }

  const overviewItems: string[] = []
  if (parent.score_interpretation) overviewItems.push(`- **成绩解读**：${parent.score_interpretation}`)
  if (parent.progress) overviewItems.push(`- **学习过程**：${parent.progress}`)
  if (parent.exam_summary) overviewItems.push(`- **考试表现**：${parent.exam_summary}`)
  if (parent.attendance_summary) overviewItems.push(`- **出勤情况**：${parent.attendance_summary}`)
  if (parent.focus_topics.length) overviewItems.push(`- **本阶段聚焦专题**：${parent.focus_topics.join('、')}`)
  if (overviewItems.length) {
    lines.push('', '## 一、当前学情与阶段概览', '', ...overviewItems)
  }

  if (parent.topic_mastery.length) {
    lines.push(
      '',
      '## 二、核心专题掌握度',
      '',
      '| 专题 | 题型定位 | 当前状态 | 掌握度 | 家长说明 |',
      '| --- | --- | --- | --- | --- |',
      ...parent.topic_mastery.map(
        (item) => `| ${item.topic} | ${item.role} | ${item.status} | ${item.level}/5 | ${item.parent_explanation.replace(/\|/g, '\\|')} |`,
      ),
    )
  }

  const progressLines: string[] = []
  if (parent.progress_evidence.length) {
    for (const item of parent.progress_evidence) {
      const datePrefix = item.date ? `${item.date} · ` : ''
      progressLines.push(`- **${datePrefix}${item.title}**：${item.evidence}（价值：${item.learning_value}）`)
    }
  } else if (parent.highlights.length) {
    for (const item of parent.highlights) {
      progressLines.push(`- ${item}`)
    }
  }
  if (parent.latest_progress) {
    progressLines.push(`- **最新进展**：${parent.latest_progress}`)
  }
  if (parent.baseline_comparison) {
    progressLines.push(`- **入班前后对比**：${parent.baseline_comparison}`)
  }
  if (parent.prior_review) {
    progressLines.push(`- **上次约定复盘**：${parent.prior_review}`)
  }
  if (progressLines.length) {
    lines.push('', '## 三、本阶段已拿稳的进步证据', '', ...progressLines)
  }

  if (parent.classroom_moments.length) {
    lines.push(
      '',
      '### 课堂亮点瞬间',
      '',
      ...parent.classroom_moments.map((moment) => `- ${moment}`),
    )
  }

  const coordLines: string[] = []
  if (parent.challenge) coordLines.push(`- **机构课堂重点突破**：${parent.challenge}`)
  if (parent.habit_focus) coordLines.push(`- **学习习惯关注**：${parent.habit_focus}`)
  if (parent.family_actions.length) {
    coordLines.push('', '### 家长轻配合清单', '')
    parent.family_actions.forEach((action, index) => {
      coordLines.push(`${index + 1}. ${action}`)
    })
  }
  if (coordLines.length) {
    lines.push('', '## 四、当前卡点与家校协同', '', ...coordLines)
  }

  if (parent.roadmap.length) {
    lines.push('', '## 五、下阶段三步提分规划', '')
    parent.roadmap.forEach((node, index) => {
      lines.push(`### Step ${index + 1}：${node.title}`)
      if (node.focus_items.length) {
        lines.push(`- **主攻 / 巩固内容**：${node.focus_items.join('、')}`)
      }
      if (node.detail) {
        lines.push(`- **阶段说明**：${node.detail}`)
      }
      if (node.training_action) {
        lines.push(`- **训练动作**：${node.training_action}`)
      }
      if (node.stage_goal) {
        lines.push(`- **阶段目标**：${node.stage_goal}`)
      }
      lines.push('')
    })
  }

  if (parent.parent_message) {
    lines.push('## 给家长的话', '', `> ${parent.parent_message}`, '', `*教研与学管服务团队 · ${report.meeting_date}*`)
  }

  return lines.join('\n').trim()
}

export function formatTeacherBriefMarkdown(
  report: ParentMeetingRecord,
  studentName: string,
  studentId: string,
): string {
  const brief = report.teacher_brief
  const displayName = studentName || studentId
  const lines: string[] = [
    `# ${displayName} · ${report.subject}家长会内部控场内参`,
    '',
    '> **内部资料 · 仅限班主任与教研查看，请勿当面展示或转发给家长**',
    '',
    `- **会议日期**：${report.meeting_date}`,
    `- **会议目的**：${meetingGoalLabel(report.meeting_goal)}`,
    `- **报告科目**：${report.subject}`,
  ]

  if (brief.strategy || brief.strategy_title) {
    lines.push('', `## 一、${brief.strategy_title || '本场策略定调'}`, '')
    if (brief.strategy) lines.push(brief.strategy)
    if (brief.taboo_phrases.length) {
      lines.push('', '**禁句提醒：**')
      brief.taboo_phrases.forEach((phrase) => lines.push(`- ${phrase}`))
    }
  }

  lines.push('', '## 二、会前核查待办', '')
  if (brief.check_items.length) {
    brief.check_items.forEach((item) => lines.push(`- [ ] ${item}`))
  } else {
    lines.push('本场没有待核查的缺失记录。')
  }

  if (report.request.internal_note) {
    lines.push('', '## 三、班主任内部备注', '', `> ${report.request.internal_note}`)
  }

  const opsLines: string[] = []
  if (brief.package_overview) opsLines.push(`- **课包概况**：${brief.package_overview}`)
  if (brief.warning_radar.length) {
    opsLines.push('- **预警雷达**：')
    brief.warning_radar.forEach((item) => opsLines.push(`  - ${item}`))
  }
  if (brief.initial_parent_concerns.length) {
    opsLines.push('- **入学时家长关注点**：')
    brief.initial_parent_concerns.forEach((item) => opsLines.push(`  - ${item}`))
  }
  if (brief.renewal_followups.length) {
    opsLines.push('- **历史续课跟进**：')
    brief.renewal_followups.forEach((item) => opsLines.push(`  - ${item}`))
  }
  if (opsLines.length) {
    lines.push('', '## 内部档案与课包参考', '', ...opsLines)
  }

  if (brief.translations.length) {
    lines.push('', '## 短板的高情商表达', '')
    brief.translations.forEach((item, index) => {
      lines.push(`${index + 1}. **${item.learning_issue}**  \n   建议表达：${item.parent_facing_phrase}`)
    })
  }

  if (brief.conversation_script.length) {
    lines.push('', '## 15 分钟控场沟通剧本', '')
    brief.conversation_script.forEach((step, index) => {
      const duration = step.duration_minutes ? `（约 ${step.duration_minutes} 分钟）` : ''
      lines.push(`### ${String(index + 1).padStart(2, '0')} · ${step.title}${duration}`, '', `> ${step.dialogue}`, '')
    })
  }

  if (brief.objections.length) {
    lines.push('## 高频异议拆弹卡', '')
    brief.objections.forEach((item, index) => {
      lines.push(`### Q${index + 1}：${item.question}`, '', item.response, '')
    })
  }

  return lines.join('\n').trim()
}

export function formatLegacyMeetingMarkdown(meeting: MeetingRecord): string {
  const briefing = meeting.briefing
  const lines: string[] = []
  if (!briefing) return ''

  lines.push(`### 既有家长会历史报告（${meeting.meeting_date}）`, '')
  if (briefing.baseline_comparison) {
    lines.push('**基线对比**', '', briefing.baseline_comparison, '')
  }
  if (briefing.habit_changes) {
    lines.push('**习惯变化**', '', briefing.habit_changes, '')
  }
  const safeSuggestions = (briefing.suggestions ?? []).filter((item) => !item.includes('承诺'))
  if (safeSuggestions.length) {
    lines.push('**沟通与教学建议**', '', ...safeSuggestions.map((item) => `- ${item}`), '')
  }
  if (briefing.recent_performance?.length) {
    lines.push('**近期课堂记录**', '')
    briefing.recent_performance.slice(0, 6).forEach((item) => {
      const detail = item.performance ? `：${item.performance}` : ''
      lines.push(`- ${item.occurred_on} · ${item.subject} · ${item.topic}${detail}`)
    })
    lines.push('')
  }
  if (briefing.exam_changes?.scores?.length) {
    lines.push('**考试成绩**', '')
    briefing.exam_changes.scores.forEach((item) => {
      const full = item.full_score != null ? ` / ${item.full_score}` : ''
      lines.push(`- ${item.exam_date} · ${item.title}（${item.subject}）：${item.score}${full} 分`)
    })
    lines.push('')
  }
  const safeQuestions = (briefing.predicted_questions ?? []).filter(
    (item) => item.question && !item.question.includes('承诺'),
  )
  if (safeQuestions.length) {
    lines.push('**可能关注的问题**', '')
    safeQuestions.forEach((item, index) => {
      const answer = item.reference_answer ? `\n  参考回复：${item.reference_answer}` : ''
      lines.push(`${index + 1}. **${item.question}**${answer}`)
    })
  }
  return lines.join('\n').trim()
}

export function downloadMarkdownFile(filename: string, content: string): void {
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
