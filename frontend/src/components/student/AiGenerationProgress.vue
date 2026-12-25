<script setup lang="ts">
import { ref, watch } from 'vue'
import AppButton from '@/components/ui/AppButton.vue'
import type { GenerationState } from './useGeneration'

const props = defineProps<{ state: GenerationState }>()
defineEmits<{ stop: []; retry: [] }>()
const thoughts = ref<HTMLPreElement>()
const raw = ref<HTMLPreElement>()
watch(() => [props.state.reasoning, props.state.raw], () => {
  for (const box of [thoughts.value, raw.value]) if (box) box.scrollTop = box.scrollHeight
}, { flush: 'post' })
</script>

<template>
  <section v-if="state.running || state.error" class="generation">
    <div class="progress-head">
      <strong>AI 生成进度</strong>
      <span>{{ state.elapsed }} 秒 · 已收 {{ state.raw.length }} 字符</span>
      <AppButton v-if="state.running" size="sm" @click="$emit('stop')">停止生成</AppButton>
      <AppButton v-else size="sm" @click="$emit('retry')">重试</AppButton>
    </div>
    <p v-if="state.error" role="alert">{{ state.error }}</p>
    <p v-else role="status">{{ state.stage }}</p>
    <p v-if="state.running && state.idle >= 25">已等待超过 25 秒，模型仍在处理，可继续等待或停止后重试。</p>
    <details v-if="state.reasoning" open>
      <summary>思考过程</summary>
      <pre ref="thoughts">{{ state.reasoning }}</pre>
    </details>
    <details v-if="state.raw">
      <summary>原始输出流</summary>
      <pre ref="raw">{{ state.raw }}</pre>
    </details>
  </section>
</template>

<style scoped>
.generation { min-width:0; border:1px solid #fed7aa; border-left:4px solid #ff6600; border-radius:10px; padding:14px; color:#1b2a41; background:white; font-size:13px }
.progress-head { display:flex; flex-wrap:wrap; gap:10px; align-items:center }
.progress-head span { margin-right:auto; font-variant-numeric:tabular-nums }
strong,[role="alert"] { color:#c2410c }
summary { cursor:pointer; padding:4px 0 }
pre { max-height:150px; overflow:auto; white-space:pre-wrap; overflow-wrap:anywhere; background:#f8fafc; padding:8px; line-height:1.55 }
</style>
