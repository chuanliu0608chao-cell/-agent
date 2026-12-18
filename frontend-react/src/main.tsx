import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './index.css'
// 设置总览网格（Motrix 风格）。放在 index.css 之后，确保能覆盖/补充基础样式。
import './settings-hub.css'
import { ErrorBoundary, installGlobalErrorHooks } from './components/ErrorBoundary'

// 全局兜底要在渲染之前挂：初始化阶段的异常也必须能被接住。
// 分工：ErrorBoundary 管 React 渲染期；这里管事件回调、setTimeout、
// 未处理的 Promise 拒绝——这些都不经过 React 的错误边界。
installGlobalErrorHooks()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* 没有这层兜底，任何组件抛错都会卸载整棵树，用户看到纯白窗口。 */}
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)