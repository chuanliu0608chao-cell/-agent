<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface ManualItem {
  name: string
  path: string
  rel: string
  brand: string
  kind: string
  ext: string
  size: number
}

const router = useRouter()
const root = ref('')
const items = ref<ManualItem[]>([])
const truncated = ref(false)
const query = ref('')
const brand = ref('全部')
const kind = ref('全部')
const loading = ref(false)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const deps = ref<Record<string, boolean>>({})
const recommend = ref<ManualItem[]>([])
const recommendReason = ref('')
const draftOpen = ref(false)
const draftName = ref('')
const draftText = ref('')
const draftPath = ref('')
const draftPages = ref(0)
const saving = ref(false)

const kindMeta: Record<string, { label: string; icon: string }> = {
  pdf: { label: 'PDF 手册', icon: 'book' },
  html: { label: '网页教程', icon: 'file' },
  text: { label: '文本资料', icon: 'file' },
  doc: { label: '文档', icon: 'book' },
  archive: { label: '压缩包', icon: 'layers' },
  binary: { label: '程序/固件', icon: 'disc' },
  image: { label: '图片', icon: 'layers' },
  other: { label: '文件', icon: 'file' },
}

const brands = computed(() =>
  [...new Set(items.value.map((i) => i.brand).filter(Boolean))].sort(),
)
const kinds = computed(() =>
  [...new Set(items.value.map((i) => i.kind).filter(Boolean))].sort(),
)
const filtered = computed(() => {
  let list = items.value
  if (brand.value !== '全部') list = list.filter((i) => i.brand === brand.value)
  if (kind.value !== '全部') list = list.filter((i) => i.kind === kind.value)
  const q = query.value.trim().toLowerCase()
  if (q) {
    list = list.filter(
      (i) => i.name.toLowerCase().includes(q) || i.rel.toLowerCase().includes(q),
    )
  }
  return list
})
const visible = computed(() => filtered.value.slice(0, 200))
const hasPdfParser = computed(() => Boolean(deps.value.pypdf || deps.value.pdfplumber))

function sizeText(size: number): string {
  if (size >= 1048576) return (size / 1048576).toFixed(1) + ' MB'
  if (size >= 1024) return Math.round(size / 1024) + ' KB'
  return `${size} B`
}

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function boot() {
  if (!bridgeAvailable()) {
    try {
      await waitBridge(4000)
    } catch {
      previewMode.value = true
      return
    }
  }
  try {
    const rootRes = await call<{ ok: boolean; root: string }>('manual_root')
    if (rootRes.ok) root.value = rootRes.root
    const depRes = await call<{ ok: boolean; deps: Record<string, boolean> }>(
      'manual_dependencies',
    )
    if (depRes.ok) deps.value = depRes.deps || {}
  } catch {
    /* 保持默认 */
  }
  await scan()
}

async function scan() {
  loading.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{
      ok: boolean
      root: string
      items: ManualItem[]
      truncated: boolean
      error?: string
    }>('manual_scan')
    root.value = res.root || root.value
    items.value = res.items || []
    truncated.value = Boolean(res.truncated)
    if (!res.ok) error.value = res.error || '扫描失败'
    else toast.value = `共 ${items.value.length} 份资料`
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

async function chooseRoot() {
  try {
    const res = await call<{ ok: boolean; root?: string; error?: string }>(
      'manual_choose_root',
    )
    if (!res.ok) {
      if (res.error && res.error !== '未选择目录') error.value = res.error
      return
    }
    await scan()
  } catch (err) {
    error.value = msg(err)
  }
}

async function loadRecommend() {
  toast.value = ''
  try {
    const res = await call<{
      ok: boolean
      items: ManualItem[]
      reason?: string
      error?: string
    }>('manual_recommend')
    if (!res.ok) throw new Error(res.error || '推荐失败')
    recommend.value = res.items || []
    recommendReason.value = res.reason || ''
  } catch (err) {
    error.value = msg(err)
  }
}

async function openItem(item: ManualItem) {
  try {
    const res = await call<{ ok: boolean; error?: string }>('manual_open', item.path)
    if (!res.ok) error.value = res.error || `无法打开：${item.path}`
  } catch (err) {
    error.value = msg(err)
  }
}

async function extractItem(item: ManualItem) {
  if (!hasPdfParser.value) {
    error.value = '抽取 PDF 文本需要 pypdf 或 pdfplumber；请先安装后再试'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const res = await call<{
      ok: boolean
      text?: string
      pages?: number
      errors?: string[]
      truncated?: boolean
      error?: string
    }>('manual_extract', item.path)
    if (!res.ok) throw new Error(res.error || '未抽取到文本')
    draftName.value = item.name
    draftText.value = res.text || ''
    draftPages.value = res.pages || 0
    draftPath.value = ''
    draftOpen.value = true
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

async function saveDraft() {
  const content = draftText.value.trim()
  if (!content) {
    error.value = '内容为空，没有可保存的文本'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; path: string; error?: string }>(
      'manual_save_draft', draftName.value, content,
    )
    if (!res.ok) throw new Error(res.error || '保存失败')
    draftPath.value = res.path
    toast.value = `草稿已保存：${res.path}`
  } catch (err) {
    error.value = msg(err)
  } finally {
    saving.value = false
  }
}

async function copyDraft() {
  try {
    await navigator.clipboard.writeText(draftText.value)
    toast.value = '已复制到剪贴板'
  } catch {
    toast.value = '复制失败，请手动选择文本'
  }
}

function clearFilters() {
  query.value = ''
  brand.value = '全部'
  kind.value = '全部'
}

onMounted(boot)
</script>

<template>
  <div class="ml">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>手册库只读取外部目录并打开文档；PDF 文本抽取会生成草稿，需人工校对后才进入知识库。</strong>
        <p>不会执行手册目录中的任何脚本或固件。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      <span v-if="loading" class="chip create">扫描中…</span>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>维修与故障排除资料</h3>
          <p>{{ loading ? '扫描中…' : `共 ${items.length} 份资料${truncated ? '（已截断）' : ''}` }}</p>
        </div>
        <div class="actions">
          <button class="btn secondary" :disabled="loading" @click="chooseRoot">
            <AppIcon name="folder" :size="15" />
            选择目录
          </button>
          <button class="btn primary" :disabled="loading" @click="scan">
            <AppIcon name="refresh" :size="15" />
            重新扫描
          </button>
        </div>
      </div>
      <div class="path">{{ root || '未设置手册目录' }}</div>

      <div class="row">
        <input v-model="query" class="input" placeholder="搜索手册名称或相对路径" />
        <select v-model="brand" class="select">
          <option value="全部">全部品牌</option>
          <option v-for="b in brands" :key="b" :value="b">{{ b }}</option>
        </select>
        <select v-model="kind" class="select">
          <option value="全部">全部类型</option>
          <option v-for="k in kinds" :key="k" :value="k">{{ kindMeta[k]?.label || k }}</option>
        </select>
        <button class="btn ghost" @click="clearFilters">清除</button>
      </div>

      <p v-if="!hasPdfParser" class="hint">
        未检测到 pypdf / pdfplumber，PDF 文本抽取不可用。安装：
        <code>C:\Python312\python.exe -m pip install pypdf pdfplumber</code>
      </p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>根据本次诊断推荐手册</h3>
          <p>按品牌/型号关键词匹配手册库，仅供人工确认。</p>
        </div>
        <button class="btn secondary" @click="loadRecommend">
          <AppIcon name="pulse" :size="15" />
          生成推荐
        </button>
      </div>
      <p v-if="recommendReason" class="hint">{{ recommendReason }}</p>
      <div v-else-if="recommend.length" class="rec-list">
        <div v-for="item in recommend" :key="item.path" class="file-row">
          <span class="file-icon">
            <AppIcon :name="kindMeta[item.kind]?.icon || 'file'" :size="16" />
          </span>
          <div class="file-text">
            <strong>{{ item.name }}</strong>
            <span>{{ item.rel }}</span>
          </div>
          <button class="btn ghost small" @click="openItem(item)">打开</button>
          <button
            v-if="item.kind === 'pdf'"
            class="btn primary small"
            :disabled="loading"
            @click="extractItem(item)"
          >
            抽取文本
          </button>
        </div>
      </div>
      <p v-else class="hint">点右上角“生成推荐”。</p>
    </section>

    <section class="list-head">
      <h3>手册与资料（{{ filtered.length }} 项）</h3>
      <span v-if="filtered.length > 200">仅显示前 200</span>
    </section>

    <div v-if="visible.length" class="file-list">
      <article v-for="item in visible" :key="item.path" class="card file-row">
        <span class="file-icon">
          <AppIcon :name="kindMeta[item.kind]?.icon || 'file'" :size="16" />
        </span>
        <div class="file-text">
          <strong>{{ item.name }}</strong>
          <span>{{ item.rel }}</span>
        </div>
        <div class="file-meta">
          <span class="chip muted">{{ kindMeta[item.kind]?.label || '文件' }}</span>
          <span>{{ sizeText(item.size) }}</span>
        </div>
        <div class="file-actions">
          <button
            v-if="item.kind === 'pdf'"
            class="btn secondary small"
            :disabled="loading"
            @click="extractItem(item)"
          >
            抽取
          </button>
          <button class="btn primary small" @click="openItem(item)">打开</button>
        </div>
      </article>
    </div>
    <section v-else class="card empty">
      <p>{{ loading ? '正在扫描手册目录…' : '没有匹配的手册，请调整搜索或切换品牌。' }}</p>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="draftOpen"
      wide
      :title="`PDF 文本草稿 - ${draftName}`"
      confirm-text="保存草稿"
      @cancel="draftOpen = false"
      @confirm="saveDraft"
    >
      <p class="draft-note">
        抽取 {{ draftPages }} 页文本；保存后写入草稿目录，不会自动进入知识库。请人工校对。
      </p>
      <textarea v-model="draftText" class="draft" spellcheck="false" />
      <p v-if="draftPath" class="draft-path">已保存：{{ draftPath }}</p>
      <button class="btn ghost small" @click="copyDraft">复制到剪贴板</button>
    </AppModal>
  </div>
</template>

<style scoped>
.ml {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  background: var(--surface-alt);
  border-color: var(--border);
}
.banner strong {
  display: block;
  font-size: 13px;
  color: var(--text);
}
.banner p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.banner .chip {
  margin-left: auto;
}
.chip.create {
  background: var(--primary-soft);
  color: var(--primary);
}
.block {
  padding: 18px 20px;
}
.block-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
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
.actions {
  display: flex;
  gap: 8px;
}
.path {
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: 7px;
  background: var(--input);
  border: 1px solid var(--border);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.input {
  flex: 1;
  min-width: 180px;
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
.select {
  height: 32px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.hint {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.hint code {
  color: var(--text-secondary);
  word-break: break-all;
}
.rec-list,
.file-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 12px;
}
.list-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 4px;
}
.list-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.list-head span {
  font-size: 11px;
  color: var(--text-muted);
}
.file-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
}
.file-icon {
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: var(--primary-soft);
  color: var(--primary);
}
.file-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.file-text strong {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.file-text span {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.file-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.file-actions {
  display: flex;
  gap: 4px;
}
.btn.small {
  height: 27px;
  padding: 0 11px;
  font-size: 11px;
}
.empty {
  padding: 34px;
  text-align: center;
  font-size: 12px;
  color: var(--text-muted);
}
.notice {
  margin: 0;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
}
.notice.fail {
  background: var(--fail-soft);
  color: var(--fail);
}
.notice.pass {
  background: var(--pass-soft);
  color: var(--pass);
}
.draft-note {
  margin: 0 0 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.draft {
  width: 100%;
  height: 320px;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 12px;
  line-height: 1.6;
  resize: vertical;
  outline: none;
}
.draft:focus {
  border-color: var(--primary);
}
.draft-path {
  margin: 8px 0;
  font-size: 11px;
  color: var(--pass);
  word-break: break-all;
}
</style>