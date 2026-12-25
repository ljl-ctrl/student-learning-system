<script setup lang="ts">
import FileDropzone from '@/components/ui/FileDropzone.vue'
import { ref } from 'vue'
import { preparePaperImages } from '@/utils/paperCoverage'

const props = defineProps<{ images: string[]; pdfBase64?: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:images': [images: string[]]; 'update:pdfBase64': [value: string]; reading: [value: boolean]; selected: [name: string] }>()
const reading = ref(false)
const messages = ref<string[]>([])
async function pick(files: File[]) {
  if (!files.length || reading.value || props.disabled) return
  reading.value = true
  emit('reading', true)
  try {
    const result = await preparePaperImages(files)
    messages.value = result.messages
    if (!result.images.length && !result.pdfBase64) return
    emit('update:images', result.images)
    emit('update:pdfBase64', result.pdfBase64 || '')
    emit('selected', files.map(f => f.name).join('、').slice(0, 255))
  } finally {
    reading.value = false
    emit('reading', false)
  }
}
</script>

<template>
  <div class="image-input">
    <FileDropzone multiple accept=".jpg,.jpeg,.png,.webp,.pdf" :disabled="disabled || reading"
      hint="单份 PDF 或多张 JPG、PNG、WebP 图片，建议单文件不超过 10 MB" @select="pick" />
    <p v-if="reading" class="text-caption">正在预处理试卷…</p>
    <p v-for="message in messages" :key="message" class="text-caption" role="status">{{ message }}</p>
    <div v-if="images.length || pdfBase64" class="thumbnails">
      <span v-if="pdfBase64" class="text-caption">已选择完整 PDF</span>
      <img v-for="(src, i) in images" :key="i" :src="src" :alt="'试卷第 ' + (i + 1) + ' 张'" />
      <button class="action-link" type="button" :disabled="disabled || reading" @click="emit('update:images', []); emit('update:pdfBase64', ''); messages = []">{{ pdfBase64 ? '移除 PDF' : '清空图片' }}</button>
    </div>
  </div>
</template>

<style scoped>
.image-input { display: grid; gap: var(--space-2); }
.thumbnails { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
.thumbnails img { width: 90px; height: 110px; object-fit: contain; border: 1px solid var(--color-border); }
</style>
