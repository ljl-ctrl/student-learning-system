<script setup lang="ts">
import { ref } from 'vue'
import { UploadCloud } from 'lucide-vue-next'

const props = defineProps<{
  accept: string
  hint: string
  title?: string
  disabled?: boolean
  multiple?: boolean
  maxMb?: number
}>()
const emit = defineEmits<{ select: [files: File[]] }>()
const dragging = ref(false)
const error = ref('')

function select(files: FileList | null | undefined) {
  dragging.value = false
  if (props.disabled || !files?.length) return
  const list = Array.from(files)
  const extensions = props.accept.split(',')
  const limit = props.maxMb
  if (!props.multiple && list.length > 1) error.value = '请一次选择一个文件'
  else if (list.some(file => !extensions.some(ext => file.name.toLowerCase().endsWith(ext)))) {
    error.value = '文件格式不支持，请检查后重新选择'
  } else if (limit && list.some(file => file.size > limit * 1024 * 1024)) {
    error.value = '文件大小不能超过 ' + limit + ' MB'
  } else {
    error.value = ''
    emit('select', list)
  }
}

function pick(event: Event) {
  const input = event.target as HTMLInputElement
  select(input.files)
  input.value = ''
}
</script>

<template>
  <label class="dropzone" :class="{ dragging, disabled }"
    @dragover.prevent="dragging = !disabled" @dragleave="dragging = false"
    @drop.prevent="select($event.dataTransfer?.files)">
    <input type="file" :accept="accept" :multiple="multiple" :disabled="disabled" @change="pick" />
    <UploadCloud :size="24" aria-hidden="true" />
    <strong>{{ title || '点击或拖拽上传 PDF / 图片' }}</strong>
    <span class="text-caption">{{ hint }}</span>
    <span v-if="error" role="alert">{{ error }}</span>
  </label>
</template>

<style scoped>
.dropzone {
  display: flex;
  position: relative;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
  padding: var(--space-4);
  border-radius: var(--radius-md);
  border: 1.5px dashed var(--color-border-strong);
  color: var(--color-primary);
  background: var(--color-surface-subtle);
  overflow-wrap: anywhere;
}
.dropzone:not(.disabled):is(:hover, :focus-within, .dragging) {
  border-color: var(--color-primary);
  background: var(--upload-bg);
}
.dropzone.disabled { opacity: .65; }
.dropzone input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.dropzone input:disabled { cursor: not-allowed; }
[role="alert"] { color: var(--color-danger); }
</style>
