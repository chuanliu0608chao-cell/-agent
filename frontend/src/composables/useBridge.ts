/**
 * 检测 pywebview bridge 就绪状态。
 * 消除 21 个 view 中重复的 bridgeAvailable + waitBridge 启动逻辑。
 */
import { ref } from 'vue'
import { bridgeAvailable, waitBridge } from '../bridge'

export interface UseBridge {
  /** bridge 是否可用 */
  ready: () => boolean
  /** 等待 bridge 就绪，失败时标记 previewMode 并返回 false；成功时清除 previewMode */
  ensure: () => Promise<boolean>
  /** 手动清除 previewMode（例如用户点击「重连后端」后调用） */
  clearPreview: () => void
  /** 浏览器预览模式（无后端） */
  previewMode: ReturnType<typeof ref<boolean>>
}

export function useBridge(timeout = 4000): UseBridge {
  const previewMode = ref(false)

  function ready(): boolean {
    return bridgeAvailable()
  }

  function clearPreview(): void {
    previewMode.value = false
  }

  async function ensure(): Promise<boolean> {
    if (bridgeAvailable()) {
      // bridge 已恢复：清除之前可能设置的预览标记
      clearPreview()
      return true
    }
    try {
      await waitBridge(timeout)
      clearPreview()
      return true
    } catch {
      previewMode.value = true
      return false
    }
  }

  return { ready, ensure, clearPreview, previewMode }
}
