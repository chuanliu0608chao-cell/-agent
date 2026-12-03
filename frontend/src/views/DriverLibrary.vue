<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import DriverPackagePanel from '../components/DriverPackagePanel.vue'
import CatalogPanel from '../components/CatalogPanel.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface DriverItem {
  name: string
  path: string
  rel: string
  category: string
  brand: string
  kind: string
  ext: string
  size: number
}

interface RecommendItem {
  item: DriverItem
  level: string
  score: number
  reason: string
  model: string
  hwid: string
  hint?: string
}

interface Links {
  brands: Record<string, string>
  portals: Record<string, string>
}

interface Library {
  ok: boolean
  error?: string
  root: string
  items: DriverItem[]
  total: number
  truncated: boolean
  brands: string[]
  categories: string[]
  links: Links
}

const root = ref('')
const items = ref<DriverItem[]>([])
const total = ref(0)
const truncated = ref(false)
const brands = ref<string[]>([])
const categories = ref<string[]>([])
const links = ref<Links>({ brands: {}, portals: {} })
const query = ref('')
const category = ref('全部')
const brand = ref('全部')
const loading = ref(false)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const recommend = ref<RecommendItem[]>([])
const recommendReason = ref('')
const brandPick = ref('')
const confirmOpen = ref(false)
const pendingInstall = ref<DriverItem | null>(null)

const kindMeta: Record<string, { icon: string; label: string }> = {
  installer: { icon: 'download', label: '安装程序' },
  archive: { icon: 'layers', label: '压缩包' },
  inf: { icon: 'disc', label: 'INF 驱动' },
  doc: { icon: 'book', label: '文档' },
  video: { icon: 'pulse', label: '视频' },
  other: { icon: 'file', label: '文件' },
}

const levelMeta: Record<string, { label: string; cls: string }> = {
  exact: { label: '精确匹配', cls: 'pass' },
  fuzzy: { label: '模糊匹配', cls: 'warn' },
  low: { label: '仅品牌', cls: 'muted' },
}

function sizeText(size: number): string {
  if (size >= 1048576) return (size / 1048576).toFixed(1) + ' MB'
  if (size >= 1024) return Math.round(size / 1024) + ' KB'
  return `${size} B`
}

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

const filtered = computed(() => {
  let list = items.value
  if (category.value !== '全部') list = list.filter((i) => i.category === category.value)
  if (brand.value !== '全部') list = list.filter((i) => i.brand === brand.value)
  const q = query.value.trim().toLowerCase()
  if (q) {
    list = list.filter(
      (i) => i.name.toLowerCase().includes(q) || i.rel.toLowerCase().includes(q),
    )
  }
  return list
})

const visible = computed(() => filtered.value.slice(0, 200))

async function boot() {
  if (!bridgeAvailable()) {
    try {
      await waitBridge(4000)
    } catch {
      previewMode.value = true
      return
    }
  }
  await refresh()
}

async function refresh() {
  loading.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await call<Library>('get_driver_library')
    root.value = res.root || ''
    items.value = res.items || []
    total.value = res.total || 0
    truncated.value = Boolean(res.truncated)
    brands.value = res.brands || []
    categories.value = res.categories || []
    links.value = res.links || { brands: {}, portals: {} }
    if (!brandPick.value && brands.value.length) brandPick.value = brands.value[0]
    if (res.error) error.value = res.error
    else if (!res.items?.length) toast.value = '驱动库目录为空或不存在，可重新选择目录'
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

async function chooseRoot() {
  try {
    const res = await call<{ ok: boolean; root?: string; error?: string }>('choose_driver_root')
    if (!res.ok) {
      if (res.error && res.error !== '未选择目录') error.value = res.error
      return
    }
    await refresh()
  } catch (err) {
    error.value = msg(err)
  }
}

async function loadRecommend() {
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; items: RecommendItem[]; reason?: string; error?: string }>(
      'recommend_drivers',
    )
    if (!res.ok) throw new Error(res.error || '推荐失败')
    recommend.value = res.items || []
    recommendReason.value = res.reason || ''
  } catch (err) {
    error.value = msg(err)
  }
}

async function openItem(item: DriverItem, select = false) {
  try {
    const res = await call<{ ok: boolean; error?: string }>('open_driver', item.path, select)
    if (!res.ok) error.value = res.error || `无法打开：${item.path}`
  } catch (err) {
    error.value = msg(err)
  }
}

function askInstall(item: DriverItem) {
  pendingInstall.value = item
  confirmOpen.value = true
}

async function doInstall() {
  const item = pendingInstall.value
  confirmOpen.value = false
  if (!item) return
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>('install_driver', item.path)
    if (res.ok) toast.value = res.message || '已启动安装程序'
    else error.value = res.error || '启动失败'
  } catch (err) {
    error.value = msg(err)
  } finally {
    pendingInstall.value = null
  }
}

async function openUrl(url: string) {
  try {
    const res = await call<{ ok: boolean; error?: string }>('open_driver_url', url)
    if (!res.ok) error.value = res.error || `无法打开：${url}`
  } catch (err) {
    error.value = msg(err)
  }
}

function openBrand() {
  const url = links.value.brands[brandPick.value]
  if (url) openUrl(url)
  else error.value = '该品牌暂未配置官网入口，请使用右侧驱动站搜索'
}

onMounted(boot)
</script>

<template>
  <div class="dl">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>驱动库只读取外部目录，并启动你点选的安装程序。</strong>
        <p>不会静默安装、不会自动解压、不会联网下载。安装向导仍由厂商程序完成。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>当前驱动库</h3>
          <p>{{ loading ? '扫描中…' : `共 ${total} 个文件${truncated ? '（已截断）' : ''}` }}</p>
        </div>
        <div class="head-actions">
          <router-link :to="{ name: 'printer_advanced' }" class="btn ghost">
            <AppIcon name="layers" :size="15" />
            高级配置
          </router-link>
          <button class="btn secondary" :disabled="loading" @click="chooseRoot">
            <AppIcon name="folder" :size="15" />
            选择目录
          </button>
          <button class="btn primary" :disabled="loading" @click="refresh">
            <AppIcon name="refresh" :size="15" />
            重新扫描
          </button>
        </div>
      </div>
      <div class="path mono">{{ root || '未设置驱动库目录' }}</div>

      <div class="row">
        <input v-model="query" class="input" placeholder="搜索文件名或路径" />
        <select v-model="category" class="select">
          <option value="全部">全部分类</option>
          <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
        </select>
        <select v-model="brand" class="select">
          <option value="全部">全部品牌</option>
          <option v-for="b in brands" :key="b" :value="b">{{ b }}</option>
        </select>
        <button class="btn ghost" @click="query = ''; category = '全部'; brand = '全部'">清除</button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>根据本次诊断推荐</h3>
          <p>按已安装打印机/驱动名称匹配驱动库目录，仅供人工确认。</p>
        </div>
        <button class="btn secondary" @click="loadRecommend">
          <AppIcon name="pulse" :size="15" />
          生成推荐
        </button>
      </div>

      <p v-if="recommendReason" class="hint">{{ recommendReason }}</p>
      <div v-else-if="!recommend.length" class="hint">点右上角“生成推荐”。</div>
      <div v-else class="recommend-list">
        <div v-for="rec in recommend" :key="rec.item.path" class="file-row">
          <span class="file-icon">
            <AppIcon :name="kindMeta[rec.item.kind]?.icon || 'file'" :size="16" />
          </span>
          <div class="file-text">
            <div class="rec-title">
              <strong>{{ rec.item.name }}</strong>
              <span class="chip" :class="levelMeta[rec.level]?.cls || 'muted'">
                {{ levelMeta[rec.level]?.label || rec.level }}
              </span>
            </div>
            <span>{{ rec.item.rel }}</span>
            <span v-if="rec.model" class="rec-model">型号：{{ rec.model }} · {{ rec.reason }}</span>
            <span v-else class="rec-model">{{ rec.reason }}</span>
            <span v-if="rec.hint" class="rec-hint">{{ rec.hint }}</span>
          </div>
          <button class="btn secondary small" @click="openItem(rec.item)">打开</button>
          <button
            v-if="rec.item.kind === 'installer'"
            class="btn primary small"
            @click="askInstall(rec.item)"
          >
            安装
          </button>
        </div>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>驱动下载入口</h3>
          <p>品牌官网与常用驱动站，仅在点击后打开浏览器。</p>
        </div>
      </div>
      <div class="row">
        <select v-model="brandPick" class="select wide">
          <option v-for="(url, name) in links.brands" :key="name" :value="name">{{ name }}</option>
        </select>
        <button class="btn primary" @click="openBrand">
          <AppIcon name="download" :size="15" />
          打开官网
        </button>
        <button
          v-for="(url, name) in links.portals"
          :key="name"
          class="btn secondary"
          @click="openUrl(url)"
        >
          {{ name }}
        </button>
      </div>
    </section>

    <DriverPackagePanel />
    <CatalogPanel />

    <section class="list-head">
      <h3>驱动与工具（{{ filtered.length }} 项）</h3>
      <span v-if="filtered.length > 200">仅显示前 200</span>
    </section>

    <div v-if="visible.length" class="file-list">
      <article v-for="item in visible" :key="item.path" class="card file-row">
        <span class="file-icon"><AppIcon :name="kindMeta[item.kind]?.icon || 'file'" :size="16" /></span>
        <div class="file-text">
          <strong>{{ item.name }}</strong>
          <span>{{ item.rel }}</span>
        </div>
        <div class="file-meta">
          <span class="chip muted">{{ kindMeta[item.kind]?.label || '文件' }}</span>
          <span>{{ sizeText(item.size) }}</span>
        </div>
        <div class="file-actions">
          <button v-if="item.kind === 'installer'" class="btn primary small" @click="askInstall(item)">
            安装
          </button>
          <button v-else class="btn secondary small" @click="openItem(item)">打开</button>
          <button class="btn ghost small" @click="openItem(item, true)">目录</button>
        </div>
      </article>
    </div>
    <section v-else class="card empty">
      <p>{{ loading ? '正在扫描驱动库…' : '没有匹配的文件，请调整搜索词或切换分类。' }}</p>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmOpen && pendingInstall"
      title="启动驱动安装程序"
      confirm-text="启动安装"
      danger
      @cancel="confirmOpen = false"
      @confirm="doInstall"
    >
      <p>将启动厂商安装程序：</p>
      <p class="mono break">{{ pendingInstall.path }}</p>
      <p>本工具不会静默安装，后续步骤由安装向导完成。是否继续？</p>
    </AppModal>
  </div>
</template>

<style scoped>
.dl {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  background: var(--primary-soft);
  border-color: var(--primary);
  color: var(--primary);
}
.banner strong {
  display: block;
  font-size: 13px;
  color: var(--text);
}
.banner p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.banner .chip {
  margin-left: auto;
}
.block {
  padding: 18px 20px;
}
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
  gap: 8px;
}
.path {
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: 7px;
  background: var(--input);
  border: 1px solid var(--border);
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
}
.mono {
  font-family: Consolas, "Cascadia Mono", monospace;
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
.select.wide {
  min-width: 140px;
}
.hint {
  margin: 14px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.recommend-list {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.file-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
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
.rec-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.rec-title strong {
  min-width: 0;
}
.rec-model {
  color: var(--text-muted);
}
.rec-hint {
  display: block;
  font-size: 11px;
  margin-top: 2px;
  color: var(--text-secondary);
  opacity: .8;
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
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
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
.break {
  word-break: break-all;
}
</style>
