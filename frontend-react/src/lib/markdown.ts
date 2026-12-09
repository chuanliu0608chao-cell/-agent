/**
 * 轻量 Markdown 渲染：只支持智能体回答里常用的标题、列表、表格、代码块、
 * 粗体与行内代码。先整体转义 HTML，再生成固定标签，避免 v-html 注入。
 */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function inline(text: string): string {
  let out = escapeHtml(text)
  out = out.replace(/`([^`]+)`/g, '<code>$1</code>')
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/__([^_]+)__/g, '<strong>$1</strong>')
  return out
}

function isTableRow(line: string): boolean {
  return /^\s*\|.*\|\s*$/.test(line)
}

function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim())
}

function isTableDivider(line: string): boolean {
  return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/.test(line)
}

export function renderMarkdown(source: string): string {
  const lines = String(source || '').replace(/\r\n/g, '\n').split('\n')
  const html: string[] = []
  let i = 0

  while (i < lines.length) {
    const raw = lines[i]
    const line = raw.trim()
    if (!line) {
      i += 1
      continue
    }

    // 代码块
    if (line.startsWith('```')) {
      const lang = line.slice(3).trim()
      i += 1
      const buffer: string[] = []
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        buffer.push(lines[i])
        i += 1
      }
      i += 1
      const cls = lang ? ` class="lang-${escapeHtml(lang)}"` : ''
      html.push(`<pre><code${cls}>${escapeHtml(buffer.join('\n'))}</code></pre>`)
      continue
    }

    // 标题
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      const level = Math.min(4, heading[1].length)
      html.push(`<h${level}>${inline(heading[2])}</h${level}>`)
      i += 1
      continue
    }

    // 分隔线
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(line)) {
      html.push('<hr />')
      i += 1
      continue
    }

    // 表格
    if (isTableRow(raw) && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
      const header = splitRow(raw)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && isTableRow(lines[i])) {
        rows.push(splitRow(lines[i]))
        i += 1
      }
      const head = header.map((cell) => `<th>${inline(cell)}</th>`).join('')
      const body = rows
        .map((row) => `<tr>${row.map((cell) => `<td>${inline(cell)}</td>`).join('')}</tr>`)
        .join('')
      html.push(`<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`)
      continue
    }

    // 有序 / 无序列表
    const ordered = /^\d+[.)]\s+/.test(line)
    if (ordered || /^[-*+]\s+/.test(line)) {
      const pattern = ordered ? /^\d+[.)]\s+(.*)$/ : /^[-*+]\s+(.*)$/
      const items: string[] = []
      while (i < lines.length) {
        const current = lines[i].trim()
        if (!current) break
        const match = pattern.exec(current)
        if (!match) break
        items.push(`<li>${inline(match[1])}</li>`)
        i += 1
      }
      const tag = ordered ? 'ol' : 'ul'
      html.push(`<${tag}>${items.join('')}</${tag}>`)
      continue
    }

    // 引用
    if (line.startsWith('>')) {
      const buffer: string[] = []
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        buffer.push(lines[i].trim().replace(/^>\s?/, ''))
        i += 1
      }
      html.push(`<blockquote>${inline(buffer.join(' '))}</blockquote>`)
      continue
    }

    // 普通段落：遇到空行或新的块级结构结束
    const buffer: string[] = [line]
    i += 1
    while (i < lines.length) {
      const current = lines[i].trim()
      if (!current) break
      if (
        /^(#{1,6})\s+/.test(current)
        || current.startsWith('```')
        || /^(-{3,}|\*{3,}|_{3,})$/.test(current)
        || /^[-*+]\s+/.test(current)
        || /^\d+[.)]\s+/.test(current)
        || current.startsWith('>')
        || isTableRow(lines[i])
      ) {
        break
      }
      buffer.push(current)
      i += 1
    }
    html.push(`<p>${buffer.map((item) => inline(item)).join('<br />')}</p>`)
  }

  return html.join('')
}
