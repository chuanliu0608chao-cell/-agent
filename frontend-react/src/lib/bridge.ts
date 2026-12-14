export interface NavItem {
  key: string
  label: string
  icon: string
}

export interface NavGroup {
  group: string
  items: NavItem[]
}

export interface AppInfo {
  name: string
  version: string
  role: string
}

declare global {
  interface Window {
    pywebview?: {
      api: Record<string, (...args: unknown[]) => Promise<unknown>>
    }
  }
}

export function bridgeReady(): Promise<void> {
  if (window.pywebview?.api) return Promise.resolve()
  return new Promise((resolve) => {
    window.addEventListener('pywebviewready', () => resolve(), { once: true })
  })
}

export function bridgeAvailable(): boolean {
  return Boolean(window.pywebview?.api)
}

export function waitBridge(ms = 4000): Promise<void> {
  if (window.pywebview?.api) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('bridge timeout')), ms)
    window.addEventListener(
      'pywebviewready',
      () => {
        clearTimeout(timer)
        resolve()
      },
      { once: true },
    )
  })
}

async function resolveFn(name: string): Promise<(...args: unknown[]) => Promise<unknown>> {
  for (let i = 0; i < 60; i += 1) {
    const fn = window.pywebview?.api?.[name]
    if (typeof fn === 'function') return fn
    await new Promise((resolve) => setTimeout(resolve, 100))
  }
  if (!window.pywebview?.api) throw new Error('Python bridge 尚未就绪')
  throw new Error(`后端未实现方法：${name}`)
}

// ------------------------------------------------------------------ 读取缓存
// 页面切换不重复扫描：只读方法短期内复用结果；变更方法调用时自动清空缓存。
const CACHE_TTL_MS = 15000

// 明确只读、可缓存的方法（挂载/切页时高频调用）
const CACHEABLE = new Set<string>([
  'machine_overview', 'machine_metrics', 'get_printer_overview', 'studio_printers',
  'system_inventory', 'devices_status', 'network_detail', 'error_reports',
  'optimization_advice', 'diagnosis_suggestions', 'system_checkup', 'bsod_scan',
  'software_shelf_overview', 'software_shelf_search', 'software_shelf_root',
  'toolbox_actions', 'external_tools', 'external_recommended', 'bundled_tools_status',
  'toolbox_classic_menu_state', 'bundled_everything_status', 'bundled_umioocr_status',
  'bundled_internettest_status',
  'get_actions', 'list_snapshots', 'snapshot_capabilities', 'knowledge_list',
  'print_jobs', 'local_printer_ips', 'experience_list', 'experience_stats',
  'scan_devices', 'scan_config', 'scan_folder_info',
  'new_printer_guide', 'oneprinter_status', 'get_ai_config', 'ai_status', 'get_bootstrap', 'catalog_status',
  'system_info', 'elevation_audit', 'get_update_config', 'get_theme',
  'remote_list_services', 'remote_list_processes', 'remote_disk_health',
  'remote_batch_asset', 'probe_shares', 'share_repair_list_backups',
  'share_repair_detect_os', 'share_knowledge', 'file_server_status',
])

const cache = new Map<string, { at: number; data: unknown }>()
const inflight = new Map<string, Promise<unknown>>()

export function invalidateAll(): void {
  cache.clear()
}

export async function call<T>(name: string, ...args: unknown[]): Promise<T> {
  const cacheable = CACHEABLE.has(name)
  // agent_* / raw_* 是轮询或流式接口，既不复用也不触发清空
  const streaming = name.startsWith('agent_') || name.startsWith('raw_')
  const keepsCache = name === 'software_shelf_reveal' || name === 'software_shelf_detail'
  let key = ''

  if (cacheable) {
    key = name + '|' + JSON.stringify(args)
    const hit = cache.get(key)
    if (hit && Date.now() - hit.at < CACHE_TTL_MS) return hit.data as T
    const running = inflight.get(key)
    if (running) return running as Promise<T>
  } else if (!streaming && !keepsCache) {
    // 变更类调用：状态可能已变，清空只读缓存
    cache.clear()
  }

  const task = (async () => {
    const fn = await resolveFn(name)
    return await fn(...args)
  })()

  if (cacheable) {
    inflight.set(key, task)
    task
      .then((data) => {
        cache.set(key, { at: Date.now(), data })
        inflight.delete(key)
      })
      .catch(() => inflight.delete(key))
  }
  return task as Promise<T>
}
