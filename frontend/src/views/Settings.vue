<script setup lang="ts">
import { onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'
import * as api from '../api/bridge-api'

interface AiConfig {
  mode: string
  base_url: string
  api_key: string
  model: string
  ollama_url: string
  ollama_model: string
  has_key?: boolean
}

const theme = ref('midnight')
const role = ref('unknown')
const ai = ref<AiConfig>({
  mode: 'offline',
  base_url: '',
  api_key: '',
  model: '',
  ollama_url: '',
  ollama_model: '',
})
const busy = ref('')
const testing = ref(false)
const aiTest = ref<{ ok: boolean; message: string } | null>(null)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)

const themes = [
  {
    key: 'midnight',
    label: '碳灰紫（默认）',
    desc: '碳灰底 + 紫色主操作色',
    app: '#18181B',
    sidebar: '#1E1E24',
    primary: '#7C5CFF',
  },
  {
    key: 'graphite',
    label: '石墨高对比',
    desc: '更深的底，适合投屏与强光环境',
    app: '#14161A',
    sidebar: '#0F1114',
    primary: '#4F8CFF',
  },
  {
    key: 'light',
    label: '浅色',
    desc: '白底蓝调，适合明亮办公环境',
    app: '#F4F7FB',
    sidebar: '#FFFFFF',
    primary: '#1890FF',
  },
]

const roles = [
  { value: 'printer_host', label: '打印主机' },
  { value: 'client', label: '客户机' },
  { value: 'local', label: '本地打印' },
  { value: 'unknown', label: '不确定' },
]

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function applyThemeAttr(name: string) {
  document.documentElement.setAttribute('data-theme', name)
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
    const boot = await call<{ app: { role: string }; theme: string }>('get_bootstrap')
    theme.value = boot.theme || 'midnight'
    role.value = boot.app?.role || 'unknown'
    applyThemeAttr(theme.value)
    const cfg = await call<{ ok: boolean; config: AiConfig }>('get_ai_config')
    if (cfg.ok) ai.value = { ...cfg.config }
  } catch (err) {
    error.value = msg(err)
  }
}

const sysInfo = ref<Record<string, any> | null>(null)
const showKey = ref(false)

async function loadSystemInfo() {
  try {
    const res = await call<Record<string, any>>('system_info')
    if (res.ok) sysInfo.value = res
  } catch {
    /* 运行信息读取失败不阻塞设置页 */
  }
}

const auditItems = ref<api.ElevationAuditItem[]>([])
const auditError = ref('')

async function loadAudit() {
  try {
    const res = await api.elevationAudit(20)
    if (res.ok) {
      auditItems.value = res.items || []
      auditError.value = ''
    } else {
      auditError.value = res.error || '读取提权记录失败'
    }
  } catch (err) {
    auditError.value = err instanceof Error ? err.message : String(err)
  }
}

async function toggleKey() {
  if (showKey.value) {
    showKey.value = false
    const masked = ai.value.has_key ? `••••${(ai.value.api_key || '').slice(-4)}` : ''
    ai.value.api_key = masked
    return
  }
  try {
    const res = await call<{ ok: boolean; api_key?: string; error?: string }>('reveal_ai_key')
    if (!res.ok) throw new Error(res.error || '读取失败')
    ai.value.api_key = res.api_key || ''
    showKey.value = true
  } catch (err) {
    error.value = msg(err)
  }
}

onMounted(loadSystemInfo)
onMounted(loadAudit)

async function pickTheme(name: string) {
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; theme: string; error?: string }>('set_theme', name)
    if (!res.ok) throw new Error(res.error || '切换失败')
    theme.value = res.theme
    applyThemeAttr(res.theme)
    toast.value = '主题已切换并保存'
  } catch (err) {
    error.value = msg(err)
  }
}

async function pickRole(value: string) {
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; role: string; error?: string }>('set_role', value)
    if (!res.ok) throw new Error(res.error || '保存失败')
    role.value = res.role
    toast.value = '角色已保存'
  } catch (err) {
    error.value = msg(err)
  }
}

async function testAi() {
  if (testing.value) return
  testing.value = true
  error.value = ''
  aiTest.value = null
  try {
    const res = await call<{ ok: boolean; message: string }>('test_ai_connection', {
      mode: ai.value.mode,
      base_url: ai.value.base_url,
      api_key: ai.value.api_key,
      model: ai.value.model,
      ollama_url: ai.value.ollama_url,
      ollama_model: ai.value.ollama_model,
    })
    aiTest.value = res
  } catch (err) {
    aiTest.value = { ok: false, message: msg(err) }
  } finally {
    testing.value = false
  }
}

async function saveAi() {
  busy.value = '保存 AI 配置'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; error?: string }>('save_ai_config', {
      mode: ai.value.mode,
      base_url: ai.value.base_url,
      api_key: ai.value.api_key,
      model: ai.value.model,
      ollama_url: ai.value.ollama_url,
      ollama_model: ai.value.ollama_model,
    })
    if (!res.ok) throw new Error(res.error || '保存失败')
    toast.value = 'AI 配置已保存'
    const cfg = await call<{ ok: boolean; config: AiConfig }>('get_ai_config')
    if (cfg.ok) ai.value = { ...cfg.config }
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

onMounted(boot)
</script>

<template>
  <div class="settings">
    <section class="card block">
      <div class="block-head">
        <div>
          <h3>界面主题</h3>
          <p>切换后立即生效，并写入本地 config.json。</p>
        </div>
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      </div>
      <div class="themes">
        <button
          v-for="item in themes"
          :key="item.key"
          class="theme-card"
          :class="{ on: theme === item.key }"
          @click="pickTheme(item.key)"
        >
          <span class="preview" :style="{ background: item.app }">
            <span class="p-sidebar" :style="{ background: item.sidebar }" />
            <span class="p-line" :style="{ background: item.primary }" />
            <span class="p-dot" :style="{ background: item.primary }" />
            <span class="p-dot small" :style="{ background: item.primary }" />
          </span>
          <strong>{{ item.label }}</strong>
          <span class="desc">{{ item.desc }}</span>
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>本机角色</h3>
          <p>角色只影响建议文案，不影响 8 层判定。</p>
        </div>
      </div>
      <div class="chips">
        <button
          v-for="item in roles"
          :key="item.value"
          class="seg"
          :class="{ on: role === item.value }"
          @click="pickRole(item.value)"
        >
          {{ item.label }}
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>运行信息</h3>
          <p>配置位置、主机名、权限与版本；只读展示，便于排障时核对环境。</p>
        </div>
        <button class="btn ghost small" @click="loadSystemInfo">刷新</button>
      </div>
      <div v-if="sysInfo" class="sysinfo">
        <div><span>配置文件</span><code>{{ sysInfo.config_path }}</code></div>
        <div><span>主机名</span><strong>{{ sysInfo.host_name }}</strong></div>
        <div><span>系统</span><span>{{ sysInfo.os }}</span></div>
        <div><span>版本</span><span>v{{ sysInfo.version }}</span></div>
        <div><span>管理员权限</span><span>{{ sysInfo.elevated ? '已提权' : '普通权限' }}</span></div>
        <div><span>AI 模式</span><span>{{ sysInfo.ai_mode }}</span></div>
      </div>

      <div class="audit">
        <div class="audit-head">
          <span>最近提权记录（最多 20 条；不记录密码与完整命令）</span>
          <button class="btn ghost small" @click="loadAudit">刷新记录</button>
        </div>
        <p v-if="auditError" class="audit-error">{{ auditError }}</p>
        <div v-else-if="auditItems.length" class="audit-list">
          <div
            v-for="(item, idx) in auditItems"
            :key="idx"
            class="audit-row"
            :class="{ fail: !item.ok }"
          >
            <code>{{ item.at }}</code>
            <span class="audit-action">{{ item.action }}</span>
            <span class="audit-target" :title="item.target">{{ item.target || '—' }}</span>
            <span class="chip" :class="item.ok ? 'pass' : 'warn'">
              {{ item.ok ? '成功' : '失败' }}
            </span>
            <span class="muted">{{ item.reason_code || item.error || item.mode || '' }}</span>
          </div>
        </div>
        <p v-else class="hint">还没有提权记录；执行修复、UNC 映射或驱动动作后会自动记录。</p>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>AI 引擎</h3>
          <p>两种模式共用同一套提示词与证据范围；API Key 只保存在本地。</p>
        </div>
        <div class="ai-actions">
          <button class="btn secondary" :disabled="testing" @click="testAi">
            <AppIcon name="pulse" :size="15" />
            {{ testing ? '测试中…' : '测试连接' }}
          </button>
          <button class="btn primary" :disabled="!!busy" @click="saveAi">
            <AppIcon name="check" :size="15" />
            保存配置
          </button>
        </div>
      </div>

      <div class="modes">
        <button class="seg" :class="{ on: ai.mode === 'offline' }" @click="ai.mode = 'offline'">
          本地 Ollama
        </button>
        <button class="seg" :class="{ on: ai.mode === 'cloud' }" @click="ai.mode = 'cloud'">
          云端 API
        </button>
        <span class="mode-note">
          {{ ai.mode === 'cloud' ? '证据摘要会发送到配置的端点' : '请求本机 11434，不出本机网络' }}
        </span>
      </div>

      <div class="form">
        <label>API 地址<input v-model="ai.base_url" placeholder="https://apihub.agnes-ai.com/v1" /></label>
        <label>
          API Key
          <span class="key-row">
            <input
              v-model="ai.api_key"
              :type="showKey ? 'text' : 'password'"
              :placeholder="ai.has_key ? '已保存，留空不覆盖' : 'sk-…'"
              autocomplete="off"
            />
            <button class="btn ghost small" @click="toggleKey">{{ showKey ? '隐藏' : '显示' }}</button>
          </span>
        </label>
        <label>云端模型<input v-model="ai.model" placeholder="agnes-2.5-flash" /></label>
        <label>Ollama 地址<input v-model="ai.ollama_url" placeholder="http://localhost:11434" /></label>
        <label>Ollama 模型<input v-model="ai.ollama_model" placeholder="llama3.2" /></label>
      </div>

      <p v-if="aiTest" class="test-result" :class="aiTest.ok ? 'ok' : 'bad'">
        {{ aiTest.message }}
      </p>

      <p class="hint">
        本地 Ollama 只是把推理放在本机，仍需要本机 Ollama 服务在运行；它不等于“禁用网络的离线模式”。
      </p>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>
  </div>
</template>

<style scoped>
.settings {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.block {
  padding: 20px 22px;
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
.themes {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-top: 16px;
}
.theme-card {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--card);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.theme-card:hover {
  border-color: var(--border-strong);
}
.theme-card.on {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.preview {
  position: relative;
  display: block;
  height: 72px;
  border-radius: 7px;
  border: 1px solid var(--border);
  overflow: hidden;
}
.p-sidebar {
  position: absolute;
  inset: 0 auto 0 0;
  width: 34%;
}
.p-line {
  position: absolute;
  left: 44%;
  top: 16px;
  width: 42%;
  height: 6px;
  border-radius: 3px;
  opacity: 0.9;
}
.p-dot {
  position: absolute;
  left: 44%;
  top: 34px;
  width: 34%;
  height: 14px;
  border-radius: 4px;
  opacity: 0.55;
}
.p-dot.small {
  top: 54px;
  width: 24%;
  height: 8px;
  opacity: 0.3;
}
.theme-card strong {
  font-size: 12px;
  font-weight: 600;
}
.desc {
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.5;
}
.chips,
.modes {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  flex-wrap: wrap;
}
.seg {
  height: 30px;
  padding: 0 14px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}
.seg:hover {
  background: var(--card-hover);
  color: var(--text);
}
.seg.on {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--text);
}
.mode-note {
  font-size: 11px;
  color: var(--text-muted);
}
.form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 18px;
  margin-top: 16px;
}
.form label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 12px;
  color: var(--text-secondary);
}
.form input {
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 12px;
  outline: none;
}
.form input:focus {
  border-color: var(--primary);
}
.ai-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.test-result {
  margin: 12px 0 0;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
  word-break: break-all;
}
.test-result.ok {
  background: var(--pass-soft);
  color: var(--pass);
}
.test-result.bad {
  background: var(--fail-soft);
  color: var(--fail);
}
.hint {
  margin: 14px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.key-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.key-row input {
  flex: 1;
}
.sysinfo {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 8px 18px;
  margin-top: 14px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 12px;
}
.sysinfo div {
  display: flex;
  gap: 10px;
  min-width: 0;
}
.sysinfo span:first-child {
  width: 84px;
  flex: 0 0 84px;
  color: var(--text-muted);
}
.sysinfo code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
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
.audit {
  margin-top: 14px;
  border-top: 1px solid var(--divider);
  padding-top: 12px;
}
.audit-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 11px;
  color: var(--text-muted);
}
.audit-list {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.audit-row {
  display: grid;
  grid-template-columns: 150px 150px minmax(120px, 1fr) 56px minmax(100px, 0.9fr);
  gap: 8px;
  align-items: center;
  padding: 5px 8px;
  border: 1px solid var(--divider);
  border-radius: 6px;
  font-size: 11px;
}
.audit-row.fail {
  border-color: var(--warn);
}
.audit-row code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
}
.audit-action {
  font-weight: 600;
  color: var(--text-secondary);
}
.audit-target {
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.audit-error {
  margin: 8px 0 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--fail-soft);
  color: var(--fail);
  font-size: 11px;
}
</style>