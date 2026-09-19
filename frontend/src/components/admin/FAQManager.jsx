import React, { useState, useEffect, useRef } from 'react'
import { Plus, Edit3, Trash2, Save, X, MessageSquare, Loader2, CheckCircle2, Upload, Download } from 'lucide-react'

export default function FAQManager({ authFetch }) {
  const [faqs, setFaqs] = useState([])
  const [loading, setLoading] = useState(true)
  const [editing, setEditing] = useState(null) // faq id being edited
  const [creating, setCreating] = useState(false)
  const [uploading, setUploading] = useState(false)
  const fileInputRef = useRef(null)
  const [form, setForm] = useState({ question: '', answer: '', category: '', priority: 0 })
  const [message, setMessage] = useState(null)

  useEffect(() => { loadFAQs() }, [])

  const loadFAQs = async () => {
    setLoading(true)
    try {
      const res = await authFetch('/api/admin/faqs')
      if (res.ok) setFaqs(await res.json())
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }

  const handleCreate = async () => {
    if (!form.question.trim() || !form.answer.trim()) return
    try {
      const res = await authFetch('/api/admin/faqs', {
        method: 'POST',
        body: JSON.stringify(form),
      })
      if (res.ok) {
        setMessage({ type: 'success', text: 'FAQ created!' })
        setCreating(false)
        setForm({ question: '', answer: '', category: '', priority: 0 })
        await loadFAQs()
      }
    } catch (e) {
      setMessage({ type: 'error', text: 'Failed to create FAQ' })
    }
  }

  const handleUpdate = async (id) => {
    try {
      const res = await authFetch(`/api/admin/faqs/${id}`, {
        method: 'PUT',
        body: JSON.stringify(form),
      })
      if (res.ok) {
        setMessage({ type: 'success', text: 'FAQ updated!' })
        setEditing(null)
        await loadFAQs()
      }
    } catch (e) {
      setMessage({ type: 'error', text: 'Failed to update FAQ' })
    }
  }

  const handleDelete = async (id) => {
    if (!confirm('Delete this FAQ?')) return
    try {
      await authFetch(`/api/admin/faqs/${id}`, { method: 'DELETE' })
      setMessage({ type: 'success', text: 'FAQ deleted' })
      await loadFAQs()
    } catch (e) {
      setMessage({ type: 'error', text: 'Failed to delete FAQ' })
    }
  }

  const startEdit = (faq) => {
    setEditing(faq.id)
    setCreating(false)
    setForm({ question: faq.question, answer: faq.answer, category: faq.category || '', priority: faq.priority })
  }

  const cancelEdit = () => {
    setEditing(null)
    setCreating(false)
    setForm({ question: '', answer: '', category: '', priority: 0 })
  }

  const handleFileUpload = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    
    if (!file.name.endsWith('.csv')) {
      setMessage({ type: 'error', text: 'Please upload a CSV file' })
      return
    }

    setUploading(true)
    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await authFetch('/api/admin/faqs/bulk-csv', {
        method: 'POST',
        // Omit Content-Type so browser sets it with boundary
        body: formData,
      })
      const data = await res.json()
      if (res.ok) {
        setMessage({ type: 'success', text: `Successfully imported ${data.inserted} FAQs!` })
        await loadFAQs()
      } else {
        setMessage({ type: 'error', text: data.detail || 'Failed to import CSV' })
      }
    } catch (e) {
      setMessage({ type: 'error', text: 'Upload failed' })
    } finally {
      setUploading(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const downloadTemplate = () => {
    const csvContent = 'question,answer,category,priority\n"What is the fee structure?","The fee structure depends on the course...","Admissions",50'
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.setAttribute('download', 'faq_template.csv')
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <p className="text-sm text-gray-400">{faqs.length} FAQ entries</p>
        <div className="flex items-center gap-2">
          <button
            onClick={downloadTemplate}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-white/[0.04] text-gray-300 hover:bg-white/[0.08] hover:text-white border border-white/[0.06] text-sm font-medium transition-all"
            title="Download CSV Template"
          >
            <Download className="w-4 h-4" />
          </button>
          <input
            type="file"
            accept=".csv"
            className="hidden"
            ref={fileInputRef}
            onChange={handleFileUpload}
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-white/[0.04] text-gray-300 hover:bg-white/[0.08] hover:text-white border border-white/[0.06] text-sm font-medium transition-all disabled:opacity-50"
          >
            {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
            Import CSV
          </button>
          <button
            onClick={() => { setCreating(true); setEditing(null); setForm({ question: '', answer: '', category: '', priority: 0 }) }}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-mits-500/10 text-mits-400 hover:bg-mits-500/20 border border-mits-500/20 text-sm font-medium transition-all"
          >
            <Plus className="w-4 h-4" /> Add FAQ
          </button>
        </div>
      </div>

      {/* Message */}
      {message && (
        <div className={`flex items-center gap-2 px-4 py-3 rounded-xl text-sm ${
          message.type === 'success' ? 'bg-emerald-500/10 border border-emerald-500/20 text-emerald-400' : 'bg-red-500/10 border border-red-500/20 text-red-400'
        }`}>
          <CheckCircle2 className="w-4 h-4" /> {message.text}
        </div>
      )}

      {/* Create/Edit Form */}
      {(creating || editing) && (
        <div className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-6 space-y-4">
          <h3 className="text-sm font-semibold text-gray-300">
            {creating ? 'Create New FAQ' : 'Edit FAQ'}
          </h3>
          <div>
            <label className="block text-xs font-medium text-gray-400 mb-1">Question</label>
            <input
              value={form.question}
              onChange={(e) => setForm({ ...form, question: e.target.value })}
              placeholder="e.g. What is the fee structure for B.Tech?"
              className="w-full px-4 py-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08] text-white text-sm placeholder-gray-500 outline-none focus:border-mits-500/40"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-400 mb-1">Answer</label>
            <textarea
              value={form.answer}
              onChange={(e) => setForm({ ...form, answer: e.target.value })}
              rows={4}
              placeholder="Detailed answer..."
              className="w-full px-4 py-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08] text-white text-sm placeholder-gray-500 outline-none focus:border-mits-500/40 resize-none"
            />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-gray-400 mb-1">Category</label>
              <input
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                placeholder="admissions, placements..."
                className="w-full px-4 py-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08] text-white text-sm placeholder-gray-500 outline-none focus:border-mits-500/40"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-400 mb-1">Priority (0-100)</label>
              <input
                type="number"
                min={0}
                max={100}
                value={form.priority}
                onChange={(e) => setForm({ ...form, priority: parseInt(e.target.value) || 0 })}
                className="w-full px-4 py-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08] text-white text-sm outline-none focus:border-mits-500/40"
              />
            </div>
          </div>
          <div className="flex gap-2 pt-2">
            <button
              onClick={creating ? handleCreate : () => handleUpdate(editing)}
              className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-mits-600 text-white text-sm font-medium hover:bg-mits-500 transition-all"
            >
              <Save className="w-4 h-4" /> {creating ? 'Create' : 'Save'}
            </button>
            <button
              onClick={cancelEdit}
              className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.06] text-gray-400 text-sm hover:text-white hover:bg-white/[0.1] transition-all"
            >
              <X className="w-4 h-4" /> Cancel
            </button>
          </div>
        </div>
      )}

      {/* FAQ List */}
      {loading ? (
        <div className="flex justify-center py-12">
          <div className="w-6 h-6 border-2 border-mits-500/30 border-t-mits-500 rounded-full animate-spin" />
        </div>
      ) : faqs.length === 0 ? (
        <div className="text-center py-16 text-gray-500 text-sm">No FAQ entries yet</div>
      ) : (
        <div className="space-y-3">
          {faqs.map((faq) => (
            <div
              key={faq.id}
              className="bg-white/[0.04] border border-white/[0.06] rounded-2xl p-5 hover:bg-white/[0.05] transition-all group"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <MessageSquare className="w-4 h-4 text-mits-400 flex-shrink-0" />
                    <p className="text-sm font-medium text-white">{faq.question}</p>
                  </div>
                  <p className="text-xs text-gray-400 line-clamp-2 ml-6">{faq.answer}</p>
                  <div className="flex gap-2 mt-2 ml-6">
                    {faq.category && (
                      <span className="px-2 py-0.5 rounded-md bg-white/[0.06] text-[10px] text-gray-400">
                        {faq.category}
                      </span>
                    )}
                    <span className="px-2 py-0.5 rounded-md bg-white/[0.06] text-[10px] text-gray-400">
                      Priority: {faq.priority}
                    </span>
                  </div>
                </div>
                <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                  <button onClick={() => startEdit(faq)} className="p-2 rounded-lg text-gray-400 hover:text-white hover:bg-white/[0.06]">
                    <Edit3 className="w-4 h-4" />
                  </button>
                  <button onClick={() => handleDelete(faq.id)} className="p-2 rounded-lg text-red-400 hover:bg-red-500/10">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
