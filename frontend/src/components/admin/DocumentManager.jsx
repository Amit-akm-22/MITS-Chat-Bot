import React, { useState, useEffect, useRef } from 'react'
import { Upload, Trash2, FileText, FileType, Search, Loader2, AlertCircle, CheckCircle2 } from 'lucide-react'

export default function DocumentManager({ authFetch }) {
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [search, setSearch] = useState('')
  const [message, setMessage] = useState(null)
  const fileRef = useRef(null)

  useEffect(() => { loadDocuments() }, [])

  const loadDocuments = async () => {
    setLoading(true)
    try {
      const res = await authFetch('/api/documents/')
      if (res.ok) {
        const data = await res.json()
        setDocuments(data.documents || [])
      }
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  const handleUpload = async (e) => {
    const files = e.target.files
    if (!files?.length) return

    setUploading(true)
    setMessage(null)
    let successCount = 0

    for (const file of files) {
      try {
        const formData = new FormData()
        formData.append('file', file)
        const res = await authFetch('/api/documents/upload', {
          method: 'POST',
          body: formData,
        })
        if (res.ok) successCount++
        else {
          const err = await res.json().catch(() => ({}))
          setMessage({ type: 'error', text: `Failed: ${file.name} — ${err.detail || 'Unknown error'}` })
        }
      } catch (err) {
        setMessage({ type: 'error', text: `Error uploading ${file.name}` })
      }
    }

    if (successCount > 0) {
      setMessage({ type: 'success', text: `${successCount} document(s) uploaded and indexed!` })
      await loadDocuments()
    }
    setUploading(false)
    if (fileRef.current) fileRef.current.value = ''
  }

  const handleDelete = async (id, filename) => {
    if (!confirm(`Delete "${filename}"? This will remove it from the vector store.`)) return
    try {
      const res = await authFetch(`/api/documents/${id}`, { method: 'DELETE' })
      if (res.ok) {
        setMessage({ type: 'success', text: `Deleted "${filename}"` })
        await loadDocuments()
      }
    } catch (e) {
      setMessage({ type: 'error', text: 'Delete failed' })
    }
  }

  const filtered = documents.filter(d =>
    d.filename.toLowerCase().includes(search.toLowerCase())
  )

  const getFileIcon = (type) => {
    const colors = {
      pdf: 'text-red-400',
      docx: 'text-blue-400',
      txt: 'text-gray-400',
      md: 'text-purple-400',
      html: 'text-orange-400',
      '.png': 'text-teal-400',
      '.jpg': 'text-teal-400',
      '.jpeg': 'text-teal-400',
    }
    return colors[type] || 'text-gray-400'
  }

  return (
    <div className="space-y-6">
      {/* Upload Section */}
      <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
        <h3 className="text-sm font-semibold text-gray-300 mb-4">Upload Documents</h3>
        <div
          className="border-2 border-dashed border-white/[0.1] rounded-xl p-8 text-center hover:border-mits-500/30 transition-colors cursor-pointer"
          onClick={() => fileRef.current?.click()}
        >
          <Upload className="w-8 h-8 text-gray-500 mx-auto mb-3" />
          <p className="text-sm text-gray-400">
            {uploading ? 'Uploading...' : 'Click to upload PDF, DOCX, TXT, MD, HTML, JPG, or PNG'}
          </p>
          <p className="text-xs text-gray-600 mt-1">Max 50 MB per file</p>
          <input
            ref={fileRef}
            type="file"
            multiple
            accept=".pdf,.docx,.txt,.md,.html,.png,.jpg,.jpeg"
            onChange={handleUpload}
            className="hidden"
          />
        </div>
        {uploading && (
          <div className="mt-4 flex items-center gap-2 text-mits-400 text-sm">
            <Loader2 className="w-4 h-4 animate-spin" />
            Processing and indexing...
          </div>
        )}
      </div>

      {/* Message */}
      {message && (
        <div className={`flex items-center gap-2 px-4 py-3 rounded-xl text-sm ${
          message.type === 'success'
            ? 'bg-emerald-500/10 border border-emerald-500/20 text-emerald-400'
            : 'bg-red-500/10 border border-red-500/20 text-red-400'
        }`}>
          {message.type === 'success' ? <CheckCircle2 className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
          {message.text}
        </div>
      )}

      {/* Document List */}
      <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold text-gray-300">
            Documents ({documents.length})
          </h3>
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
            <input
              type="text"
              placeholder="Search..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-9 pr-4 py-2 rounded-lg bg-white/[0.06] border border-white/[0.08] text-sm text-white placeholder-gray-500 outline-none focus:border-mits-500/40 w-52"
            />
          </div>
        </div>

        {loading ? (
          <div className="flex justify-center py-12">
            <div className="w-6 h-6 border-2 border-mits-500/30 border-t-mits-500 rounded-full animate-spin" />
          </div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-12 text-gray-500 text-sm">
            {search ? 'No matching documents' : 'No documents uploaded yet'}
          </div>
        ) : (
          <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
            {filtered.map((doc) => (
              <div
                key={doc.id}
                className="flex items-center gap-3 px-4 py-3 rounded-xl bg-white/[0.02] hover:bg-white/[0.05] border border-white/[0.04] transition-all group"
              >
                <FileText className={`w-5 h-5 flex-shrink-0 ${getFileIcon(doc.file_type)}`} />
                <div className="flex-1 min-w-0">
                  <p className="text-sm text-white truncate">{doc.filename}</p>
                  <p className="text-xs text-gray-500">
                    {doc.chunk_count} chunks • {(doc.file_size / 1024).toFixed(1)} KB • {doc.status}
                  </p>
                </div>
                <button
                  onClick={() => handleDelete(doc.id, doc.filename)}
                  className="opacity-0 group-hover:opacity-100 p-2 rounded-lg text-red-400 hover:bg-red-500/10 transition-all"
                  title="Delete document"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
