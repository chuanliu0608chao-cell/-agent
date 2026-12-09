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

export async function call<T>(name: string, ...args: unknown[]): Promise<T> {
  const fn = await resolveFn(name)
  return (await fn(...args)) as T
}
