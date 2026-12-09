const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron')
const { spawn } = require('child_process')
const http = require('http')
const path = require('path')
const readline = require('readline')

const ROOT = path.resolve(__dirname, '..')
const DIST = path.join(ROOT, 'frontend', 'dist', 'index.html')
const PYTHON = process.env.PRINTER_AGENT_PYTHON || 'C:\\Python312\\python.exe'
const ROUTE = process.env.PA_ROUTE || '/'

let backend = null
let bridgeInfo = null
let mainWindow = null

function startBackend() {
  return new Promise((resolve, reject) => {
    backend = spawn(PYTHON, [path.join(ROOT, 'web_api', 'rpc_server.py')], {
      cwd: ROOT,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    })

    let settled = false
    const finish = (err, info) => {
      if (settled) return
      settled = true
      if (err) reject(err)
      else resolve(info)
    }

    const timer = setTimeout(() => finish(new Error('Python 后端启动超时')), 30000)

    readline.createInterface({ input: backend.stdout }).on('line', (line) => {
      const text = String(line || '').trim()
      if (!text) return
      if (text.startsWith('BRIDGE_READY ')) {
        try {
          const info = JSON.parse(text.slice('BRIDGE_READY '.length))
          bridgeInfo = info
          clearTimeout(timer)
          finish(null, info)
        } catch (err) {
          clearTimeout(timer)
          finish(err)
        }
        return
      }
      console.log('[python]', text)
    })

    backend.stderr.on('data', (chunk) => {
      console.error('[python:err]', chunk.toString())
    })

    backend.on('error', (err) => {
      clearTimeout(timer)
      finish(err)
    })

    backend.on('exit', (code) => {
      clearTimeout(timer)
      if (!settled) {
        finish(new Error(`Python 后端已退出，代码 ${code}`))
      } else if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.close()
      }
      backend = null
    })
  })
}

function rpcCall(method, args) {
  return new Promise((resolve, reject) => {
    if (!bridgeInfo) {
      reject(new Error('Python 后端尚未就绪'))
      return
    }
    const payload = JSON.stringify({ method, args })
    const req = http.request(
      {
        host: '127.0.0.1',
        port: bridgeInfo.port,
        path: '/rpc',
        method: 'POST',
        timeout: 120000,
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': Buffer.byteLength(payload),
          'X-Bridge-Token': bridgeInfo.token,
        },
      },
      (res) => {
        let body = ''
        res.setEncoding('utf8')
        res.on('data', (chunk) => {
          body += chunk
        })
        res.on('end', () => {
          try {
            const data = JSON.parse(body || '{}')
            if (res.statusCode >= 400) {
              reject(new Error(data.error || `bridge ${res.statusCode}`))
            } else {
              resolve(data)
            }
          } catch (err) {
            reject(new Error(`bridge 返回不是 JSON：${err.message}`))
          }
        })
      },
    )
    req.on('timeout', () => req.destroy(new Error('bridge 请求超时')))
    req.on('error', reject)
    req.write(payload)
    req.end()
  })
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1100,
    minHeight: 720,
    title: '打印机排障 Agent',
    backgroundColor: '#FAFAFC',
    show: false,
    frame: false,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: false,
      nodeIntegration: false,
      sandbox: false,
    },
  })

  mainWindow.once('ready-to-show', () => mainWindow.show())
  mainWindow.on('maximize', () => mainWindow.webContents.send('win:maximized', true))
  mainWindow.on('unmaximize', () => mainWindow.webContents.send('win:maximized', false))
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })
  mainWindow.webContents.on('did-fail-load', (_event, code, desc) => {
    dialog.showErrorBox('页面加载失败', `${code} ${desc}\n${DIST}`)
  })
  mainWindow.on('closed', () => {
    mainWindow = null
  })

  mainWindow.loadFile(DIST, { hash: ROUTE })
  if (process.argv.includes('--devtools')) {
    mainWindow.webContents.openDevTools({ mode: 'detach' })
  }
}

ipcMain.handle('bridge:rpc', (_event, method, args) => {
  if (typeof method !== 'string' || !/^[a-z][a-z0-9_]*$/.test(method)) {
    throw new Error('非法的桥接方法')
  }
  return rpcCall(method, Array.isArray(args) ? args : [args])
})

ipcMain.on('win:minimize', () => {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.minimize()
})
ipcMain.on('win:toggle-maximize', () => {
  if (!mainWindow || mainWindow.isDestroyed()) return
  if (mainWindow.isMaximized()) mainWindow.unmaximize()
  else mainWindow.maximize()
})
ipcMain.on('win:close', () => {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.close()
})

const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.focus()
    }
  })

  app.whenReady().then(async () => {
    try {
      await startBackend()
      createWindow()
    } catch (err) {
      dialog.showErrorBox('后端启动失败', String(err && err.message ? err.message : err))
      app.quit()
    }
  })

  app.on('window-all-closed', () => {
    if (backend) {
      backend.kill()
      backend = null
    }
    app.quit()
  })

  app.on('before-quit', () => {
    if (backend) {
      backend.kill()
      backend = null
    }
  })
}
