const { ipcRenderer } = require('electron')

// 把 Electron 的 ipcRenderer 伪装成 pywebview 的 window.pywebview.api，
// 让现有 React 前端的 bridge.ts 直接可用（contextIsolation:false 时可直接挂到 window）。
const api = new Proxy(Object.create(null), {
  get(_target, prop) {
    if (typeof prop !== 'string' || prop === 'then') return undefined
    return (...args) => ipcRenderer.invoke('bridge:rpc', prop, args)
  },
})

window.pywebview = { api }

// 无边框窗口控制（自绘标题栏使用）
window.desktop = {
  isElectron: true,
  minimize: () => ipcRenderer.send('win:minimize'),
  toggleMaximize: () => ipcRenderer.send('win:toggle-maximize'),
  close: () => ipcRenderer.send('win:close'),
  onMaximizeChange: (cb) => {
    const handler = (_event, value) => cb(Boolean(value))
    ipcRenderer.on('win:maximized', handler)
    return () => ipcRenderer.removeListener('win:maximized', handler)
  },
}

// 兼容 bridge.ts 的 pywebviewready 事件等待逻辑
window.addEventListener('DOMContentLoaded', () => {
  window.dispatchEvent(new Event('pywebviewready'))
})
