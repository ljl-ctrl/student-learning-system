<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CheckCircle2, Lock, Printer, RefreshCw } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type { RenewalListResponse, RenewalMaterialsResponse, RenewalStage } from '@/types/api'

import { canAccessRenewals } from '@/utils/permissions'
import { ROLE_LABEL } from '@/utils/labels'

const router = useRouter()
const route = useRoute()
const session = useSessionStore()
const toast = useToastStore()

const canAccess = computed(() => canAccessRenewals(session.role))
const loading = ref(true)
const error = ref<string | null>(null)
const data = ref<RenewalListResponse | null>(null)
const stageFilter = ref<string>('')

const drawerOpen = ref(false)
const matLoading = ref(false)
const materials = ref<RenewalMaterialsResponse | null>(null)
let listSeq = 0
let matSeq = 0

const filteredItems = computed(() =>
  (data.value?.items ?? []).filter((item) => !stageFilter.value || item.stage === stageFilter.value),
)

const activeStudentName = computed(() => {
  if (!materials.value) return ''
  return (
    data.value?.items.find((item) => item.student_id === materials.value?.student_id)?.student_name ||
    materials.value.student_id
  )
})

function stageTone(stage: RenewalStage): 'danger' | 'warning' | 'primary' | 'success' | 'neutral' {
  if (stage === 'urgent_followup' || stage === 'closure_review') return 'danger'
  if (stage === 'communicate' || stage === 'prepare_plan') return 'warning'
  if (stage === 'prepare_results') return 'primary'
  return 'success'
}

async function loadRenewals() {
  if (!canAccess.value) {
    data.value = null
    error.value = null
    loading.value = false
    return
  }
  const seq = ++listSeq
  loading.value = true
  error.value = null
  try {
    if (!session.me) await session.loadMe()
    const res = await api.getRenewals()
    if (seq !== listSeq) return
    data.value = res
  } catch (err) {
    if (seq !== listSeq) return
    data.value = null
    error.value = err instanceof Error ? err.message : '无权访问续课列表或加载失败'
  } finally {
    if (seq === listSeq) loading.value = false
  }
}

async function openMaterials(studentId: string) {
  const seq = ++matSeq
  drawerOpen.value = true
  matLoading.value = true
  materials.value = null
  try {
    const res = await api.getRenewalMaterials(studentId)
    if (seq !== matSeq) return
    materials.value = res
  } catch (err) {
    if (seq !== matSeq) return
    toast.danger(err instanceof Error ? err.message : '生成续课材料失败')
    drawerOpen.value = false
  } finally {
    if (seq === matSeq) matLoading.value = false
  }
}

function handlePrint() {
  window.print()
}

function closeMaterials() {
  matSeq++
  drawerOpen.value = false
  materials.value = null
  if (route.query.student) router.replace({ path: '/renewals' })
}

function loadPage() {
  matSeq++
  listSeq++
  drawerOpen.value = false
  materials.value = null
  loadRenewals()
  const id = route.query.student
  if (canAccess.value && typeof id === 'string' && id) openMaterials(id)
}

watch(() => session.roleVersion, loadPage)
watch(() => route.query.student, (id) => {
  if (canAccess.value && typeof id === 'string' && id) openMaterials(id)
  else if (!id) closeMaterials()
})
onMounted(loadPage)
</script>

<template>
  <div class="renewals-page">
    <section class="page-header no-print">
      <div>
        <h1 class="page-title">智能续课与拓科管理</h1>
        <p class="text-aux">按「预计剩余学习周数 = 剩余课时 ÷ 每周消耗」分级预警，进入续课期自动生成四份客观材料。</p>
      </div>
      <AppButton variant="secondary" size="sm" @click="loadRenewals">
        <RefreshCw :size="14" aria-hidden="true" />
        刷新
      </AppButton>
    </section>

    <section v-if="!canAccess" class="surface-card perm-card no-print">
      <Lock :size="18" class="perm-icon" aria-hidden="true" />
      <div>
        <strong>当前身份（{{ ROLE_LABEL[session.role] }}）不可查看续课课包信息</strong>
        <p class="text-aux">续课周期与四份沟通材料仅对班主任及授权管理角色开放，请在顶栏切换身份后查看。</p>
      </div>
    </section>

    <div v-else-if="loading" class="surface-card">
      <StatePanel mode="loading" title="正在核算各学员剩余学习周期…" />
    </div>
    <div v-else-if="error" class="surface-card">
      <StatePanel mode="error" title="无法加载续课列表" :description="error" @retry="loadRenewals" />
    </div>

    <template v-else-if="data">
      <section class="filter-bar no-print">
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === '' }" @click="stageFilter = ''">
          全部（{{ data.items.length }}）
        </button>
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === 'urgent_followup' }" @click="stageFilter = 'urgent_followup'">
          重点跟进 (&lt;2周)
        </button>
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === 'communicate' }" @click="stageFilter = 'communicate'">
          续课沟通 (2~4周)
        </button>
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === 'prepare_plan' }" @click="stageFilter = 'prepare_plan'">
          方案准备 (4~6周)
        </button>
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === 'prepare_results' }" @click="stageFilter = 'prepare_results'">
          成果整理 (6~8周)
        </button>
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === 'normal' }" @click="stageFilter = 'normal'">
          正常教学 (≥8周)
        </button>
        <button type="button" class="pill" :class="{ 'is-active': stageFilter === 'closure_review' }" @click="stageFilter = 'closure_review'">
          课时已用完 (0周)
        </button>
      </section>

      <section class="surface-card panel-card no-print">
        <StatePanel
          v-if="filteredItems.length === 0"
          mode="empty"
          title="当前阶段暂无学员"
          description="可切换筛选条件查看其他续课周期的学员。"
        />
        <div v-else class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>学生</th>
                <th>科目</th>
                <th>剩余课时 / 每周消耗</th>
                <th>预计剩余周数</th>
                <th>预警阶段</th>
                <th class="col-action">四份材料</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in filteredItems" :key="item.id">
                <td>
                  <RouterLink :to="`/students/${encodeURIComponent(item.student_id)}`" class="student-link">
                    {{ item.student_name }}
                  </RouterLink>
                  <div class="text-caption tabular-nums">{{ item.student_id }}</div>
                </td>
                <td>{{ item.subjects.join('、') }}</td>
                <td class="tabular-nums">{{ item.remaining_lessons }} {{ item.unit }} / 每周 {{ item.weekly_rate }} 节</td>
                <td class="tabular-nums"><strong>{{ item.remaining_weeks }} 周</strong></td>
                <td>
                  <div class="stage-cell">
                    <AppBadge :tone="stageTone(item.stage)">{{ item.stage_label }}</AppBadge>
                    <AppBadge v-if="item.goal_reached" tone="success">已达阶段目标</AppBadge>
                  </div>
                </td>
                <td class="col-action">
                  <AppButton variant="secondary" size="sm" @click="openMaterials(item.student_id)">
                    生成续课方案
                  </AppButton>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- 四份续课材料应用内抽屉 -->
    <AppDrawer
      :open="drawerOpen"
      :title="materials ? `${activeStudentName} · 续课方案` : '续课材料'"
      width="640px"
      @close="closeMaterials"
    >
      <StatePanel v-if="matLoading" mode="loading" title="正在汇总四份续课材料…" />
      <div v-else-if="materials" class="materials-stack">
        <div class="mat-head">
          <AppBadge v-if="materials.goal_reached" tone="success">
            <CheckCircle2 :size="12" aria-hidden="true" />
            已达目标：支持建议降频 / 自主学习 / 正常结课
          </AppBadge>
          <AppButton variant="secondary" size="sm" @click="handlePrint">
            <Printer :size="14" aria-hidden="true" />
            打印材料
          </AppButton>
        </div>

        <article class="parent-surface mat-card">
          <div class="mat-head">
            <h3>① {{ materials.outcome_comparison.title }}</h3>
            <AppBadge tone="parent">家长沟通对照</AppBadge>
          </div>
          <p class="text-aux prose-measure">{{ materials.outcome_comparison.baseline_comparison }}</p>
          <p class="text-caption">{{ materials.outcome_comparison.exam_comparison.comparability_note }}</p>
          <p v-if="materials.outcome_comparison.exam_comparison.conclusion" class="text-aux">
            {{ materials.outcome_comparison.exam_comparison.conclusion }}
          </p>
          <ul v-if="materials.outcome_comparison.exam_comparison.scores?.length" class="bullet-list">
            <li v-for="sc in materials.outcome_comparison.exam_comparison.scores" :key="`${sc.exam_id}-${sc.subject}`" class="text-caption tabular-nums">
              {{ sc.exam_date }} · {{ sc.title }}（{{ sc.subject }}）：{{ sc.score }} / {{ sc.full_score }}
            </li>
          </ul>
        </article>

        <article class="internal-surface mat-card">
          <div class="mat-head">
            <h3>② {{ materials.current_weaknesses.title }}</h3>
          </div>
          <p class="text-aux follow-up">{{ materials.current_weaknesses.note }}</p>
        </article>

        <article class="parent-surface mat-card">
          <div class="mat-head">
            <h3>③ {{ materials.next_stage_plan.title }}</h3>
            <AppBadge tone="parent">家长预览参考</AppBadge>
          </div>
          <p class="text-aux tabular-nums">建议课次：{{ materials.next_stage_plan.recommended_lessons ?? '按需评估' }} 节</p>
          <ul class="bullet-list">
            <li v-for="(r, idx) in materials.next_stage_plan.recommendations" :key="idx">{{ r }}</li>
          </ul>
          <p v-if="materials.next_stage_plan.plan_reference" class="text-caption">
            规划依据：{{ materials.next_stage_plan.plan_reference }}
          </p>
          <p class="text-caption">{{ materials.next_stage_plan.expansion_note }}</p>
        </article>

        <article class="internal-surface mat-card">
          <div class="mat-head">
            <h3>④ {{ materials.homeroom_reference.title }}</h3>
          </div>
          <ul class="bullet-list">
            <li v-for="(t, idx) in materials.homeroom_reference.talking_points" :key="idx">{{ t }}</li>
          </ul>
          <div v-if="materials.homeroom_reference.options.length" class="chip-row">
            <AppBadge v-for="opt in materials.homeroom_reference.options" :key="opt" tone="primary">
              可选方案：{{ opt }}
            </AppBadge>
          </div>
        </article>

        <div class="mat-foot">
          <AppButton variant="secondary" size="sm" @click="router.push(`/students/${encodeURIComponent(materials.student_id)}/meetings`)">
            前往家长会记录 →
          </AppButton>
        </div>
      </div>
    </AppDrawer>

    <!-- 脱离固定抽屉的专用打印文档层，确保四份续课材料完整分页不裁切 -->
    <section v-if="materials" class="print-only renewal-print-sheet">
      <h1>{{ activeStudentName }}（{{ materials.student_id }}）· 续课方案</h1>
      <p>生成基准日期：{{ session.today || data?.today || '—' }}</p>
      <article>
        <h2>① {{ materials.outcome_comparison.title }}</h2>
        <p>{{ materials.outcome_comparison.baseline_comparison }}</p>
        <p>{{ materials.outcome_comparison.exam_comparison.comparability_note }}</p>
        <ul v-if="materials.outcome_comparison.exam_comparison.scores?.length">
          <li v-for="sc in materials.outcome_comparison.exam_comparison.scores" :key="`ps-${sc.exam_id}-${sc.subject}`">
            {{ sc.exam_date }} · {{ sc.title }}（{{ sc.subject }}）：{{ sc.score }} / {{ sc.full_score }}
          </li>
        </ul>
      </article>
      <article>
        <h2>② {{ materials.current_weaknesses.title }}</h2>
        <p>{{ materials.current_weaknesses.note }}</p>
      </article>
      <article>
        <h2>③ {{ materials.next_stage_plan.title }}</h2>
        <p>建议课次：{{ materials.next_stage_plan.recommended_lessons ?? '按需评估' }} 节</p>
        <ul>
          <li v-for="(r, idx) in materials.next_stage_plan.recommendations" :key="`pr-${idx}`">{{ r }}</li>
        </ul>
      </article>
      <article>
        <h2>④ {{ materials.homeroom_reference.title }}</h2>
        <ul>
          <li v-for="(t, idx) in materials.homeroom_reference.talking_points" :key="`pt-${idx}`">{{ t }}</li>
        </ul>
        <p v-if="materials.homeroom_reference.options.length">可选方案：{{ materials.homeroom_reference.options.join(' / ') }}</p>
      </article>
    </section>
  </div>
</template>

<style src="@/styles/modules/renewals.css" scoped></style>
