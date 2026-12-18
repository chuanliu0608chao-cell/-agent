/**
 * AuditTimeline.tsx —— 提权记录时间轴
 *
 * 取代原先「一行一条、平铺 20 行」的列表：按天分组、左轨 + 圆点，失败条目
 * 用 bad 色圆点并把错误原因直接展开——现场排查时最常问的就是「上次哪一步失败了」。
 *
 * 数据来自己有的 elevation_audit（core/elevation.py 的 _audit 写入）：
 * at / action / target / ok / detail / error / reason_code / duration_ms / mode。
 */
import type { ElevationAuditItem } from '../lib/api'
import { Chip } from './ui'
import { cn } from '../lib/utils'

/** "2026-12-16 20:33:01" → { date, time } */
function splitAt(at: string): { date: string; time: string } {
  const text = String(at || '').trim()
  const [date, rest] = text.split(/[ T]/)
  return { date: date || '', time: (rest || '').slice(0, 8) }
}

function dayLabel(date: string): string {
  if (!date) return '未记录时间'
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  if (date === today) return `今天 · ${date}`
  const y = new Date(now.getTime() - 86400000)
  const yesterday = `${y.getFullYear()}-${pad(y.getMonth() + 1)}-${pad(y.getDate())}`
  if (date === yesterday) return `昨天 · ${date}`
  return date
}

function duration(ms?: number): string {
  const value = Number(ms || 0)
  if (!value) return ''
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${value} ms`
}

export function AuditTimeline({ items }: { items: ElevationAuditItem[] }) {
  if (!items.length) {
    return (
      <p className="rounded-lg border border-dashed border-line py-6 text-center text-[11px] text-muted">
        还没有提权记录。需要管理员权限的动作成功或失败后，都会记在这里。
      </p>
    )
  }

  // 新记录在前，按日期分组；同一天的继续沿用数组顺序
  const groups: { date: string; label: string; items: ElevationAuditItem[] }[] = []
  for (const item of items) {
    const { date } = splitAt(item.at)
    const last = groups[groups.length - 1]
    if (last && last.date === date) last.items.push(item)
    else groups.push({ date, label: dayLabel(date), items: [item] })
  }

  return (
    <div className="audit-timeline">
      {groups.map((group) => (
        <section key={group.date || 'nodate'} className="audit-day">
          <h3 className="audit-day__label">{group.label}</h3>
          <ol className="audit-list">
            {group.items.map((item, index) => {
              const { time } = splitAt(item.at)
              const took = duration(item.duration_ms)
              return (
                <li key={`${item.at}-${item.action}-${index}`} className={cn('audit-item', !item.ok && 'audit-item--fail')}>
                  <div className="audit-item__head">
                    <span className="audit-item__time">{time || '--:--:--'}</span>
                    <span className="audit-item__action">{item.action || '未命名动作'}</span>
                    <Chip tone={item.ok ? 'ok' : 'bad'}>{item.ok ? '成功' : '失败'}</Chip>
                    {item.mode ? <span className="audit-item__meta">{item.mode}</span> : null}
                    {took ? <span className="audit-item__meta">{took}</span> : null}
                  </div>
                  {item.target ? <p className="audit-item__target">{item.target}</p> : null}
                  {!item.ok && item.error ? (
                    <p className="audit-item__error">
                      {item.error}
                      {item.reason_code ? <span className="audit-item__code">{item.reason_code}</span> : null}
                    </p>
                  ) : null}
                  {item.ok && item.detail ? <p className="audit-item__detail">{item.detail}</p> : null}
                </li>
              )
            })}
          </ol>
        </section>
      ))}
    </div>
  )
}