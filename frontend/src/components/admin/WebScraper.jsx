import React, { useState } from 'react'
import { Globe, Loader2, CheckCircle2, AlertCircle, ExternalLink, Zap } from 'lucide-react'

export default function WebScraper({ authFetch }) {
  const [baseUrl, setBaseUrl] = useState('https://web.mitsgwalior.in/')
  const [maxPages, setMaxPages] = useState(200)
  const [scraping, setScraping] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)

  const handleScrape = async () => {
    setScraping(true)
    setResult(null)
    setError(null)
    try {
      const res = await authFetch(`/api/admin/scrape?base_url=${encodeURIComponent(baseUrl)}&max_pages=${maxPages}`, {
        method: 'POST',
      })
      if (res.ok) {
        const data = await res.json()
        setResult(data)
      } else {
        const err = await res.json().catch(() => ({}))
        setError(err.detail || 'Scraping failed')
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setScraping(false)
    }
  }

  return (
    <div className="space-y-6 max-w-2xl">
      {/* Scraper Config */}
      <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/10 flex items-center justify-center">
            <Globe className="w-5 h-5 text-cyan-400" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-white">Website Scraper</h3>
            <p className="text-xs text-gray-500">Crawl website and index all pages</p>
          </div>
        </div>

        <div className="space-y-4">
          {/* Target URL */}
          <div>
            <label className="block text-xs font-medium text-gray-400 mb-1.5">Target URL</label>
            <div className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08] text-sm">
              <ExternalLink className="w-4 h-4 text-gray-500" />
              <input
                type="url"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                className="w-full bg-transparent text-white text-sm outline-none placeholder-gray-500"
                placeholder="https://example.com"
              />
            </div>
          </div>

          {/* Max Pages */}
          <div>
            <label className="block text-xs font-medium text-gray-400 mb-1.5">Max Pages to Crawl</label>
            <input
              type="number"
              min={10}
              max={1000}
              value={maxPages}
              onChange={(e) => setMaxPages(parseInt(e.target.value) || 200)}
              className="w-full px-4 py-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08] text-white text-sm outline-none focus:border-mits-500/40"
            />
            <p className="text-xs text-gray-600 mt-1">Higher = more complete but slower (1s delay between requests)</p>
          </div>

          {/* Start Button */}
          <button
            onClick={handleScrape}
            disabled={scraping}
            className="w-full py-3 rounded-xl bg-gradient-to-r from-cyan-600 to-cyan-500 text-white font-semibold hover:from-cyan-500 hover:to-cyan-400 disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center justify-center gap-2 shadow-lg shadow-cyan-500/15"
          >
            {scraping ? (
              <>
                <Loader2 className="w-5 h-5 animate-spin" />
                Scraping... This may take several minutes
              </>
            ) : (
              <>
                <Zap className="w-5 h-5" />
                Start Scraping
              </>
            )}
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-sm">
          <AlertCircle className="w-4 h-4" />
          {error}
        </div>
      )}

      {/* Result */}
      {result && (
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
          <div className="flex items-center gap-2 mb-4">
            <CheckCircle2 className="w-5 h-5 text-emerald-400" />
            <h3 className="text-sm font-semibold text-emerald-400">Scrape Complete!</h3>
          </div>
          <div className="grid grid-cols-2 gap-3">
            {[
              ['Status', result.status],
              ['Pages Processed', result.pages_processed],
              ['Chunks Indexed', result.chunks_indexed],
              ['Total Vectors', result.total_vectors],
              ['URLs Visited', result.urls_visited],
              ['Errors', result.errors],
              ['Time Elapsed', `${result.elapsed_seconds}s`],
            ].map(([label, value]) => (
              <div key={label} className="px-3 py-2.5 rounded-lg bg-white/[0.03] border border-white/[0.05]">
                <p className="text-[10px] uppercase tracking-wide text-gray-500">{label}</p>
                <p className="text-sm font-semibold text-white mt-0.5">{value}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* How it works */}
      <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
        <h3 className="text-sm font-semibold text-gray-300 mb-3">How it works</h3>
        <ol className="space-y-2 text-xs text-gray-400">
          <li className="flex gap-2">
            <span className="w-5 h-5 rounded-full bg-white/[0.06] flex items-center justify-center text-[10px] text-gray-300 flex-shrink-0 mt-0.5">1</span>
            Crawls all internal pages starting from the MITS homepage
          </li>
          <li className="flex gap-2">
            <span className="w-5 h-5 rounded-full bg-white/[0.06] flex items-center justify-center text-[10px] text-gray-300 flex-shrink-0 mt-0.5">2</span>
            Extracts clean text content from each page (strips nav, footer, scripts)
          </li>
          <li className="flex gap-2">
            <span className="w-5 h-5 rounded-full bg-white/[0.06] flex items-center justify-center text-[10px] text-gray-300 flex-shrink-0 mt-0.5">3</span>
            Splits text into chunks and generates embeddings (all-MiniLM-L6-v2)
          </li>
          <li className="flex gap-2">
            <span className="w-5 h-5 rounded-full bg-white/[0.06] flex items-center justify-center text-[10px] text-gray-300 flex-shrink-0 mt-0.5">4</span>
            Indexes in FAISS with the original URL preserved as a citation
          </li>
        </ol>
      </div>
    </div>
  )
}
