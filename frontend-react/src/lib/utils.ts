import { useCallback, useEffect, useState } from 'react'
import { clsx, type ClassValue } from 'clsx'
import { bridgeAvailable } from './bridge'

export function cn(...inputs: ClassValue[]): string {
  return clsx(inputs)
}

export function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

export function fmtBytes(n?: number): string {
  if (!n || n <= 0) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = n
  let i = 0
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024
    i += 1
  }
  return `${value.toFixed(value >= 10 || i === 0 ? 0 : 1)} ${units[i]}`
}

/** 复制文本到剪贴板。
 *  pywebview / WebView2 下页面可能不是安全上下文，navigator.clipboard 会不可用，
 *  因此保留 execCommand 兜底，返回是否成功。 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    /* 走兜底 */
  }
  try {
    const area = document.createElement('textarea')
    area.value = text
    area.setAttribute('readonly', 'true')
    area.style.position = 'fixed'
    area.style.top = '-1000px'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(area)
    return ok
  } catch {
    return false
  }
}

export function nowTime(): string {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export function useBridgeReady(): boolean {
  const [ready, setReady] = useState(bridgeAvailable())
  useEffect(() => {
    if (ready) return
    let alive = true
    let tries = 0
    let timer: ReturnType<typeof setTimeout> | null = null
    const tick = () => {
      if (!alive) return
      if (bridgeAvailable()) {
        setReady(true)
        return
      }
      tries += 1
      if (tries >= 60) return
      timer = setTimeout(tick, 100)
    }
    tick()
    return () => {
      alive = false
      if (timer) clearTimeout(timer)
    }
  }, [ready])
  return ready
}

export function useAsync<T>() {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const run = useCallback(async (fn: () => Promise<T>): Promise<T | null> => {
    setLoading(true)
    setError('')
    try {
      const result = await fn()
      setData(result)
      return result
    } catch (err) {
      setError(msg(err))
      return null
    } finally {
      setLoading(false)
    }
  }, [])
  return { data, loading, error, run, setData, setError }
}

export function useLocalToggle(key: string, initial = false) {
  const [value, setValue] = useState<boolean>(() => {
    try {
      const raw = localStorage.getItem(key)
      return raw == null ? initial : raw === '1'
    } catch {
      return initial
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(key, value ? '1' : '0')
    } catch {
      /* ignore */
    }
  }, [key, value])
  return [value, setValue] as const
}
