import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { nextTick } from 'vue'
import { useAsyncAction } from '../useAsyncAction'
import { useBridge } from '../useBridge'

// ------------------------------------------------------------------ useAsyncAction

describe('useAsyncAction', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('初始状态空闲且无错误/提示', () => {
    const { busy, error, toast, previewMode } = useAsyncAction()
    expect(busy.value).toBe('')
    expect(error.value).toBe('')
    expect(toast.value).toBe('')
    expect(previewMode.value).toBe(false)
  })

  it('run 执行期间 busy 为标签，完成后清空', async () => {
    const { busy, run } = useAsyncAction()
    let phase = ''
    const result = await run('工作中', async () => {
      phase = `busy=${busy.value}`
      return 42
    })
    expect(result).toBe(42)
    expect(phase).toBe('busy=工作中')
    expect(busy.value).toBe('')
  })

  it('busy 守卫：已有操作运行时直接返回 undefined', async () => {
    const { busy, run } = useAsyncAction()
    let firstDone = false
    const outer = run('外', async () => {
      // 内层应被守卫拦截
      const inner = await run('内', async () => 'should not run')
      return inner
    })
    const result = await outer
    // 外层的 fn 返回 inner（undefined），所以 result 是 undefined
    expect(result).toBeUndefined()
    expect(busy.value).toBe('')
  })

  it('fn 抛错时捕获到 error 并返回 undefined', async () => {
    const { error, run } = useAsyncAction()
    const result = await run('失败', async () => {
      throw new Error('boom')
    })
    expect(result).toBeUndefined()
    expect(error.value).toBe('boom')
  })

  it('previewMode 拦截：标记后 run 不再执行 fn', async () => {
    const { error, previewMode, markPreview, run } = useAsyncAction()
    markPreview()
    const fn = vi.fn(async () => 'nope')
    const result = await run('拦截', fn)
    expect(fn).not.toHaveBeenCalled()
    expect(result).toBeUndefined()
    expect(error.value).toContain('浏览器预览模式')
  })

  it('toastOnSuccess 字符串：成功后设置 toast', async () => {
    const { toast, run } = useAsyncAction()
    await run('ok', async () => 'x', { toastOnSuccess: '完成！' })
    expect(toast.value).toBe('完成！')
  })

  it('toastOnSuccess 函数：接收结果生成 toast', async () => {
    const { toast, run } = useAsyncAction()
    await run('ok', async () => ({ n: 5 }), { toastOnSuccess: (r) => `数量 ${r.n}` })
    expect(toast.value).toBe('数量 5')
  })

  it('toast 在 TTL 后自动清空', async () => {
    vi.useFakeTimers()
    const { toast, run } = useAsyncAction({ toastTtl: 1000 })
    await run('ok', async () => 'x', { toastOnSuccess: '临时' })
    expect(toast.value).toBe('临时')
    vi.advanceTimersByTime(1001)
    expect(toast.value).toBe('')
  })

  it('连续两次成功 toast 只保留最后一次并重置计时', async () => {
    vi.useFakeTimers()
    const { toast, run } = useAsyncAction({ toastTtl: 1000 })
    await run('a', async () => 1, { toastOnSuccess: '第一条' })
    vi.advanceTimersByTime(600)
    await run('b', async () => 2, { toastOnSuccess: '第二条' })
    expect(toast.value).toBe('第二条')
    // 第一次的计时已被重置：600+400=1000 后才清空
    vi.advanceTimersByTime(300)
    expect(toast.value).toBe('第二条')
    vi.advanceTimersByTime(800)
    expect(toast.value).toBe('')
  })

  it('setError / setToast / clearError / errMsg 工具方法', () => {
    const { setError, setToast, clearError, errMsg, error, toast } = useAsyncAction()
    setError('e1')
    expect(error.value).toBe('e1')
    clearError()
    expect(error.value).toBe('')
    setToast('t1')
    expect(toast.value).toBe('t1')
    expect(errMsg(new Error('msg'))).toBe('msg')
    expect(errMsg('plain')).toBe('plain')
  })
})

// ------------------------------------------------------------------ useBridge

describe('useBridge', () => {
  const ORIGINAL = window.pywebview

  beforeEach(() => {
    delete (window as any).pywebview
  })

  afterEach(() => {
    if (ORIGINAL) (window as any).pywebview = ORIGINAL
    else delete (window as any).pywebview
  })

  it('ready() 反映 window.pywebview.api 是否存在', () => {
    const { ready } = useBridge()
    expect(ready()).toBe(false)
    ;(window as any).pywebview = { api: {} }
    expect(ready()).toBe(true)
  })

  it('ensure()：bridge 已就绪时立即返回 true', async () => {
    ;(window as any).pywebview = { api: {} }
    const { ensure, previewMode } = useBridge()
    expect(await ensure()).toBe(true)
    expect(previewMode.value).toBe(false)
  })

  it('ensure()：就绪事件在超时前触发时返回 true', async () => {
    const { ensure, previewMode } = useBridge(200)
    setTimeout(() => {
      ;(window as any).pywebview = { api: {} }
      window.dispatchEvent(new Event('pywebviewready'))
    }, 30)
    expect(await ensure()).toBe(true)
    expect(previewMode.value).toBe(false)
  })

  it('ensure()：超时未就绪时返回 false 并标记 previewMode', async () => {
    const { ensure, previewMode } = useBridge(50)
    expect(await ensure()).toBe(false)
    expect(previewMode.value).toBe(true)
  })

  it('同一实例的 previewMode 在重试成功前保持标记', async () => {
    const { ensure, previewMode } = useBridge(50)
    expect(await ensure()).toBe(false)
    expect(previewMode.value).toBe(true)
    ;(window as any).pywebview = { api: {} }
    // 再次 ensure：bridge 已恢复，应清除预览标记并返回 true
    expect(await ensure()).toBe(true)
    expect(previewMode.value).toBe(false)
  })

  it('clearPreview 手动清除 previewMode（用于「重连后端」按钮）', async () => {
    const { ensure, clearPreview, previewMode } = useBridge(50)
    expect(await ensure()).toBe(false)
    expect(previewMode.value).toBe(true)
    clearPreview()
    expect(previewMode.value).toBe(false)
  })

  it('ensure 成功路径（就绪事件触发）也会清除 previewMode', async () => {
    const { ensure, clearPreview, previewMode } = useBridge(200)
    // 先人为标记为预览模式（模拟之前失败过）
    clearPreview()
    previewMode.value = true
    setTimeout(() => {
      ;(window as any).pywebview = { api: {} }
      window.dispatchEvent(new Event('pywebviewready'))
    }, 30)
    expect(await ensure()).toBe(true)
    expect(previewMode.value).toBe(false)
  })
})
