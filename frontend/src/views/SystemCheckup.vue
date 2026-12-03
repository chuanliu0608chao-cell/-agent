<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

type Result = api.SystemCheckupResult

const router = useRouter()
const { ensure, previewMode } = useBridge()
const { busy, error, toast, run: runAction } = useAsyncAction()

const days = ref(7)
const result = ref<Result | null>(null)
const expanded = ref('')
const bsod = ref<any>(null)

const statusMeta: Record<string, { label: string; cls: string }> = {
  PASS: { label: '正常', cls: 'pass' },
  WARN: { label: '需关注', cls: 'warn' },
  FAIL: { label: '异常', cls: 'fail' },
  UNKNOWN: { label: '未知', cls: 'muted' },
}

const portRows = computed(() => {
  if (!result.value) return []
  const listening = result.value.ports.listening || []
  return result.value.watch_ports.map((item) => ({
    ...item,
    rows: listening.filter((row) => Number(row.port) === Number(item.port)),
  }))
})

const serviceRows = computed(() => result.value?.services || [])
const startupRows = computed(() => result.value?.startup_items?.items || [])
const diskRows = computed(() => result.value?.disk_health?.disks || [])

function fmtSize(bytes: number): string {
  if (!bytes) return '—'
  if (bytes >= 1073741824) return (bytes / 1073741824).toFixed(1) + ' GB'
  return (bytes / 1048576).toFixed(0) + ' MB'
}

function runService(row: { status?: string }): boolean {
  return String(row.status || '').toLowerCase() === 'running'
}

function toggle(key: string) {
  expanded.value = expanded.value === key ? '' : key
}

async function boot() {
  await ensure()
}

async function run() {
  if (previewMode.value) {
    error.value = '浏览器预览模式没有后端，请在应用窗口中运行。'
    return
  }
  const res = await runAction(
    '系统体检',
    async () => {
      const r = await api.systemCheckup(Number(days.value) || 7)
      if (!r.ok) throw new Error((r as any).error || '系统体检失败')
      return r
    },
    { toastOnSuccess: (r) => `体检完成 · 耗时 ${r.elapsed_ms}ms` },
  )
  if (res) result.value = res
}

async function exportEvidence() {
  if (previewMode.value) return
  await runAction(
    '导出证据包',
    async () => {
      const r = await api.exportEvidence()
      if (!r.ok) throw new Error(r.error || '导出失败')
      return r
    },
    { toastOnSuccess: (r) => `证据包已导出：${r.path || ''}` },
  )
}

async function loadBsod() {
  if (previewMode.value) return
  const res = await runAction(
    '扫描蓝屏',
    async () => {
      const r = await api.bsodScan(4)
      if (!r.ok) throw new Error(r.error || '扫描失败')
      return r
    },
    {
      toastOnSuccess: (r) =>
        r.analyzed?.length ? `解析 ${r.analyzed.length} 个 dump` : '没有可解析的 minidump',
    },
  )
  if (res) bsod.value = res
}

function goRepair() {
  router.push({ name: 'repair' })
}

onMounted(boot)
</script>

<template>
  <div class="sys">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>系统体检只读：只查端口、服务、事件日志、磁盘健康与开机启动项，不改服务、注册表或网络。</strong>
        <p>用于判断“打印不通”是打印链路、共享端口、服务依赖，还是蓝屏/硬件/磁盘导致的系统性问题。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <button class="btn ghost small" @click="exportEvidence">导出证据包</button>
        <button class="btn ghost small" @click="router.push({ name: 'diagnosis' })">返回诊断</button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>系统体检</h3>
          <p v-if="result?.timestamp">最近一次：{{ result.timestamp }} · {{ result.events_total }} 条事件</p>
          <p v-else>端口监听、服务依赖与失败事件、蓝屏与磁盘/硬件日志；默认看最近 7 天。</p>
        </div>
        <div class="actions">
          <select v-model.number="days" class="select">
            <option :value="7">最近 7 天</option>
            <option :value="14">最近 14 天</option>
            <option :value="30">最近 30 天</option>
          </select>
          <button class="btn primary" :disabled="!!busy" @click="run">
            <AppIcon name="pulse" :size="15" />
            {{ busy ? '体检中…' : '开始体检' }}
          </button>
        </div>
      </div>
    </section>

    <section v-if="!!busy" class="card block progress">
      <span class="spinner" />
      <div>
        <strong>正在采集</strong>
        <p>端口监听 → 服务状态与依赖 → 事件日志聚合，约 8–15 秒。</p>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <template v-if="result">
      <section class="summary card">
        <span class="chip pass">PASS {{ result.counts.PASS || 0 }}</span>
        <span class="chip warn">WARN {{ result.counts.WARN || 0 }}</span>
        <span class="chip fail">FAIL {{ result.counts.FAIL || 0 }}</span>
        <span class="muted">监听端口 {{ result.ports.total }} · 关注端口命中 {{ result.ports.listening.length }} · TIME_WAIT {{ result.ports.time_wait }}</span>
      </section>

      <div class="section-head">
        <h3>体检结论</h3>
        <span>按打印链路优先级排序</span>
      </div>
      <article
        v-for="item in result.checks"
        :key="item.name"
        class="check card"
        :class="'v-' + String(item.status).toLowerCase()"
      >
        <span class="bar" />
        <div class="check-body">
          <div class="check-top">
            <strong>{{ item.name }}</strong>
            <span class="chip" :class="statusMeta[item.status]?.cls || 'muted'">
              {{ statusMeta[item.status]?.label || item.status }} {{ item.status }}
            </span>
          </div>
          <p>{{ item.detail }}</p>
          <div v-if="item.action_id" class="check-foot">
            <span>建议动作：{{ item.action_id }}</span>
            <button class="btn ghost small" @click="goRepair">去修复</button>
          </div>
        </div>
      </article>

      <div class="section-head">
        <h3>端口矩阵</h3>
        <span>打印与共享相关端口；显示占用进程，便于排查端口冲突</span>
      </div>
      <section class="card block">
        <div class="table">
          <div class="tr thead ports">
            <span>端口</span><span>用途</span><span>状态</span><span>监听地址</span><span>占用进程</span>
          </div>
          <div v-for="item in portRows" :key="item.port" class="tr ports">
            <span class="mono">{{ item.port }}</span>
            <span class="muted">{{ item.label }}</span>
            <span>
              <span class="chip" :class="item.rows.length ? 'pass' : 'muted'">
                {{ item.rows.length ? '监听' : '未监听' }}
              </span>
            </span>
            <span class="mono">{{ item.rows.map((r) => r.address).join('、') || '—' }}</span>
            <span class="mono">
              {{ item.rows.map((r) => `${r.process || '未知'}(${r.pid})`).join('、') || '—' }}
            </span>
          </div>
        </div>
      </section>

      <div class="section-head">
        <h3>服务健康</h3>
        <span>打印与共享依赖的关键服务</span>
      </div>
      <section class="card block">
        <div class="table">
          <div class="tr thead svc">
            <span>服务</span><span>状态</span><span>启动类型</span><span>依赖</span>
          </div>
          <div v-for="row in serviceRows" :key="row.name" class="tr svc">
            <span>
              <strong>{{ row.name }}</strong>
              <span class="muted display">{{ row.display }}</span>
            </span>
            <span>
              <span class="chip" :class="runService(row) ? 'pass' : 'fail'">{{ row.status }}</span>
            </span>
            <span class="muted">{{ row.start }}</span>
            <span class="mono">
              {{ (row.deps || []).map((d) => `${d.name}(${d.status})`).join('、') || '—' }}
            </span>
          </div>
        </div>
      </section>

      <div class="section-head">
        <h3>开机启动项</h3>
        <span>注册表 Run/RunOnce 与启动文件夹；只读枚举，不自动修改</span>
      </div>
      <section class="card block">
        <p v-if="result.startup_items?.error" class="hint">{{ result.startup_items.error }}</p>
        <div v-else-if="startupRows.length" class="table">
          <div class="tr thead startup"><span>来源</span><span>名称</span><span>值 / 路径</span></div>
          <div v-for="(item, idx) in startupRows" :key="idx" class="tr startup">
            <span class="muted">{{ item.source }}</span>
            <strong>{{ item.name }}</strong>
            <span class="mono">{{ item.value }}</span>
          </div>
        </div>
        <p v-else class="hint">未检测到 Run/RunOnce/启动文件夹项。</p>
      </section>

      <div class="section-head">
        <h3>磁盘健康</h3>
        <span>SMART / 存储控制器健康状态；只读，不修改磁盘</span>
      </div>
      <section class="card block">
        <p v-if="result.disk_health?.error" class="hint">{{ result.disk_health.error }}</p>
        <div v-else-if="diskRows.length" class="table">
          <div class="tr thead startup"><span>磁盘</span><span>类型 / 容量</span><span>健康状态</span></div>
          <div v-for="(item, idx) in diskRows" :key="idx" class="tr startup">
            <span class="muted">{{ item.disk }}</span>
            <span>{{ item.media || '—' }} · {{ fmtSize(item.size) }}</span>
            <strong :style="{ color: item.status === 'PASS' ? 'var(--pass)' : item.status === 'FAIL' ? 'var(--fail)' : 'var(--warn)' }">{{ item.health }}</strong>
          </div>
        </div>
        <p v-else class="hint">未采集到物理磁盘信息。</p>
      </section>

      <div class="section-head">
        <h3>蓝屏记录</h3>
        <span>C:\Windows\Minidump 解析；只读，不上传 dump</span>
      </div>
      <section class="card block">
        <div class="block-head">
          <div>
            <h3>蓝屏 dump</h3>
            <p>读取 BugCheck 代码、参数与可疑模块；目录无权限时会如实提示。</p>
          </div>
          <button class="btn secondary" :disabled="!!busy" @click="loadBsod">
            <AppIcon name="folder" :size="15" />
            {{ busy === '扫描蓝屏' ? '解析中…' : '扫描蓝屏记录' }}
          </button>
        </div>
        <template v-if="bsod">
          <p v-if="bsod.error" class="hint">{{ bsod.error }}</p>
          <div v-if="bsod.dumps.length" class="table dump-table">
            <div class="tr thead dump"><span>文件</span><span>时间</span><span>大小</span></div>
            <div v-for="item in bsod.dumps" :key="item.path" class="tr dump">
              <span class="mono">{{ item.name }}</span>
              <span class="muted">{{ item.mtime }}</span>
              <span class="muted">{{ item.size_mb }} MB</span>
            </div>
          </div>
          <p v-else class="hint">没有找到 dump 文件。</p>
          <div v-for="item in bsod.analyzed" :key="item.path" class="bsod">
            <div class="bsod-head">
              <span class="chip fail">{{ item.bugcheck }}</span>
              <strong>{{ item.bugcheck_name }}</strong>
              <span class="muted">{{ item.name }}</span>
            </div>
            <p>{{ item.hint }}</p>
            <p class="muted">参数：{{ (item.params || []).join(' / ') || '—' }}</p>
            <p v-if="(item.suspects || []).length" class="warn-text">
              可疑模块：{{ item.suspects.join('、') }}
            </p>
            <p v-if="item.format_note" class="muted">{{ item.format_note }}</p>
          </div>
          <div v-for="item in bsod.failed || []" :key="item.name" class="bsod failed">
            <div class="bsod-head">
              <span class="chip warn">无法解析</span>
              <strong>{{ item.name }}</strong>
            </div>
            <p>{{ item.error }}</p>
          </div>
        </template>
        <p v-else class="hint">点“扫描蓝屏记录”读取本机最近的 minidump；解析失败不影响其他体检项。</p>
      </section>

      <div class="section-head">
        <h3>事件日志聚合</h3>
        <span>最近 {{ result.days }} 天 · 按 provider + 事件 ID 归类</span>
      </div>
      <section class="card block">
        <div v-if="result.groups.length" class="groups">
          <div
            v-for="group in result.groups"
            :key="group.provider + group.id"
            class="group"
            @click="toggle(group.provider + group.id)"
          >
            <div class="group-head">
              <span class="chip" :class="group.level === '错误' ? 'fail' : group.level === '警告' ? 'warn' : 'muted'">
                {{ group.level || '信息' }}
              </span>
              <strong>{{ group.label || group.provider }}</strong>
              <code>{{ group.provider }} · {{ group.id }}</code>
              <span class="count">×{{ group.count }}</span>
              <span class="time">{{ group.last }}</span>
            </div>
            <div v-if="expanded === group.provider + group.id" class="samples">
              <p v-for="(sample, idx) in group.samples" :key="idx">{{ sample }}</p>
            </div>
          </div>
        </div>
        <p v-else class="hint">最近 {{ result.days }} 天没有命中关注事件。</p>
      </section>
    </template>

    <section v-else-if="!busy && !error" class="card empty">
      <p>尚未体检</p>
      <span>点上方「开始体检」，只读采集端口、服务、系统日志与开机启动项；不会修改任何系统配置。</span>
      <button class="btn primary" @click="run">开始体检</button>
    </section>
  </div>
</template>

<style scoped>
.sys {
  display: flex;
  flex-direction: column;
  gap: 10px;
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
.banner .actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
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
  align-items: center;
  gap: 8px;
}
.select {
  height: 32px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
}
.progress {
  display: flex;
  align-items: center;
  gap: 14px;
}
.spinner {
  width: 20px;
  height: 20px;
  flex: 0 0 20px;
  border: 2px solid var(--primary-soft);
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.progress p {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.summary {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 18px;
  font-size: 12px;
  flex-wrap: wrap;
}
.section-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 8px;
}
.section-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.section-head span {
  font-size: 11px;
  color: var(--text-muted);
}
.check {
  display: flex;
  overflow: hidden;
}
.check .bar {
  width: 3px;
  flex: 0 0 3px;
  background: var(--text-muted);
}
.check.v-pass .bar {
  background: var(--pass);
}
.check.v-warn .bar {
  background: var(--warn);
}
.check.v-fail .bar {
  background: var(--fail);
}
.check-body {
  padding: 12px 16px;
  flex: 1;
  min-width: 0;
}
.check-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.check-top strong {
  font-size: 13px;
}
.check-body p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.check-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.check-foot .btn {
  margin-left: auto;
}
.table {
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.tr {
  display: grid;
  gap: 8px;
  align-items: center;
  padding: 8px 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.tr.ports {
  grid-template-columns: 64px 110px 84px 1fr 1.2fr;
}
.tr.svc {
  grid-template-columns: 1.2fr 90px 100px 2fr;
}
.tr.startup {
  grid-template-columns: 160px 200px 1fr;
}
.tr.dump {
  grid-template-columns: 1.2fr 1fr 100px;
}
.bsod {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--fail-soft);
  border: 1px solid var(--fail);
  font-size: 12px;
}
.bsod-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.bsod p {
  margin: 6px 0 0;
  color: var(--text-secondary);
  line-height: 1.6;
}
.warn-text {
  color: var(--warn) !important;
}
.bsod.failed {
  background: var(--surface-alt);
  border-color: var(--border);
}
.mono {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.muted {
  color: var(--text-muted);
  font-size: 11px;
}
.display {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.groups {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.group {
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  cursor: pointer;
}
.group-head {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  flex-wrap: wrap;
}
.group-head strong {
  font-size: 12px;
}
.group-head code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
}
.group-head .count {
  margin-left: auto;
  color: var(--text-secondary);
  font-size: 11px;
}
.group-head .time {
  font-size: 10px;
  color: var(--text-muted);
}
.samples {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--border);
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.samples p {
  margin: 0 0 6px;
  word-break: break-all;
}
.hint {
  margin: 10px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.empty {
  padding: 36px 24px;
  text-align: center;
}
.empty p {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.empty span {
  display: block;
  margin: 6px auto 14px;
  max-width: 560px;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.btn.small {
  height: 26px;
  padding: 0 10px;
  font-size: 11px;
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
</style>
