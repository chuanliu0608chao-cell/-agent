import { useNavigate, useParams } from 'react-router-dom'
import { Tabs } from '../components/ui'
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

export function CapabilitiesView() {
  const params = useParams()
  const navigate = useNavigate()
  const current = (TABS.some((item) => item.value === params.tab) ? params.tab : 'diagnose') as TabKey

  return (
    <div className="flex h-full flex-col">
      <div className="shrink-0 border-b border-line bg-panel/40 px-5 py-3">
        <Tabs value={current} items={TABS.map((item) => ({ ...item }))} onChange={(value) => navigate(`/capabilities/${value}`)} />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-6xl px-5 py-5">
          {current === 'diagnose' ? <DiagnoseTab /> : null}
          {current === 'repair' ? <RepairTab /> : null}
          {current === 'print' ? <PrintTab /> : null}
          {current === 'drivers' ? <DriversTab /> : null}
          {current === 'scan' ? <ScanTab /> : null}
          {current === 'share' ? <ShareTab /> : null}
          {current === 'remote' ? <RemoteTab /> : null}
          {current === 'knowledge' ? <KnowledgeTab /> : null}
          {current === 'snapshots' ? <SnapshotsTab /> : null}
        </div>
      </div>
    </div>
  )
}
