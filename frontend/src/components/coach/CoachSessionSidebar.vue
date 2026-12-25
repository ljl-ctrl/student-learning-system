<script setup lang="ts">
import { computed, ref } from 'vue'
import { Edit2, Pin, Plus, Search, Trash2 } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { CoachSession } from '@/types/coach'

const props = defineProps<{
  sessions: CoachSession[]
  activeId: string | null
  loading: boolean
}>()

const emit = defineEmits<{
  create: []
  select: [sessionId: string]
  pin: [session: CoachSession]
  rename: [session: CoachSession, title: string]
  remove: [session: CoachSession]
}>()

const keyword = ref('')
const editingId = ref<string | null>(null)
const editingTitle = ref('')

const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return props.sessions
  return props.sessions.filter(
    (s) =>
      s.title.toLowerCase().includes(q) ||
      (s.student_name || '').toLowerCase().includes(q) ||
      (s.messages || []).some((m) => (m.content || '').toLowerCase().includes(q)),
  )
})

const modeLabel: Record<CoachSession['mode'], string> = {
  consult: '问诊',
  record: '录音',
  train: '陪练',
}

function startRename(s: CoachSession) {
  editingId.value = s.id
  editingTitle.value = s.title
}

function commitRename(s: CoachSession) {
  const next = editingTitle.value.trim()
  editingId.value = null
  if (next && next !== s.title) emit('rename', s, next)
}
</script>

<template>
  <aside class="surface-card coach-sidebar" aria-label="会话历史">
    <div class="coach-sidebar__head">
      <AppButton variant="primary" size="md" block @click="emit('create')">
        <Plus :size="15" aria-hidden="true" />
        新建会话
      </AppButton>
      <div class="coach-sidebar__search">
        <Search :size="14" class="coach-sidebar__search-icon" aria-hidden="true" />
        <input v-model="keyword" type="text" class="form-input coach-sidebar__input" placeholder="搜索历史对话…" aria-label="搜索历史对话" />
      </div>
    </div>

    <div class="coach-sidebar__list">
      <p v-if="loading && !sessions.length" class="coach-sidebar__empty text-caption">加载中…</p>
      <p v-else-if="!filtered.length" class="coach-sidebar__empty text-caption">
        {{ keyword ? '未搜到相关会话' : '暂无会话，点击上方新建' }}
      </p>
      <div
        v-for="s in filtered"
        :key="s.id"
        class="session-item"
        :class="{ 'is-active': s.id === activeId }"
        @click="emit('select', s.id)"
      >
        <input
          v-if="editingId === s.id"
          v-model="editingTitle"
          type="text"
          class="form-input session-item__rename"
          @click.stop
          @keydown.enter.prevent="commitRename(s)"
          @keydown.esc="editingId = null"
          @blur="commitRename(s)"
        />
        <template v-else>
          <div class="session-item__top">
            <strong class="session-item__title">{{ s.title || '新对话' }}</strong>
            <Pin v-if="s.pinned" :size="12" class="session-item__pin" aria-hidden="true" />
          </div>
          <div class="session-item__meta">
            <AppBadge :tone="s.mode === 'train' ? 'primary' : 'neutral'">{{ modeLabel[s.mode] }}</AppBadge>
            <span class="text-caption truncate">
              {{ s.target_mode === 'real' ? (s.student_name || s.student_id || '真实学生') : '虚拟角色' }}
            </span>
          </div>
          <div class="session-item__ops" @click.stop>
            <button type="button" class="op-btn" :title="s.pinned ? '取消置顶' : '置顶'" @click="emit('pin', s)">
              <Pin :size="12" aria-hidden="true" />
            </button>
            <button type="button" class="op-btn" title="改名" @click="startRename(s)">
              <Edit2 :size="12" aria-hidden="true" />
            </button>
            <button type="button" class="op-btn op-btn--danger" title="删除" @click="emit('remove', s)">
              <Trash2 :size="12" aria-hidden="true" />
            </button>
          </div>
        </template>
      </div>
    </div>
  </aside>
</template>

<style src="@/styles/modules/coach-session-sidebar.css" scoped></style>
