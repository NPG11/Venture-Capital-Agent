const KIND_LABEL = {
  sec_xbrl: 'SEC financials',
  sec_filing: 'SEC filing',
  wikipedia: 'Wikipedia',
  market_data: 'Market data',
  company_data: 'Company data',
  web: 'Web',
}

const hostOf = (url) => {
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return '' }
}

export default function SourceList({ sources = [], citedCounts = {} }) {
  if (!sources.length) return <p className="text-sm text-gray-400">No sources collected.</p>
  return (
    <ol className="space-y-2">
      {sources.map((s) => (
        <li
          key={s.id}
          id={`src-${s.id}`}
          className="flex gap-3 p-3 rounded-lg border border-gray-100 transition-shadow scroll-mt-24"
        >
          <span className="flex-shrink-0 w-9 text-xs font-bold text-gray-500 pt-0.5">{s.id}</span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <a href={s.url} target="_blank" rel="noreferrer"
                 className="text-sm font-medium text-gray-900 hover:text-[#4f46e5] truncate max-w-full">
                {s.title}
              </a>
              <span className="text-[10px] uppercase tracking-wide font-semibold text-gray-400">
                {KIND_LABEL[s.kind] || s.kind}
              </span>
              {citedCounts[s.id] > 0 && (
                <span className="text-[10px] text-gray-400">cited {citedCounts[s.id]}×</span>
              )}
            </div>
            <p className="text-xs text-gray-400 truncate">{hostOf(s.url)}</p>
            {s.snippet && <p className="text-xs text-gray-500 mt-1 line-clamp-2">{s.snippet}</p>}
          </div>
        </li>
      ))}
    </ol>
  )
}
