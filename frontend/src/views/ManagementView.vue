<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { AlertTriangle, Building2, Info, Lock, RefreshCw } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import PageHeader from '@/components/ui/PageHeader.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useAppDataStore } from '@/stores/appData'
import type { ManagementOverview, RateStat } from '@/types/api'
import { RENEWAL_STAGE_LABEL, ROLE_LABEL } from '@/utils/labels'
import { canAccessManagement } from '@/utils/permissions'
import { STUDENT_STAGES } from '@/utils/studentFilters'
import { resolveSourceLink } from '@/utils/sourceLinks'

const session = useSessionStore()
const appData = useAppDataStore()
const canAccess = computed(() => canAccessManagement(session.role))

const loading = ref(true)
const error = ref<string | null>(null)
const data = ref<ManagementOverview | null>(null)
const activeRiskTab = ref<'churn' | 'service' | 'cross'>('churn')
const campusFilter = ref('')
const studentNames = ref<Record<string, string>>({})
let loadSeq = 0

function fmtRate(stat?: RateStat): string {
  if (!stat || stat.rate == null) return '暂无样本'
  return `${Math.round(stat.rate * 100)}%（${stat.completed}/${stat.total}）`
}

function studentLabel(id: string): string {
  return studentNames.value[id] ? `${studentNames.value[id]}（${id}）` : id
}

const activeRisks = computed(() => {
  if (!data.value) return []
  const list =
    activeRiskTab.value === 'churn'
      ? data.value.churn_risks
        : activeRiskTab.value === 'service'
          ? data.value.service_gaps
          : data.value.cross_subject_hints
  return campusFilter.value ? list.filter((i) => i.campus === campusFilter.value) : list
})

async function loadOverview() {
  if (!canAccess.value) {
    data.value = null
    error.value = null
    loading.value = false
    return
  }
  const seq = ++loadSeq
  loading.value = true
  error.value = null
  try {
    if (!session.me) await session.loadMe()
    const [ov, studs] = await Promise.all([
      api.getManagementOverview(),
      appData.fetchStudents({ q: '', grade: '' }, false).catch(() => []),
    ])
    if (seq !== loadSeq) return
    data.value = ov
    const names: Record<string, string> = {}
    for (const s of studs) names[s.id] = s.name
    studentNames.value = names
  } catch (err) {
    if (seq !== loadSeq) return
    data.value = null
    error.value = err instanceof Error ? err.message : '加载运营总览失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

watch(() => session.roleVersion, loadOverview)
onMounted(loadOverview)
</script>

<template>
  <PageShell>
    <PageHeader
      title="运营与风控"
      :badge="data ? `${data.campus_comparison.length} 个校区` : undefined"
      badge-tone="neutral"
      :subtitle="data ? `当前数据范围：${data.campus_scope || '全部校区'} · 基准日 ${data.today}` : '多校区经营与教学风控看板（后端按角色与校区严格隔离）'"
    >
      <template #actions>
        <AppButton variant="secondary" size="md" :loading="loading" @click="loadOverview">
          <RefreshCw :size="15" aria-hidden="true" />
          刷新列表
        </AppButton>
      </template>
    </PageHeader>

    <section v-if="!canAccess" class="surface-card perm-card">
      <Lock :size="18" class="warn-icon" aria-hidden="true" />
      <div>
        <strong>当前身份（{{ ROLE_LABEL[session.role] }}）无权访问运营与风控总览</strong>
        <p class="text-aux">仅大老板、校区老板与教务负责人可查看，请在顶部切换身份。</p>
      </div>
    </section>

    <div v-else-if="loading" class="surface-card"><StatePanel mode="loading" title="正在汇总运营指标与风控清单…" /></div>
    <div v-else-if="error" class="surface-card"><StatePanel mode="error" title="无法加载总览" :description="error" @retry="loadOverview" /></div>

    <template v-else-if="data">
      <!-- 反唯分数声明 -->
      <section class="internal-surface notice-card">
        <Info :size="16" aria-hidden="true" />
        <span class="text-aux"><strong>评价原则：</strong>{{ data.teacher_evaluation_notice }}</span>
      </section>

      <!-- 核心 KPI -->
      <section class="kpi-grid">
        <div class="surface-card kpi-card">
          <span class="text-caption">学员状态分布</span>
          <strong class="kpi-val tabular-nums">{{ data.kpis.active_count }} 已成交 / 在读</strong>
          <span class="text-caption tabular-nums">{{ STUDENT_STAGES.filter(s => !['enrolled', 'studying'].includes(s.key)).map(s => s.label + ' ' + data!.kpis.stage_counts[s.key]).join(' · ') }}</span>
        </div>
        <div class="surface-card kpi-card">
          <span class="text-caption">教学执行率</span>
          <strong class="kpi-val tabular-nums">{{ fmtRate(data.kpis.teaching_execution) }}</strong>
          <span class="text-caption">已存课堂反馈 / 有签到到课记录</span>
        </div>
        <div class="surface-card kpi-card">
          <span class="text-caption">试卷与复测完成率</span>
          <strong class="kpi-val tabular-nums">{{ fmtRate(data.kpis.service_completion) }}</strong>
          <span class="text-caption tabular-nums">
            出勤 {{ data.kpis.attendance_rate == null ? '待记录' : `${Math.round(data.kpis.attendance_rate * 100)}%` }}
            · 作业 {{ data.kpis.homework_completion_rate == null ? '待记录' : `${Math.round(data.kpis.homework_completion_rate * 100)}%` }}
          </span>
        </div>
        <div class="surface-card kpi-card">
          <span class="text-caption">续课率（真实记录口径）</span>
          <strong class="kpi-val tabular-nums">{{ data.kpis.renewal_rate == null ? '待记录' : `${Math.round(data.kpis.renewal_rate * 100)}%` }}</strong>
          <span class="text-caption">{{ data.kpis.renewal_note }}</span>
          <div v-if="data.kpis.non_renewal_reasons?.length" class="text-caption">
            结课/未续原因：{{ data.kpis.non_renewal_reasons.join('、') }}
          </div>
        </div>
      </section>

      <!-- 剩余周期 6 级分布 + 校区对比 -->
      <div class="two-col">
        <section class="surface-card panel-card">
          <h2 class="section-title">剩余学习周期分布</h2>
          <div class="dist-grid">
            <div v-for="(cnt, tier) in data.kpis.remaining_cycle_distribution" :key="tier" class="dist-item">
              <span class="text-caption">{{ RENEWAL_STAGE_LABEL[tier] || tier }}</span>
              <strong class="tabular-nums">{{ cnt }} 份</strong>
            </div>
          </div>
          <p class="text-caption">{{ data.kpis.comparable_assessment_summary }}</p>
        </section>

        <section class="surface-card panel-card">
          <div class="panel-head">
            <h2 class="section-title inline-heading"><Building2 :size="16" aria-hidden="true" /> 多校区对比下钻</h2>
            <div class="panel-head">
              <AppButton v-if="campusFilter" variant="ghost" size="sm" @click="campusFilter = ''">
                清除筛选（{{ campusFilter }}）
              </AppButton>
              <AppBadge tone="neutral">{{ data.campus_comparison.length }} 个校区</AppBadge>
            </div>
          </div>
          <div class="table-scroll">
            <table class="data-table campus-table">
              <thead>
                <tr>
                  <th>校区</th>
                  <th>{{ STUDENT_STAGES.map(s => s.label).join('/') }}</th>
                  <th class="col-exec">执行率</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="c in data.campus_comparison.filter(row => row.campus !== '全部校区')"
                  :key="c.campus"
                  class="campus-row"
                  :class="{ 'is-selected': campusFilter === c.campus }"
                  tabindex="0"
                  role="button"
                  @click="campusFilter = campusFilter === c.campus ? '' : c.campus"
                  @keydown.enter.prevent="campusFilter = campusFilter === c.campus ? '' : c.campus"
                >
                  <td><strong>{{ c.campus }}</strong></td>
                  <td class="tabular-nums">{{ STUDENT_STAGES.map(s => c.kpis.stage_counts[s.key]).join(' / ') }}</td>
                  <td class="tabular-nums col-exec">{{ fmtRate(c.kpis.teaching_execution) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <!-- 主动风控清单 -->
      <section class="surface-card panel-card">
        <div class="panel-head">
          <h2 class="section-title inline-heading">
            <AlertTriangle :size="16" class="danger-icon" aria-hidden="true" /> 主动风控预警
            <AppBadge v-if="campusFilter" tone="primary">{{ campusFilter }}</AppBadge>
          </h2>
          <AppTabs
            v-model="activeRiskTab"
            variant="segmented"
            aria-label="风控类型切换"
            :items="[
              { key: 'churn', label: '流失风险', count: data.churn_risks.length },
              { key: 'service', label: '教学服务缺失', count: data.service_gaps.length },
              { key: 'cross', label: '跨学科提示', count: data.cross_subject_hints.length },
            ]"
          />
        </div>

        <p v-if="activeRiskTab === 'churn'" class="text-caption">{{ data.churn_review_notice }}</p>

        <StatePanel
          v-if="activeRisks.length === 0"
          mode="empty"
          title="当前筛选暂无预警"
          description="当前校区或风险类型下暂无待介入记录。"
        />
        <div v-else class="risk-list">
          <article
            v-for="(item, idx) in activeRisks"
            :key="`${item.student_id}-${idx}`"
            class="risk-item"
          >
            <div class="risk-item__top">
              <RouterLink :to="`/students/${encodeURIComponent(item.student_id)}`" class="tabular-nums">
                <strong>{{ studentLabel(item.student_id) }}</strong>
              </RouterLink>
              <div class="source-chips">
                <AppBadge tone="neutral">{{ item.campus }}</AppBadge>
              </div>
            </div>
            <p class="text-aux">{{ item.reason }}</p>
            <div v-if="item.source_ids.length" class="source-chips">
              <span class="text-caption">来源：</span>
              <RouterLink
                v-for="sid in item.source_ids"
                :key="sid"
                :to="resolveSourceLink({ studentId: item.student_id, sourceId: sid })?.to || `/students/${encodeURIComponent(item.student_id)}`"
                class="source-chip tabular-nums"
              >
                {{ sid }}
              </RouterLink>
            </div>
          </article>
        </div>
      </section>

    </template>
  </PageShell>
</template>

<style src="@/styles/modules/management.css" scoped></style>
