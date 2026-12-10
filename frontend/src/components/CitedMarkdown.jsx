import ReactMarkdown from 'react-markdown'

const CITATION = /\[((?:[WDF]\d+)(?:\s*,\s*[WDF]\d+)*)\]/g

// "[W1, F2]" -> "[W1](#src-W1)[F2](#src-F2)" so citations render as links we can style.
const linkCitations = (md) =>
  (md || '').replace(CITATION, (_, group) =>
    group.split(/\s*,\s*/).map((id) => `[${id}](#src-${id})`).join(''))

export function focusSource(id) {
  const el = document.getElementById(`src-${id}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.add('ring-2', 'ring-[#6366f1]')
  setTimeout(() => el.classList.remove('ring-2', 'ring-[#6366f1]'), 1600)
}

export function CitationChip({ id, source }) {
  const tone = id.startsWith('F') ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
    : id.startsWith('D') ? 'bg-sky-50 text-sky-700 border-sky-200'
    : 'bg-indigo-50 text-[#4f46e5] border-indigo-200'
  return (
    <button
      type="button"
      onClick={() => focusSource(id)}
      title={source ? `${source.title}\n${source.url}` : `Unknown source ${id}`}
      className={`inline-flex items-center align-baseline mx-0.5 px-1.5 rounded border text-[10px] font-semibold leading-4 ${
        source ? tone : 'bg-red-50 text-red-600 border-red-200'}`}
    >
      {id}
    </button>
  )
}

/** Plain text with inline [W1, F2] citations rendered as chips. */
export function CitedText({ text, sources = [] }) {
  if (!text) return null
  const byId = Object.fromEntries(sources.map((s) => [s.id, s]))
  const parts = []
  let last = 0
  for (const m of text.matchAll(CITATION)) {
    parts.push(text.slice(last, m.index))
    m[1].split(/\s*,\s*/).forEach((id) => parts.push(<CitationChip key={`${m.index}-${id}`} id={id} source={byId[id]} />))
    last = m.index + m[0].length
  }
  parts.push(text.slice(last))
  return <>{parts}</>
}

export default function CitedMarkdown({ children, sources = [] }) {
  const byId = Object.fromEntries(sources.map((s) => [s.id, s]))
  return (
    <div className="memo">
      <ReactMarkdown
        components={{
          a: ({ href = '', children: label, ...rest }) => {
            if (href.startsWith('#src-')) {
              const id = href.slice(5)
              return <CitationChip id={id} source={byId[id]} />
            }
            return <a href={href} target="_blank" rel="noreferrer" {...rest}>{label}</a>
          },
        }}
      >
        {linkCitations(children)}
      </ReactMarkdown>
    </div>
  )
}
