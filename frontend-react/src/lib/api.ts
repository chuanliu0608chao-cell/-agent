/**
 * 鍚庣 bridge 鏂规硶闆嗕腑灏佽銆? * 鎵€鏈夊 Python 鍚庣鐨勮皟鐢ㄧ粺涓€浠庤繖閲屽鍏ワ紝鏀瑰悗绔柟娉曠鍚嶆椂鍙渶鏀硅繖涓€澶勩€? */
import { call } from './bridge'

// ------------------------------------------------------------------ 閫氱敤
export interface StorageInfo {
  mode: 'portable' | 'local' | string
  root: string
  fallback: boolean
  reason?: string
  printer_agent_home?: string
}

export function getBootstrap() {
  return call<{
    ok: boolean
    app: { name: string; version: string; role: string; storage?: StorageInfo }
    nav: { group: string; items: { key: string; label: string; icon: string }[] }[]
    theme: string
    error?: string
  }>('get_bootstrap')
}

// ------------------------------------------------------------------ 诊断与体检
// 规范 Finding 模型：全链路唯一的“诊断发现”单元，与后端 core/models.py 的 Finding 对应。
export interface FindingSuggestion {
  step: string
  verdict: string
  layer: string
  action_id?: string | null
  action_name?: string
}

export interface Finding {
  id?: string
  name: string
  verdict: string
  detail: string
  evidence_ids: string[]
  suggestion?: FindingSuggestion | null
}

// 向后兼容别名（旧名 Layer/Suggestion 一律收敛到 Finding）
export type DiagnosisLayer = Finding
export type DiagnosisSuggestion = FindingSuggestion

export interface DiagnosisResult {
  ok: boolean
  error?: string
  timestamp: string
  role: string
  overall: string
  counts: Record<string, number>
  layers: Finding[]
  steps?: unknown[]
  summary: { printers: number; drivers: number; ports: number; jobs: number }
  elapsed_ms: number
}

export interface PrinterOverview {
  ok: boolean
  error?: string
  printers: number
  ports: number
  drivers: number
  details: { printers: string[]; ports: string[]; drivers: string[] }
  elapsed_ms: number
}

export interface SystemCheckupCheck {
  name: string
  status: string
  detail: string
  action_id?: string
}

export interface SystemCheckupResult {
  ok: boolean
  timestamp: string
  days: number
  ports: {
    listening: { port: number; address: string; pid: number; process: string }[]
    total: number
    time_wait: number
    error?: string
  }
  watch_ports: { port: number; label: string }[]
  services: {
    name: string
    display: string
    status: string
    start: string
    deps: { name: string; status: string }[]
  }[]
  time_status?: {
    ok: boolean
    timezone: string
    ntp_source: string
    stratum: string
    leap: string
    synced: boolean
    raw: string
    error?: string
  }
  service_groups?: {
    group: string
    items: { name: string; desc: string; status: string; start: string }[]
  }[]
  runtimes?: {
    framework: { name?: string; version?: string; release?: number; install?: string }[]
    vcredist: { key?: string; version?: string; installed?: number }[]
    error?: string
  }
  startup_items?: {
    items: { source: string; name: string; value: string; location: string }[]
    count: number
    error?: string
  }
  disk_health?: {
    ok: boolean
    source: string
    disks: { disk: string; model?: string; size: number; media?: string; health: string; status: string }[]
    error?: string
  }
  groups: {
    provider: string
    id: number
    count: number
    last: string
    level: string
    label: string
    samples: string[]
  }[]
  events_total: number
  checks: SystemCheckupCheck[]
  counts: Record<string, number>
  elapsed_ms: number
}

export interface FallbackAction {
  id: string
  label: string
  note?: string
}

export interface ElevationFailureFields {
  reason_code?: string
  reason_label?: string
  fallback?: FallbackAction[]
  manual_command?: string
}

export interface ActionResult extends ElevationFailureFields {
  ok: boolean
  state: 'pass' | 'warn' | 'fail'
  title: string
  detail: string
  snapshot_id?: string | null
  elapsed_ms: number
}

export interface ActionInfo {
  id: string
  name: string
  risk: 'low' | 'medium' | 'high'
  description: string
  reversible: boolean
  requires_elevation: boolean
  security_impact: string
  verify_hint: string
}

export interface ActionGroup {
  key: 'low' | 'medium' | 'high'
  title: string
  note: string
  items: ActionInfo[]
}

export function runDiagnosis(role = 'unknown', target = '') {
  return call<DiagnosisResult>('run_diagnosis', role, target)
}

export function diagnosisSuggestions() {
  return call<{ ok: boolean; error?: string; steps?: DiagnosisSuggestion[] }>('diagnosis_suggestions')
}

export function printerOverview() {
  return call<PrinterOverview>('get_printer_overview')
}

export interface CheckupResult {
  local: SystemCheckupCheck[]
  deps: SystemCheckupCheck[]
  drivers: SystemCheckupCheck[]
  extra: Record<string, unknown>
}

export function runCheckup() {
  return call<{
    ok: boolean
    result?: CheckupResult
    timestamp?: string
    error?: string
  }>('run_checkup')
}

export function systemCheckup(days = 7) {
  return call<SystemCheckupResult>('system_checkup', days)
}

export function batchCheckup() {
  return call<{
    ok: boolean
    printers?: {
      Name?: string
      Status?: string
      Driver?: string
      Port?: string
      Shared?: boolean
      Jobs?: number
    }[]
    error?: string
  }>('batch_checkup')
}

export function bsodScan(limit = 4) {
  return call<{
    ok: boolean
    dumps?: { path: string; name: string; mtime: string; size_mb: number }[]
    analyzed?: {
      path: string
      name: string
      bugcheck: string
      bugcheck_name: string
      params: string[]
      suspects: string[]
      hint: string
      format_note?: string
    }[]
    failed?: { name: string; error: string }[]
    error?: string
  }>('bsod_scan', limit)
}

export function networkCheck(target = '') {
  return call<{ ok: boolean; result?: unknown; error?: string }>('network_check', target)
}

// ------------------------------------------------------------------ 证据与报告
export function evidenceData() {
  return call<{
    ok: boolean
    timestamp?: string
    layers?: Finding[]
    data?: Record<string, unknown>
    error?: string
  }>('evidence_data')
}

export function exportReport() {
  return call<{ ok: boolean; path?: string; error?: string }>('export_report')
}

export function exportEvidence() {
  return call<{ ok: boolean; path?: string; error?: string }>('export_evidence')
}

export function assetReport() {
  return call<{
    ok: boolean
    path?: string
    printers?: number
    drivers?: number
    ports?: number
    shares?: number
    error?: string
  }>('asset_report')
}

// ------------------------------------------------------------------ AI
export function aiAnalyze(errorCode = '') {
  return call<{ ok: boolean; text?: string; mode?: string; error?: string }>('ai_analyze', errorCode)
}

export function aiStatus() {
  return call<{ ok: boolean; ready?: boolean; label?: string; target?: string; error?: string }>('ai_status')
}

export function aiPreview() {
  return call<{ ok: boolean; rows?: { label: string; value: unknown }[]; error?: string }>('ai_preview')
}

export interface AiConfig {
  mode: string
  base_url: string
  api_key: string
  model: string
  ollama_url: string
  ollama_model: string
  has_key?: boolean
}

/**
 * AI 能力参数。原先硬编码在 ai/engine.py（温度 0.3、超时 90s、重试 2 次）
 * 和 ai/agent.py（无窗口上限、无降级），现在由设置页维护、后端读取生效。
 */
export interface AiTuning {
  temperature: number
  context_messages: number
  request_timeout: number
  max_retries: number
  fallback: 'stop' | 'ollama'
}

export function getAiTuning() {
  return call<{ ok: boolean; tuning: AiTuning; error?: string; locked?: boolean }>('get_ai_tuning')
}

export function saveAiTuning(data: Partial<AiTuning>) {
  return call<{ ok: boolean; tuning?: AiTuning; error?: string; locked?: boolean }>('save_ai_tuning', data)
}

export function getAiConfig() {
  return call<{ ok: boolean; config: AiConfig; error?: string; locked?: boolean }>('get_ai_config')
}

export function saveAiConfig(data: unknown) {
  return call<{ ok: boolean; error?: string; locked?: boolean }>('save_ai_config', data)
}

export function testAiConnection(data: unknown) {
  return call<{ ok: boolean; message: string; error?: string; locked?: boolean }>('test_ai_connection', data)
}

export function revealAiKey() {
  return call<{ ok: boolean; api_key?: string; error?: string; locked?: boolean }>('reveal_ai_key')
}

/** 预置状态：分发版是否内置了模型配置，以及模型配置是否需要超级管理员解锁。 */
export interface ProvisionStatus {
  ok: boolean
  enabled: boolean
  has_key: boolean
  admin: boolean
  locked: boolean
  mode?: string
  base_url?: string
  model?: string
}

export function provisionStatus() {
  return call<ProvisionStatus>('provision_status')
}

export function adminUnlock(passphrase: string) {
  return call<{ ok: boolean; error?: string; retry_after?: number }>('admin_unlock', passphrase)
}

export function adminLock() {
  return call<{ ok: boolean }>('admin_lock')
}

// ------------------------------------------------------------------ 淇涓庡揩鐓?// 修复与快照
export function getActions() {
  return call<{ ok: boolean; groups?: ActionGroup[]; error?: string }>('get_actions')
}

export function runAction(actionId: string) {
  return call<ActionResult>('run_action', actionId)
}

export function planAutoFix(layers: unknown) {
  return call<{ ok: boolean; items?: { id: string; name: string; risk: string }[]; error?: string }>('plan_auto_fix', layers)
}

export function createSnapshot(reason = '手动创建') {
  return call<{ ok: boolean; snapshot_id?: string; path?: string; error?: string }>('create_snapshot', reason)
}

export function listSnapshots() {
  return call<{
    ok: boolean
    items?: {
      snapshot_id: string
      created_at: string
      reason?: string
      services_state?: Record<string, string>
      net_profile?: unknown
    }[]
    error?: string
  }>('list_snapshots')
}

export function restoreSnapshot(snapshotId: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('restore_snapshot', snapshotId)
}

export function snapshotCapabilities() {
  return call<{
    ok: boolean
    included?: string[]
    excluded?: string[]
    dir?: string
    error?: string
    registry_keys?: string[]
  }>('snapshot_capabilities')
}

// ------------------------------------------------------------------ 椹卞姩
export interface DriverLibraryItem {
  name: string
  path: string
  rel: string
  category: string
  brand: string
  kind: string
  ext: string
  size: number
}

export interface DriverLibraryLinks {
  brands: Record<string, string>
  portals: Record<string, string>
}

export function getDriverLibrary() {
  return call<{
    ok: boolean
    error?: string
    root?: string
    items?: DriverLibraryItem[]
    total?: number
    truncated?: boolean
    brands?: string[]
    categories?: string[]
    links?: DriverLibraryLinks
  }>('get_driver_library')
}

export function setDriverRoot(path: string) {
  return call<{ ok: boolean; error?: string }>('set_driver_root', path)
}

export function chooseDriverRoot() {
  return call<{ ok: boolean; root?: string; error?: string }>('choose_driver_root')
}

export function installDriver(path: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('install_driver', path)
}

export function openDriver(path: string, select = false) {
  return call<{ ok: boolean; error?: string }>('open_driver', path, select)
}

export function driverExportPlan() {
  return call<{
    ok: boolean
    items?: {
      driver: string
      manufacturer: string
      environment: string
      inf_path: string
      original: string
      published: string
      provider: string
      version: string
      signer: string
      exportable: boolean
      builtin: boolean
    }[]
    error?: string
  }>('driver_export_plan')
}

export function driverExport(published: unknown) {
  return call<{ ok: boolean; path?: string; size?: number; error?: string }>(
    'driver_export',
    published,
  )
}

export interface DriverPackageEntry {
  published: string
  original?: string
  provider?: string
  version?: string
  class?: string
  remove_command?: string
}

export function listDriverPackages() {
  return call<{ ok: boolean; entries?: DriverPackageEntry[]; error?: string }>(
    'list_driver_packages',
  )
}

export function driverImport(path: string, selected: unknown) {
  return call<{ ok: boolean; result?: string; verify?: string; error?: string }>(
    'driver_import',
    path,
    selected,
  )
}

export function removeDriverPackage(published: string) {
  return call<{ ok: boolean; result?: string; verify?: string; error?: string }>(
    'remove_driver_package',
    published,
  )
}

export function chooseDriverPackage() {
  return call<{ ok: boolean; path?: string; error?: string }>('choose_driver_package')
}

export interface DriverPkgEntry {
  driver: string
  published: string
  provider: string
  version: string
  signer: string
  found: boolean
  inf_rel: string
}

export function driverInspect(path: string) {
  return call<{
    ok: boolean
    valid?: DriverPkgEntry[]
    invalid?: unknown[]
    file_count?: number
    error?: string
  }>('driver_inspect', path)
}

export interface RecommendItem {
  item: {
    name: string
    path: string
    rel: string
    category: string
    brand: string
    kind: string
    ext: string
    size: number
  }
  level: string
  score: number
  reason: string
  model: string
  hwid: string
  hint?: string
}

export function recommendDrivers() {
  return call<{ ok: boolean; items?: RecommendItem[]; reason?: string; error?: string }>(
    'recommend_drivers',
  )
}

export function catalogStatus() {
  return call<{ ok: boolean; enabled?: boolean; error?: string }>('catalog_status')
}

export function catalogSetEnabled(enabled: boolean) {
  return call<{ ok: boolean; enabled?: boolean; error?: string }>('catalog_set_enabled', enabled)
}

export function catalogSearch(keyword: string) {
  return call<{
    ok: boolean
    items?: {
      guid: string
      title: string
      products: string
      classification: string
      updated: string
      version: string
      size: string
      update_id: string
    }[]
    total?: number
    disabled?: boolean
    error?: string
  }>('catalog_search', keyword)
}

export function catalogDownload(guid: string) {
  return call<{
    ok: boolean
    cab?: string
    dir?: string
    files?: string[]
    file_count?: number
    size?: number
    sha256?: string
    signatures?: string[]
    error?: string
  }>('catalog_download', guid)
}

export function catalogDownloadUrl(guid: string) {
  return call<{ ok: boolean; url?: string; error?: string }>('catalog_download_url', guid)
}

export function openDriverUrl(url: string) {
  return call<{ ok: boolean; error?: string }>('open_driver_url', url)
}

export interface NewPrinterMatch {
  name: string
  path: string
  rel: string
  kind: string
  size: number
}

export interface NewPrinterStep {
  title: string
  detail: string
}

export interface NewPrinterGuideResult {
  ok: boolean
  error?: string
  model?: string
  installed?: { name: string; driver: string; port: string; shared: boolean }[]
  devices?: { name: string; instance_id: string; status: string; class: string; problem?: number | null }[]
  candidates?: string[]
  brand?: string
  official_link?: string
  portals?: Record<string, string>
  matches?: NewPrinterMatch[]
  library_root?: string
  steps?: NewPrinterStep[]
  note?: string
  library_error?: string
}

export function newPrinterGuide(model = '') {
  return call<NewPrinterGuideResult>('new_printer_guide', model)
}

// ------------------------------------------------------------------ 鎵撳嵃鏈?// 打印
export interface PrinterItem {
  name: string
  driver?: string
  port?: string
  shared?: boolean
  share_name?: string
}

export function studioPrinters() {
  return call<{ ok: boolean; items?: PrinterItem[]; error?: string }>('studio_printers')
}

export interface DiscoveredDevice {
  ip: string
  source?: string
  ports?: number[]
  sources?: string[]
  services?: string[]
  server?: string
  print_shares?: string[]
  needs_credentials?: boolean
  share_error?: string
  confidence?: number
  confidence_label?: string
  evidence?: string[]
}

export function discoverPrinters() {
  return call<{ ok: boolean; devices?: DiscoveredDevice[]; error?: string }>('discover_printers')
}

export interface ConnectResult {
  ip: string
  share?: string
  host?: string
  label?: string
  status: string
  status_label?: string
  reason?: string
  advice?: string
}

export function connectBatch(devices: DiscoveredDevice[], selected: string[]) {
  return call<{
    ok: boolean
    results?: ConnectResult[]
    summary?: Record<string, number>
    total?: number
    success?: number
    error?: string
  }>('connect_batch', devices, selected)
}

export function connectShared(host: string, share: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('connect_shared', host, share)
}

export function connectDiscovered(host: string, share: string) {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'connect_discovered',
    host,
    share,
  )
}

export function probeShares(host: string) {
  return call<{ ok: boolean; shares?: string[]; error?: string }>('probe_shares', host)
}

export function localPrinterIps() {
  return call<{ ok: boolean; ips: string[]; error?: string }>('local_printer_ips')
}

export function printTestPage(printer = '') {
  return call<{ ok: boolean; message?: string; error?: string }>('print_test_page', printer)
}

export function studioTestPage(printer = '') {
  return call<{ ok: boolean; error?: string }>('studio_test_page', printer)
}

export function setDefaultPrinter(printer = '') {
  return call<{ ok: boolean; message?: string; error?: string }>('set_default_printer', printer)
}

export function printJobs(printer = '') {
  return call<{
    ok: boolean
    jobs?: { PrinterName?: string; Id?: number; DocumentName?: string; JobStatus?: string; Size?: number }[]
    error?: string
  }>('print_jobs', printer)
}

export function printJobAction(printer: string, jobId: number, action: string) {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'print_job_action',
    printer,
    jobId,
    action,
  )
}

export function setPrintConfig(printer: string, paper: string, duplex: unknown, color: unknown) {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'set_print_config',
    printer,
    paper,
    duplex,
    color,
  )
}

export function studioBatchPrint(paths: unknown, printer: string, options: unknown) {
  return call<{
    ok: boolean
    results?: { path?: string; ok?: boolean; message?: string }[]
    ok_count?: number
    total?: number
    error?: string
  }>('studio_batch_print', paths, printer, options)
}

export function studioEnablePdf() {
  return call<{ ok: boolean; message?: string; error?: string }>('studio_enable_pdf')
}

export function studioShare(printer: string, share: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('studio_share', printer, share)
}

export function choosePrintFiles() {
  return call<{ ok: boolean; paths?: string[]; error?: string }>('choose_print_files')
}

export function choosePdf() {
  return call<{ ok: boolean; path?: string; error?: string }>('choose_pdf')
}

export function qrPng(text: string) {
  return call<{ ok: boolean; data_url?: string; error?: string }>('qr_png', text)
}

export function printerConfig() {
  return call<{
    ok: boolean
    timestamp: string
    ports: {
      Name: string
      Description?: string
      PrinterHostAddress?: string
      PrinterPortNumber?: number
      SNMPEnabled?: boolean
      SNMPCommunity?: string
      LprQueueName?: string
    }[]
    monitors: { name: string; driver: string }[]
    processors: { name: string; driver: string }[]
    policies: { key: string; label: string; value: string; set: boolean }[]
    printers: {
      name: string
      driver: string
      port: string
      shared: boolean
      share_name: string
      default: boolean
      processor: string
      data_type: string
      keep_jobs: boolean
      priority: number
      separator: string
      work_offline: boolean
      status: number
    }[]
    acl: { name: string; sddl: string; flags: string[] }[]
    services: { name: string; display: string; status: string; start: string }[]
    errors: string[]
    elapsed_ms: number
    error?: string
  }>('printer_config')
}

export function openPrinterSettings() {
  return call<{ ok: boolean; error?: string }>('open_printer_settings')
}

export function printerAclElevated() {
  return call<{ ok: boolean; acl?: { name: string; sddl: string; flags: string[] }[]; snapshot_id?: string; error?: string }>('printer_acl_elevated')
}

// ------------------------------------------------------------------ 鐭ヨ瘑搴?// 知识库
export function knowledgeList() {
  return call<{
    ok: boolean
    items: {
      code: string
      aliases: string[]
      scene: string
      root_cause: string
      checks: string[]
      action: string
      risk: string
      action_id: string
      _hit?: string
    }[]
    scenes: string[]
    stats: { total: number; executable: number; advisory: number }
    error?: string
  }>('knowledge_list')
}

export function knowledgeSearch(query: string) {
  return call<{
    ok: boolean
    items: {
      code: string
      aliases: string[]
      scene: string
      root_cause: string
      checks: string[]
      action: string
      risk: string
      action_id: string
      _hit?: string
    }[]
    error?: string
  }>('knowledge_search', query)
}

export interface ScreenshotMatch {
  code: string
  scene: string
  root_cause: string
  checks: string[]
  action: string
  risk: string
  action_id: string
  action_executable: boolean
  query: string
}

export function screenshotPick() {
  return call<{ ok: boolean; canceled?: boolean; path?: string; error?: string }>('screenshot_pick')
}

export function screenshotDiagnose(imagePath: string) {
  return call<{
    ok: boolean
    text: string
    codes: string[]
    queries?: string[]
    matches: ScreenshotMatch[]
    ocr_elapsed?: unknown
    image?: string
    error?: string
  }>('screenshot_diagnose', imagePath)
}

export function screenshotPickAndDiagnose() {
  return call<{
    ok: boolean
    text: string
    codes: string[]
    queries?: string[]
    matches: ScreenshotMatch[]
    ocr_elapsed?: unknown
    image?: string
    canceled?: boolean
    error?: string
  }>('screenshot_pick_and_diagnose')
}

export interface ShareKnowledgeItem {
  code: string
  scene: string
  root_cause: string
  action: string
  risk: string
}

export function shareKnowledge(query: string) {
  return call<{ ok: boolean; items?: ShareKnowledgeItem[]; error?: string }>('share_knowledge', query)
}

export function decisionNode(nodeId = 'start') {
  return call<{
    ok: boolean
    id: string
    node: {
      title?: string
      question?: string
      yes?: string
      no?: string
      is_conclusion?: boolean
    }
    error?: string
  }>('decision_node', nodeId)
}

export interface ManualItem {
  name: string
  path: string
  rel: string
  brand: string
  kind: string
  ext: string
  size: number
}

export function manualRecommend() {
  return call<{ ok: boolean; items?: ManualItem[]; reason?: string; error?: string }>(
    'manual_recommend',
  )
}

export function manualScan() {
  return call<{
    ok: boolean
    root?: string
    items?: ManualItem[]
    truncated?: boolean
    error?: string
  }>('manual_scan')
}

export function manualChooseRoot() {
  return call<{ ok: boolean; root?: string; error?: string }>('manual_choose_root')
}

export function manualRoot() {
  return call<{ ok: boolean; root: string; error?: string }>('manual_root')
}

export function manualOpen(path: string) {
  return call<{ ok: boolean; error?: string }>('manual_open', path)
}

export function manualExtract(path: string) {
  return call<{
    ok: boolean
    text?: string
    pages?: number
    errors?: string[]
    truncated?: boolean
    error?: string
  }>('manual_extract', path)
}

export function manualSaveDraft(filename: string, content: string) {
  return call<{ ok: boolean; path: string; error?: string }>(
    'manual_save_draft',
    filename,
    content,
  )
}

export function manualDependencies() {
  return call<{ ok: boolean; deps?: Record<string, boolean>; error?: string }>(
    'manual_dependencies',
  )
}

// ------------------------------------------------------------------ 鍏变韩涓?UNC
export interface ShareCheckItem {
  name: string
  status: string
  detail: string
  action_id?: string
}

export interface ShareAssessResult {
  ready: boolean
  checks: ShareCheckItem[]
  fails: number
  warns: number
  actions: string[]
  printers?: string[]
  timestamp?: string
  error?: string
}

export function shareAssess(role = 'printer_host') {
  return call<ShareAssessResult>('share_assess', role)
}

export interface UncPrinterOption {
  name: string
  driver?: string
  port?: string
}

export function uncOptions() {
  return call<{
    ok: boolean
    printers?: UncPrinterOption[]
    drivers?: { name: string }[]
    error?: string
  }>('unc_options')
}

export function uncMap(host: string, share: string, driver: string, name: string) {
  return call<Record<string, unknown> & ElevationFailureFields>(
    'unc_map',
    host,
    share,
    driver,
    name,
  )
}

export interface CredentialGuideResult {
  target?: string
  reachable?: boolean
  steps?: string[]
  commands?: string[]
  error?: string
}

export function credentialGuide(host: string, share: string) {
  return call<CredentialGuideResult>('credential_guide', host, share)
}

export function saveCredential(host: string, username: string, password: string) {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'save_credential',
    host,
    username,
    password,
  )
}

export function removeCredential(host: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('remove_credential', host)
}

export function openCredentialManager() {
  return call<{ ok: boolean; error?: string }>('open_credential_manager')
}

// ------------------------------------------------------------------ 鏈満纭欢 / 缃戠粶锛堝彧璇伙級
export interface MachineCpu {
  name: string
  cores: number
  threads: number
  max_mhz: number
  load: number
}

export interface MachineMemoryInfo {
  total: number
  free: number
  used: number
  percent: number
}

export interface MachineMemoryModule {
  slot: string
  size: number
  speed: number
  manufacturer: string
}

export interface MachineVolume {
  drive: string
  label: string
  fs: string
  total: number
  free: number
  used: number
  percent: number
}

export interface MachineDisk {
  model: string
  size: number
  media: string
  interface: string
  status: string
}

export interface MachineGpu {
  name: string
  memory: number
  driver: string
  virtual?: boolean
}

export interface MachineHardware {
  ok: boolean
  error?: string
  os?: {
    caption: string
    version: string
    build: string
    arch: string
    uptime_seconds: number
    boot_time: string
  }
  computer?: { manufacturer: string; model: string; domain: string; hostname: string }
  board?: { manufacturer: string; product: string; serial: string }
  cpu?: MachineCpu[]
  memory?: MachineMemoryInfo & { modules?: MachineMemoryModule[] }
  disks?: MachineDisk[]
  volumes?: MachineVolume[]
  gpus?: MachineGpu[]
  unsupported?: string[]
}

export interface MachineAdapter {
  name: string
  description: string
  mac: string
  speed: string
  status: string
  virtual: boolean
  ipv4: string[]
  ipv6: string[]
  gateway: string[]
  dns: string[]
  dhcp: boolean
}

export interface MachineNeighbor {
  ip: string
  mac: string
  state: string
  adapter: string
}

export interface MachineNetwork {
  ok: boolean
  error?: string
  hostname?: string
  adapters?: MachineAdapter[]
  profiles?: { name: string; category: string; ipv4: string; ipv6: string }[]
  neighbors?: MachineNeighbor[]
  wifi?: { ssid: string; state: string }
  counts?: { total: number; up: number }
}

export interface MachinePrintJob {
  printer: string
  id: number
  document: string
  status: string
  size: number
}

export interface MachinePrintEvent {
  time: string
  id: number
  level: string
  message: string
}

export interface MachinePrintStatus {
  ok: boolean
  error?: string
  spooler?: { status: string; start: string }
  job_count?: number
  jobs?: MachinePrintJob[]
  recent_events?: MachinePrintEvent[]
  listening?: { port: number; address: string }[]
  ports?: Record<string, boolean>
  at?: number
  source?: string
}

export interface MachineOverview {
  ok: boolean
  error?: string
  hardware?: MachineHardware
  network?: MachineNetwork
  fetched_at?: number
  collected_at?: number
  ttl?: number
  source?: string
  etag?: string
  not_modified?: boolean
}

export interface MachineMetrics {
  ok: boolean
  error?: string
  cpu_load?: number | null
  memory?: MachineMemoryInfo
  volumes?: MachineVolume[]
  print?: MachinePrintStatus
  at?: number
  collected_at?: number
  ttl?: number
  source?: string
  etag?: string
  not_modified?: boolean
}

export function machineOverview(force = false, ifNoneMatch = '') {
  return call<MachineOverview>('machine_overview', force, ifNoneMatch)
}

export function machineMetrics(ifNoneMatch = '') {
  return call<MachineMetrics>('machine_metrics', ifNoneMatch)
}


// ------------------------------------------------------------------ 宸ュ叿绠?// 工具箱
export function toolboxActions() {
  return call<{
    ok: boolean
    items?: {
      id: string
      name: string
      risk: string
      description: string
      reversible: boolean
      security_impact?: string
    }[]
    error?: string
  }>('toolbox_actions')
}

export function toolboxRun(actionId: string) {
  return call<
    { ok: boolean; title?: string; detail?: string; error?: string } & ElevationFailureFields
  >('toolbox_run', actionId)
}

export interface ToolSnapshot {
  spooler: Record<string, any>
  printers: any[]
  jobs: any[]
  drivers: any[]
  adapters: any[]
  ip: any[]
  prefix?: string
}

export function toolboxSnapshot() {
  return call<{ ok: boolean; error?: string } & ToolSnapshot>(
    'toolbox_snapshot',
  )
}

export function toolboxPing(host: string, count = 4) {
  return call<{ ok: boolean; host?: string; output?: string; error?: string }>(
    'toolbox_ping',
    host,
    count,
  )
}

export function toolboxScanLan(prefix = '') {
  return call<{ ok: boolean; prefix?: string; hosts?: string[]; error?: string }>(
    'toolbox_scan_lan',
    prefix,
  )
}

export interface LanHost {
  ip: string
  hostname: string
  mac: string
  shares: string[]
}

export function lanHosts(prefix = '', timeoutMs = 600, withShares = true) {
  return call<{ ok: boolean; hosts?: LanHost[]; prefix?: string; error?: string }>(
    'lan_hosts',
    prefix,
    timeoutMs,
    withShares,
  )
}

export function toolboxIpPlan(
  adapter: string,
  ip: string,
  mask: string,
  gateway: string,
  dns = '',
) {
  return call<{ ok: boolean; plan?: Record<string, unknown>; error?: string }>(
    'toolbox_ip_plan',
    adapter,
    ip,
    mask,
    gateway,
    dns,
  )
}

export function toolboxApplyIp(
  adapter: string,
  ip: string,
  mask: string,
  gateway: string,
  dns = '',
) {
  return call<{ ok: boolean; detail?: string; error?: string }>(
    'toolbox_apply_ip',
    adapter,
    ip,
    mask,
    gateway,
    dns,
  )
}

export function toolboxRestoreDhcp(adapter: string) {
  return call<{ ok: boolean; detail?: string; error?: string }>('toolbox_restore_dhcp', adapter)
}

export function toolboxOpenPanel(key: string) {
  return call<{ ok: boolean; error?: string }>('toolbox_open_panel', key)
}

export function snmpSupplies(host: string, community = 'public') {
  return call<{
    ok: boolean
    supplies?: { oid: string; name: string; value: number; max: number }[]
    error?: string
  }>('snmp_supplies', host, community)
}

// ------------------------------------------------------------------ ToolboxPro：内置工具 / 二维码 / 计划任务（收敛直调）
export interface BundledTools {
  umioocr?: { installed: boolean; data_ready?: boolean }
  everything?: { installed: boolean }
  hwcheck?: { crystaldiskinfo: boolean; cpuz: boolean; displayx: boolean }
  internettest?: { installed: boolean; path?: string }
  ext?: Record<string, { name: string; installed: boolean; path?: string }>
}

export interface HardwareSummary {
  ok: boolean
  cpu?: Array<{ name: string; cores: number; logical: number; max_mhz: number }>
  ram_gb?: number
  os?: { caption: string; version: string }
  disks?: Array<{ name: string; media: string; bus: string; health: string; size_gb: number }>
  volumes?: Array<{ letter: string; label: string; size_gb: number; free_gb: number }>
  unhealthy_disks?: string[]
  error?: string
}

export function bundledToolsStatus() {
  return call<{ ok: boolean; tools?: BundledTools; error?: string }>('bundled_tools_status')
}

export function bundledUmioocrStatus() {
  return call<{ ok: boolean; running?: boolean; port?: number }>('bundled_umioocr_status')
}

export function bundledUmioocrStart() {
  return call<{ ok: boolean; port?: number; error?: string }>('bundled_umioocr_start')
}

export function bundledUmioocrStop() {
  return call<{ ok: boolean; message?: string; error?: string }>('bundled_umioocr_stop')
}

export function bundledEverythingStatus() {
  return call<{ ok: boolean; running?: boolean }>('bundled_everything_status')
}

export function bundledEverythingStart() {
  return call<{ ok: boolean; error?: string }>('bundled_everything_start')
}

export function bundledEverythingStop() {
  return call<{ ok: boolean; message?: string; error?: string }>('bundled_everything_stop')
}

export function bundledEverythingQuery(query: string, limit = 50) {
  return call<{ ok: boolean; items?: string[]; count?: number; error?: string }>(
    'bundled_everything_query',
    query,
    limit,
  )
}

export function bundledHardwareSummary() {
  return call<HardwareSummary & { ok: boolean }>('bundled_hardware_summary')
}

export function bundledHwcheckLaunch(kind: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('bundled_hwcheck_launch', kind)
}

export function bundledInternettestStatus() {
  return call<{ ok: boolean; installed?: boolean; path?: string; error?: string }>('bundled_internettest_status')
}

export function bundledInternettestLaunch() {
  return call<{ ok: boolean; message?: string; error?: string }>('bundled_internettest_launch')
}

export function bundledExtToolsStatus() {
  return call<{ ok: boolean; tools?: Record<string, { name: string; installed: boolean; path?: string }>; error?: string }>('bundled_ext_tools_status')
}

export function bundledExtToolLaunch(key: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('bundled_ext_tool_launch', key)
}

export function bundledOcrRecognize(path: string) {
  return call<{ ok: boolean; text?: string; error?: string }>('bundled_ocr_recognize', path)
}

export function chooseImagePath(save = false) {
  return call<{ ok: boolean; path?: string; error?: string }>('choose_image_path', save)
}

export function choosePdfPath() {
  return call<{ ok: boolean; path?: string; error?: string }>('choose_pdf_path')
}

export function toolboxCapabilities() {
  return call<{ ok: boolean; qr_generate?: boolean; qr_decode?: boolean; pdf_text?: boolean }>(
    'toolbox_capabilities',
  )
}

export function toolboxQrGenerate(text: string) {
  return call<{ ok: boolean; data_url?: string; path?: string; error?: string }>(
    'toolbox_qr_generate',
    text,
  )
}

export function toolboxQrSave(dataUrl: string) {
  return call<{ ok: boolean; path?: string; error?: string }>('toolbox_qr_save', dataUrl)
}

export function toolboxQrDecode(path: string) {
  return call<{
    ok: boolean
    items?: { text: string; kind: string }[]
    count?: number
    error?: string
  }>('toolbox_qr_decode', path)
}

export function toolboxPdfText(path: string, maxPages = 20) {
  return call<{
    ok: boolean
    pages?: number
    extracted?: number
    encrypted?: boolean
    text?: string
    error?: string
  }>('toolbox_pdf_text', path, maxPages)
}

export function toolboxWifiProfiles() {
  return call<{ ok: boolean; items?: { name: string }[]; error?: string }>('toolbox_wifi_profiles')
}

export function toolboxWifiKey(profile: string) {
  return call<{ ok: boolean; key?: string; auth?: string; error?: string }>(
    'toolbox_wifi_key',
    profile,
  )
}

export function toolboxActivation() {
  return call<{ ok: boolean; xpr?: string; dli?: string; error?: string }>('toolbox_activation')
}

export function toolboxClassicMenuState() {
  return call<{ ok: boolean; mode?: string; error?: string }>('toolbox_classic_menu_state')
}

export function toolboxSetClassicMenu(mode: string) {
  return call<{ ok: boolean; state?: string; title?: string; detail?: string }>(
    'toolbox_set_classic_menu',
    mode,
  )
}

export function toolboxScheduleShutdown(minutes: number) {
  return call<{ ok: boolean; error?: string; detail?: string }>(
    'toolbox_schedule_shutdown',
    minutes,
  )
}

export function toolboxCancelShutdown() {
  return call<{ ok: boolean; error?: string; detail?: string }>('toolbox_cancel_shutdown')
}

// ------------------------------------------------------------------ 澶栭儴宸ュ叿
export function externalTools() {
  return call<{
    ok: boolean
    items?: {
      id: string
      name: string
      path: string
      args?: string
      note?: string
      requires_elevation?: boolean
    }[]
    error?: string
  }>('external_tools')
}

export function externalAdd(data: { name: string; path: string; args?: string; note?: string; elevate?: boolean }) {
  return call<{ ok: boolean; tool?: { id: string; name: string; path: string; args?: string; note?: string; requires_elevation?: boolean }; error?: string }>('external_add', data)
}

export function externalLaunch(toolId: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('external_launch', toolId)
}

export function externalRemove(toolId: string) {
  return call<{ ok: boolean; error?: string }>('external_remove', toolId)
}

export function chooseExternalPath() {
  return call<{ ok: boolean; path?: string; error?: string }>('choose_external_path')
}

export interface RecommendedTool {
  key: string
  name: string
  purpose: string
  license: string
  homepage: string
  note?: string
  installed: boolean
  local_path: string
  requires_elevation?: boolean
}

export function externalRecommended() {
  return call<{ ok: boolean; items?: RecommendedTool[]; error?: string }>('external_recommended')
}

// ------------------------------------------------------------------ 浜戞墦鍗?/ 闈欓粯鎵撳嵃
export interface CloudSolution {
  name: string
  path: string
  rel: string
  kind: string
  ext: string
  size: number
}

export interface CloudServerStatus {
  running: boolean
  port?: number
  jobs?: number
  last_job?: string
  last_error?: string
}

export function cloudOverview() {
  return call<{
    ok: boolean
    root?: string
    items?: CloudSolution[]
    truncated?: boolean
    server?: CloudServerStatus
    ips?: string[]
    error?: string
  }>('cloud_overview')
}

export function cloudChooseRoot() {
  return call<{ ok: boolean; root?: string; error?: string }>('cloud_choose_root')
}

export function cloudLaunch(path: string) {
  return call<{ ok: boolean; error?: string }>('cloud_launch', path)
}

export function cloudOpen(path: string) {
  return call<{ ok: boolean; error?: string }>('cloud_open', path)
}

export function silentStart(port = 17798, token = '', printer = '') {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'silent_start',
    port,
    token,
    printer,
  )
}

export function silentStop() {
  return call<{ ok: boolean; message?: string; error?: string }>('silent_stop')
}

export function silentTest(host: string, port = 17798) {
  return call<{ ok: boolean; message?: string; error?: string }>('silent_test', host, port)
}

export function silentSend(host: string, port: number, path: string, token: string) {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'silent_send',
    host,
    port,
    path,
    token,
  )
}

// ------------------------------------------------------------------ RAW 鎵撳嵃鏈嶅姟绔?/ Windows 鎵撳嵃瀹㈡埛绔?// RAW 打印服务端 / Windows 打印客户端
export interface RawJob {
  id: number
  at: string
  ip: string
  size: number
  kind: string
  status: string
  error?: string
}

export interface RawStatus {
  ok?: boolean
  running: boolean
  port: number
  printer: string
  mode: string
  total: number
  pending: number
  failed: number
  last_error?: string
  urls?: string[]
}

export interface ClientPrinter {
  name: string
  driver: string
  port: string
  status: string
}

export function rawStatus() {
  return call<RawStatus>('raw_status')
}

export function rawStart(port = 9100, printer = '', mode = 'auto') {
  return call<{ ok: boolean; message?: string; port?: number; urls?: string[]; error?: string }>(
    'raw_start',
    port,
    printer,
    mode,
  )
}

export function rawStop() {
  return call<{ ok: boolean; message?: string; error?: string }>('raw_stop')
}

export function rawJobs(limit = 20) {
  return call<{ ok: boolean; items: RawJob[]; error?: string }>('raw_jobs', limit)
}

export function rawRetry(jobId: number) {
  return call<{ ok: boolean; message?: string; error?: string }>('raw_retry', jobId)
}

export function rawClear() {
  return call<{ ok: boolean; message?: string; error?: string }>('raw_clear')
}

export function printClientDrivers() {
  return call<{ ok: boolean; items: string[]; error?: string }>('print_client_drivers')
}

export function printClientPrinters() {
  return call<{ ok: boolean; items: ClientPrinter[]; error?: string }>('print_client_printers')
}

export function printClientAdd(host: string, port: number, driver: string, name: string) {
  return call<{ ok: boolean; message?: string; error?: string; verified?: boolean; output?: string }>(
    'print_client_add',
    host,
    port,
    driver,
    name,
  )
}

export function printClientRemove(name: string) {
  return call<{ ok: boolean; message?: string; error?: string }>('print_client_remove', name)
}

export function printClientTest(host: string, port = 9100) {
  return call<{ ok: boolean; message?: string; error?: string }>('print_client_test', host, port)
}

// ------------------------------------------------------------------ 鏂囦欢鏈嶅姟鍣紙SerFile锛?// 文件服务器（SerFile）
export interface FileServerStatus {
  ok?: boolean
  running: boolean
  port: number
  root: string
  token_set: boolean
  allow_upload: boolean
  downloads: number
  uploads: number
  urls: string[]
  last_error?: string
  uptime?: number
  error?: string
}

export function fileServerStatus() {
  return call<FileServerStatus>('file_server_status')
}

export function fileServerStart(port = 17801, token = '', root = '', allowUpload = false) {
  return call<{ ok: boolean; message?: string; urls?: string[]; error?: string }>(
    'file_server_start',
    port,
    token,
    root,
    allowUpload,
  )
}

export function fileServerStop() {
  return call<{ ok: boolean; message?: string; error?: string }>('file_server_stop')
}

export function fileServerChooseRoot() {
  return call<{ ok: boolean; root?: string; error?: string }>('file_server_choose_root')
}

export function fileServerOpenRoot() {
  return call<{ ok: boolean; root?: string; error?: string }>('file_server_open_root')
}

export function webPrintStart(port = 17800, token = '', printer = '') {
  return call<{ ok: boolean; message?: string; error?: string }>(
    'web_print_start',
    port,
    token,
    printer,
  )
}

export function webPrintStop() {
  return call<{ ok: boolean; error?: string }>('web_print_stop')
}

export function webPrintStatus() {
  return call<{
    ok?: boolean
    running?: boolean
    port?: number
    urls?: string[]
    error?: string
  }>('web_print_status')
}

// ------------------------------------------------------------------ Office 杞崲
export function officeConverters() {
  return call<{ ok: boolean; converters?: unknown[]; error?: string }>('office_converters')
}

export function officeChooseFilee() {
  return call<{ ok: boolean; filee?: string; path?: string; error?: string }>(
    'office_choose_filee',
  )
}

export function officeSetFilee(path: string) {
  return call<{ ok: boolean; error?: string }>('office_set_filee', path)
}

// ------------------------------------------------------------------ 閰嶇疆涓庤缃?// 配置与设置
export function setRole(role: string) {
  return call<{ ok: boolean; role: string; error?: string }>('set_role', role)
}

export function getTheme() {
  // 已弃用（能力审计 B 组）：主题读取由 get_bootstrap 的 theme 字段承担，
  // 无任何视图消费本方法，仅保留包装层以免破坏 199 包装函数数量契约。
  return call<{ ok: boolean; theme?: string; error?: string }>('get_theme')
}

export function setTheme(name: string) {
  return call<{ ok: boolean; theme: string; error?: string }>('set_theme', name)
}

export interface ConfigBackupItem {
  path: string
  name: string
  size: number
  mtime: string
}

export interface PlanRestoreItem {
  kind: string
  name: string
  action: string
  reason: string
  key: string
}

export interface PlanRestoreSummary {
  create: number
  skip: number
  conflict: number
  warn: number
  total: number
  executable: number
}

export interface PlanRestoreResult {
  ok: boolean
  items: PlanRestoreItem[]
  summary: PlanRestoreSummary
  error?: string
  path?: string
}

export function exportConfig() {
  return call<{
    ok: boolean
    path?: string
    counts?: { printers?: number; ports?: number; drivers?: number }
    error?: string
  }>('export_config')
}

export function listConfigBackups() {
  return call<{ ok: boolean; items?: ConfigBackupItem[]; error?: string }>(
    'list_config_backups',
  )
}

export function planRestore(path: string) {
  return call<PlanRestoreResult>('plan_restore', path)
}

export function applyRestore(path: string, selected: unknown) {
  return call<{
    ok: boolean
    applied?: unknown[]
    errors?: { name: string; output: string }[]
    error?: string
  }>('apply_restore', path, selected)
}

export function updateStatus() {
  return call<{
    ok: boolean
    paused?: boolean
    expiry?: string
    feature?: string
    quality?: string
    error?: string
  }>('update_status')
}

export function updatePause(days = 30) {
  return call<{ ok: boolean; message?: string; error?: string }>('update_pause', days)
}

export function updateResume() {
  return call<{ ok: boolean; message?: string; error?: string }>('update_resume')
}

export function xiucaiStatus() {
  return call<{
    ok: boolean
    path?: string
    exists?: boolean
    print_port?: boolean
    file_port?: boolean
    error?: string
  }>('xiucai_status')
}

export function xiucaiLaunch() {
  return call<{ ok: boolean; message?: string; error?: string }>('xiucai_launch')
}

export function xiucaiSetPath(path: string) {
  return call<{ ok: boolean; error?: string }>('xiucai_set_path', path)
}

export function chooseXiucai() {
  return call<{ ok: boolean; path?: string; error?: string }>('choose_xiucai')
}

export function openLocalFile(path: string) {
  return call<{ ok: boolean; error?: string }>('open_local_file', path)
}

export function systemInfo() {
  return call<{
    ok: boolean
    config_path?: string
    config_dir?: string
    storage?: StorageInfo
    host_name?: string
    os?: string
    python?: string
    elevated?: boolean
    ai_mode?: string
    role?: string
    version?: string
    /** Bridge 实现来源：'source' 正常；'bytecode' 说明源码加载失败已回退 */
    bridge_impl?: 'source' | 'bytecode' | string
    error?: string
  }>('system_info')
}

export interface ElevationAuditItem {
  at: string
  action: string
  target: string
  ok: boolean
  detail?: string
  error?: string
  reason_code?: string
  duration_ms?: number
  mode?: string
  user?: string
  admin?: boolean
}

export function elevationAudit(limit = 50) {
  return call<{ ok: boolean; path?: string; items?: ElevationAuditItem[]; error?: string }>(
    'elevation_audit',
    limit,
  )
}

// ------------------------------------------------------------------ 澶嶅嵃鏈烘壂鎻?// 复印机扫描
export interface ScanProfile {
  id: string
  name: string
  dpi: number
  color: 'color' | 'gray' | 'bw' | string
  paper: string
  format: 'pdf' | 'png' | 'jpg' | string
  duplex: boolean
  brightness?: number
  contrast?: number
}

export interface ScanDevice {
  id: string
  name: string
  kind: string
  description?: string
  type?: string
  port?: string
  server?: string
  manufacturer?: string
  source: string
  scannable: boolean
}

export interface ScanCheck {
  name: string
  status: 'PASS' | 'WARN' | 'FAIL' | string
  detail: string
  suggestion?: string
  action_id?: string
}

export interface ScanConfigResult {
  ok: boolean
  error?: string
  config?: {
    output_dir: string
    profiles: ScanProfile[]
    last_device: string
    share_name: string
  }
  folder?: ScanFolderInfo
}

export interface ScanFolderInfo {
  ok: boolean
  error?: string
  output_dir?: string
  share_name?: string
  share?: { exists: boolean; name?: string; path?: string; description?: string }
  host?: string
  ips?: string[]
  unc_paths?: string[]
  instructions?: string[]
}

export function scanDevices() {
  return call<{
    ok: boolean
    error?: string
    wia_available?: boolean
    devices: ScanDevice[]
    pnp_devices: ScanDevice[]
    services: { name: string; display: string; status: string; start: string }[]
    checked_at?: string
  }>('scan_devices')
}

export function scanDiagnostics() {
  return call<{
    ok: boolean
    error?: string
    overall?: string
    counts?: Record<string, number>
    checks: ScanCheck[]
    devices: ScanDevice[]
    pnp_devices?: ScanDevice[]
    services?: { name: string; display: string; status: string; start: string }[]
    config?: ScanConfigResult['config']
    share?: ScanFolderInfo['share']
    firewall?: Record<string, unknown>
    checked_at?: string
  }>('scan_diagnostics')
}

export function scanConfig() {
  return call<ScanConfigResult>('scan_config')
}

export function scanSaveProfile(data: Partial<ScanProfile>) {
  return call<{ ok: boolean; error?: string; profile?: ScanProfile; profiles?: ScanProfile[] }>(
    'scan_save_profile', data,
  )
}

export function scanDeleteProfile(profileId: string) {
  return call<{ ok: boolean; error?: string; profiles?: ScanProfile[] }>(
    'scan_delete_profile', profileId,
  )
}

export function scanResetProfiles() {
  return call<{ ok: boolean; error?: string; profiles?: ScanProfile[] }>('scan_reset_profiles')
}

export function scanSetFolder(path: string) {
  return call<{ ok: boolean; error?: string; output_dir?: string }>('scan_set_folder', path)
}

export function scanChooseFolder() {
  return call<{ ok: boolean; error?: string; output_dir?: string }>('scan_choose_folder')
}

export function scanRun(data: Record<string, unknown>) {
  return call<{
    ok: boolean
    error?: string
    hint?: string
    files?: string[]
    pages?: number
    format?: string
    warning?: string
    profile?: ScanProfile
    device?: string
    output_dir?: string
    elapsed_ms?: number
  }>('scan_run', data)
}

export function scanFolderInfo() {
  return call<ScanFolderInfo>('scan_folder_info')
}

export function scanPrepareFolder(path: string) {
  return call<{ ok: boolean; error?: string; output_dir?: string; folder?: ScanFolderInfo }>(
    'scan_prepare_folder', path,
  )
}

export function scanShareFolder(path: string, share: string) {
  return call<{ ok: boolean; error?: string; result?: string; verify?: string; folder?: ScanFolderInfo }>(
    'scan_share_folder', path, share,
  )
}

export function scanUnshareFolder(share: string) {
  return call<{ ok: boolean; error?: string; result?: string; verify?: string }>(
    'scan_unshare_folder', share,
  )
}

export function scanOpenFolder(path = '') {
  return call<{ ok: boolean; error?: string; path?: string }>('scan_open_folder', path)
}

export function scanGuides() {
  return call<{
    ok: boolean
    items: { id: string; title: string; path: string; exists: boolean }[]
    error?: string
  }>('scan_guides')
}

// ------------------------------------------------------------------ 缁忛獙搴?/ 鑷涔?// 经验库 / 自学习
export interface ExperienceCase {
  id: string
  created_at: string
  updated_at: string
  source: string
  status: string
  symptom: string
  error_code: string
  printer: { name?: string; model?: string; driver?: string }
  layers: { name: string; verdict: string; detail: string }[]
  actions: {
    id: string
    name?: string
    risk?: string
    state?: string
    ok?: boolean | null
    detail?: string
    at?: string
    snapshot_id?: string
  }[]
  root_cause: string
  resolution_note: string
  notes: string
  ai_text: string
  tags: string[]
  signature: string
  verified: boolean
  helpful: number
  not_helpful: number
  hits: number
  confidence: number
  _score?: number
  _reasons?: string[]
  _success_rate?: number
  _deduped?: boolean
}

export interface LearningRule {
  id: string
  code: string
  aliases: string[]
  scene: string
  root_cause: string
  checks: string[]
  action: string
  risk: string
  action_id: string
  confidence: number
  support: number
  success: number
  success_rate: number
  source_cases: string[]
  enabled: boolean
  created_at: string
  updated_at: string
  adopted_at: string
  status?: string
}

export function experienceStats() {
  return call<{
    ok: boolean
    error?: string
    total?: number
    open?: number
    closed?: number
    counts?: Record<string, number>
    success_rate?: number
    top_actions?: { id: string; name: string; used: number; success: number; rate: number }[]
    top_codes?: { code: string; count: number }[]
    top_tags?: { tag: string; count: number }[]
    last_updated?: string
    learned?: {
      version?: number
      total?: number
      enabled?: number
      executable?: number
      avg_confidence?: number
      updated_at?: string
    }
  }>('experience_stats')
}

export function experienceList(query = '', status = '', limit = 50, offset = 0) {
  return call<{
    ok: boolean
    error?: string
    items: ExperienceCase[]
    total: number
    offset: number
    limit: number
  }>('experience_list', query, status, limit, offset)
}

export function experienceGet(caseId: string) {
  return call<{ ok: boolean; error?: string; case?: ExperienceCase }>('experience_get', caseId)
}

export function experienceCreate(data: Record<string, unknown>) {
  return call<{ ok: boolean; error?: string; case?: ExperienceCase }>('experience_create', data)
}

export function experienceUpdate(caseId: string, data: Record<string, unknown>) {
  return call<{ ok: boolean; error?: string; case?: ExperienceCase }>(
    'experience_update', caseId, data,
  )
}

export function experienceDelete(caseId: string) {
  return call<{ ok: boolean; error?: string }>('experience_delete', caseId)
}

export function experienceFeedback(caseId: string, helpful: boolean) {
  return call<{ ok: boolean; error?: string; case?: ExperienceCase }>(
    'experience_feedback', caseId, helpful,
  )
}

export function experienceSuggest(errorCode = '') {
  return call<{
    ok: boolean
    error?: string
    timestamp?: string
    cases: ExperienceCase[]
    actions: { id: string; name: string; risk: string; used: number; success: number; rate: number; score: number; cases: string[] }[]
  }>('experience_suggest', errorCode)
}

export function experienceDraft() {
  return call<{ ok: boolean; error?: string; draft?: Record<string, unknown>; case_id?: string }>(
    'experience_draft',
  )
}

export function experienceExport(includeOpen = false) {
  return call<{ ok: boolean; error?: string; path?: string; cases?: number; rules?: number }>(
    'experience_export', includeOpen,
  )
}

export function experienceChoosePack() {
  return call<{ ok: boolean; error?: string; added?: number; updated?: number; skipped?: number; rules?: number; path?: string }>(
    'experience_choose_pack',
  )
}

export function experienceImport(path: string) {
  return call<{ ok: boolean; error?: string; added?: number; updated?: number; skipped?: number; rules?: number; path?: string }>(
    'experience_import', path,
  )
}

export function learningCandidates(minSupport = 0, minSuccess = 0) {
  return call<{ ok: boolean; error?: string; items: LearningRule[] }>(
    'learning_candidates', minSupport, minSuccess,
  )
}

export function learningRules() {
  return call<{ ok: boolean; error?: string; version?: number; updated_at?: string; rules: LearningRule[] }>(
    'learning_rules',
  )
}

export function learningAdopt(data: LearningRule | Record<string, unknown>) {
  return call<{ ok: boolean; error?: string; rule?: LearningRule; version?: number }>(
    'learning_adopt', data,
  )
}

export function learningEvolve() {
  return call<{
    ok: boolean
    error?: string
    changed?: boolean
    adopted?: number
    updated?: number
    disabled?: number
    version?: number
    candidates?: number
    trigger?: string
  }>('learning_evolve')
}

export function learningToggle(ruleId: string, enabled: boolean) {
  return call<{ ok: boolean; error?: string; rule?: LearningRule; version?: number }>(
    'learning_toggle', ruleId, enabled,
  )
}

export function learningDelete(ruleId: string) {
  return call<{ ok: boolean; error?: string; version?: number }>('learning_delete', ruleId)
}

export function learningVersions() {
  return call<{ ok: boolean; error?: string; items: { version: number; rules: number; updated_at: string; current?: boolean }[] }>(
    'learning_versions',
  )
}

export function learningRollback(version: number) {
  return call<{ ok: boolean; error?: string; version?: number; rolled_back_to?: number; rules?: number }>(
    'learning_rollback', version,
  )
}

// ------------------------------------------------------------------ 打印机共享专项修复向导
export interface OSFamilyInfo {
  ok: boolean
  family: 'win7' | 'win10' | 'win11' | 'unknown'
  caption?: string
  build?: string
  os_info?: Record<string, unknown>
  error?: string
}

export interface ShareRepairAction {
  id: string
  name: string
  risk: string
  description: string
  requires_elevation: boolean
  reversible: boolean
  security_impact: string
}

export interface ShareRepairRecommend {
  ok: boolean
  family: string
  order: string[]
  recommended: ShareRepairAction[]
  note: string
  error?: string
}

export interface ShareRepairPlanResult {
  ok: boolean
  results: Array<{
    id: string
    ok: boolean
    title: string
    error: string
    reason_code: string
    manual_command: string
  }>
}

export interface FileBackupItem {
  name: string
  target: string
  size: number
  mtime: string
}

export function shareRepairDetectOS() {
  return call<OSFamilyInfo>('share_repair_detect_os')
}

export function shareRepairRecommend(family: string) {
  return call<ShareRepairRecommend>('share_repair_recommend_actions', family)
}

export function shareRepairRunPlan(actionIds: string[]) {
  return call<ShareRepairPlanResult>('share_repair_run_plan', actionIds)
}

export function shareRepairPauseUpdate(days = 35) {
  return call<{ ok: boolean; error?: string }>('share_repair_pause_update', days)
}

export function shareRepairReplaceFile(source: string, target: string) {
  return call<{ ok: boolean; error?: string }>('share_repair_replace_file', source, target)
}

export function shareRepairRestoreFile(target: string) {
  return call<{ ok: boolean; error?: string }>('share_repair_restore_file', target)
}

export function shareRepairListBackups() {
  return call<{ ok: boolean; items?: FileBackupItem[]; error?: string }>('share_repair_list_backups')
}


// ============================================================
// 远程运维（4.7.0）
// ============================================================

export interface RemoteHostInfo {
  host: string
  user?: string
  password?: string
  port?: number
}

export interface RemoteCheckResult {
  host: string
  ok: boolean
  reachable?: boolean
  details: string[]
  score?: number
  diagnosis_ok?: boolean
  diagnosis_error?: string
  diagnosis?: any
  asset?: any
  asset_ok?: boolean
}

export interface RemoteServiceItem {
  Name: string
  DisplayName: string
  Status: string
  StartType: string
}

export interface RemoteProcessItem {
  Name: string
  ID: number
  CPU: number
  WorkingSet64: number
  MainWindowTitle: string
}

export interface RemoteDiskVolume {
  letter: string
  volume_name: string
  size_gb: number
  free_gb: number
  pct_free: number
  status: string
}

export interface RemoteBatchDiagResult {
  ok: boolean
  total: number
  reachable: number
  results: RemoteCheckResult[]
  errors: string[]
  elapsed_s: number
}

export function remoteCheckHost(host: string, user = '', password = '', port = 5985) {
  return call<any>('remote_check_host', host, user, password, port)
}

export function remoteBatchDiagnosis(hosts: RemoteHostInfo[], parallel = 5) {
  return call<RemoteBatchDiagResult>('remote_batch_diagnosis', hosts, parallel)
}

export function remoteBatchAsset(hosts: RemoteHostInfo[], parallel = 5) {
  return call<any>('remote_batch_asset', hosts, parallel)
}

export interface RemoteEventItem {
  channel: string
  id?: number
  level: string
  provider: string
  time: string
  message: string
}

export interface RemoteEventResult {
  ok: boolean
  host: string
  method: 'wec' | 'winrm' | 'none'
  events: RemoteEventItem[]
  error?: string
  elapsed_s: number
}

export interface RemoteEventsBatchResult {
  ok: boolean
  total: number
  ok_count: number
  failed: number
  wec: number
  winrm: number
  elapsed_s: number
  wec_recommended?: boolean
  results: RemoteEventResult[]
  error?: string
}

export function remoteCollectEvents(hosts: RemoteHostInfo[], parallel = 4, forceMethod: 'auto' | 'wec' | 'winrm' = 'auto') {
  return call<RemoteEventsBatchResult>('remote_collect_events', hosts, parallel, forceMethod)
}

export function remoteProbeWec(host: string) {
  return call<{ ok: boolean; host: string; port?: number; error?: string }>('remote_probe_wec', host)
}

export function remoteListServices(host: string, user = '', password = '', port = 5985) {
  return call<{ ok: boolean; services?: RemoteServiceItem[]; total?: number; running?: number; stopped?: number; error?: string }>('remote_list_services', host, user, password, port)
}

export function remoteStartService(host: string, user: string, password: string, serviceName: string, port = 5985) {
  return call<{ ok: boolean; error?: string }>('remote_start_service', host, user, password, serviceName, port)
}

export function remoteStopService(host: string, user: string, password: string, serviceName: string, port = 5985) {
  return call<{ ok: boolean; error?: string }>('remote_stop_service', host, user, password, serviceName, port)
}

export function remoteRestartService(host: string, user: string, password: string, serviceName: string, port = 5985) {
  return call<{ ok: boolean; error?: string }>('remote_restart_service', host, user, password, serviceName, port)
}

export function remoteListProcesses(host: string, user = '', password = '', port = 5985) {
  return call<{ ok: boolean; processes?: RemoteProcessItem[]; count?: number; error?: string }>('remote_list_processes', host, user, password, port)
}

export function remoteKillProcess(host: string, user: string, password: string, pid: number, port = 5985) {
  return call<{ ok: boolean; error?: string }>('remote_kill_process', host, user, password, pid, port)
}

export function remoteDiskHealth(host: string, user = '', password = '', port = 5985) {
  return call<{ ok: boolean; data?: any; error?: string }>('remote_disk_health', host, user, password, port)
}

export function remoteNetTest(host: string, user: string, password: string, targets: string[], port = 5985) {
  return call<{ ok: boolean; tests?: any[]; error?: string }>('remote_net_test', host, user, password, targets, port)
}

export function remoteExportAssetsCsv(hosts: RemoteHostInfo[]) {
  return call<{ ok: boolean; csv?: string; error?: string }>('remote_export_assets_csv', hosts)
}

// ------------------------------------------------------------------ 智能体
export interface AgentHistoryRow {
  role: 'user' | 'assistant'
  content: string
}

export interface AgentChatResult {
  ok: boolean
  text?: string
  mode?: string
  model?: string
  tool_calls?: unknown[]
  error?: string
}

export interface AgentStatusResult {
  ok: boolean
  mode?: string
  effective?: string
  model?: string
  has_key?: boolean
  running?: boolean
  tools?: number
  error?: string
}

/** 顶栏用的路由名。没 Key、也没配成本机单机时，不显示成「未就绪」。 */
export function routeLabel(status?: { ok?: boolean; mode?: string; effective?: string; model?: string; has_key?: boolean } | null): string {
  if (!status?.ok) return 'AI 未就绪'
  const effective = status.effective || (status.mode === 'desk' || (status.mode === 'cloud' && !status.has_key) ? 'desk' : status.mode)
  if (effective === 'desk') return '本机单机'
  if (status.mode === 'cloud') return `云端 · ${status.model || '未配置'}`
  return `本地 · ${status.model || '未配置'}`
}

export interface AgentEvent {
  type?: string
  id?: string
  role?: string
  content?: string
  tool?: string
  args?: Record<string, unknown>
  detail?: string
  risk?: string
  readonly?: boolean
  result?: string
  summary?: string
  cancelled?: boolean
  failed?: boolean
  approved?: boolean
  reason?: string
  requires_typed_confirm?: boolean
  // 实际将执行的动作与命令摘要（取自白名单注册表，不经过模型）
  action_id?: string
  command_summary?: string
  reversible?: boolean | null
  steps?: number
}

export interface AgentStartResult {
  ok: boolean
  run_id?: string
  mode?: string
  model?: string
  error?: string
}

export interface AgentPollResult {
  ok: boolean
  events?: AgentEvent[]
  cursor?: number
  done?: boolean
  running?: boolean
  waiting_confirm?: boolean
  error?: string
}

export interface AgentConfirmResult {
  ok: boolean
  approved?: boolean
  error?: string
}

export function agentStatus() {
  return call<AgentStatusResult>('agent_status')
}

export function agentChat(message: string, history: AgentHistoryRow[] = []) {
  return call<AgentChatResult>('agent_chat', message, history)
}

export function agentStart(message: string, allowMutating = true) {
  return call<AgentStartResult>('agent_start', message, [], allowMutating)
}

export function agentPoll(runId: string, cursor = 0) {
  return call<AgentPollResult>('agent_poll', runId, cursor)
}

export function agentConfirm(
  runId: string,
  requestId: string,
  approved: boolean,
  typedConfirm = '',
) {
  return call<AgentConfirmResult>('agent_confirm', runId, requestId, approved, typedConfirm)
}

export function agentCancel(runId: string) {
  return call<{ ok: boolean; error?: string }>('agent_cancel', runId)
}

export function agentReset() {
  return call<{ ok: boolean; error?: string }>('agent_reset')
}

// ------------------------------------------------------------------ 联网更新
export interface UpdateCheckResult {
  ok: boolean
  current?: string
  latest?: string
  update_available?: boolean
  notes?: string
  source?: string
  /** 'api' = REST 接口；'web' = 网页跳转兜底。仅在 source 为 github 时有值 */
  channel?: 'api' | 'web' | string
  page_url?: string
  manifest?: Record<string, unknown>
  error?: string
}

export interface UpdateDownloadResult {
  ok: boolean
  version?: string
  path?: string
  cached?: boolean
  error?: string
}

export interface UpdateConfigResult {
  ok: boolean
  manifest_url?: string
  allow_insecure?: boolean
  installed?: { version: string; path: string }[]
  error?: string
}

export function checkUpdate() {
  return call<UpdateCheckResult>('check_update')
}

export function openWebPage(url: string) {
  return call<{ ok: boolean; url?: string; error?: string }>('open_web_page', url)
}

export function downloadUpdate(manifest: Record<string, unknown>) {
  return call<UpdateDownloadResult>('download_update', manifest)
}

export function getUpdateConfig() {
  return call<UpdateConfigResult>('get_update_config')
}

export function setUpdateConfig(manifestUrl: string, allowInsecure = false) {
  return call<{ ok: boolean; manifest_url?: string; allow_insecure?: boolean; error?: string }>(
    'set_update_config', manifestUrl, allowInsecure,
  )
}

// ------------------------------------------------------------------ 无边框窗口
// pywebview frameless：系统标题栏已去掉，窗口按钮统一走后端（工作区最大化）。
export function windowMinimize() {
  return call<{ ok: boolean; error?: string }>('window_minimize')
}

export function windowToggleMaximize() {
  return call<{ ok: boolean; maximized?: boolean; error?: string }>('window_toggle_maximize')
}

export function windowState() {
  return call<{ ok: boolean; maximized?: boolean }>('window_state')
}

export function windowClose() {
  return call<{ ok: boolean; error?: string }>('window_close')
}

// ------------------------------------------------------------------ 环境体检
export interface EnvCheckItem {
  key: string
  label: string
  status: 'ok' | 'warn' | 'bad'
  detail: string
  fix_hint?: string
  route?: string
}

export interface EnvCheckResult {
  ok: boolean
  app?: { name: string; version: string; build: string; frozen: boolean }
  machine?: { hostname: string; user: string; os_release: string; arch: string; admin: boolean }
  data?: {
    mode: 'portable' | 'local'
    root: string
    reason?: string
    fallback?: boolean
    writable?: boolean
    config_path?: string
    config_exists?: boolean
    portable_home?: string
    hosts?: {
      tracked: boolean
      new_host: boolean
      fresh_volume: boolean
      known_hosts: number
      current?: string
    }
  }
  webview2?: { available: boolean; detail: string; dir?: string }
  ai?: {
    mode: string
    effective?: string
    model: string
    ready: boolean
    fallback?: boolean
    message: string
    hint?: string
    has_key?: boolean
  }
  print?: { spooler: string; printers: number; jobs: number; ok: boolean }
  checks?: EnvCheckItem[]
  ready?: boolean
  blocking?: string[]
  error?: string
}

export function envCheck(force = false) {
  return call<EnvCheckResult>('env_check', force)
}

// ---------------------------------------------------------------- 工具目录
export type ToolAvailability = 'native' | 'external' | 'blocked'

export interface ToolItem {
  id: string
  name: string
  cat: string
  desc: string
  native_action: string
  availability: ToolAvailability
  hint: string
}

export interface ToolCategory {
  id: string
  name: string
  desc: string
  icon: string
  accent: string
  count: number
  native: number
}

export interface ToolDirectoryResult {
  ok: boolean
  source?: string
  platform?: 'win7' | 'modern'
  has_plugin?: boolean
  plugin_state?: 'ready' | 'installer' | 'missing'
  plugin_path?: string
  data_root?: string
  categories?: ToolCategory[]
  tools?: ToolItem[]
  counts?: { total: number; native: number; external: number; blocked: number }
  error?: string
}

export function toolDirectory() {
  return call<ToolDirectoryResult>('tool_directory')
}

export function toolLaunchPlugin() {
  return call<{ ok: boolean; path?: string; installer?: string; message?: string; error?: string }>(
    'tool_launch_plugin',
  )
}

export function docToolsList() {
  return call<{ ok: boolean; items?: { action: string; label: string }[]; error?: string }>('doc_tools_list')
}

export function docPick(kind: 'pdf' | 'image' | 'office' | 'any' = 'any', multiple = false) {
  return call<{ ok: boolean; paths?: string[]; error?: string }>('doc_pick', kind, multiple)
}

export function docPickDir() {
  return call<{ ok: boolean; paths?: string[]; error?: string }>('doc_pick_dir')
}

export interface DocRunResult {
  ok: boolean
  message?: string
  outputs?: string[]
  error?: string
  before?: number
  after?: number
}

export function docToolRun(action: string, params: Record<string, unknown> = {}) {
  return call<DocRunResult>('doc_tool_run', action, params)
}

export function docOpenOutput(path: string) {
  return call<{ ok: boolean; error?: string }>('doc_open_output', path)
}

export function openDataFolder() {
  return call<{ ok: boolean; path?: string; error?: string }>('open_data_folder')
}

// ------------------------------------------------------------------ 前端错误上报
/** 前端异常详情。字段名对应 bridge.py 的 log_frontend_error 解析。 */
export interface FrontendErrorPayload {
  message: string
  stack?: string
  component_stack?: string
  /** hash 路由，用于定位是哪个视图崩的 */
  route?: string
  ua?: string
  /** render = ErrorBoundary 捕获；window.error / unhandledrejection 是全局兜底 */
  kind?: 'render' | 'window.error' | 'unhandledrejection' | string
}

/**
 * 把前端异常写进后端 app.log。
 * 后端做了限流（同一信息 60s 内最多 5 条），前端不用自己防重。
 */
export function logFrontendError(payload: FrontendErrorPayload) {
  return call<{ ok: boolean; throttled?: boolean }>('log_frontend_error', payload)
}

export function openLogDir() {
  return call<{ ok: boolean; path?: string; error?: string }>('open_log_dir')
}
