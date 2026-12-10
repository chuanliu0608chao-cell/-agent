import { useEffect, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Tabs } from '../components/ui'
import { cn } from '../lib/utils'
import { DiagnoseTab } from './capabilities/DiagnoseTab'
import { RepairTab } from './capabilities/RepairTab'
import { PrintTab } from './capabilities/PrintTab'
import { DriversTab } from './capabilities/DriversTab'
import { ScanTab } from './capabilities/ScanTab'
import { ShareTab } from './capabilities/ShareTab'
import { RemoteTab } from './capabilities/RemoteTab'
import { KnowledgeTab } from './capabilities/KnowledgeTab'
import { SnapshotsTab } from './capabilities/SnapshotsTab'

const TABS = [
  { value: 'diagnose', label: '诊断' },
  { value: 'repair', label: '修复' },
  { value: 'print', label: '打印' },
  { value: 'drivers', label: '驱动' },
  { value: 'scan', label: '扫描' },
  { value: 'share', label: '共享' },
  { value: 'remote', label: '远程' },
  { value: 'knowledge', label: '知识' },
  { value: 'snapshots', label: '快照' },
] as const

type TabKey = (typeof TABS)[number]['value']

// 每个标签首次进入后保活，切换只隐藏不卸载
const TAB_VIEWS: Record<TabKey, () => ReactNode> = {
  diagnose: () => <DiagnoseTab />,
  repair: () => <RepairTab />,
  print: () => <PrintTab />,
  drivers: () => <DriversTab />,
  scan: () => <ScanTab />,
  share: () => <ShareTab />,
  remote: () => <RemoteTab />,
  knowledge: () => <KnowledgeTab />,
  snapshots: () => <SnapshotsTab />,
}

export function CapabilitiesView() {
  const location = useLocation()
  const navigate = useNavigate()
  const seg = location.pathname.split('/')[2] || ''
  const current = (TABS.some((item) => item.value === seg) ? seg : 'diagnose') as TabKey
  const [visited, setVisited] = useState<TabKey[]>([current])

  useEffect(() => {
    setVisited((prev) => (prev.includes(current) ? prev : [...prev, current]))
  }, [current])

  const keys = visited.includes(current) ? visited : [...visited, current]

  return (
    <div className="flex h-full flex-col">
      <div className="shrink-0 border-b border-line bg-panel/40 px-5 py-3">
        <Tabs value={current} items={TABS.map((item) => ({ ...item }))} onChange={(value) => navigate(`/capabilities/${value}`)} />
      </div>
      <div className="min-h-0 flex-1">
        {keys.map((key) => (
          <div key={key} className={cn('h-full overflow-y-auto', key === current ? 'block' : 'hidden')}>
            <div className="mx-auto w-full max-w-6xl px-5 py-5">{TAB_VIEWS[key]()}</div>
          </div>
        ))}
      </div>
    </div>
  )
}
