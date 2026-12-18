/**
 * ErrorBoundary.tsx —— 兜住整棵 React 树的异常
 *
 * 为什么必须有：React 18 里任一组件抛错会卸载整棵树，用户看到的是纯白窗口。
 * 对一个给非技术用户用的现场运维工具，白屏等于"程序坏了、只能重启"，
 * 而且没有任何痕迹可查。
 *
 * 这里做三件事：
 *   1. 显示可操作的界面（重试 / 复制详情 / 打开日志目录），而不是白屏；
 *   2. 把错误通过桥回传给 Python，写进 app.log —— 前端崩溃也要在日志里留痕；
 *   3. 区分「首次崩溃」和「重试后又崩」，后者说明是可复现的 bug，文案要变。
 */
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, Copy, FolderOpen, RotateCcw } from 'lucide-react'
import * as api from '../lib/api'
import { bridgeAvailable } from '../lib/bridge'

type Props = { children: ReactNode }
type State = { error: Error | null; info: string; retried: boolean; copied: boolean }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, info: '', retried: false, copied: false }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    const detail = info.componentStack || ''
    this.setState({ info: detail })
    // 回传后端写日志。失败不能再次抛出——否则兜底自己会炸。
    void this.report(error, detail)
  }

  /** 前端异常写进后端 app.log，现场排障才有东西可看 */
  private async report(error: Error, componentStack: string) {
    // bridge 未就绪时 resolveFn 会重试 6 秒才报错，那时反而拖慢崩溃界面。
    // 日志只是"有则更好"，不值得为它阻塞——详情本来就在界面上可复制。
    if (!bridgeAvailable()) return
    try {
      await api.logFrontendError({
        message: String(error?.message || error),
        stack: String(error?.stack || ''),
        component_stack: componentStack,
        // hash 路由下的当前页，便于定位是哪个视图崩的
        route: typeof location !== 'undefined' ? location.hash : '',
        ua: typeof navigator !== 'undefined' ? navigator.userAgent : '',
      })
    } catch {
      /* 后端也不可用时只能放弃，界面上的详情仍可复制 */
    }
  }

  private retry = () => {
    // 记住"曾经崩过"：再次崩溃时文案要提示这是可复现问题
    this.setState({ error: null, info: '', retried: true, copied: false })
  }

  private copy = async () => {
    const text = buildReport(this.state.error, this.state.info)
    try {
      await navigator.clipboard.writeText(text)
      this.setState({ copied: true })
      setTimeout(() => this.setState({ copied: false }), 2000)
    } catch {
      /* 剪贴板不可用（权限/非安全上下文）时退化成选中文本，用户手动复制 */
      const pre = document.getElementById('eb-detail')
      if (pre) {
        const range = document.createRange()
        range.selectNodeContents(pre)
        const sel = window.getSelection()
        sel?.removeAllRanges()
        sel?.addRange(range)
      }
    }
  }

  private openLogs = async () => {
    try {
      await api.openLogDir()
    } catch {
      /* 打开目录失败不影响主流程 */
    }
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children

    return (
      <div className="flex h-full w-full items-center justify-center bg-bg px-6 py-10">
        <div className="w-full max-w-2xl rounded-2xl border border-line bg-card p-6 shadow-lift">
          <div className="flex items-start gap-3">
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-bad/10 text-bad">
              <AlertTriangle size={18} />
            </div>
            <div className="min-w-0">
              <h1 className="text-[15px] font-semibold tracking-tight text-ink">
                {this.state.retried ? '界面再次出错' : '界面出现了问题'}
              </h1>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                {this.state.retried
                  ? '重试后又崩了，说明这是可复现的问题。请把下面的详情发给技术支持。'
                  : '这一步操作没能完成，其他功能不受影响。错误已经写进日志。'}
              </p>
            </div>
          </div>

          <pre
            id="eb-detail"
            className="mt-4 max-h-56 overflow-auto whitespace-pre-wrap break-all rounded-xl border border-line bg-bg/60 p-3 font-mono text-[10px] leading-relaxed text-muted"
          >
            {buildReport(error, this.state.info)}
          </pre>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={this.retry}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-accent-strong"
            >
              <RotateCcw size={13} /> 重试
            </button>
            <button
              type="button"
              onClick={this.copy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-card px-3.5 py-2 text-xs font-medium text-ink transition-colors hover:border-accent/50 hover:text-accent"
            >
              <Copy size={13} /> {this.state.copied ? '已复制' : '复制详情'}
            </button>
            <button
              type="button"
              onClick={this.openLogs}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-card px-3.5 py-2 text-xs font-medium text-ink transition-colors hover:border-accent/50 hover:text-accent"
            >
              <FolderOpen size={13} /> 打开日志目录
            </button>
          </div>

          <p className="mt-3 text-[10px] leading-relaxed text-muted/70">
            若重试无效，关闭程序重新打开即可；已写好的配置和会话不会丢失。
          </p>
        </div>
      </div>
    )
  }
}

/** 错误报告文本：控制台、剪贴板、日志文件用的是同一份格式 */
function buildReport(error: Error | null, componentStack: string): string {
  if (!error) return ''
  const lines = [
    `[${new Date().toISOString()}] ${error.name || 'Error'}: ${error.message || ''}`,
    `路由: ${typeof location !== 'undefined' ? location.hash || '(无)' : '(未知)'}`,
  ]
  if (error.stack) lines.push('', '堆栈:', error.stack)
  if (componentStack) lines.push('', '组件栈:', componentStack.trim())
  return lines.join('\n')
}

/**
 * 挂全局异常监听：ErrorBoundary 只兜 React 渲染期。
 * 事件回调、setTimeout、未处理的 Promise 拒绝都不经过它，必须单独接。
 */
export function installGlobalErrorHooks(): void {
  if (typeof window === 'undefined') return

  window.addEventListener('error', (event) => {
    const err = event.error instanceof Error ? event.error : new Error(String(event.message || 'unknown'))
    if (!bridgeAvailable()) return
    void api.logFrontendError({
      message: err.message,
      stack: String(err.stack || ''),
      component_stack: '',
      route: location.hash,
      ua: navigator.userAgent,
      kind: 'window.error',
    }).catch(() => {})
  })

  window.addEventListener('unhandledrejection', (event) => {
    const reason = (event as PromiseRejectionEvent).reason
    const err = reason instanceof Error ? reason : new Error(String(reason))
    if (!bridgeAvailable()) return
    void api.logFrontendError({
      message: err.message,
      stack: String(err.stack || ''),
      component_stack: '',
      route: location.hash,
      ua: navigator.userAgent,
      kind: 'unhandledrejection',
    }).catch(() => {})
  })
}