<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from './components/AppIcon.vue'
import { bridgeAvailable, bridgeReady, call, waitBridge, type NavGroup } from './bridge'

interface Bootstrap {
  ok: boolean
  app: { name: string; version: string; role: string }
  nav: NavGroup[]
  theme: string
  error?: string
}

const route = useRoute()
const router = useRouter()

const appName = ref('打印机排障 Agent')
const version = ref('—')
const role = ref('')
const nav = ref<NavGroup[]>([])
const collapsed = ref(false)
const bridgeError = ref('')


const fallbackNav: NavGroup[] = [
  {
    group: '概览',
    items: [
      { key: 'dashboard', label: '工作台', icon: 'grid' },
    ],
  },
  {
    group: '打印与驱动',
    items: [
      { key: 'print_studio', label: '打印工作台', icon: 'printer' },
      { key: 'driver_library', label: '驱动库', icon: 'disc' },
      { key: 'scan_studio', label: '扫描工作室', icon: 'scan' },
    ],
  },
  {
    group: '诊断与修复',
    items: [
      { key: 'diagnosis', label: '智能诊断', icon: 'pulse' },
      { key: 'repair', label: '智能修复', icon: 'wrench' },
    ],
  },
  {
    group: '工具与知识',
    items: [
      { key: 'toolbox', label: '实用工具箱', icon: 'tool' },
      { key: 'toolbox_pro', label: '工具箱增强', icon: 'scan' },
      { key: 'knowledge', label: '知识库', icon: 'book' },
      { key: 'experience', label: '经验库', icon: 'spark' },
    ],
  },
  {
    group: '共享与系统',
    items: [
      { key: 'remote_hosts', label: '远程运维', icon: 'server' },
      { key: 'share_wizard', label: '共享映射', icon: 'share' },
      { key: 'settings', label: '系统设置', icon: 'gear' },
    ],
  },
]

const title = computed(() => (route.meta.title as string) || '工作台')
const subtitle = computed(() => (route.meta.subtitle as string) || '')
const parentName = computed(() => (route.meta.parent as string) || '')
const parentTitle = computed(() => {
  if (!parentName.value) return ''
  try {
    return (router.resolve({ name: parentName.value }).meta.title as string) || ''
  } catch {
    return ''
  }
})

function goParent() {
  if (parentName.value) router.push({ name: parentName.value })
}
const roleLabel = computed(() => {
  const map: Record<string, string> = { host: '主机', client: '客户机', unknown: '未设置角色' }
  return map[role.value] || role.value
})

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return Promise.race([
    promise,
    new Promise<T>((_, reject) => setTimeout(() => reject(new Error('bridge timeout')), ms)),
  ])
}

onMounted(async () => {
  if (!bridgeAvailable()) {
    try {
      await waitBridge(3000)
    } catch {
      nav.value = fallbackNav
      version.value = '—'
      return
    }
  }
  try {
    await withTimeout(bridgeReady(), 3000)
    const boot = await withTimeout(call<Bootstrap>('get_bootstrap'), 5000)
    if (!boot?.ok) throw new Error(boot?.error || 'bootstrap 失败')
    appName.value = boot.app?.name || appName.value
    version.value = boot.app?.version || version.value
    role.value = boot.app?.role || ''
    nav.value = boot.nav?.length ? boot.nav : fallbackNav
    document.documentElement.setAttribute('data-theme', boot.theme || 'midnight')
  } catch (err) {
    bridgeError.value = err instanceof Error ? err.message : String(err)
    nav.value = fallbackNav
  }
})

function go(key: string) {
  if (router.hasRoute(key)) router.push({ name: key })
}


</script>

<template>
  <div class="shell">
    <aside class="sidebar" :class="{ collapsed }">
      <div class="brand">
        <div class="logo"><AppIcon name="printer" :size="20" /></div>
        <div v-show="!collapsed" class="brand-text">
          <strong>{{ appName }}</strong>
          <span>v{{ version }} · 只读诊断 + 分级修复</span>
        </div>
      </div>

      <div class="line" />

      <nav class="nav">
        <template v-for="group in nav" :key="group.group">
          <div v-show="!collapsed" class="group">{{ group.group }}</div>
          <button
            v-for="item in group.items"
            :key="item.key"
            class="nav-item"
            :class="{ active: route.name === item.key }"
            @click="go(item.key)"
          >
            <AppIcon :name="item.icon" :size="17" />
            <span v-show="!collapsed">{{ item.label }}</span>
          </button>
        </template>
      </nav>

      <div class="foot">
        <button class="foot-btn" @click="collapsed = !collapsed">
          <AppIcon name="chevron" :size="14" />
          <span v-show="!collapsed">折叠侧栏</span>
        </button>

        <div v-show="!collapsed" class="version">v{{ version }}</div>
      </div>
    </aside>

    <main class="main">
      <header class="topbar">
        <div class="titles">
          <h2>{{ title }}</h2>
          <p>
            <button v-if="parentName" class="crumb-link" @click="goParent">← {{ parentTitle }}</button>
            <span v-if="parentName" class="sep">·</span>
            <span>{{ subtitle }}</span>
          </p>
        </div>
        <div class="actions">
          <span v-if="role" class="chip muted">{{ roleLabel }}</span>
          <span class="chip" :class="bridgeError ? 'fail' : 'pass'">
            {{ bridgeError ? '后端未连接' : '后端已连接' }}
          </span>
        </div>
      </header>
      <section class="content">
        <router-view />
      </section>
    </main>
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  height: 100%;
}
.sidebar {
  width: 240px;
  flex: 0 0 240px;
  background: var(--sidebar);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  transition: width 0.18s ease, flex-basis 0.18s ease;
  overflow: hidden;
}
.sidebar.collapsed {
  width: 64px;
  flex-basis: 64px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 20px 16px 16px;
}
.logo {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  display: grid;
  place-items: center;
  border-radius: 9px;
  color: var(--primary);
  background: var(--primary-soft);
}
.brand-text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.brand-text strong {
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
}
.brand-text span {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
}
.line {
  height: 1px;
  margin: 0 16px;
  background: var(--border);
}
.nav {
  flex: 1;
  padding: 8px 12px;
  overflow-y: auto;
}
.group {
  padding: 12px 8px 6px;
  font-size: 11px;
  color: var(--text-muted);
  font-weight: 600;
}
.nav-item {
  width: 100%;
  height: 36px;
  margin-bottom: 2px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  cursor: pointer;
  text-align: left;
}
.nav-item:hover {
  background: var(--card-hover);
  color: var(--text);
}
.nav-item.active {
  background: var(--primary-soft);
  color: var(--text);
}
.nav-item.active svg {
  color: var(--primary);
}
.foot {
  padding: 12px 12px 16px;
  border-top: 1px solid var(--border);
}
.foot-btn {
  width: 100%;
  height: 32px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  cursor: pointer;
}
.foot-btn:hover {
  background: var(--card-hover);
  color: var(--text-secondary);
}
.version {
  padding: 8px 10px 0;
  font-size: 11px;
  color: var(--text-muted);
}
.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.topbar {
  height: 84px;
  flex: 0 0 84px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 32px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}
.titles h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}
.titles p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.crumb-link {
  border: 0;
  background: transparent;
  padding: 0;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
}
.crumb-link:hover {
  text-decoration: underline;
}
.sep {
  margin: 0 6px;
  color: var(--text-muted);
}
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.content {
  flex: 1;
  overflow-y: auto;
  padding: 24px 32px 40px;
}
</style>
