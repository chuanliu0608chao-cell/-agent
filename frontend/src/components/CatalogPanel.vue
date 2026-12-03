<script setup lang="ts">
import { onMounted, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

const enabled = ref(false)
const keyword = ref('')
type CatalogItem = NonNullable<Awaited<ReturnType<typeof api.catalogSearch>>['items']>[number]

const items = ref<CatalogItem[]>([])
const current = ref<CatalogItem | null>(null)
const url = ref('')
const downloaded = ref<Awaited<ReturnType<typeof api.catalogDownload>> | null>(null)
const { ensure, previewMode } = useBridge()
const { busy, error, toast, run } = useAsyncAction()

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function sizeText(size?: number): string {
  if (!size) return ''
  if (size >= 1048576) return (size / 1048576).toFixed(1) + ' MB'
  return Math.round(size / 1024) + ' KB'
}

async function boot() {
  if (!await ensure()) return
  try {
    const res = await api.catalogStatus()
    enabled.value = Boolean(res.enabled)
  } catch {
    enabled.value = false
  }
}

async function toggle() {
  const target = !enabled.value
  try {
    const res = await api.catalogSetEnabled(target)
    if (!res.ok) throw new Error(res.error || '保存失败')
    enabled.value = Boolean(res.enabled)
    if (!enabled.value) {
      items.value = []
      current.value = null
      url.value = ''
      downloaded.value = null
    }
  } catch (err) {
    error.value = msg(err)
  }
}

async function search() {
  if (!keyword.value.trim()) return
  downloaded.value = null
  const res = await run(
    '查询',
    async () => {
      const r = await api.catalogSearch(keyword.value.trim())
      if (!r.ok) throw new Error(r.error || '查询失败')
      items.value = r.items || []
      return r
    },
    {
      toastOnSuccess: (r) =>
        `共 ${r.total ?? items.value.length} 条，显示 ${items.value.length} 条`,
    },
  )
}

async function showUrl(item: CatalogItem) {
  current.value = item
  url.value = ''
  downloaded.value = null
  const res = await run('获取地址', async () => {
    const r = await api.catalogDownloadUrl(item.guid)
    if (!r.ok) throw new Error(r.error || '获取失败')
    url.value = r.url || ''
  })
}

async function download(item: CatalogItem) {
  current.value = item
  url.value = ''
  downloaded.value = null
  const res = await run(
    '下载并校验',
    async () => {
      const r = await api.catalogDownload(item.guid)
      downloaded.value = r
      if (!r.ok) throw new Error(r.error || '下载失败')
      return r
    },
    { toastOnSuccess: () => '下载完成，签名校验通过' },
  )
}

onMounted(boot)
</script>

<template>
  <section class="card block">
    <div class="block-head">
      <div>
        <h3>在线驱动候选（L3）</h3>
        <p>微软 Update Catalog 查询与下载；仅候选展示，不自动安装，下载后强制校验签名。</p>
      </div>
      <div class="head-actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <span v-if="busy" class="chip create">{{ busy }}…</span>
        <label class="switch">
          <input type="checkbox" :checked="enabled" @change="toggle" />
          <span>启用联网</span>
        </label>
      </div>
    </div>

    <p v-if="!enabled" class="hint">
      默认关闭。开启后会向 catalog.update.microsoft.com 发送查询；下载的驱动包只在签名校验通过后保留。
    </p>

    <template v-else>
      <div class="row">
        <input
          v-model="keyword"
          class="input"
          placeholder="型号或关键词，例如 HP LaserJet M404"
          @keyup.enter="search"
        />
        <button class="btn primary" :disabled="!!busy" @click="search">
          <AppIcon name="search" :size="15" />
          搜索
        </button>
      </div>

      <div v-if="items.length" class="table">
        <div class="tr thead">
          <span class="c-title">标题</span>
          <span class="c-products">适用系统</span>
          <span class="c-size">大小</span>
          <span class="c-actions"></span>
        </div>
        <div v-for="item in items" :key="item.guid" class="tr">
          <span class="c-title">
            {{ item.title }}
            <small v-if="item.updated">{{ item.updated }}</small>
          </span>
          <span class="c-products">{{ item.products }}</span>
          <span class="c-size">{{ item.size }}</span>
          <span class="c-actions">
            <button class="btn ghost small" :disabled="!!busy" @click="showUrl(item)">地址</button>
            <button class="btn secondary small" :disabled="!!busy" @click="download(item)">
              下载并校验
            </button>
          </span>
        </div>
      </div>

      <div v-if="url" class="detail">
        <span class="label">下载地址</span>
        <code>{{ url }}</code>
      </div>

      <div v-if="downloaded" class="detail" :class="{ fail: !downloaded.ok }">
        <template v-if="downloaded.ok">
          <span class="label">已下载</span>
          <code>{{ downloaded.cab }}</code>
          <span>文件 {{ downloaded.file_count }} 个 · {{ sizeText(downloaded.size) }}</span>
          <span>签名 {{ (downloaded.signatures || []).join(', ') || '无 .cat' }}</span>
          <span class="hash">SHA256 {{ downloaded.sha256 }}</span>
          <span class="note">仅候选展示；安装请使用 pnputil 白名单动作或驱动包导入。</span>
        </template>
        <template v-else>
          <span class="label">失败</span>
          <code>{{ downloaded.error }}</code>
        </template>
      </div>
    </template>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>
  </section>
</template>

<style scoped>
.block-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.block h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.block-head p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;
}
.switch input {
  accent-color: var(--primary);
}
.chip.create {
  background: var(--primary-soft);
  color: var(--primary);
}
.hint {
  margin: 14px 0 0;
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.6;
}
.row {
  display: flex;
  gap: 8px;
  margin-top: 14px;
}
.input {
  flex: 1;
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.input:focus {
  border-color: var(--primary);
}
.table {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.tr {
  display: grid;
  grid-template-columns: minmax(240px, 2fr) minmax(180px, 1.2fr) 80px 190px;
  align-items: center;
  gap: 8px;
  min-height: 38px;
  padding: 6px 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.c-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.c-title small {
  margin-left: 8px;
  color: var(--text-muted);
  font-size: 11px;
}
.c-products {
  font-size: 11px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.c-size {
  font-size: 11px;
  color: var(--text-muted);
}
.c-actions {
  display: flex;
  justify-content: flex-end;
  gap: 4px;
}
.btn.small {
  height: 26px;
  padding: 0 10px;
  font-size: 11px;
}
.detail {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
}
.detail.fail {
  background: var(--fail-soft);
  border-color: var(--fail);
  color: var(--fail);
}
.label {
  font-size: 11px;
  color: var(--text-muted);
}
.hash {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text-muted);
}
.note {
  color: var(--text-muted);
}
.notice {
  margin: 12px 0 0;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
  word-break: break-all;
}
.notice.fail {
  background: var(--fail-soft);
  color: var(--fail);
}
.notice.pass {
  background: var(--pass-soft);
  color: var(--pass);
}
</style>
