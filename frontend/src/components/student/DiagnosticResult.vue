<script setup lang="ts">
import { computed } from 'vue'
import type { DiagnosisAgentOutput, DiagnosticReportView } from '@/types/api'

const props = defineProps<{ result: DiagnosisAgentOutput; report?: DiagnosticReportView }>()
const details = computed(() => props.report?.report_details)
const axes = [
  '学习态度与钻研',
  '计划性与执行力',
  '归因方式与抗挫折',
  '记忆策略与效率',
  '创造力与任务执行',
  '课堂参与与求知',
  '团队协作与沟通',
  '学习环境偏好',
]
const colors: Record<string, string> = { red: '红', yellow: '黄', blue: '蓝', green: '绿' }

function coordinate(index: number, value: number) {
  const angle = (index * Math.PI) / 4 - Math.PI / 2
  return [180 + 21 * value * Math.cos(angle), 150 + 21 * value * Math.sin(angle)]
}

function polygon(values: number[]) {
  return values.map((value, index) => coordinate(index, value).join(',')).join(' ')
}

const radarValues = computed(() => axes.map((axis) => Number(props.report?.radar_scores?.[axis] ?? 0)))
const hasRadar = computed(() => Object.keys(props.report?.radar_scores || {}).length > 0)
const radarPoints = computed(() => polygon(radarValues.value))
const labelPositions = [
  { x: 180, y: 24, anchor: 'middle' },
  { x: 266, y: 66, anchor: 'start' },
  { x: 296, y: 154, anchor: 'start' },
  { x: 266, y: 236, anchor: 'start' },
  { x: 180, y: 278, anchor: 'middle' },
  { x: 94, y: 236, anchor: 'end' },
  { x: 64, y: 154, anchor: 'end' },
  { x: 94, y: 66, anchor: 'end' },
]

function toneClass(tone?: string) {
  if (tone === 'green') return 'b-green'
  if (tone === 'amber') return 'b-amber'
  if (tone === 'red') return 'b-red'
  return 'b-blue'
}
</script>

<template>
  <div class="v3-doc">
    <!-- 模块 1：封面与画像 -->
    <section id="module-1" class="cover-card">
      <h3>1. 封面与画像</h3>
      <span class="persona-badge">{{ result.module1_cover.persona_tag }}</span>
      <h4 class="cover-title">{{ result.module1_cover.report_title }}</h4>
      <div class="meta-grid">
        <div class="meta-item"><span class="k">学生姓名</span><strong class="v">{{ details?.profile.name || '—' }}</strong></div>
        <div class="meta-item"><span class="k">年级 / 学校</span><strong class="v">{{ details?.profile.grade || '—' }} · {{ details?.profile.school || '—' }}</strong></div>
        <div class="meta-item"><span class="k">诊断科目</span><strong class="v">{{ report?.subject_labels.join('、') || '—' }}</strong></div>
        <div class="meta-item"><span class="k">报告日期</span><strong class="v">{{ report?.created_at?.slice(0, 10) || '—' }}</strong></div>
        <div class="meta-item"><span class="k">家长核心诉求</span><strong class="v">{{ details?.profile.core_needs || '结合沟通记录诊断' }}</strong></div>
        <div class="meta-item"><span class="k">模板版本</span><strong class="v">v3 完整 7 模块</strong></div>
      </div>
      <p class="cover-desc"><strong>标签解读：</strong>{{ result.module1_cover.tag_interpretation }}</p>
      <div class="info-box ib-amber"><strong>数据与试卷口径说明：</strong>{{ result.module1_cover.data_scope_note }}</div>
    </section>

    <hr class="mod-sep" />

    <!-- 模块 2：整体概览 -->
    <section id="module-2">
      <h3 class="mod-title">模块 2 ｜ 整体概览</h3>
      <div class="two-col">
        <div class="ov-card warm">
          <h4>学科一句话诊断</h4>
          <div v-for="(item, idx) in result.module2_overview.subject_diagnoses" :key="idx" class="ov-item">
            <p><strong>{{ item.subject }}：</strong>{{ item.headline }}</p>
            <p>{{ item.detail }}</p>
          </div>
        </div>
        <div class="ov-card red-top">
          <h4>{{ result.module2_overview.core_problem_title }}</h4>
          <p>{{ result.module2_overview.core_problem_summary }}</p>
        </div>
      </div>
    </section>

    <hr class="mod-sep" />

    <!-- 模块 3：试卷总评 -->
    <section v-if="result.module3_paper_summary" id="module-3">
      <h3 class="mod-title">模块 3 ｜ 试卷总评（{{ result.module3_paper_summary.paper_title }}）</h3>
      <div class="paper-grid">
        <div class="paper-stat"><div class="k">总分值与时长</div><div class="v">{{ result.module3_paper_summary.total_score_label }}</div><div class="s">{{ result.module3_paper_summary.duration_label }}</div></div>
        <div class="paper-stat"><div class="k">题目数量</div><div class="v">{{ result.module3_paper_summary.question_count_label }}</div><div class="s">{{ result.module3_paper_summary.question_breakdown }}</div></div>
        <div class="paper-stat"><div class="k">难度系数（1.0–5.0）</div><div class="v">{{ result.module3_paper_summary.difficulty_score?.toFixed(1) }} {{ result.module3_paper_summary.difficulty_label }}</div><div class="s">{{ result.module3_paper_summary.ratio_note }}</div></div>
        <div class="paper-stat"><div class="k">区分度评价</div><div class="v">{{ result.module3_paper_summary.discrimination_label }}</div><div class="s">{{ result.module3_paper_summary.discrimination_note }}</div></div>
      </div>
      <table>
        <thead><tr><th>题型</th><th>题量与分值</th><th>占比</th><th>覆盖核心模块与命题特点</th></tr></thead>
        <tbody>
          <tr v-for="(row, i) in result.module3_paper_summary.question_types" :key="i">
            <td><strong>{{ row.type_name }}</strong></td>
            <td>{{ row.count_and_score }}</td>
            <td>{{ row.ratio_pct.toFixed(1) }}%</td>
            <td>{{ row.modules_and_features }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <hr v-if="result.module3_paper_summary" class="mod-sep" />

    <!-- 模块 4：学科深度诊断 -->
    <section id="module-4">
      <h3 class="mod-title">模块 4 ｜ 学科深度诊断</h3>
      <div v-for="(subj, sIdx) in result.module4_subject_diagnosis.subjects" :key="sIdx" class="subject-block">
        <h4 class="sec-title">{{ subj.subject }}</h4>
        <table>
          <thead><tr><th>学习习惯</th><th>当前状态</th><th>对成绩的具体影响</th></tr></thead>
          <tbody>
            <tr v-for="(h, hi) in subj.habits" :key="hi">
              <td><strong>{{ h.habit }}</strong></td>
              <td><span class="badge" :class="toneClass(h.tone)">{{ h.status }}</span></td>
              <td>{{ h.impact }}</td>
            </tr>
          </tbody>
        </table>

        <div class="kp-box">
          <div v-if="subj.knowledge_points.good.length" class="kp-group">
            <div class="kp-label good">✅ 掌握较好（{{ subj.knowledge_points.good.length }} 项）· {{ subj.knowledge_points.good_note }}</div>
            <div class="kp-tags"><span v-for="kp in subj.knowledge_points.good" :key="kp" class="kp-tag kt-good">{{ kp }}</span></div>
          </div>
          <div v-if="subj.knowledge_points.mid.length" class="kp-group">
            <div class="kp-label mid">⚠️ 掌握一般（{{ subj.knowledge_points.mid.length }} 项）· {{ subj.knowledge_points.mid_note }}</div>
            <div class="kp-tags"><span v-for="kp in subj.knowledge_points.mid" :key="kp" class="kp-tag kt-mid">{{ kp }}</span></div>
          </div>
          <div v-if="subj.knowledge_points.bad.length" class="kp-group">
            <div class="kp-label bad">❌ 掌握不理想（{{ subj.knowledge_points.bad.length }} 项）· {{ subj.knowledge_points.bad_note }}</div>
            <div class="kp-tags"><span v-for="kp in subj.knowledge_points.bad" :key="kp" class="kp-tag kt-bad">{{ kp }}</span></div>
          </div>
          <div v-if="subj.knowledge_points.not_learned.length" class="kp-group">
            <div class="kp-label none">未学到（{{ subj.knowledge_points.not_learned.length }} 项）</div>
            <div class="kp-tags"><span v-for="kp in subj.knowledge_points.not_learned" :key="kp" class="kp-tag kt-none">{{ kp }}</span></div>
          </div>
        </div>
        <div class="info-box ib-purple"><strong>💡 亮点发现：</strong>{{ subj.highlight_finding }}</div>

        <div v-if="hasRadar" class="radar-section">
          <svg viewBox="-80 0 520 310" class="radar-svg" role="img" aria-label="八维性格与学习力雷达图">
            <polygon v-for="tick in 5" :key="tick" :points="polygon(axes.map(() => tick))" fill="none" stroke="#e2e8f0" stroke-width="1" />
            <line v-for="(axis, i) in axes" :key="'l-' + axis" x1="180" y1="150" :x2="coordinate(i, 5)[0]" :y2="coordinate(i, 5)[1]" stroke="#e2e8f0" />
            <polygon :points="radarPoints" fill="rgba(255, 102, 0, 0.18)" stroke="#FF6600" stroke-width="2.2" />
            <circle v-for="(val, i) in radarValues" :key="'c-' + i" :cx="coordinate(i, val)[0]" :cy="coordinate(i, val)[1]" r="3.5" fill="#FF6600" stroke="#fff" stroke-width="1.2" />
            <text
              v-for="(axis, i) in axes"
              :key="'t-' + axis"
              :x="labelPositions[i].x"
              :y="labelPositions[i].y"
              :text-anchor="labelPositions[i].anchor"
              font-size="11.5"
              fill="#334155"
              font-weight="600"
            >{{ axis }} {{ radarValues[i].toFixed(1) }}</text>
          </svg>
          <div class="dim-grid">
            <div v-for="(axis, i) in axes" :key="'d-' + axis" class="dim-card">
              <span>{{ axis }}</span><strong>{{ radarValues[i].toFixed(1) }}</strong>
            </div>
            <div v-if="Object.keys(report?.personality_counts || {}).length" class="dim-card dim-card--full">
              <span>四色统计</span>
              <strong><span v-for="(count, color) in report?.personality_counts" :key="color">{{ colors[color] || color }}{{ count }} </span></strong>
            </div>
          </div>
        </div>

        <table v-if="subj.personality_cross_analysis.length">
          <thead><tr><th>性格特质</th><th>对应的学习行为</th><th>数据印证</th></tr></thead>
          <tbody>
            <tr v-for="(row, ri) in subj.personality_cross_analysis" :key="ri">
              <td><strong>{{ row.trait }}</strong><br /><span class="sub-note">{{ row.evidence_items.join('、') }}</span></td>
              <td>{{ row.learning_behavior }}</td>
              <td>{{ row.strength_or_issue }}</td>
            </tr>
            <tr>
              <td><strong>综合关联</strong></td>
              <td colspan="2">{{ subj.overall_link }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <hr class="mod-sep" />

    <!-- 模块 5：试卷深度分析 -->
    <section id="module-5">
      <h3 class="mod-title">模块 5 ｜ 深度分析 · {{ result.module5_deep_analysis.section_subtitle }}</h3>
      <div v-for="(card, ci) in result.module5_deep_analysis.weak_cards" :key="ci" class="weak-card">
        <div class="weak-head">
          <strong>{{ card.index_label }} {{ card.title }}</strong>
          <div>
            <span class="badge" :class="toneClass(card.freq_tone)">{{ card.freq_tag }}</span>
            <span class="badge" :class="toneClass(card.bias_tone)">{{ card.bias_tag }}</span>
          </div>
        </div>
        <p><strong>考查内容：</strong>{{ card.tested_content }}</p>
        <p><strong>学生问题：</strong>{{ card.student_issue }}</p>
        <p><strong>核心归因：</strong>{{ card.core_attribution }}</p>
      </div>
      <div class="info-box ib-blue"><strong>🔑 自评偏差分析：</strong>{{ result.module5_deep_analysis.bias_summary }}</div>
    </section>

    <hr class="mod-sep" />

    <!-- 模块 6：交叉验证与核心归因 -->
    <section id="module-6">
      <h3 class="mod-title">模块 6 ｜ 交叉验证与核心归因</h3>
      <table>
        <thead><tr><th>交叉维度</th><th>验证内容</th><th>结论</th></tr></thead>
        <tbody>
          <tr v-for="(check, i) in result.module6_cross_validation.cross_checks" :key="i">
            <td><strong>{{ check.dimension }}</strong></td>
            <td>{{ check.finding }}</td>
            <td><span class="badge" :class="toneClass(check.tone)">{{ check.status_tag }}</span></td>
          </tr>
        </tbody>
      </table>
      <div class="info-box ib-amber"><strong>偏差说明：</strong>{{ result.module6_cross_validation.bias_note }}</div>
      <div class="info-box ib-orange">
        <p><strong>🔑 核心归因：{{ result.module6_cross_validation.core_attribution_formula }}</strong></p>
        <p><strong>具体分析：</strong>{{ result.module6_cross_validation.core_attribution_analysis }}</p>
        <p><strong>纠正路径：</strong>{{ result.module6_cross_validation.correction_path }}</p>
      </div>
    </section>

    <hr class="mod-sep" />

    <!-- 模块 7：个性化提升方案 -->
    <section id="module-7">
      <h3 class="mod-title">模块 7 ｜ 个性化提升方案（{{ result.module7_improvement_plan.route_subtitle }}）</h3>
      <h4 class="sec-title">7.1 水平判断与提分策略表</h4>
      <table>
        <thead><tr><th>提分类型</th><th>主攻板块</th><th>当前得分率</th><th>目标得分率</th><th>差距/难度</th><th>核心提分策略</th></tr></thead>
        <tbody>
          <tr v-for="(row, i) in result.module7_improvement_plan.strategies" :key="i">
            <td><span class="badge" :class="toneClass(row.tone)">{{ row.plan_type }}</span><br /><span class="sub-note">{{ row.timeline }}</span></td>
            <td>{{ row.focus_area }}</td>
            <td>{{ row.current_rate }}</td>
            <td>{{ row.target_rate }}</td>
            <td>{{ row.gap_and_difficulty }}</td>
            <td>{{ row.strategy }}</td>
          </tr>
        </tbody>
      </table>

      <h4 class="sec-title">7.2 课型推荐与组合逻辑（四象限）</h4>
      <div class="quad-grid">
        <div v-for="q in result.module7_improvement_plan.quadrants" :key="q.key" class="quad" :class="{ hit: q.hit }">
          <h4>📌 {{ q.title }}（{{ q.subtitle }}）</h4>
          <p>{{ q.description }}</p>
        </div>
      </div>

      <h4 class="sec-title">7.3 课程组合推荐</h4>
      <div class="info-box ib-green">
        <strong>{{ result.module7_improvement_plan.course_combo_title }}</strong>
        <p>{{ result.module7_improvement_plan.course_combo_detail }}</p>
      </div>

      <h4 class="sec-title">7.4 行为修正方案</h4>
      <table>
        <thead><tr><th>待修正项</th><th>具体动作</th><th>频率</th><th>预期效果</th><th>三方分工</th></tr></thead>
        <tbody>
          <tr v-for="(row, i) in result.module7_improvement_plan.behavior_corrections" :key="i">
            <td><strong>{{ row.item }}</strong></td>
            <td>{{ row.action }}</td>
            <td>{{ row.frequency }}</td>
            <td>{{ row.expected_effect }}</td>
            <td>{{ row.three_party_split }}</td>
          </tr>
        </tbody>
      </table>

      <h4 class="sec-title">7.5 家长 · 学生 · 机构三方配合方案</h4>
      <div class="tri-grid">
        <div class="tri-card"><h4>家长配合</h4><ul><li v-for="a in result.module7_improvement_plan.parent_actions" :key="a">{{ a }}</li></ul></div>
        <div class="tri-card"><h4>学生执行</h4><ul><li v-for="a in result.module7_improvement_plan.student_actions" :key="a">{{ a }}</li></ul></div>
        <div class="tri-card"><h4>机构输出</h4><ul><li v-for="a in result.module7_improvement_plan.org_actions" :key="a">{{ a }}</li></ul></div>
      </div>

      <h4 class="sec-title">7.6 预期效果（按方案执行 3 个月）</h4>
      <div class="info-box ib-purple">
        <p v-for="(out, i) in result.module7_improvement_plan.expected_outcomes" :key="i"><strong>🔵 {{ out.subject }}：{{ out.score_shift }}</strong>（{{ out.path }}）</p>
        <p><strong>🏆 信心建立：</strong>{{ result.module7_improvement_plan.confidence_note }}</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.v3-doc { color: #1B2A41; display: flex; flex-direction: column; gap: 14px; font-size: 13.5px; line-height: 1.72; }
.cover-card { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 16px; padding: 20px; }
.cover-card h3 { display: none; }
.persona-badge { display: inline-block; padding: 3px 12px; border-radius: 999px; background: #FF6600; color: #fff; font-weight: 700; font-size: 12.5px; margin-bottom: 6px; }
.cover-title { margin: 0 0 12px; font-size: 19px; color: #1B2A41; }
.meta-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 12px; }
.meta-item { background: #fff; border: 1px solid #f1e6dc; border-radius: 10px; padding: 8px 10px; display: flex; flex-direction: column; }
.meta-item .k { font-size: 11px; color: #64748b; }
.meta-item .v { font-size: 13px; color: #1B2A41; }
.cover-desc { background: #fff; border: 1px solid #f1e6dc; border-radius: 10px; padding: 10px 12px; margin: 0; }
.mod-sep { border: none; border-top: 1px dashed #cbd5e1; margin: 8px 0; }
.mod-title { margin: 0 0 10px; font-size: 16px; color: #c2410c; padding-left: 10px; border-left: 5px solid #FF6600; }
.sec-title { margin: 14px 0 8px; font-size: 14px; color: #1B2A41; }
.two-col, .quad-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.tri-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.paper-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 10px; }
.paper-stat { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 10px; padding: 10px; }
.paper-stat .k { font-size: 11px; color: #9a3412; }
.paper-stat .v { font-size: 16px; font-weight: 800; color: #1B2A41; }
.paper-stat .s { font-size: 11.5px; color: #475569; }
.ov-card, .weak-card, .tri-card, .kp-box { border: 1px solid #E6E2DA; border-radius: 12px; padding: 12px 14px; background: #fff; }
.ov-card.warm { background: #fffbf7; border-color: #fed7aa; }
.ov-card.red-top h4 { color: #b91c1c; }
.ov-card h4, .tri-card h4 { margin: 0 0 6px; color: #c2410c; font-size: 13.5px; }
.ov-item p { margin: 4px 0; }
.info-box { border-radius: 10px; padding: 10px 14px; margin: 10px 0; font-size: 13px; }
.info-box p { margin: 4px 0; }
.ib-amber { background: #fffbeb; border-left: 4px solid #f59e0b; color: #78350f; }
.ib-blue { background: #eff6ff; border-left: 4px solid #2563eb; color: #1e3a8a; }
.ib-purple { background: #f5f3ff; border-left: 4px solid #7c3aed; color: #4c1d95; }
.ib-green { background: #ecfdf5; border-left: 4px solid #10b981; color: #065f46; }
.ib-orange { background: #fff7ed; border-left: 4px solid #FF6600; color: #7c2d12; }
table { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 12.5px; }
th, td { border: 1px solid #E6E2DA; padding: 7px 9px; text-align: left; vertical-align: top; }
th { background: #F6F4EF; }
.badge { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11.5px; font-weight: 600; margin-left: 4px; }
.b-green { background: #dcfce7; color: #166534; }
.b-amber { background: #fef3c7; color: #92400e; }
.b-red { background: #fee2e2; color: #991b1b; }
.b-blue { background: #dbeafe; color: #1e40af; }
.kp-group { margin-bottom: 10px; }
.kp-group:last-child { margin-bottom: 0; }
.kp-label { font-weight: 700; font-size: 12.5px; margin-bottom: 5px; }
.kp-label.good { color: #065f46; }
.kp-label.mid { color: #92400e; }
.kp-label.bad { color: #991b1b; }
.kp-label.none { color: #475569; }
.kp-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.kp-tag { padding: 2px 9px; border-radius: 999px; font-size: 12px; }
.kt-good { background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }
.kt-mid { background: #fffbeb; color: #92400e; border: 1px solid #fde68a; }
.kt-bad { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; font-weight: 600; }
.kt-none { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
.radar-section { display: grid; grid-template-columns: 360px 1fr; gap: 14px; align-items: center; margin: 12px 0; }
.radar-svg { width: 100%; max-width: 380px; height: auto; display: block; margin: 0 auto; }
.dim-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.dim-card { display: flex; justify-content: space-between; padding: 6px 10px; border-radius: 8px; background: #f8fafc; border: 1px solid #e2e8f0; font-size: 12px; }
.dim-card strong { color: #c2410c; }
.dim-card--full { grid-column: 1 / -1; }
.weak-head { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 6px; padding-bottom: 6px; margin-bottom: 6px; border-bottom: 1px dashed #e2e8f0; }
.weak-card p { margin: 4px 0; }
.quad { border: 1px solid #e2e8f0; border-radius: 10px; padding: 10px 12px; background: #f8fafc; }
.quad.hit { background: #fff7ed; border: 1.5px solid #FF6600; }
.quad h4 { margin: 0 0 4px; font-size: 13px; color: #1B2A41; }
.quad.hit h4 { color: #c2410c; }
.quad p { margin: 0; font-size: 12.5px; color: #475569; }
.tri-card ul { margin: 0; padding-left: 16px; }
.sub-note { font-size: 11.5px; color: #64748b; }
@media (max-width: 760px) {
  .meta-grid, .two-col, .paper-grid, .quad-grid, .tri-grid, .radar-section { grid-template-columns: 1fr; }
}
</style>
