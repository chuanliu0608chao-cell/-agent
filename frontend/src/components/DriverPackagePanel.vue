<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import AppModal from './AppModal.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

type PkgDriver = NonNullable<Awaited<ReturnType<typeof api.driverExportPlan>>['items']>[number]

const items = ref<PkgDriver[]>([])
const selected = ref<Set<string>>(new Set())
const { ensure, previewMode } = useBridge()
const { busy, error, toast, run } = useAsyncAction()
const scanned = ref(false)

const pkgPath = ref('')
const pkgInfo = ref<Awaited<ReturnType<typeof api.driverInspect>> | null>(null)
const pkgSelected = ref<Set<string>>(new Set())
const confirmExport = ref(false)
const confirmImport = ref(false)

const exportable = computed(() => items.value.filter((i) => i.exportable))
const canExport = computed(() => selected.value.size > 0 && !busy.value)
const canImport = computed(() => pkgSelected.value.size > 0 && !busy.value)

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function boot() {
  if (!await ensure()) return
}

async function scan() {
  const res = await run('扫描驱动', async () => {
    const r = await api.driverExportPlan()
    if (!r.ok) throw new Error(r.error || '扫描失败')
    items.value = r.items || []
    scanned.value = true
    selected.value = new Set(exportable.value.map((i) => i.published))
  })
}

function toggle(published: string) {
  const next = new Set(selected.value)
  if (next.has(published)) next.delete(published)
  else next.add(published)
  selected.value = next
}

function askExport() {
  if (canExport.value) confirmExport.value = true
}

async function doExport() {
  confirmExport.value = false
  const res = await run(
    '导出驱动包',
    async () => {
      const r = await api.driverExport([...selected.value])
      if (!r.ok) throw new Error(r.error || '导出失败')
      return r
    },
    {
      toastOnSuccess: (r) =>
        `已导出：${r.path}（${Math.round((r.size || 0) / 1024)} KB）`,
    },
  )
}

async function choosePkg() {
  error.value = ''
  try {
    const picked = await api.chooseDriverPackage()
    if (!picked.ok) {
      if (picked.error && picked.error !== '未选择文件') error.value = picked.error
      return
    }
    pkgPath.value = picked.path || ''
    const info = await api.driverInspect(pkgPath.value)
    if (!info.ok) throw new Error(info.error || '读取驱动包失败')
    pkgInfo.value = info
    pkgSelected.value = new Set(
      (info.valid || []).map((e) => e.published),
    )
  } catch (err) {
    error.value = msg(err)
    pkgInfo.value = null
  }
}

function togglePkg(published: string) {
  const next = new Set(pkgSelected.value)
  if (next.has(published)) next.delete(published)
  else next.add(published)
  pkgSelected.value = next
}

function askImport() {
  if (canImport.value) confirmImport.value = true
}

async function doImport() {
  confirmImport.value = false
  const res = await run(
    '安装驱动',
    async () => {
      const r = await api.driverImport(pkgPath.value, [...pkgSelected.value])
      if (!r.ok) throw new Error(r.error || '安装失败')
      return r
    },
    { toastOnSuccess: (r) => r.verify || r.result || '已执行' },
  )
}

onMounted(boot)
</script>

<template>
  <section class="card block">
    <div class="block-head">
      <div>
        <h3>驱动包（L1）</h3>
        <p>只导出当前打印机用到的 OEM 驱动；只安装校验通过的包内 INF。导出与安装都会弹 UAC。</p>
      </div>
      <div class="head-actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <span v-if="busy" class="chip create">{{ busy }}…</span>
        <button class="btn secondary" :disabled="!!busy" @click="scan">
          <AppIcon name="pulse" :size="15" />
          扫描当前打印机驱动
        </button>
        <button class="btn secondary" :disabled="!!busy" @click="choosePkg">
          <AppIcon name="folder" :size="15" />
          选择驱动包
        </button>
      </div>
    </div>

    <div v-if="scanned" class="table">
      <div class="tr thead">
        <span class="c-check"></span>
        <span class="c-driver">驱动名</span>
        <span class="c-pub">发布名</span>
        <span class="c-sign">签名</span>
      </div>
      <div
        v-for="item in items"
        :key="item.driver"
        class="tr"
        :class="{ selected: selected.has(item.published), clickable: item.exportable }"
        @click="item.exportable && toggle(item.published)"
      >
        <span class="c-check">
          <span class="check" :class="{ on: selected.has(item.published), off: !item.exportable }">
            <AppIcon v-if="selected.has(item.published)" name="check" :size="11" />
          </span>
        </span>
        <span class="c-driver">{{ item.driver }}</span>
        <span class="c-pub">
          <template v-if="item.exportable">{{ item.published }}</template>
          <span v-else class="chip muted">系统内置</span>
        </span>
        <span class="c-sign">{{ item.signer || '—' }}</span>
      </div>
    </div>

    <div v-if="scanned" class="foot-row">
      <button class="btn primary" :disabled="!canExport" @click="askExport">
        <AppIcon name="download" :size="15" />
        导出驱动包
      </button>
      <span>仅导出已安装且签名信息可见的 OEM 驱动；内置驱动不参与。</span>
    </div>

    <template v-if="pkgInfo">
      <div class="pkg-path">{{ pkgPath }}</div>
      <div class="table">
        <div class="tr thead">
          <span class="c-check"></span>
          <span class="c-driver">驱动名</span>
          <span class="c-pub">包内 INF</span>
          <span class="c-sign">签名</span>
        </div>
        <div
          v-for="entry in pkgInfo.valid"
          :key="entry.published"
          class="tr"
          :class="{ selected: pkgSelected.has(entry.published), clickable: entry.found }"
          @click="entry.found && togglePkg(entry.published)"
        >
          <span class="c-check">
            <span class="check" :class="{ on: pkgSelected.has(entry.published), off: !entry.found }">
              <AppIcon v-if="pkgSelected.has(entry.published)" name="check" :size="11" />
            </span>
          </span>
          <span class="c-driver">{{ entry.driver || '—' }}</span>
          <span class="c-pub">{{ entry.inf_rel || '未找到 INF' }}</span>
          <span class="c-sign">{{ entry.signer || '—' }}</span>
        </div>
      </div>
      <div class="foot-row">
        <button class="btn danger" :disabled="!canImport" @click="askImport">
          <AppIcon name="download" :size="15" />
          安装选中驱动
        </button>
        <span>安装前会校验包内路径与 .cat 签名；不会自动创建打印机，打印机请走配置还原。</span>
      </div>
    </template>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmExport"
      title="导出驱动包"
      confirm-text="导出"
      @cancel="confirmExport = false"
      @confirm="doExport"
    >
      <p>将导出 {{ selected.size }} 个 OEM 驱动，并打包为 zip：</p>
      <ul>
        <li v-for="pub in [...selected]" :key="pub">{{ pub }}</li>
      </ul>
      <p>导出需要管理员权限，会弹出 UAC。</p>
    </AppModal>

    <AppModal
      v-if="confirmImport"
      title="安装驱动包"
      confirm-text="安装"
      danger
      @cancel="confirmImport = false"
      @confirm="doImport"
    >
      <p>将安装 {{ pkgSelected.size }} 个驱动包：</p>
      <ul>
        <li v-for="pub in [...pkgSelected]" :key="pub">{{ pub }}</li>
      </ul>
      <p>安装会调用 pnputil /add-driver 并弹出 UAC；不自动创建打印机。</p>
    </AppModal>
  </section>
</template>

<style scoped>
.block {
  display: flex;
  flex-direction: column;
  gap: 0;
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
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.chip.create {
  background: var(--primary-soft);
  color: var(--primary);
}
.table {
  margin-top: 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.tr {
  display: grid;
  grid-template-columns: 30px minmax(180px, 1.4fr) minmax(160px, 1fr) minmax(140px, 1fr);
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 0 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.tr.clickable {
  cursor: pointer;
}
.tr.clickable:hover {
  background: var(--card-hover);
}
.tr.selected {
  background: var(--primary-soft);
}
.c-driver {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.c-pub {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.c-sign {
  font-size: 11px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.check {
  width: 16px;
  height: 16px;
  display: grid;
  place-items: center;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  background: var(--input);
  color: var(--on-primary);
}
.check.on {
  background: var(--primary);
  border-color: var(--primary);
}
.check.off {
  opacity: 0.35;
}
.foot-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
.foot-row span {
  font-size: 11px;
  color: var(--text-muted);
}
.btn.danger {
  background: var(--fail-soft);
  border: 1px solid var(--fail);
  color: var(--fail);
}
.pkg-path {
  margin-top: 14px;
  padding: 8px 10px;
  border-radius: 7px;
  background: var(--input);
  border: 1px solid var(--border);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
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
