<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import { useToastStore } from '@/stores/toast'
import type { PackageInfo, StudentDetail } from '@/types/api'
import { DEFAULT_SUBJECTS } from '@/utils/labels'
import { makeIdempotencyKey } from '@/utils/sourceLinks'

export type RecordMode = 'followup' | 'trial' | 'feedback' | 'package'

const props = defineProps<{
  open: boolean
  mode: RecordMode
  detail: StudentDetail | null
  editingPackage?: PackageInfo | null
}>()

const emit = defineEmits<{
  close: []
  saved: [mode: RecordMode]
}>()

const session = useSessionStore()
const toast = useToastStore()
const saving = ref(false)
let idemKey = ''

const titleMap: Record<RecordMode, string> = {
  followup: '记一次家长沟通',
  trial: '记一次体验课',
  feedback: '记一次课堂反馈',
  package: '新增课程课包',
}

const drawerTitle = computed(() => {
  if (props.mode === 'package' && props.editingPackage) return '修改课包信息'
  return titleMap[props.mode]
})

const subjectOptions = computed(() => {
  const fromStudent = props.detail?.subjects ?? []
  return Array.from(new Set([...fromStudent, ...DEFAULT_SUBJECTS]))
})

const followupForm = reactive({
  subject: '',
  occurred_on: '',
  channel: '微信',
  contact_or_teacher: '',
  content: '',
  parent_feedback: '',
  next_followup_date: '',
})

const feedbackForm = reactive({
  subject: '数学',
  occurred_on: '',
  topic: '',
  attendance: 'present' as 'present' | 'absent',
  raw_note: '',
  classroom_performance: '',
  homework_assigned: '',
  next_lesson_todo: '',
  risk_flags_text: '',
  parent_wechat_final: '',
})

const packageForm = reactive({
  subjects: ['数学'] as string[],
  total_lessons: '' as string | number,
  used_lessons: '' as string | number,
  remaining_lessons: '' as string | number,
  weekly_rate: 1,
  unit: '课时',
  expires_on: '',
  as_of: '',
  source: 'manual',
  goal_reached: false,
})

function resetForms() {
  const today = session.today || new Date().toISOString().slice(0, 10)
  const actorName = session.me?.name ?? ''
  idemKey = makeIdempotencyKey(props.mode)

  followupForm.occurred_on = today
  followupForm.subject = props.detail?.subjects?.[0] || ''
  followupForm.channel = props.mode === 'trial' ? '线下体验' : '微信'
  followupForm.contact_or_teacher = actorName
  followupForm.content = ''
  followupForm.parent_feedback = ''
  followupForm.next_followup_date = props.detail?.next_followup_date ?? ''

  feedbackForm.subject = props.detail?.subjects?.[0] || '数学'
  feedbackForm.occurred_on = today
  feedbackForm.topic = ''
  feedbackForm.attendance = 'present'
  feedbackForm.raw_note = ''
  feedbackForm.classroom_performance = ''
  feedbackForm.homework_assigned = ''
  feedbackForm.next_lesson_todo = ''
  feedbackForm.risk_flags_text = ''
  feedbackForm.parent_wechat_final = ''

  const pkg = props.editingPackage
  if (pkg) {
    packageForm.subjects = [...pkg.subjects]
    packageForm.total_lessons = pkg.total_lessons ?? ''
    packageForm.used_lessons = pkg.used_lessons ?? ''
    packageForm.remaining_lessons = pkg.balance
    packageForm.weekly_rate = pkg.weekly_rate ?? 1
    packageForm.unit = pkg.unit || '课时'
    packageForm.expires_on = pkg.expires_on ?? ''
    packageForm.as_of = pkg.as_of || today
    packageForm.source = pkg.source || 'manual'
    packageForm.goal_reached = Boolean(pkg.goal_reached)
  } else {
    packageForm.subjects = props.detail?.subjects?.length ? [...props.detail.subjects] : ['数学']
    packageForm.total_lessons = ''
    packageForm.used_lessons = ''
    packageForm.remaining_lessons = ''
    packageForm.weekly_rate = 1
    packageForm.unit = '课时'
    packageForm.expires_on = ''
    packageForm.as_of = today
    packageForm.source = 'manual'
    packageForm.goal_reached = false
  }
}

watch(
  () => [props.open, props.mode, props.editingPackage?.id, props.detail?.id],
  ([isOpen]) => {
    if (isOpen) resetForms()
  },
  { immediate: true },
)

function togglePkgSubject(subject: string) {
  const idx = packageForm.subjects.indexOf(subject)
  if (idx >= 0) {
    if (packageForm.subjects.length > 1) packageForm.subjects.splice(idx, 1)
  } else {
    packageForm.subjects.push(subject)
  }
}

function parseOptionalNumber(val: string | number): number | null {
  if (val === '' || val === null || val === undefined) return null
  const num = Number(val)
  return Number.isFinite(num) ? num : null
}

async function handleSubmit() {
  if (!props.detail || saving.value) return
  const studentId = props.detail.id
  saving.value = true
  try {
    if (props.mode === 'followup' || props.mode === 'trial') {
      if (!followupForm.content.trim()) {
        toast.warning(props.mode === 'trial' ? '请填写体验课内容' : '请填写沟通内容')
        return
      }
      await api.addStudentFollowup(
        studentId,
        {
          kind: props.mode,
          occurred_on: followupForm.occurred_on,
          channel: followupForm.channel.trim() || null,
          contact_or_teacher: followupForm.contact_or_teacher.trim() || null,
          content: followupForm.content.trim(),
          parent_feedback: followupForm.parent_feedback.trim() || null,
          next_followup_date: followupForm.next_followup_date.trim() || null,
          ...(props.mode === 'trial' ? {
            subject: followupForm.subject || null,
          } : {}),
        },
        idemKey,
      )
      toast.success(props.mode === 'trial' ? '已记录体验课，同步进入时间轴' : '已记录家长沟通，同步进入时间轴')
    } else if (props.mode === 'feedback') {
      if (!feedbackForm.raw_note.trim()) {
        toast.warning('请填写课堂原始记录')
        return
      }
      const riskFlags = feedbackForm.risk_flags_text
        .split(/[\n,，;；]+/)
        .map((s) => s.trim())
        .filter(Boolean)
      await api.addStudentFeedback(
        studentId,
        {
          subject: feedbackForm.subject.trim() || '数学',
          occurred_on: feedbackForm.occurred_on,
          topic: feedbackForm.topic.trim() || null,
          attendance: feedbackForm.attendance,
          raw_note: feedbackForm.raw_note.trim(),
          classroom_performance: feedbackForm.classroom_performance.trim(),
          homework_assigned: feedbackForm.homework_assigned.trim(),
          next_lesson_todo: feedbackForm.next_lesson_todo.trim(),
          risk_flags: riskFlags,
          parent_wechat_final: feedbackForm.parent_wechat_final.trim() || null,
        },
        idemKey,
      )
      toast.success('已保存课堂反馈（不自动扣课），同步更新进度与时间轴')
    } else if (props.mode === 'package') {
      const total = parseOptionalNumber(packageForm.total_lessons)
      const used = parseOptionalNumber(packageForm.used_lessons)
      const remaining = parseOptionalNumber(packageForm.remaining_lessons)
      const weeklyRate = Number(packageForm.weekly_rate)
      if (!Number.isFinite(weeklyRate) || weeklyRate <= 0) {
        toast.warning('每周消耗课时必须大于 0')
        return
      }
      if (remaining === null && (total === null || used === null)) {
        toast.warning('请填写「剩余课时」，或同时填写「总课时」和「已消耗课时」')
        return
      }
      if (props.editingPackage) {
        await api.updatePackage(props.editingPackage.id, {
          subjects: packageForm.subjects,
          total_lessons: total,
          used_lessons: used,
          remaining_lessons: remaining,
          weekly_rate: weeklyRate,
          unit: packageForm.unit.trim() || '课时',
          expires_on: packageForm.expires_on.trim() || null,
          as_of: packageForm.as_of.trim() || null,
          source: packageForm.source,
          goal_reached: packageForm.goal_reached,
        })
        toast.success('已更新课包信息')
      } else {
        await api.createStudentPackage(
          studentId,
          {
            subjects: packageForm.subjects,
            total_lessons: total,
            used_lessons: used,
            remaining_lessons: remaining,
            weekly_rate: weeklyRate,
            unit: packageForm.unit.trim() || '课时',
            expires_on: packageForm.expires_on.trim() || null,
            as_of: packageForm.as_of.trim() || null,
            source: packageForm.source,
            goal_reached: packageForm.goal_reached,
          },
          idemKey,
        )
        toast.success('已新增课程课包')
      }
    }
    emit('saved', props.mode)
    emit('close')
  } catch (err) {
    toast.danger(err instanceof Error ? err.message : '保存失败，请稍后重试')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <AppDrawer :open="open" :title="drawerTitle" width="560px" @close="emit('close')">
    <form class="record-form" @submit.prevent="handleSubmit">
      <!-- 家长沟通 / 体验课 -->
      <template v-if="mode === 'followup' || mode === 'trial'">
        <label v-if="mode === 'trial'" class="field">
          <span class="field__label">体验课学科（选填）</span>
          <select v-model="followupForm.subject" class="form-select" aria-label="体验课学科" :disabled="saving">
            <option value="">未指定</option>
            <option v-for="sub in subjectOptions" :key="sub">{{ sub }}</option>
          </select>
        </label>
        <div class="field-grid">
          <label class="field">
            <span class="field__label">{{ mode === 'trial' ? '体验课日期 *' : '沟通日期 *' }}</span>
            <input v-model="followupForm.occurred_on" type="date" class="form-input" :disabled="saving" required />
          </label>
          <label class="field">
            <span class="field__label">{{ mode === 'trial' ? '授课形式' : '沟通方式' }}</span>
            <select v-model="followupForm.channel" class="form-select">
              <template v-if="mode === 'trial'">
                <option value="线下体验">线下体验</option>
                <option value="线上体验">线上体验</option>
                <option value="试听插班">试听插班</option>
              </template>
              <template v-else>
                <option value="微信">微信</option>
                <option value="电话">电话</option>
                <option value="面谈">面谈</option>
                <option value="其他">其他</option>
              </template>
            </select>
          </label>
        </div>

        <label class="field">
          <span class="field__label">{{ mode === 'trial' ? '负责/试听老师' : '跟进人 / 沟通对象' }}</span>
          <input
            v-model="followupForm.contact_or_teacher"
            :disabled="saving"
            type="text"
            class="form-input"
            :placeholder="mode === 'trial' ? '如：陈老师' : '如：周班主任 / 妈妈'"
          />
        </label>

        <label class="field">
          <span class="field__label">{{ mode === 'trial' ? '体验课内容与学生表现 *' : '沟通内容 *' }}</span>
          <textarea
            v-model="followupForm.content"
            :disabled="saving"
            class="form-textarea"
            rows="4"
            :placeholder="
              mode === 'trial'
                ? '讲了哪些知识模块、学生参与度与薄弱反应…'
                : '今天和家长聊了什么、达成什么共识、待确认的问题…'
            "
            required
          />
        </label>

        <label class="field">
          <span class="field__label">家长反馈</span>
          <textarea
            v-model="followupForm.parent_feedback"
            class="form-textarea"
            rows="2"
            placeholder="家长对效果、节奏、时间或方案的反馈（选填）"
          />
        </label>

        <label class="field">
          <span class="field__label">更新下次跟进日期（选填）</span>
          <input v-model="followupForm.next_followup_date" type="date" class="form-input" />
          <span class="text-caption">填写后会同步更新到学生基础资料的下次跟进日。</span>
        </label>
      </template>

      <!-- 自由课堂反馈 -->
      <template v-else-if="mode === 'feedback'">
        <div class="field-grid">
          <label class="field">
            <span class="field__label">学科 *</span>
            <select v-model="feedbackForm.subject" class="form-select">
              <option v-for="sub in subjectOptions" :key="sub" :value="sub">{{ sub }}</option>
            </select>
          </label>
          <label class="field">
            <span class="field__label">上课日期 *</span>
            <input v-model="feedbackForm.occurred_on" type="date" class="form-input" required />
          </label>
          <label class="field">
            <span class="field__label">本课主题</span>
            <input v-model="feedbackForm.topic" type="text" class="form-input" placeholder="如：一次函数应用题专项" />
          </label>
          <label class="field">
            <span class="field__label">出勤状态</span>
            <select v-model="feedbackForm.attendance" class="form-select">
              <option value="present">已到课</option>
              <option value="absent">缺勤 / 请假</option>
            </select>
          </label>
        </div>

        <label class="field">
          <span class="field__label">课堂原始记录 *</span>
          <textarea
            v-model="feedbackForm.raw_note"
            class="form-textarea"
            rows="4"
            placeholder="直接写口语化记录，如：今天讲了计费函数应用，基础读表能做对，两段费用比较漏了边界点…"
            required
          />
        </label>

        <div class="internal-surface inner-box">
          <div class="box-head">
            <span class="field__label">结构化证据</span>
          </div>
          <label class="field">
            <span class="field__label">课堂表现</span>
            <input v-model="feedbackForm.classroom_performance" type="text" class="form-input" />
          </label>
          <label class="field">
            <span class="field__label">布置作业</span>
            <input v-model="feedbackForm.homework_assigned" type="text" class="form-input" />
          </label>
          <label class="field">
            <span class="field__label">下次课待办</span>
            <input v-model="feedbackForm.next_lesson_todo" type="text" class="form-input" />
          </label>
          <label class="field">
            <span class="field__label">薄弱或风险提示（逗号/换行分隔）</span>
            <input v-model="feedbackForm.risk_flags_text" type="text" class="form-input" placeholder="如：审题漏条件, 未做独立检测" />
          </label>
        </div>

        <label class="field">
          <span class="field__label">可发家长版本（选填）</span>
          <textarea
            v-model="feedbackForm.parent_wechat_final"
            class="form-textarea"
            rows="3"
            placeholder="确认后的微信沟通文案（不含内部备注与风险标签）"
          />
        </label>

        <p class="text-caption">提示：保存课堂反馈仅记录学习轨迹并更新教学执行率，不会自动扣减课包课时。</p>
      </template>

      <!-- 新增 / 修改课包 -->
      <template v-else-if="mode === 'package'">
        <div class="internal-surface inner-box">
          <div class="box-head">
            <span class="field__label">课包记录（仅授权管理/教务可维护）</span>
          </div>
          <div class="field">
            <span class="field__label">适用科目 *</span>
            <div class="subject-chips">
              <button
                v-for="sub in subjectOptions"
                :key="sub"
                type="button"
                class="chip-btn"
                :class="{ 'is-active': packageForm.subjects.includes(sub) }"
                @click="togglePkgSubject(sub)"
              >
                {{ sub }}
              </button>
            </div>
          </div>
          <div class="field-grid">
            <label class="field">
              <span class="field__label">总购买课时</span>
              <input v-model="packageForm.total_lessons" type="number" min="0" step="0.5" class="form-input" placeholder="选填" />
            </label>
            <label class="field">
              <span class="field__label">已消耗课时</span>
              <input v-model="packageForm.used_lessons" type="number" min="0" step="0.5" class="form-input" placeholder="选填" />
            </label>
            <label class="field">
              <span class="field__label">剩余课时</span>
              <input v-model="packageForm.remaining_lessons" type="number" min="0" step="0.5" class="form-input" placeholder="留空则按总-已耗计算" />
            </label>
            <label class="field">
              <span class="field__label">每周预计消耗 *</span>
              <input v-model.number="packageForm.weekly_rate" type="number" min="0.5" step="0.5" class="form-input" required />
            </label>
            <label class="field">
              <span class="field__label">单位</span>
              <input v-model="packageForm.unit" type="text" class="form-input" placeholder="课时" />
            </label>
            <label class="field">
              <span class="field__label">到期日期</span>
              <input v-model="packageForm.expires_on" type="date" class="form-input" />
            </label>
            <label class="field">
              <span class="field__label">统计截止日</span>
              <input v-model="packageForm.as_of" type="date" class="form-input" />
            </label>
            <label class="field">
              <span class="field__label">记录来源</span>
              <select v-model="packageForm.source" class="form-select">
                <option value="manual">手动录入</option>
                <option value="enrolled">报名录入</option>
                <option value="renewal">续课新增</option>
                <option value="adjustment">教务调整</option>
              </select>
            </label>
          </div>
          <label class="inline-check">
            <input v-model="packageForm.goal_reached" type="checkbox" />
            <span>阶段目标已达成（允许建议降频或正常结课）</span>
          </label>
        </div>
      </template>

      <div class="drawer-actions">
        <AppButton type="button" variant="secondary" @click="emit('close')">取消</AppButton>
        <AppButton type="submit" variant="primary" :loading="saving">
          {{ mode === 'package' && editingPackage ? '保存修改' : '确认保存' }}
        </AppButton>
      </div>
    </form>
  </AppDrawer>
</template>

<style src="@/styles/modules/student-record-drawer.css" scoped></style>
