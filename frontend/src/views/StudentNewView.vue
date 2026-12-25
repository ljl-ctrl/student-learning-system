<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Lock,
  Search,
  UserPlus,
} from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import PageShell from '@/components/ui/PageShell.vue'
import { ApiError, api } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type { DuplicateCheck, EnrollmentInput } from '@/types/api'
import { STUDENT_STATUS_LABEL, ROLE_LABEL } from '@/utils/labels'
import { canEnrollStudent } from '@/utils/permissions'

const router = useRouter()
const session = useSessionStore()
const appData = useAppDataStore()
const toast = useToastStore()

const SUBJECT_PRESETS = ['数学', '英语', '物理', '化学', '语文']
const GRADE_OPTIONS = ['初一', '初二', '初三', '高一', '高二', '高三']
const CAMPUS_PRESETS = ['演示校区', '天河校区', '海珠校区', '西城分校']
const defaultCampus = (campus?: string | null) =>
  campus && campus !== '全部校区' ? campus : '演示校区'

const form = reactive({
  name: '',
  school: '',
  grade: '初二',
  campus: defaultCampus(session.me?.campus),
  guardian_name: '',
  guardian_phone: '',
  owner: session.me?.role === 'homeroom' ? session.me.name : '',
  consultant: '',
  next_followup_date: '',
  gender: '',
  subjects: ['数学'] as string[],
  customSubject: '',
  allow_duplicate: false,
})

const dupLoading = ref(false)
const dupResult = ref<DuplicateCheck | null>(null)
const dupError = ref<string | null>(null)
const submitting = ref(false)
const submitError = ref<string | null>(null)
const lastIdemKey = ref('')
const lastPayloadDigest = ref('')
let dupTimer: number | null = null

const canEnroll = computed(() => canEnrollStudent(session.role))
const statusTone = (status: string) =>
  ['enrolled', 'studying'].includes(status) ? 'success' : status === 'consulting' ? 'warning' : 'neutral'

watch(
  () => session.me,
  (me, previous) => {
    if (!me) return
    if (!form.campus || form.campus === '演示校区' || form.campus === '全部校区') {
      form.campus = defaultCampus(me.campus)
    }
    if (!form.owner || form.owner === previous?.name) {
      form.owner = me.role === 'homeroom' ? me.name : ''
    }
  },
)

function removeSubject(subject: string) {
  const idx = form.subjects.indexOf(subject)
  if (idx >= 0) form.subjects.splice(idx, 1)
}

function makeIdemKey(): string {
  const random = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID().replace(/-/g, '').slice(0, 16)
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
  return `enroll-${random}`
}

function toggleSubject(subject: string) {
  const idx = form.subjects.indexOf(subject)
  if (idx >= 0) {
    form.subjects.splice(idx, 1)
  } else {
    form.subjects.push(subject)
  }
}

function addCustomSubject() {
  const val = form.customSubject.trim()
  if (!val) return
  if (!form.subjects.includes(val)) {
    form.subjects.push(val)
  }
  form.customSubject = ''
}

async function runDuplicateCheck() {
  const name = form.name.trim()
  const phone = form.guardian_phone.trim()
  if (!name && !phone) {
    dupResult.value = null
    dupError.value = null
    return
  }
  dupLoading.value = true
  dupError.value = null
  try {
    dupResult.value = await api.checkDuplicate(name, phone)
    if (!dupResult.value.has_exact_match) {
      form.allow_duplicate = false
    }
  } catch (err) {
    dupError.value = err instanceof Error ? err.message : '查重请求失败'
  } finally {
    dupLoading.value = false
  }
}

watch(
  () => [form.name, form.guardian_phone],
  () => {
    if (dupTimer) window.clearTimeout(dupTimer)
    dupTimer = window.setTimeout(() => {
      runDuplicateCheck()
    }, 350)
  },
)

function buildPayload(): EnrollmentInput {
  return {
    name: form.name.trim(),
    school: form.school.trim(),
    grade: form.grade.trim(),
    campus: form.campus.trim(),
    guardian_name: form.guardian_name.trim(),
    guardian_phone: form.guardian_phone.trim(),
    owner: form.owner.trim(),
    consultant: form.consultant.trim() || null,
    next_followup_date: form.next_followup_date || null,
    gender: form.gender.trim() || null,
    subjects: form.subjects.slice(),
    allow_duplicate: form.allow_duplicate,
  }
}

async function handleSubmit() {
  submitError.value = null
  if (!canEnroll.value) {
    submitError.value = `当前身份为「${ROLE_LABEL[session.role]}」，无权新建学生档案。请切换至班主任或授权管理身份。`
    return
  }
  const payload = buildPayload()
  const requiredFields: [string, string][] = [
    [payload.name, '学生姓名'],
    [payload.school, '就读学校'],
    [payload.grade, '年级'],
    [payload.campus, '所在校区'],
    [payload.guardian_name, '监护人姓名'],
    [payload.guardian_phone, '监护人电话'],
    [payload.owner, '班主任'],
  ]
  const missing = requiredFields.filter(([val]) => !val).map(([, label]) => label)
  if (missing.length > 0) {
    submitError.value = `请完善必填项：${missing.join('、')}`
    return
  }
  if (payload.campus === '全部校区') {
    submitError.value = '所在校区不能填写「全部校区」，请选择或输入具体校区名称'
    return
  }

  const digest = JSON.stringify(payload)
  if (digest !== lastPayloadDigest.value || !lastIdemKey.value) {
    lastIdemKey.value = makeIdemKey()
    lastPayloadDigest.value = digest
  }

  submitting.value = true
  try {
    const created = await api.createStudent(lastIdemKey.value, payload)
    appData.studentsLoaded = false
    toast.success('学生档案创建成功')
    await router.push(`/students/${encodeURIComponent(created.id)}`)
  } catch (err) {
    if (err instanceof ApiError && err.code === 'DUPLICATE_STUDENT') {
      submitError.value = '检测到同手机号/重名档案。请先核对下方查重结果；如确认非同一学生，可勾选“确认非同一学生，仍继续建档”。'
      await runDuplicateCheck()
    } else {
      submitError.value = err instanceof Error ? err.message : '建档失败，请重试（表单内容已保留）'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <PageShell class="enroll-page">
    <div class="back-row">
      <button type="button" class="back-link" @click="router.push('/students')">
        <ArrowLeft :size="15" aria-hidden="true" />
        返回学生档案
      </button>
    </div>

    <section class="page-header">
      <div class="page-header__title-wrap">
        <div class="title-row">
          <h1 class="page-title">入学建档</h1>
        </div>
        <p class="text-aux">录入基础信息并自动生成唯一学号。</p>
      </div>
    </section>

    <section v-if="!canEnroll" class="surface-card role-banner">
      <Lock :size="16" class="role-banner__icon" aria-hidden="true" />
      <div class="role-banner__text">
        <strong>当前身份不可建档</strong>
        <p class="text-aux">当前为「{{ ROLE_LABEL[session.role] }}」，仅有权查看档案。请切换至班主任或授权管理身份后操作。</p>
      </div>
    </section>

    <div class="enroll-grid">
      <form class="surface-card form-card" @submit.prevent="handleSubmit">
        <div class="form-section">
          <h2 class="section-title">基础档案（必填）</h2>
          <div class="form-row-2">
            <label class="field">
              <span class="field__label">学生姓名 <span class="req">*</span></span>
              <input v-model="form.name" type="text" class="form-input" placeholder="如：林知夏（演示）" />
            </label>
            <label class="field">
              <span class="field__label">性别（选填）</span>
              <select v-model="form.gender" class="form-select">
                <option value="">暂不填写</option>
                <option value="男">男</option>
                <option value="女">女</option>
              </select>
            </label>
          </div>

          <div class="form-row-2">
            <label class="field">
              <span class="field__label">就读学校 <span class="req">*</span></span>
              <input v-model="form.school" type="text" class="form-input" placeholder="如：示例实验中学" />
            </label>
            <label class="field">
              <span class="field__label">年级 <span class="req">*</span></span>
              <select v-model="form.grade" class="form-select">
                <option v-for="g in GRADE_OPTIONS" :key="g" :value="g">{{ g }}</option>
              </select>
            </label>
          </div>

          <div class="form-row-2">
            <label class="field">
              <span class="field__label">所在校区 <span class="req">*</span></span>
              <input v-model="form.campus" type="text" list="campus-presets" class="form-input" placeholder="请选择或输入具体校区" />
              <datalist id="campus-presets">
                <option v-for="cp in CAMPUS_PRESETS" :key="cp" :value="cp" />
              </datalist>
            </label>
            <label class="field">
              <span class="field__label">班主任 <span class="req">*</span></span>
              <input v-model="form.owner" type="text" class="form-input" placeholder="周班主任" />
            </label>
          </div>
        </div>

        <div class="form-section">
          <h2 class="section-title">监护人与顾问信息</h2>
          <div class="form-row-2">
            <label class="field">
              <span class="field__label">监护人姓名 <span class="req">*</span></span>
              <input v-model="form.guardian_name" type="text" class="form-input" placeholder="如：林女士" />
            </label>
            <label class="field">
              <span class="field__label">监护人联系电话 <span class="req">*</span></span>
              <input v-model="form.guardian_phone" type="tel" class="form-input" placeholder="用于唯一性查重" />
            </label>
          </div>
          <div class="form-row-2">
            <label class="field">
              <span class="field__label">课程顾问（选填）</span>
              <input v-model="form.consultant" type="text" class="form-input" placeholder="如：王顾问" />
            </label>
            <label class="field">
              <span class="field__label">下次跟进时间（选填）</span>
              <input v-model="form.next_followup_date" type="date" class="form-input" />
            </label>
          </div>
        </div>

        <div class="form-section">
          <h2 class="section-title">意向 / 报读学科</h2>
          <div class="chip-group">
            <button
              v-for="subj in SUBJECT_PRESETS"
              :key="subj"
              type="button"
              class="subject-chip"
              :class="{ 'is-active': form.subjects.includes(subj) }"
              @click="toggleSubject(subj)"
            >
              {{ subj }}
            </button>
          </div>
          <div class="custom-subject-row">
            <input
              v-model="form.customSubject"
              type="text"
              class="form-input"
              placeholder="输入其他学科并添加…"
              @keyup.enter.prevent="addCustomSubject"
            />
            <AppButton variant="secondary" size="sm" @click="addCustomSubject">添加学科</AppButton>
          </div>
          <div v-if="form.subjects.length > 0" class="chip-group">
            <span class="text-caption">已选（点击移除）：</span>
            <button
              v-for="subj in form.subjects"
              :key="`sel-${subj}`"
              type="button"
              class="subject-chip is-active"
              :aria-label="`移除学科 ${subj}`"
              @click="removeSubject(subj)"
            >
              {{ subj }} ×
            </button>
          </div>
        </div>

        <div v-if="dupResult?.has_exact_match" class="dup-confirm-box">
          <label class="checkbox-label">
            <input v-model="form.allow_duplicate" type="checkbox" />
            <span>已核对右侧查重记录，确认非同一位学生，允许继续创建新档案</span>
          </label>
        </div>

        <div v-if="submitError" class="error-banner" role="alert">
          <AlertTriangle :size="15" aria-hidden="true" />
          <span>{{ submitError }}</span>
        </div>

        <div class="form-actions sticky-mobile-actions">
          <AppButton variant="secondary" @click="router.push('/students')">取消</AppButton>
          <AppButton type="submit" variant="primary" :loading="submitting" :disabled="!canEnroll">
            <UserPlus :size="16" aria-hidden="true" />
            确认建档
            <ArrowRight :size="15" aria-hidden="true" />
          </AppButton>
        </div>
      </form>

      <aside class="surface-card dup-rail">
        <div class="dup-rail__head">
          <div class="dup-rail__title">
            <Search :size="16" aria-hidden="true" />
            <h2 class="section-title">实时查重</h2>
          </div>
          <AppButton variant="ghost" size="sm" :loading="dupLoading" @click="runDuplicateCheck">
            立即查重
          </AppButton>
        </div>

        <p class="text-caption">输入学生姓名或监护人电话时自动查重，防止重复建档拆散同一学生的学习档案。</p>

        <div v-if="dupError" class="text-caption dup-error">{{ dupError }}</div>

        <div v-else-if="!dupResult" class="dup-empty">
          <span class="text-aux">暂无查重结果，请先输入姓名或电话。</span>
        </div>

        <div v-else-if="dupResult.matches.length === 0" class="dup-clear">
          <CheckCircle2 :size="18" class="dup-clear__icon" aria-hidden="true" />
          <div>
            <strong>未发现重复档案</strong>
            <p class="text-caption">可放心创建新学生编号。</p>
          </div>
        </div>

        <div v-else class="dup-list">
          <div class="dup-summary">
            <AppBadge :tone="dupResult.has_exact_match ? 'danger' : 'warning'">
              {{ dupResult.has_exact_match ? '命中精确匹配' : '存在疑似重名' }}
            </AppBadge>
            <span class="text-caption tabular-nums">共 {{ dupResult.matches.length }} 条</span>
          </div>
          <article v-for="m in dupResult.matches" :key="m.id" class="dup-item">
            <div class="dup-item__top">
              <strong>{{ m.name }}</strong>
              <AppBadge :tone="m.match_type === 'exact' ? 'danger' : 'warning'">
                {{ m.match_type === 'exact' ? '精确匹配' : '疑似匹配' }}
              </AppBadge>
            </div>
            <div class="text-caption tabular-nums">
              {{ m.id }} · {{ m.grade }} · {{ m.school }}
            </div>
            <div class="dup-item__foot">
              <AppBadge :tone="statusTone(m.status)">{{ STUDENT_STATUS_LABEL[m.status] }}</AppBadge>
              <RouterLink :to="`/students/${encodeURIComponent(m.id)}`" class="text-caption">
                查看档案 →
              </RouterLink>
            </div>
          </article>
        </div>
      </aside>
    </div>
  </PageShell>
</template>

<style src="@/styles/modules/student-new.css" scoped></style>
