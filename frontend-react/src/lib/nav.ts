import {
  BookOpen,
  Boxes,
  Disc3,
  Hammer,
  History,
  LayoutDashboard,
  MessageSquare,
  Monitor,
  MonitorSmartphone,
  Printer,
  ScanLine,
  Settings2,
  Share2,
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
  { to: '/', label: '对话', desc: '和桌面运维智能体聊', icon: MessageSquare, group: 'core', accent: 'text-indigo-500' },
  { to: '/workspace', label: '工作台', desc: '本机打印环境概览', icon: LayoutDashboard, group: 'core', accent: 'text-sky-500' },
  { to: '/system', label: '系统信息', desc: '硬件、网络、设备与错误', icon: Monitor, group: 'core', accent: 'text-cyan-500' },
  { to: '/software', label: '软件库', desc: '离线安装包与工具', icon: Boxes, group: 'core', accent: 'text-amber-500' },
  { to: '/toolbox', label: '工具库', desc: '维护动作与外部工具', icon: Wrench, group: 'core', accent: 'text-amber-500' },
  { to: '/capabilities/diagnose', label: '智能诊断', desc: '八层判定与证据链', icon: Stethoscope, group: 'capability', accent: 'text-violet-500' },
  { to: '/capabilities/repair', label: '智能修复', desc: '白名单动作与快照', icon: Hammer, group: 'capability', accent: 'text-rose-500' },
  { to: '/capabilities/print', label: '打印管理', desc: '打印机、队列与测试页', icon: Printer, group: 'capability', accent: 'text-cyan-500' },
  { to: '/capabilities/drivers', label: '驱动库', desc: '本地驱动与推荐', icon: Disc3, group: 'capability', accent: 'text-emerald-500' },
  { to: '/capabilities/scan', label: '扫描', desc: 'WIA 设备与扫描输出', icon: ScanLine, group: 'capability', accent: 'text-blue-500' },
  { to: '/capabilities/share', label: '共享接入', desc: '发现与连接共享打印机', icon: Share2, group: 'capability', accent: 'text-teal-500' },
  { to: '/capabilities/remote', label: '远程运维', desc: '多机诊断与服务管控', icon: MonitorSmartphone, group: 'capability', accent: 'text-fuchsia-500' },
  { to: '/capabilities/knowledge', label: '知识库', desc: '错误码与经验案例', icon: BookOpen, group: 'capability', accent: 'text-orange-500' },
  { to: '/capabilities/snapshots', label: '快照', desc: '回滚注册表与服务', icon: History, group: 'capability', accent: 'text-lime-600' },
  { to: '/settings', label: '设置', desc: 'AI 引擎与运行信息', icon: Settings2, group: 'core', accent: 'text-zinc-500' },
]

export function pageMeta(pathname: string): { title: string; desc: string } {
  if (pathname.startsWith('/capabilities/')) {
    return { title: '能力中心', desc: '诊断、修复、设备与资料' }
  }
  const direct = NAV.find((item) => item.to === pathname)
  if (direct) return { title: direct.label, desc: direct.desc }
  return { title: '工作台', desc: '桌面运维' }
}
