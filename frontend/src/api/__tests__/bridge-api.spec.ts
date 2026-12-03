import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import * as api from '../bridge-api'

/**
 * bridge-api smoke 测试：mock window.pywebview.api，
 * 验证各 wrapper 调用的后端方法名正确、参数按顺序透传、返回值原样返回。
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function mockBridge(methods: Record<string, (...args: any[]) => unknown>) {
  const apiObj: Record<string, (...args: any[]) => Promise<unknown>> = {}
  for (const [name, fn] of Object.entries(methods)) {
    apiObj[name] = vi.fn(async (...args: any[]) => fn(...args))
  }
  ;(window as any).pywebview = { api: apiObj }
  return apiObj
}

describe('bridge-api smoke', () => {
  const ORIGINAL = window.pywebview

  beforeEach(() => {
    delete (window as any).pywebview
  })

  afterEach(() => {
    if (ORIGINAL) (window as any).pywebview = ORIGINAL
    else delete (window as any).pywebview
  })

  it('bridge 未就绪时抛出明确错误', async () => {
    await expect(api.getBootstrap()).rejects.toThrow('Python bridge 尚未就绪')
  })

  it('调用后端不存在的方法时抛出明确错误', async () => {
    mockBridge({})
    await expect(api.getBootstrap()).rejects.toThrow('后端未实现方法：get_bootstrap')
  })

  it('getBootstrap 调用 get_bootstrap 且无参数', async () => {
    const impl = vi.fn(async () => ({ ok: true, app: { name: 'x', version: '1', role: 'host' }, nav: [], theme: 'midnight' }))
    const apiObj = mockBridge({ get_bootstrap: impl })
    const res = await api.getBootstrap()
    expect(apiObj.get_bootstrap).toHaveBeenCalledTimes(1)
    expect(apiObj.get_bootstrap).toHaveBeenCalledWith()
    expect(res.ok).toBe(true)
    expect(res.app.name).toBe('x')
  })

  it('runDiagnosis 透传 role 与 target', async () => {
    const impl = vi.fn(async (role: string, target: string) => ({ ok: true, role, target }))
    const apiObj = mockBridge({ run_diagnosis: impl })
    const res = await api.runDiagnosis('printer_host', 'PC-01')
    expect(apiObj.run_diagnosis).toHaveBeenCalledWith('printer_host', 'PC-01')
    expect(res.role).toBe('printer_host')
    expect((res as unknown as { target: string }).target).toBe('PC-01')
  })

  it('systemCheckup 默认 7 天，可覆盖', async () => {
    const impl = vi.fn(async (days: number) => ({ ok: true, days }))
    const apiObj = mockBridge({ system_checkup: impl })
    await api.systemCheckup()
    expect(apiObj.system_checkup).toHaveBeenCalledWith(7)
    await api.systemCheckup(30)
    expect(apiObj.system_checkup).toHaveBeenLastCalledWith(30)
  })

  it('uncMap 按 host/share/driver/name 顺序透传', async () => {
    const impl = vi.fn(async (...a: unknown[]) => ({ ok: true, got: a }))
    const apiObj = mockBridge({ unc_map: impl })
    const res = await api.uncMap('192.168.1.10', 'HP404', 'HP Driver', 'HP404-Local')
    expect(apiObj.unc_map).toHaveBeenCalledWith('192.168.1.10', 'HP404', 'HP Driver', 'HP404-Local')
    expect((res as unknown as { got: unknown[] }).got).toEqual(['192.168.1.10', 'HP404', 'HP Driver', 'HP404-Local'])
  })

  it('saveCredential 透传 host/username/password', async () => {
    const impl = vi.fn(async (...a: unknown[]) => ({ ok: true, message: 'saved' }))
    const apiObj = mockBridge({ save_credential: impl })
    const res = await api.saveCredential('PC-01', 'admin', 'secret')
    expect(apiObj.save_credential).toHaveBeenCalledWith('PC-01', 'admin', 'secret')
    expect(res.message).toBe('saved')
  })

  it('toolboxPing 默认 count=4，可覆盖', async () => {
    const impl = vi.fn(async (host: string, count: number) => ({ ok: true, host, output: `ping ${host} x${count}` }))
    const apiObj = mockBridge({ toolbox_ping: impl })
    const res1 = await api.toolboxPing('10.0.0.1')
    expect(apiObj.toolbox_ping).toHaveBeenLastCalledWith('10.0.0.1', 4)
    expect(res1.output).toContain('x4')
    const res2 = await api.toolboxPing('10.0.0.1', 2)
    expect(apiObj.toolbox_ping).toHaveBeenLastCalledWith('10.0.0.1', 2)
    expect(res2.output).toContain('x2')
  })

  it('silentSend 透传 host/port/path/token', async () => {
    const impl = vi.fn(async (...a: unknown[]) => ({ ok: true, got: a }))
    const apiObj = mockBridge({ silent_send: impl })
    const res = await api.silentSend('192.168.1.5', 17798, 'C:\\a.pdf', 'tok')
    expect(apiObj.silent_send).toHaveBeenCalledWith('192.168.1.5', 17798, 'C:\\a.pdf', 'tok')
    expect((res as unknown as { got: unknown[] }).got).toEqual(['192.168.1.5', 17798, 'C:\\a.pdf', 'tok'])
  })

  it('planRestore 透传 path 并返回 summary', async () => {
    const impl = vi.fn(async (path: string) => ({
      ok: true,
      path,
      items: [{ kind: 'printer', name: 'p1', action: 'create', reason: '', key: 'k1' }],
      summary: { create: 1, skip: 0, conflict: 0, warn: 0, total: 1, executable: 1 },
    }))
    const apiObj = mockBridge({ plan_restore: impl })
    const res = await api.planRestore('backup.json')
    expect(apiObj.plan_restore).toHaveBeenCalledWith('backup.json')
    expect(res.summary?.create).toBe(1)
    expect(res.items?.[0].key).toBe('k1')
  })
})
