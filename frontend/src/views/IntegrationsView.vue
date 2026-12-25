<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Lock, Plug, RefreshCw, ShieldCheck } from 'lucide-vue-next'
import AppBadge from '@/components/ui/AppBadge.vue'
import AppButton from '@/components/ui/AppButton.vue'
import PageHeader from '@/components/ui/PageHeader.vue'
import PageShell from '@/components/ui/PageShell.vue'
import StatePanel from '@/components/ui/StatePanel.vue'
import { api } from '@/api/client'
import { useSessionStore } from '@/stores/session'
import type { IntegrationStatus } from '@/types/api'

import { formatAgentName, formatAiMode, ROLE_LABEL } from '@/utils/labels'
import { canAccessIntegrations } from '@/utils/permissions'

const session = useSessionStore()
const canAccess = computed(() => canAccessIntegrations(session.role))

const loading = ref(true)
const error = ref<string | null>(null)
const status = ref<IntegrationStatus | null>(null)

async function loadStatus() {
  if (!canAccess.value) {
    status.value = null
    error.value = null
    loading.value = false
    return
  }
  loading.value = true
  error.value = null
  try {
    if (!session.me) await session.loadMe()
    status.value = await api.getIntegrationsStatus()
  } catch (err) {
    status.value = null
    error.value = err instanceof Error ? err.message : '加载集成状态失败'
  } finally {
    loading.value = false
  }
}

watch(() => session.roleVersion, loadStatus)
onMounted(loadStatus)
</script>

<template>
  <PageShell>
    <PageHeader
      title="集成状态"
      :badge="status ? `${status.tiers.filter(t => t.configured).length}/${status.tiers.length} 已配置` : undefined"
      :badge-tone="status?.llm_status.configured ? 'success' : 'warning'"
      subtitle="集中查看大模型接入模式与外部能力占位状态（严格脱敏，永不展示密钥）。"
    >
      <template #actions>
        <AppButton variant="secondary" size="md" :loading="loading" @click="loadStatus">
          <RefreshCw :size="15" aria-hidden="true" />
          刷新状态
        </AppButton>
      </template>
    </PageHeader>

    <section v-if="!canAccess" class="surface-card perm-card">
      <Lock :size="18" class="warn-icon" aria-hidden="true" />
      <div>
        <strong>当前身份（{{ ROLE_LABEL[session.role] }}）不可查看系统集成状态</strong>
        <p class="text-aux">请在顶部切换至大老板、校区老板或教务负责人。</p>
      </div>
    </section>

    <div v-else-if="loading" class="surface-card"><StatePanel mode="loading" title="正在读取集成状态…" /></div>
    <div v-else-if="error" class="surface-card"><StatePanel mode="error" title="无法加载状态" :description="error" @retry="loadStatus" /></div>

    <div v-else-if="status" class="int-grid">
      <article class="surface-card int-card">
        <div class="int-card__head">
          <div class="title-row">
            <Plug :size="16" aria-hidden="true" />
            <h2 class="section-title">统一大模型接口（LLM）</h2>
          </div>
          <AppBadge :tone="status.llm_status.mode === 'llm' ? 'success' : 'warning'">
            {{ formatAiMode(status.llm_status.mode) }}
          </AppBadge>
        </div>
        <dl class="kv-grid">
          <dt>是否已配置 Key</dt>
          <dd>{{ status.llm_status.configured ? '已配置（密钥已隐藏）' : '未配置（自动走本地规则降级）' }}</dd>
          <dt>模型标识</dt>
          <dd class="tabular-nums">{{ status.llm_status.model }}</dd>
          <dt>接口域名</dt>
          <dd class="tabular-nums">{{ status.llm_status.base_url_host }}</dd>
        </dl>
        <p class="text-caption inline-note"><ShieldCheck :size="13" aria-hidden="true" /> 配置方式：仅在后端环境配置文件 <code>.env</code> 中设置 <code>LLM_BASE_URL</code> / <code>LLM_API_KEY</code> / <code>LLM_MODEL</code>。</p>
      </article>

      <article v-for="tier in status.tiers" :key="tier.tier" class="surface-card int-card">
        <div class="int-card__head">
          <h2 class="section-title">{{ tier.tier }}</h2>
          <AppBadge :tone="tier.configured ? 'success' : 'warning'">{{ tier.configured ? '已配置' : '未配置' }}</AppBadge>
        </div>
        <dl class="kv-grid">
          <dt>模型标识</dt><dd>{{ tier.model }}</dd>
          <dt>接口域名</dt><dd>{{ tier.base_url_host }}</dd>
          <dt>运行模式</dt><dd>{{ formatAiMode(tier.mode) }}</dd>
          <dt>默认 DeepSeek</dt><dd>{{ tier.using_default_fallback ? '回退默认配置' : '独立路由' }}</dd>
        </dl>
      </article>
      <article v-if="status.usage_summary" class="surface-card int-card usage-card">
        <h2 class="section-title">近期调用统计</h2>
        <dl class="kv-grid">
          <dt>总调用</dt><dd>{{ status.usage_summary.total_calls }}</dd>
          <dt>成功 / 降级</dt><dd>{{ status.usage_summary.ok_count }} / {{ status.usage_summary.fallback_count }}</dd>
          <dt>未配置 / 错误</dt><dd>{{ status.usage_summary.unconfigured_count }} / {{ status.usage_summary.error_count }}</dd>
          <dt>平均耗时</dt><dd>{{ status.usage_summary.avg_latency_ms }} ms</dd>
          <dt>Prompt tokens</dt><dd>{{ status.usage_summary.total_prompt_tokens }}</dd>
          <dt>Completion tokens</dt><dd>{{ status.usage_summary.total_completion_tokens }}</dd>
        </dl>
        <div class="table-frame">
          <table class="data-table">
            <thead><tr><th>Agent</th><th>总调用</th><th>成功</th><th>降级</th><th>未配置</th><th>错误</th><th>平均 ms</th><th>Prompt</th><th>Completion</th></tr></thead>
            <tbody><tr v-for="([agent, metrics]) in Object.entries(status.usage_summary.by_agent).filter(([key]) => key.length > 1)" :key="agent">
              <td :title="agent">{{ formatAgentName(agent) }}</td><td>{{ metrics.total_calls }}</td><td>{{ metrics.ok_count }}</td><td>{{ metrics.fallback_count }}</td><td>{{ metrics.unconfigured_count }}</td><td>{{ metrics.error_count }}</td><td>{{ metrics.avg_latency_ms }}</td><td>{{ metrics.total_prompt_tokens }}</td><td>{{ metrics.total_completion_tokens }}</td>
            </tr></tbody>
          </table>
        </div>
      </article>

      <article class="surface-card int-card">
        <div class="int-card__head">
          <h2 class="section-title">试卷 OCR 识别</h2>
          <AppBadge tone="warning">{{ formatAiMode(status.ocr) }}</AppBadge>
        </div>
        <p class="text-aux">本地暂未接入外部 OCR 服务，当前采用示例识别结果并支持人工增改核分。</p>
      </article>

      <article class="surface-card int-card">
        <div class="int-card__head">
          <h2 class="section-title">语音纪要转写</h2>
          <AppBadge tone="neutral">{{ formatAiMode(status.voice) }}</AppBadge>
        </div>
        <p class="text-aux">可将转写文本粘贴到对应家长会报告的会后记录中。</p>
      </article>

      <article class="surface-card int-card">
        <div class="int-card__head">
          <h2 class="section-title">财务导出 / 对账与数据导入</h2>
          <AppBadge tone="neutral">{{ formatAiMode(status.export) }} / {{ formatAiMode(status.reconciliation) }}</AppBadge>
        </div>
        <p class="text-aux">仅保留占位状态管理，不涉及真实扣课与财务流水写入。</p>
      </article>
    </div>
  </PageShell>
</template>

<style scoped>
.int-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.title-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.perm-card {
  padding: var(--space-4);
  background: var(--color-warning-soft);
  border-color: var(--color-warning-border);
  display: flex;
  gap: var(--space-3);
}

.warn-icon {
  color: var(--color-warning);
}

.int-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--space-4);
}

.int-card {
  padding: var(--space-4) var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.kv-grid {
  margin: 0;
  display: grid;
  grid-template-columns: 120px minmax(0, 1fr);
  gap: var(--space-2);
  font-size: var(--font-size-aux);
}

.kv-grid dt {
  color: var(--color-text-muted);
}

.kv-grid dd {
  margin: 0;
}

.inline-note {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.usage-card { grid-column: 1 / -1; }
.table-frame { overflow-x: auto; }
</style>
