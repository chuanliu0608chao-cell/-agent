import {
  Boxes,
  Gauge,
  LayoutDashboard,
  LayoutGrid,
  MessageSquare,
  Monitor,
  Settings2,
  Stethoscope,
  Wrench,
  type LucideIcon,
} from 'lucide-react'

export interface NavEntry {
  to: string
  label: string
  desc: string
  icon: LucideIcon
  group: 'core' | 'capability'
  accent: string
  /** 出现在顶栏和侧栏。其余页面仍可打开，但由对话去调用，不铺在导航上。 */
  primary?: boolean
}

export const NAV: NavEntry[] = [
  { to: '/chat', label: '对话', desc: '说清楚要办的事', icon: MessageSquare, group: 'core', accent: 'text-indigo-500', primary: true },
  { to: '/software', label: '软件库', desc: '本机安装包与官网下载', icon: Boxes, group: 'core', accent: 'text-amber-500', primary: true },
  { to: '/settings', label: '设置', desc: 'AI 引擎与运行信息', icon: Settings2, group: 'core', accent: 'text-zinc-500', primary: true },
  // 下面这些能力仍由智能体调用。路由留着，导航不再铺开。
  { to: '/', label: '概览', desc: '环境体检 · 一键进入', icon: LayoutDashboard, group: 'core', accent: 'text-indigo-500' },
  { to: '/workspace', label: '工作台', desc: '本机打印环境概览', icon: Gauge, group: 'core', accent: 'text-sky-500' },
  { to: '/system', label: '系统信息', desc: '硬件、网络、设备与错误', icon: Monitor, group: 'core', accent: 'text-cyan-500' },
  { to: '/toolbox', label: '工具库', desc: '维护动作与外部工具', icon: Wrench, group: 'core', accent: 'text-amber-500' },
  { to: '/directory', label: '工具目录', desc: '桌面工具统一入口', icon: LayoutGrid, group: 'core', accent: 'text-rose-500' },
  { to: '/capabilities/diagnose', label: '能力中心', desc: '诊断 · 修复 · 设备 · 资料', icon: Stethoscope, group: 'core', accent: 'text-violet-500' },
]

export function pageMeta(pathname: string): { title: string; desc: string } {
  if (pathname === '/' || pathname === '/chat') {
    return { title: '对话', desc: '说清楚要办的事' }
  }
  if (pathname.startsWith('/capabilities/')) {
    return { title: '能力中心', desc: '诊断、修复、设备与资料' }
  }
  const direct = NAV.find((item) => item.to === pathname)
  if (direct) return { title: direct.label, desc: direct.desc }
  return { title: '对话', desc: '桌面运维' }
}
