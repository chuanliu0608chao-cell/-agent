# 打印机排障 Agent · 前端（React + Vite）

这是 5.x 版本的新前端。旧的 Vue 3 前端已停止维护，原构建产物备份在
`../frontend/dist-vue-backup/`。

## 技术栈

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 框架 | React 18 + TypeScript | 函数组件 + Hooks |
| 构建 | Vite 5 | 产物直接写入 `../frontend/dist` |
| 样式 | Tailwind CSS 3 | 颜色、圆角、阴影统一走 CSS 变量 |
| 状态 | Zustand（persist） | 主题、右侧面板、最近对话存 localStorage |
| 动画 | Framer Motion | 仅用于必要的过渡，不滥用 |
| 图标 | lucide-react | 线性图标，不使用 emoji |
| 桌面壳 | pywebview | 保持 Win7 / 32 位可用的既有方案 |

> 没有迁移到 Tauri / Electron：Tauri 2 不支持 Win7，Electron 体积过大。
> 桌面壳仍然由 `app_web.py` 启动 pywebview，并加载 `frontend/dist/index.html`。

## 开发

```powershell
cd frontend-react
npm install
npm run dev        # http://localhost:5174，仅浏览器预览
npm run typecheck
npm run build      # 输出到 ..\frontend\dist
```

打包桌面程序：

```powershell
# 在项目根目录
.\build.ps1
```

`build.ps1` 只检查 `frontend/dist/index.html` 是否存在，因此换框架不影响打包流程。

## 目录结构

```
src/
  App.tsx                 路由与全局快捷键（Ctrl+K / Ctrl+N）
  layout/
    Sidebar.tsx           左侧导航 + 最近对话
    TopBar.tsx            页面标题、AI 状态、命令面板、右侧面板开关
    ContextPanel.tsx      右侧「运行环境」：概览 / 打印机 / 快捷
    CommandPalette.tsx    Ctrl+K 搜索跳转
  views/
    AgentView.tsx         对话主界面（核心）
    WorkspaceView.tsx     本机打印环境概览
    ToolboxView.tsx       维护动作 / 外部工具 / 内置与快捷
    CapabilitiesView.tsx  能力中心 9 个标签
    SettingsView.tsx      AI 引擎、角色、外观、运行信息
    capabilities/*        诊断、修复、打印、驱动、扫描、共享、远程、知识、快照
  components/
    ui.tsx                基础组件（Button / Card / Chip / Modal / Tabs ...）
    Markdown.tsx          轻量 Markdown 渲染（无第三方依赖）
  lib/
    bridge.ts             pywebview bridge；call() 会自动等待后端就绪
    api.ts                后端方法封装
    nav.ts                导航与页面元信息
    utils.ts              cn / 时间 / useBridgeReady / useAsync
  store/app.ts            Zustand 全局状态
```

## 与后端的约定

- 所有能力仍然通过 `window.pywebview.api` 调用，白名单动作、提权 Helper、
  确认弹窗都没有改变。
- `agent_start` 发起任务，`agent_poll(run_id, cursor)` 拉取增量事件；
  `message / thinking / tool_call / tool_result / confirm_request / done`
  对应到对话流里的消息、思考状态、工具卡片和确认弹窗。
- 高风险动作仍要求输入 `CONFIRM`；前端只负责收集输入，校验在后端。

## 布局约定

- `≥1536px`：右侧「运行环境」作为固定栏常驻。
- `1024–1535px`：右侧面板以浮层抽屉出现，不挤压主内容。
- `<1024px`：侧栏与右侧面板都是抽屉，主内容占满。
- 默认窗口尺寸 1440×900，最小 1100×720。

## 兼容性说明

- React 18 需要现代浏览器内核；Win7 客户机依赖 WebView2（109 为最后支持版本）。
- 若目标机器只有 IE/MSHTML，新旧前端都无法运行，这不是本次迁移引入的问题。
- 打包产物仍是 `PrinterAgentWeb.exe` + `PrinterAgentHelper.exe`，与 4.x 一致。
