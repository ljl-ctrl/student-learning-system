<script setup lang="ts">
import { ref, watch } from 'vue'
import { ArrowLeft, BookOpen, Search } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import AppDrawer from '@/components/ui/AppDrawer.vue'
import AppTabs from '@/components/ui/AppTabs.vue'
import { coachApi } from '@/api/coach'
import type { CoachKbDoc, CoachKbRef, CoachLearnItem, CoachLearnLesson, CoachLearnTrack } from '@/types/coach'

const props = defineProps<{
  open: boolean
  initialDocId?: string | null
}>()

const emit = defineEmits<{ close: [] }>()

const activeTab = ref<'kb' | 'learn'>('kb')
const kbQuery = ref('')
const kbLoading = ref(false)
const kbResults = ref<CoachKbRef[]>([])
const activeKbDoc = ref<CoachKbDoc | null>(null)

const learnTrack = ref<CoachLearnTrack>('consultant')
const learnLoading = ref(false)
const learnItems = ref<CoachLearnItem[]>([])
const activeLesson = ref<CoachLearnLesson | null>(null)

const drawerTabs = [
  { key: 'kb' as const, label: '知识库检索' },
  { key: 'learn' as const, label: '学习中心' },
]

const trackTabs = [
  { key: 'consultant' as const, label: '顾问 12 课' },
  { key: 'manager' as const, label: '管理 12 课' },
]

async function searchKb() {
  if (!kbQuery.value.trim()) return
  kbLoading.value = true
  activeKbDoc.value = null
  try {
    kbResults.value = await coachApi.searchKb(kbQuery.value.trim(), 8)
  } finally {
    kbLoading.value = false
  }
}

async function openKbDoc(docId: string) {
  kbLoading.value = true
  try {
    activeKbDoc.value = await coachApi.getKbDoc(docId)
  } finally {
    kbLoading.value = false
  }
}

async function loadLearn(track: CoachLearnTrack) {
  learnTrack.value = track
  activeLesson.value = null
  learnLoading.value = true
  try {
    learnItems.value = await coachApi.getLearnIndex(track)
  } finally {
    learnLoading.value = false
  }
}

async function openLesson(item: CoachLearnItem) {
  learnLoading.value = true
  try {
    activeLesson.value = await coachApi.getLearnLesson(learnTrack.value, item.file)
  } finally {
    learnLoading.value = false
  }
}

watch(
  () => [props.open, props.initialDocId] as const,
  async ([open, docId]) => {
    if (!open) return
    if (docId) {
      activeTab.value = 'kb'
      await openKbDoc(docId)
    } else if (!kbResults.value.length) {
      kbQuery.value = '价格'
      await searchKb()
    }
    if (!learnItems.value.length) await loadLearn('consultant')
  },
)
</script>

<template>
  <AppDrawer :open="open" title="谈单知识库与学习中心" width="600px" @close="emit('close')">
    <div class="res-drawer">
      <AppTabs v-model="activeTab" :items="drawerTabs" variant="underline" aria-label="知识库与学习中心" />

      <div v-if="activeTab === 'kb'" class="res-pane">
        <div v-if="activeKbDoc" class="doc-detail">
          <AppButton size="sm" variant="ghost" @click="activeKbDoc = null">
            <ArrowLeft :size="14" aria-hidden="true" />
            返回列表
          </AppButton>
          <div class="doc-detail__head">
            <AppBadge tone="primary">{{ activeKbDoc.id }}</AppBadge>
            <span class="text-caption">{{ activeKbDoc.chapter }}</span>
          </div>
          <h3>{{ activeKbDoc.title }}</h3>
          <pre class="doc-detail__body">{{ activeKbDoc.content }}</pre>
        </div>

        <template v-else>
          <div class="search-row">
            <div class="search-input-wrap">
              <Search :size="15" class="search-icon" aria-hidden="true" />
              <input
                v-model="kbQuery"
                type="text"
                class="form-input search-input"
                placeholder="搜关键词，如：太贵、回去商量、外呼…"
                @keydown.enter.prevent="searchKb"
              />
            </div>
            <AppButton variant="primary" size="md" :loading="kbLoading" @click="searchKb">检索</AppButton>
          </div>
          <p v-if="!kbResults.length && !kbLoading" class="text-caption empty-tip">输入关键词检索 133 篇知识切片。</p>
          <div class="res-list">
            <button
              v-for="item in kbResults"
              :key="item.id"
              type="button"
              class="res-card"
              @click="openKbDoc(item.id)"
            >
              <div class="res-card__top">
                <AppBadge tone="primary">{{ item.id }}</AppBadge>
                <span class="text-caption">{{ item.chapter }}</span>
              </div>
              <strong>{{ item.title }}</strong>
              <p class="text-caption">{{ item.excerpt }}</p>
            </button>
          </div>
        </template>
      </div>

      <div v-else class="res-pane">
        <AppTabs :model-value="learnTrack" :items="trackTabs" variant="segmented" @update:model-value="loadLearn" />

        <div v-if="activeLesson" class="doc-detail">
          <AppButton size="sm" variant="ghost" @click="activeLesson = null">
            <ArrowLeft :size="14" aria-hidden="true" />
            返回课程目录
          </AppButton>
          <h3>{{ activeLesson.title }}</h3>
          <p v-if="activeLesson.summary" class="text-aux">{{ activeLesson.summary }}</p>
          <div v-if="activeLesson.sections?.length" class="lesson-sections">
            <article v-for="(sec, idx) in activeLesson.sections" :key="idx" class="lesson-sec">
              <strong v-if="sec.title || sec.heading">{{ sec.title || sec.heading }}</strong>
              <p v-if="sec.body || sec.text || sec.content" class="text-aux">{{ sec.body || sec.text || sec.content }}</p>
              <ul v-if="sec.items?.length">
                <li v-for="(it, i) in sec.items" :key="i" class="text-aux">{{ it }}</li>
              </ul>
            </article>
          </div>
          <div v-else-if="activeLesson.blocks?.length" class="lesson-sections">
            <article v-for="(blk, idx) in activeLesson.blocks" :key="idx" class="lesson-sec">
              <p v-if="blk.text" class="text-aux">{{ blk.text }}</p>
              <ul v-if="blk.items?.length">
                <li v-for="(it, i) in blk.items" :key="i" class="text-aux">{{ it }}</li>
              </ul>
            </article>
          </div>
          <pre v-else-if="activeLesson.content" class="doc-detail__body">{{ activeLesson.content }}</pre>
        </div>

        <div v-else class="res-list">
          <p v-if="learnLoading" class="text-caption empty-tip">加载课程目录中…</p>
          <button
            v-for="item in learnItems"
            :key="item.file"
            type="button"
            class="res-card"
            @click="openLesson(item)"
          >
            <div class="res-card__top">
              <BookOpen :size="14" aria-hidden="true" />
              <span class="text-caption">第 {{ item.disp ?? item.no }} 课 · {{ item.minutes ?? 0 }} 分钟</span>
            </div>
            <strong>{{ item.title }}</strong>
            <p v-if="item.summary" class="text-caption">{{ item.summary }}</p>
          </button>
        </div>
      </div>
    </div>
  </AppDrawer>
</template>

<style src="@/styles/modules/coach-resource-drawer.css" scoped></style>
