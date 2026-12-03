/**
 * 统一处理 bridge 调用的 loading / error / toast 状态。
 * 消除 21 个 view 中重复的 busy/error/toast/msg 模板代码。
 */
import { ref, type Ref } from 'vue'

export interface AsyncActionState {
  /** 正在执行的标签（空字符串 = 空闲），可同时跟踪多个操作 */
  busy: Ref<string>
  /** 当前错误消息（空 = 无错误） */
  error: Ref<string>
  /** 成功提示（空 = 无提示），3 秒后自动清空 */
  toast: Ref<string>
  /** 是否处于浏览器预览模式（无后端） */
  previewMode: Ref<boolean>
}

export function useAsyncAction(opts?: {
  /** toast 自动清空延迟（毫秒），默认 3000 */
  toastTtl?: number
}): AsyncActionState & {
  /** 执行异步操作，自动管理 busy/error/toast */
  run: <T>(
    label: string,
    fn: () => Promise<T>,
    opts?: { toastOnSuccess?: string | ((result: T) => string) },
  ) => Promise<T | undefined>
  /** 手动设置错误 */
  setError: (msg: string) => void
  /** 手动设置 toast */
  setToast: (msg: string) => void
  /** 清空错误 */
  clearError: () => void
  /** 标记预览模式 */
  markPreview: () => void
  /** 格式化错误对象为字符串 */
  errMsg: (err: unknown) => string
} {
  const toastTtl = opts?.toastTtl ?? 3000
  const busy = ref('')
  const error = ref('')
  const toast = ref('')
  const previewMode = ref(false)
  let toastTimer: ReturnType<typeof setTimeout> | undefined

  function setToast(msg: string) {
    toast.value = msg
    if (toastTimer) clearTimeout(toastTimer)
    if (msg) {
      toastTimer = setTimeout(() => {
        toast.value = ''
        toastTimer = undefined
      }, toastTtl)
    }
  }

  async function run<T>(
    label: string,
    fn: () => Promise<T>,
    runOpts?: { toastOnSuccess?: string | ((result: T) => string) },
  ): Promise<T | undefined> {
    if (busy.value) return undefined
    if (previewMode.value) {
      error.value = '浏览器预览模式没有后端，请在应用窗口中运行。'
      return undefined
    }
    busy.value = label
    error.value = ''
    try {
      const result = await fn()
      if (runOpts?.toastOnSuccess) {
        setToast(
          typeof runOpts.toastOnSuccess === 'function'
            ? runOpts.toastOnSuccess(result)
            : runOpts.toastOnSuccess,
        )
      }
      return result
    } catch (err) {
      error.value = errMsg(err)
      return undefined
    } finally {
      busy.value = ''
    }
  }

  function errMsg(err: unknown): string {
    return err instanceof Error ? err.message : String(err)
  }

  return {
    busy,
    error,
    toast,
    previewMode,
    run,
    setError: (msg: string) => {
      error.value = msg
    },
    setToast,
    clearError: () => {
      error.value = ''
    },
    markPreview: () => {
      previewMode.value = true
    },
    errMsg,
  }
}
