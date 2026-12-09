/**
 * 系统洞察与软件库接口。
 * 与 api.ts 分开维护，避免历史编码问题影响新模块。
 */
import { call } from './bridge'
import type { MachineHardware, MachineNetwork } from './api'

// ------------------------------------------------------------------ 系统洞察
export interface SystemDevice {
  name: string
  class: string
  status: string
  code: number
  problem: string
  device_id: string
  manufacturer: string
  service: string
  missing_driver: boolean
  disabled: boolean
}

export interface DeviceCounts {
  problems: number
  missing_drivers: number
  disabled: number
  other: number
}

export interface DevicesResult {
  ok: boolean
  total: number
  items: SystemDevice[]
  missing_drivers: SystemDevice[]
  counts: DeviceCounts
  error?: string
}

export interface ErrorEvent {
  time: string
  log: string
  id: number
  level: string
  provider: string
  message: string
}

export interface ErrorSource {
  provider: string
  id: number
  count: number
  level: string
  last: string
  sample: string
}

export interface WerReport {
  folder: string
  time: string
  app: string
  type: string
  signature: string
}

export interface Minidump {
  name: string
  time: string
  size: number
}

export interface ShutdownEvent {
  time: string
  id: number
  provider: string
  message: string
}

export interface ErrorCounts {
  events: number
  errors: number
  critical: number
  wer: number
  dumps: number
  unexpected_shutdowns: number
}

export interface ErrorReportsResult {
  ok: boolean
  events: ErrorEvent[]
  top_sources: ErrorSource[]
  wer: WerReport[]
  dumps: Minidump[]
  unexpected_shutdowns: ShutdownEvent[]
  counts: ErrorCounts
  error?: string
}

export interface OptimizationProfile {
  profile: string
  label: string
  score: number
  cpu: { name: string; cores: number; threads: number }
  memory_gb: number
  ssd: boolean
  discrete_gpu: boolean
  laptop: boolean
  os: { caption: string; build: string; arch: string }
  startup_count: number
  power_plan: string
}

export interface OptimizationRecommendation {
  id: string
  title: string
  detail: string
  risk: string
  kind: string
  action_id?: string
  page?: string
  tool?: string
  software_query?: string
}

export interface OptimizationChecklistItem {
  id: string
  title: string
  detail: string
}

export interface OptimizationAdvice {
  ok: boolean
  profile: OptimizationProfile
  recommendations: OptimizationRecommendation[]
  checklist: OptimizationChecklistItem[]
  devices: { counts: Partial<DeviceCounts>; missing_drivers: SystemDevice[] }
  errors: Partial<ErrorCounts>
  collected_at: number
  error?: string
}

export interface SystemInventory {
  ok: boolean
  hardware: MachineHardware
  network: MachineNetwork
  devices: {
    ok: boolean
    counts: Partial<DeviceCounts>
    missing_drivers: SystemDevice[]
    problems: SystemDevice[]
  }
  errors: {
    ok: boolean
    counts: Partial<ErrorCounts>
    top_sources: ErrorSource[]
    unexpected_shutdowns: ShutdownEvent[]
    dumps: Minidump[]
  }
  collected_at: number
  error?: string
}

export function systemInventory(force = false) {
  return call<SystemInventory>('system_inventory', force)
}

export function deviceProblems(force = false) {
  return call<DevicesResult>('devices_status', force)
}

export function networkDetail(force = false) {
  return call<MachineNetwork>('network_detail', force)
}

export function errorReports(days = 7, force = false) {
  return call<ErrorReportsResult>('error_reports', days, force)
}

export function optimizationAdvice(force = false) {
  return call<OptimizationAdvice>('optimization_advice', force)
}

export interface SystemToolItem {
  key: string
  label: string
}

export function listSystemTools() {
  return call<{ ok: boolean; items: SystemToolItem[]; error?: string }>('list_system_tools')
}

export function openSystemTool(key: string) {
  return call<{ ok: boolean; key?: string; label?: string; target?: string; error?: string }>(
    'open_system_tool',
    key,
  )
}

// ------------------------------------------------------------------ 软件库
export interface ShelfItem {
  name: string
  file: string
  path: string
  rel: string
  category: string
  subcategory: string
  ext: string
  kind: 'installer' | 'archive' | 'doc' | 'other'
  size: number
  modified: number
}

export interface ShelfOverview {
  ok: boolean
  root: string
  exists: boolean
  total: number
  categories: { name: string; count: number }[]
  kinds: Partial<Record<'installer' | 'archive' | 'doc' | 'other', number>>
  error?: string
}

export interface ShelfSearchResult {
  ok: boolean
  root: string
  query: string
  total: number
  items: ShelfItem[]
  error?: string
}

export function shelfOverview(force = false) {
  return call<ShelfOverview>('software_shelf_overview', force)
}

export function shelfSearch(query = '', category = '', kind = '', limit = 200, force = false) {
  return call<ShelfSearchResult>('software_shelf_search', query, category, kind, limit, force)
}

export function shelfRoot() {
  return call<{ ok: boolean; root?: string; exists?: boolean; error?: string }>('software_shelf_root')
}

export function shelfSetRoot(path: string) {
  return call<{ ok: boolean; root?: string; error?: string }>('software_shelf_set_root', path)
}

export function chooseShelfRoot() {
  return call<{ ok: boolean; root?: string; error?: string }>('choose_software_root')
}

export function shelfLaunch(path: string) {
  return call<{ ok: boolean; path?: string; name?: string; kind?: string; error?: string }>(
    'software_shelf_launch',
    path,
  )
}
