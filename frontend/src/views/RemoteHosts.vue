<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

const router = useRouter()
const { ensure } = useBridge()
const { error, toast } = useAsyncAction()

const activeTab = ref('hosts')
const hosts = ref<any[]>([])
const newHost = ref({ host: '', user: '', password: '', port: 5985 })
const showAddForm = ref(false)
const diagResults = ref<any>(null)
const diagBusy = ref(false)
const selectedHost = ref<any>(null)
const services = ref<any[]>([])
const serviceBusy = ref(false)
const serviceFilter = ref('all')
const processes = ref<any[]>([])
const processBusy = ref(false)
const assetCsv = ref('')
const assetBusy = ref(false)
const eventResults = ref<any>(null)
const eventBusy = ref(false)
const eventMethod = ref<'auto' | 'wec' | 'winrm'>('auto')
const eventDetailHosts = computed(() => {
  if (!eventResults.value) return []
  return (eventResults.value.results || []).filter((r: any) => r.ok && r.events?.length)
})

function addHost() {
  if (!newHost.value.host.trim()) return
  hosts.value.push({ ...newHost.value })
  newHost.value = { host: '', user: '', password: '', port: 5985 }
  showAddForm.value = false
}
function removeHost(i: number) { hosts.value.splice(i, 1) }
function scoreColor(s: number) { return s >= 80 ? 'pass' : s >= 50 ? 'warn' : 'fail' }

async function runBatchDiagnosis() {
  if (!hosts.value.length) { toast.value = '请先添加主机'; return }
  diagBusy.value = true; diagResults.value = null
  try {
    const r = await api.remoteBatchDiagnosis(hosts.value)
    if (!r.ok) throw new Error((r as any).error || '诊断失败')
    diagResults.value = r
  } catch (e) { error.value = String(e) }
  finally { diagBusy.value = false }
}

async function runBatchEvents() {
  if (!hosts.value.length) { toast.value = '请先添加主机'; return }
  eventBusy.value = true; eventResults.value = null
  try {
    const r = await api.remoteCollectEvents(hosts.value, 4, eventMethod.value)
    if (!r.ok) throw new Error((r as any).error || '事件采集失败')
    eventResults.value = r
  } catch (e) { error.value = String(e) }
  finally { eventBusy.value = false }
}

function eventLevelCls(level: string) {
  const l = (level || '').toLowerCase()
  if (l.includes('error') || l.includes('严重') || l.includes('错误') || l === '1') return 'fail'
  if (l.includes('warn') || l.includes('警告') || l === '2') return 'warn'
  return 'ok'
}
async function loadServices() {
  if (!selectedHost.value) return
  serviceBusy.value = true; services.value = []
  try {
    const h = selectedHost.value
    const r = await api.remoteListServices(h.host, h.user || '', h.password || '', h.port || 5985)
    if (r.ok) services.value = (r as any).services || []
  } catch (e) { error.value = String(e) }
  finally { serviceBusy.value = false }
}

async function controlService(action: string, svc: any) {
  if (!selectedHost.value) return
  const h = selectedHost.value
  const fns: Record<string, any> = {
    start: api.remoteStartService, stop: api.remoteStopService, restart: api.remoteRestartService
  }
  try {
    const r = await fns[action](h.host, h.user, h.password, svc.Name, h.port || 5985)
    if (r.ok) { toast.value = '已执行 ' + action + ' ' + svc.Name; await loadServices() }
  } catch (e) { error.value = String(e) }
}

async function loadProcesses() {
  if (!selectedHost.value) return
  processBusy.value = true; processes.value = []
  try {
    const h = selectedHost.value
    const r = await api.remoteListProcesses(h.host, h.user || '', h.password || '', h.port || 5985)
    if (r.ok) processes.value = (r as any).processes || []
  } catch (e) { error.value = String(e) }
  finally { processBusy.value = false }
}

async function killProc(pid: number, name: string) {
  if (!selectedHost.value) return
  const h = selectedHost.value
  try {
    const r = await api.remoteKillProcess(h.host, h.user, h.password, pid, h.port || 5985)
    if (r.ok) { toast.value = '已终止 ' + name; await loadProcesses() }
  } catch (e) { error.value = String(e) }
}

async function exportAssets() {
  if (!hosts.value.length) { toast.value = '请先添加主机'; return }
  assetBusy.value = true; assetCsv.value = ''
  try {
    const r = await api.remoteExportAssetsCsv(hosts.value)
    if (r.ok) assetCsv.value = (r as any).csv || ''
  } catch (e) { error.value = String(e) }
  finally { assetBusy.value = false }
}

const filteredServices = computed(() =>
  serviceFilter.value === 'all' ? services.value : services.value.filter((s: any) => s.Status === serviceFilter.value))
const runningCount = computed(() => services.value.filter((s: any) => s.Status === 'Running').length)
const stoppedCount = computed(() => services.value.filter((s: any) => s.Status === 'Stopped').length)

onMounted(() => ensure())
</script>

<template>
  <div class="remote-page">
    <div class="page-header">
      <div><h2>远程运维</h2><p class="sub">WinRM 多机诊断 · 服务/进程管控 · 资产盘点</p></div>
      <button class="btn ghost" @click="router.push('/diagnosis')">本机诊断</button>
    </div>
    <div class="tab-bar">
      <button :class="['tab', activeTab==='hosts' && 'on']" @click="activeTab='hosts'">主机列表</button>
      <button :class="['tab', activeTab==='diag' && 'on']" @click="activeTab='diag'">批量诊断</button>
      <button :class="['tab', activeTab==='services' && 'on']" @click="activeTab='services'">服务管理</button>
      <button :class="['tab', activeTab==='procs' && 'on']" @click="activeTab='procs'">进程监控</button>
      <button :class="['tab', activeTab==='asset' && 'on']" @click="activeTab='asset'">资产导出</button>
      <button :class="['tab', activeTab==='events' && 'on']" @click="activeTab='events'">事件日志</button>
    </div>
    <div v-if="activeTab==='hosts'" class="card">
      <div class="card-head"><h3>添加远程主机</h3>
        <button class="btn primary" @click="showAddForm=!showAddForm">{{ showAddForm?'取消':'+ 添加主机' }}</button>
      </div>
      <div v-if="showAddForm" class="form-row">
        <input v-model="newHost.host" class="input" placeholder="IP 或主机名" />
        <input v-model="newHost.user" class="input" placeholder="用户名（域\用户）" />
        <input v-model="newHost.password" class="input" type="password" placeholder="密码" />
        <input v-model.number="newHost.port" class="input port" type="number" placeholder="5985" />
        <button class="btn primary" @click="addHost">确认</button>
      </div>
      <div class="host-list">
        <div v-if="!hosts.length" class="empty">暂无主机<br><small>目标机器需开启 WinRM: winrm quickconfig</small></div>
        <div v-for="(h, i) in hosts" :key="i" class="host-row">
          <span class="hn">{{ h.host }}</span><span class="hp">:{{ h.port || 5985 }}</span>
          <span v-if="h.user" class="hu">@{{ h.user }}</span>
          <button class="btn danger ghost sm" @click="removeHost(i)">✕</button>
        </div>
      </div>
    </div>
    <div v-if="activeTab==='diag'" class="card">
      <div class="card-head"><h3>批量诊断</h3>
        <button class="btn primary" :disabled="diagBusy || !hosts.length" @click="runBatchDiagnosis">{{ diagBusy ? '诊断中...' : '诊断 ' + hosts.length + ' 台主机' }}</button>
      </div>
      <div v-if="diagResults" class="diag-res">
        <div class="summary">
          <div class="stat"><b>{{ diagResults.reachable }}</b><span>在线</span></div>
          <div class="stat"><b>{{ diagResults.total }}</b><span>总计</span></div>
          <div class="stat"><b>{{ diagResults.elapsed_s }}s</b><span>耗时</span></div>
        </div>
        <div class="dtable">
          <div class="drow hdr"><span>主机</span><span>状态</span><span>健康分</span><span>详情</span></div>
          <div v-for="r in diagResults.results" :key="r.host" class="drow">
            <span class="dh">{{ r.host }}</span>
            <span :class="['ds', r.ok ? 'ok' : 'fail']">{{ r.ok ? '在线' : '离线' }}</span>
            <span :class="['sc', scoreColor(r.score || 0)]">{{ r.score != null ? r.score + '%' : '-' }}</span>
            <span class="dd">{{ (r.details || []).join('; ') }}</span>
          </div>
        </div>
      </div>
    </div>
    <div v-if="activeTab==='services'" class="card">
      <div class="card-head"><h3>服务管理</h3>
        <select v-model="selectedHost" class="sel"><option v-for="h in hosts" :key="h.host" :value="h">{{ h.host }}</option></select>
        <button class="btn primary" :disabled="serviceBusy || !selectedHost" @click="loadServices">刷新</button>
      </div>
      <div class="filters">
        <button :class="['fb', serviceFilter==='all' && 'on']" @click="serviceFilter='all'">全部 ({{ services.length }})</button>
        <button :class="['fb', serviceFilter==='Running' && 'on']" @click="serviceFilter='Running'">运行中 ({{ runningCount }})</button>
        <button :class="['fb', serviceFilter==='Stopped' && 'on']" @click="serviceFilter='Stopped'">已停止 ({{ stoppedCount }})</button>
      </div>
      <div v-if="serviceBusy" class="empty">加载中...</div>
      <div v-else-if="!services.length" class="empty">选择主机并点击刷新</div>
      <div v-else class="stable">
        <div class="srow hdr"><span>名称</span><span>显示名</span><span>状态</span><span>启动</span><span>操作</span></div>
        <div v-for="s in filteredServices" :key="s.Name" class="srow">
          <span class="mn">{{ s.Name }}</span><span class="fn">{{ s.DisplayName }}</span>
          <span :class="s.Status === 'Running' ? 'ok' : 'warn'">{{ s.Status }}</span>
          <span>{{ s.StartType }}</span>
          <div class="acts">
            <button v-if="s.Status !== 'Running'" class="btn sm" @click="controlService('start', s)">启动</button>
            <button v-else class="btn sm warnb" @click="controlService('stop', s)">停止</button>
            <button class="btn sm" @click="controlService('restart', s)">重启</button>
          </div>
        </div>
      </div>
    </div>
    <div v-if="activeTab==='procs'" class="card">
      <div class="card-head"><h3>进程监控 TOP50</h3>
        <select v-model="selectedHost" class="sel"><option v-for="h in hosts" :key="h.host" :value="h">{{ h.host }}</option></select>
        <button class="btn primary" :disabled="processBusy || !selectedHost" @click="loadProcesses">刷新</button>
      </div>
      <div v-if="processBusy" class="empty">加载中...</div>
      <div v-else-if="!processes.length" class="empty">选择主机并点击刷新</div>
      <div v-else class="stable">
        <div class="srow hdr"><span>进程</span><span>PID</span><span>CPU(s)</span><span>内存MB</span><span>窗口</span><span></span></div>
        <div v-for="p in processes" :key="p.ID" class="srow">
          <span class="mn">{{ p.Name }}</span><span>{{ p.ID }}</span>
          <span>{{ p.CPU != null ? p.CPU.toFixed(1) : '-' }}</span>
          <span>{{ Math.round((p.WorkingSet64 || 0) / 1048576) }}</span>
          <span class="tt">{{ p.MainWindowTitle || '—' }}</span>
          <button class="btn sm danger" @click="killProc(p.ID, p.Name)">终止</button>
        </div>
      </div>
    </div>
    <div v-if="activeTab==='asset'" class="card">
      <div class="card-head"><h3>资产清单导出</h3>
        <button class="btn primary" :disabled="assetBusy || !hosts.length" @click="exportAssets">导出 CSV</button>
      </div>
      <div v-if="assetBusy" class="empty">采集生成中...</div>
      <div v-else-if="assetCsv"><pre class="csv">{{ assetCsv }}</pre></div>
      <div v-else class="empty">选择主机后点击导出，将生成 CSV 格式的资产清单</div>
    </div>
    <div v-if="activeTab==='events'" class="card">
      <div class="card-head">
        <h3>批量事件日志采集</h3>
        <div class="evt-ctl">
          <select v-model="eventMethod" class="sel">
            <option value="auto">WEC 优先（自动回退）</option>
            <option value="wec">仅 WEC</option>
            <option value="winrm">仅逐台 WinRM</option>
          </select>
          <button class="btn primary" :disabled="eventBusy || !hosts.length" @click="runBatchEvents">{{ eventBusy ? '采集中...' : '采集 ' + hosts.length + ' 台' }}</button>
        </div>
      </div>
      <div v-if="eventBusy" class="empty">采集生成中（WEC 探测 + 回退）...</div>
      <div v-else-if="eventResults" class="diag-res">
        <div class="summary">
          <div class="stat"><b>{{ eventResults.ok_count }}</b><span>成功</span></div>
          <div class="stat"><b>{{ eventResults.failed }}</b><span>失败</span></div>
          <div class="stat"><b>{{ eventResults.wec }}</b><span>WEC</span></div>
          <div class="stat"><b>{{ eventResults.winrm }}</b><span>WinRM</span></div>
          <div class="stat"><b>{{ eventResults.elapsed_s }}s</b><span>耗时</span></div>
        </div>
        <p v-if="eventResults.wec_recommended" class="evt-tip">主机超过 20 台：WEC 批量拉取比逐台 WinRM 更快（已对 WEC 端点可达的主机自动启用）。</p>
        <div class="dtable">
          <div class="drow hdr"><span>主机</span><span>方式</span><span>事件数</span><span>详情</span></div>
          <div v-for="r in eventResults.results" :key="r.host" class="drow">
            <span class="dh">{{ r.host }}</span>
            <span :class="['ds', r.ok ? 'ok' : 'fail']">{{ r.method === 'wec' ? 'WEC' : r.method === 'winrm' ? 'WinRM' : (r.ok ? '—' : '失败') }}</span>
            <span :class="['sc', r.ok ? 'pass' : 'fail']">{{ r.ok ? r.events.length : (r.error || '-') }}</span>
            <span class="dd">{{ r.ok ? '最近事件 ' + r.events.length + ' 条' : (r.error || '') }}</span>
          </div>
        </div>
        <details v-for="r in eventDetailHosts" :key="'d-'+r.host" class="evt-detail">
          <summary>{{ r.host }} · {{ r.events.length }} 条事件（{{ r.method.toUpperCase() }}）</summary>
          <div class="evt-list">
            <div v-for="(ev, ei) in r.events" :key="ei" class="evt-row" :class="eventLevelCls(ev.level)">
              <span class="evt-time">{{ ev.time }}</span>
              <span class="evt-lv">{{ ev.level || '-' }}</span>
              <span class="evt-ch">{{ ev.channel }} #{{ ev.id }}</span>
              <span class="evt-msg">{{ ev.message }}</span>
            </div>
          </div>
        </details>
      </div>
      <div v-else class="empty">选择主机后点击采集，将拉取最近 24 小时的 Application / System / 打印服务事件（只读）。</div>
    </div>
  </div>
</template>

<style scoped>
.remote-page{display:flex;flex-direction:column;gap:16px}
.page-header{display:flex;justify-content:space-between;align-items:flex-start}
.sub{color:var(--text-muted);font-size:13px;margin-top:4px}
.tab-bar{display:flex;gap:4px;border-bottom:1px solid var(--border)}
.tab{padding:8px 16px;background:none;border:none;cursor:pointer;color:var(--text-muted);font-size:13px;border-bottom:2px solid transparent;margin-bottom:-1px}
.tab.on{color:var(--text-primary);border-bottom-color:var(--accent)}
.card-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;flex-wrap:wrap;gap:8px}
.form-row{display:flex;gap:8px;align-items:center;margin-bottom:16px;flex-wrap:wrap}
.form-row .input{flex:1;min-width:100px}
.port{max-width:80px}
.host-list{display:flex;flex-direction:column;gap:8px}
.host-row{display:flex;justify-content:space-between;align-items:center;padding:10px 12px;background:var(--surface);border-radius:6px}
.hn{font-weight:500}.hp{color:var(--text-muted);font-size:12px}.hu{color:var(--text-muted);font-size:12px;margin-left:8px}
.summary{display:flex;gap:24px;padding:16px;background:var(--surface);border-radius:8px;margin-bottom:16px}
.stat{text-align:center}.stat b{display:block;font-size:24px}.stat span{font-size:12px;color:var(--text-muted)}
.dtable,.stable{display:flex;flex-direction:column;gap:2px;max-height:400px;overflow-y:auto}
.drow,.srow{display:flex;gap:12px;padding:8px 12px;border-radius:4px;align-items:center;font-size:13px}
.hdr{color:var(--text-muted);font-size:12px;font-weight:500}
.drow:hover,.srow:hover{background:var(--surface)}
.dh{font-weight:500;min-width:120px}
.ds{font-size:12px;padding:2px 8px;border-radius:4px}
.ds.ok{background:rgba(34,197,94,.1);color:#22c55e}
.ds.fail{background:rgba(239,68,68,.1);color:#ef4444}
.sc{font-weight:600;min-width:40px}
.sc.pass{color:#22c55e}.sc.warn{color:#f59e0b}.sc.fail{color:#ef4444}
.dd{font-size:12px;color:var(--text-muted);flex:1}
.evt-ctl{display:flex;gap:8px;align-items:center}
.evt-tip{font-size:12px;color:var(--accent);margin:0 0 10px}
.evt-detail{margin-top:10px;font-size:13px}
.evt-detail summary{cursor:pointer;padding:6px 0;color:var(--text-secondary)}
.evt-list{display:flex;flex-direction:column;gap:4px;margin-top:6px;max-height:300px;overflow-y:auto}
.evt-row{display:grid;grid-template-columns:150px 70px 160px 1fr;gap:10px;padding:6px 10px;border-radius:4px;font-size:12px;background:var(--surface);border-left:3px solid transparent}
.evt-row.fail{border-left-color:#ef4444}
.evt-row.warn{border-left-color:#f59e0b}
.evt-row.ok{border-left-color:#22c55e}
.evt-time{color:var(--text-muted);font-family:Consolas,monospace}
.evt-lv{font-weight:600}
.evt-ch{color:var(--text-muted)}
.evt-msg{color:var(--text-primary);word-break:break-all}
.filters{display:flex;gap:8px;margin-bottom:12px}
.fb{padding:4px 12px;border:1px solid var(--border);border-radius:4px;background:none;cursor:pointer;font-size:12px;color:var(--text-muted)}
.fb.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.mn{font-family:monospace;font-size:12px;min-width:100px}
.fn{flex:1}
.ok{color:#22c55e}.warn{color:#f59e0b}.warnb{color:#f59e0b}
.acts{display:flex;gap:4px}
.tt{flex:1;font-size:12px;color:var(--text-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:200px}
.csv{background:var(--surface);padding:12px;border-radius:6px;white-space:pre-wrap;font-size:12px;max-height:300px;overflow-y:auto}
.sel{padding:6px 10px;border:1px solid var(--border);border-radius:4px;background:var(--surface);color:var(--text-primary);font-size:13px}
.empty{text-align:center;padding:40px;color:var(--text-muted);font-size:13px}
.btn.sm{padding:3px 8px;font-size:12px}
.btn.danger{color:#ef4444}
</style>
