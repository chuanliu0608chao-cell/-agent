import { useMemo } from 'react'
import { renderMarkdown } from '../lib/markdown'

export function Markdown({ text }: { text: string }) {
  const html = useMemo(() => renderMarkdown(text), [text])
  return <div className="prose-agent" dangerouslySetInnerHTML={{ __html: html }} />
}
