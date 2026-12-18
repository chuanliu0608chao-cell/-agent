/**
 * SettingsHub.tsx —— Motrix 式「设置总览」网格
 *
 * 放置位置：frontend-react/src/components/SettingsHub.tsx
 * 依赖：settings-hub.css（在 index.css 末尾 @import 或 main.tsx 里 import）
 *      图标资源：把 settings-icons/ 整个目录放到 frontend-react/src/settings-icons/
 *
 * 用法（在 SettingsView 顶部）：
 *   <SettingsHub items={HUB_ITEMS} />
 * 每个条目的 id 对应下方 Card 的 id（如 id="ai-config"），点击即滚动并高亮。
 *
 * 设计取自 Motrix 2.6.1：3 列 × 0.5px 分隔线 × 48px 彩色立体图标，
 * 页面背景透明（不套卡片），靠分隔线分区——比一堆 Card 堆叠更清爽。
 */
import { cn } from '../lib/utils'

// ---- 图标：Motrix 原版彩色 3D 资源（webp，Vite 会自动处理 hash 与体积）----
import mxGeneral from '../settings-icons/mx-general.webp'
import mxAppearance from '../settings-icons/mx-appearance.webp'
import mxIntegration from '../settings-icons/mx-integration.webp'
import mxNetwork from '../settings-icons/mx-network.webp'
import mxAdvanced from '../settings-icons/mx-advanced.webp'
import mxAbout from '../settings-icons/mx-about.webp'
import mxDownload from '../settings-icons/mx-download.webp'
import mxBittorrent from '../settings-icons/mx-bittorrent.webp'
import mxImport from '../settings-icons/mx-import.webp'

export const MX_ICONS = {
  general: mxGeneral,
  appearance: mxAppearance,
  integration: mxIntegration,
  network: mxNetwork,
  advanced: mxAdvanced,
  about: mxAbout,
  download: mxDownload,
  bittorrent: mxBittorrent,
  import: mxImport,
} as const

export interface SettingsHubItem {
  /** 对应下方区块的 DOM id */
  id: string
  title: string
  desc: string
  iconSrc: string
  /** 右下角状态：ai 已配置 / 未配置 */
  badge?: { text: string; state: 'on' | 'off' }
  disabled?: boolean
}

interface SettingsHubProps {
  items: SettingsHubItem[]
  className?: string
  onOpen?: (id: string) => void
}

export function SettingsHub({ items, className, onOpen }: SettingsHubProps) {
  function open(item: SettingsHubItem) {
    if (item.disabled) return
    if (onOpen) {
      // 二级路由模式：滚动与高亮交给目标子页自己处理。
      // 不能在这里先 navigate 再 getElementById —— 那会拿到即将被隐藏的旧区块。
      onOpen(item.id)
      return
    }
    const target = document.getElementById(item.id)
    if (!target) return
    target.scrollIntoView({ behavior: 'smooth', block: 'start' })
    // 高亮一下，让用户知道跳到了哪
    target.classList.remove('settings-flash')
    // 强制 reflow，保证连续点击也能重放动画
    void target.offsetWidth
    target.classList.add('settings-flash')
    window.setTimeout(() => target.classList.remove('settings-flash'), 1200)
  }

  return (
    <div className={cn('settings-hub', className)}>
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          onClick={() => open(item)}
          disabled={item.disabled}
          className={cn('settings-hub__item', item.disabled && 'settings-hub__item--muted')}
        >
          <img className="settings-hub__icon" src={item.iconSrc} alt="" aria-hidden="true" draggable={false} />
          <span className="settings-hub__title">{item.title}</span>
          <span className="settings-hub__desc">{item.desc}</span>
          {item.badge ? (
            <span className="settings-hub__badge" data-state={item.badge.state}>
              <i />
              {item.badge.text}
            </span>
          ) : null}
        </button>
      ))}
    </div>
  )
}