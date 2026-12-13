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
}

export const NAV: NavEntry[] = [
  { to: '/', label: '概览', desc: '环境体检 · 一键进入', icon: LayoutDashboard, group: 'core', accent: 'text-indigo-500' },
  { to: '/chat', label: '对话', desc: '和桌面运维智能体聊', icon: MessageSquare, group: 'core', accent: 'text-indigo-500' },
  { to: '/workspace', label: '工作台', desc: '本机打印环境概览', icon: Gauge, group: 'core', accent: 'text-sky-500' },
  { to: '/system', label: '系统信息', desc: '硬件、网络、设备与错误', icon: Monitor, group: 'core', accent: 'text-cyan-500' },
  { to: '/software', label: '软件库', desc: '离线安装包与工具', icon: Boxes, group: 'core', accent: 'text-amber-500' },
  { to: '/toolbox', label: '工具库', desc: '维护动作与外部工具', icon: Wrench, group: 'core', accent: 'text-amber-500' },
  { to: '/directory', label: '工具目录', desc: '92 项桌面工具统一入口', icon: LayoutGrid, group: 'core', accent: 'text-rose-500' },
  // 诊断/修复/打印/驱动/扫描/共享/远程/知识/快照 是同一个能力中心页内的标签，
  // 侧栏只留一个入口，避免左侧重复堆叠。
  { to: '/capabilities/diagnose', label: '能力中心', desc: '诊断 · 修复 · 设备 · 资料', icon: Stethoscope, group: 'core', accent: 'text-violet-500' },
  { to: '/settings', label: '设置', desc: 'AI 引擎与运行信息', icon: Settings2, group: 'core', accent: 'text-zinc-500' },
]

export function pageMeta(pathname: string): { title: string; desc: string } {
  if (pathname.startsWith('/capabilities/')) {
    return { title: '能力中心', desc: '诊断、修复、设备与资料' }
  }
  const direct = NAV.find((item) => item.to === pathname)
  if (direct) return { title: direct.label, desc: direct.desc }
  return { title: '概览', desc: '桌面运维' }
}
