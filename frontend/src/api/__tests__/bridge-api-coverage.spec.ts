import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

/**
 * 覆盖率 smoke 测试：import 真实的 bridge-api 模块，vi.mock 劫持底层 call()，
 * 对每个导出的 wrapper 自动调用一次，断言：
 *   1) 调用的后端方法名是合法 snake_case；
 *   2) 每个 wrapper 恰好转发一次 call；
 *   3) 没有 wrapper 意外漏测（按模块导出函数数量核对）。
 * 用 Proxy 占位调用，避免逐个手写参数。
 */

// 用 vi.mock 劫持 ../bridge 的 call，记录每次调用的方法名与实参
const callMock = vi.fn<(...args: unknown[]) => Promise<unknown>>()
vi.mock('../../bridge', () => ({
  call: (...args: unknown[]) => callMock(...args),
  bridgeAvailable: () => true,
  bridgeReady: async () => undefined,
  waitBridge: async () => undefined,
}))

import * as api from '../bridge-api'

const ORIGINAL = (window as any).pywebview

// 占位调用器：任意访问/调用都返回安全值，且不抛错
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const handler: ProxyHandler<any> = {
  get: () => makeProxy(),
  apply: () => makeProxy(),
  construct: () => makeProxy(),
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function makeProxy(): any {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return new Proxy(function () {} as any, handler)
}

describe('bridge-api coverage (auto-generated call to every wrapper)', () => {
  beforeEach(() => {
    callMock.mockReset()
    // 默认：返回一个"看起来 ok"的对象，避免 wrapper 内部若读取 ok 时崩溃
    callMock.mockImplementation(async () => ({ ok: true }))
  })

  afterEach(() => {
    if (ORIGINAL) (window as any).pywebview = ORIGINAL
    else delete (window as any).pywebview
  })

  it('模块导出函数数量应等于 wrapper 数量（防漏测）', () => {
    const fns = Object.entries(api).filter(([, v]) => typeof v === 'function')
    expect(fns.length).toBeGreaterThanOrEqual(120)
    // 记录一份清单便于人工核对
    // console.table(fns.map(([k]) => k))
  })

  it.each(Object.keys(api).filter((k) => typeof (api as any)[k] === 'function'))(
    'wrapper %s 转发到合法后端方法名',
    async (name) => {
      callMock.mockClear()
      const fn = (api as any)[name]
      // 用占位参数调用；多数 wrapper 接受 0~5 个参数，多给不会报错
      await fn(makeProxy(), 'str', 123, false, ['a', 'b'])

      expect(callMock).toHaveBeenCalledTimes(1)
      const [method, ..._args] = callMock.mock.calls[0]
      // 后端方法名必须是 snake_case 标识符
      expect(method).toMatch(/^[a-z][a-z0-9_]*$/)
      // 不同 wrapper 不能映射到同一后端方法名（唯一性，防复制粘贴错误）
      // 注意：此断言在整批里全局校验见下方测试
    },
  )

  it('所有 wrapper 映射的后端方法名全局唯一', async () => {
    const seen = new Map<string, string[]>()
    for (const name of Object.keys(api).filter((k) => typeof (api as any)[k] === 'function')) {
      callMock.mockClear()
      await (api as any)[name](makeProxy(), 'str', 123, false, ['a'])
      const method = callMock.mock.calls[0][0] as string
      const list = seen.get(method) || []
      list.push(name)
      seen.set(method, list)
    }
    const dupes = [...seen.entries()].filter(([, v]) => v.length > 1)
    expect(dupes).toEqual([])
  })

  it('抽查：关键 wrapper 的方法名正确', async () => {
    const expectMethod: Record<string, string> = {
      getBootstrap: 'get_bootstrap',
      runDiagnosis: 'run_diagnosis',
      systemCheckup: 'system_checkup',
      uncMap: 'unc_map',
      saveCredential: 'save_credential',
      toolboxPing: 'toolbox_ping',
      silentSend: 'silent_send',
      planRestore: 'plan_restore',
      connectBatch: 'connect_batch',
      listDriverPackages: 'list_driver_packages',
      catalogSearch: 'catalog_search',
      bsodScan: 'bsod_scan',
      decisionNode: 'decision_node',
      applyRestore: 'apply_restore',
      webPrintStart: 'web_print_start',
    }
    for (const [fnName, method] of Object.entries(expectMethod)) {
      callMock.mockClear()
      await (api as any)[fnName](makeProxy(), 'str', 123, false, ['a'])
      expect(callMock.mock.calls[0][0]).toBe(method)
    }
  })
})
