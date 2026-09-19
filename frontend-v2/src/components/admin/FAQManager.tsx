"use client";

import { useEffect, useState, useRef } from "react";
import { Plus, Trash2, Edit2, Check, X, Search, Loader2, UploadCloud, Download } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface FAQ {
  id: string;
  question: string;
  answer: string;
  priority: number;
  is_active: boolean;
}

export function FAQManager({ token }: { token: string }) {
  const [faqs, setFaqs] = useState<FAQ[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isImporting, setIsImporting] = useState(false);

  const [isAdding, setIsAdding] = useState(false);
  const [newFaq, setNewFaq] = useState({ question: "", answer: "", priority: 1, is_active: true });

  const fetchFaqs = async () => {
    setLoading(true);
    try {
      const res = await fetch(getApiUrl("/admin/faqs"), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setFaqs(await res.json());
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchFaqs();
  }, [token]);

  const handleAddFaq = async () => {
    if (!newFaq.question || !newFaq.answer) return;
    try {
      const res = await fetch(getApiUrl("/admin/faqs"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(newFaq),
      });
      if (res.ok) {
        setIsAdding(false);
        setNewFaq({ question: "", answer: "", priority: 1, is_active: true });
        fetchFaqs();
      }
    } catch (err) {
      console.error(err);
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Are you sure you want to delete this FAQ?")) return;
    try {
      await fetch(getApiUrl(`/admin/faqs/${id}`), {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      fetchFaqs();
    } catch (err) {
      console.error(err);
    }
  };

  const filteredFaqs = faqs.filter(
    (f) => f.question.toLowerCase().includes(searchTerm.toLowerCase()) || f.answer.toLowerCase().includes(searchTerm.toLowerCase())
  );

  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    setIsImporting(true);
    try {
      const text = await file.text();
      const rows = text.split('\n').filter(r => r.trim());
      let addedCount = 0;
      
      const startIndex = rows[0].toLowerCase().includes('question') ? 1 : 0;
      
      for (let i = startIndex; i < rows.length; i++) {
        const row = rows[i];
        // Regex to split by comma, respecting double quotes
        const match = row.match(/(".*?"|[^",\s]+)(?=\s*,|\s*$)/g);
        if (!match || match.length < 2) continue;
        
        const question = match[0].replace(/^"|"$/g, '').trim();
        const answer = match[1].replace(/^"|"$/g, '').trim();
        const priorityStr = match[2] ? match[2].replace(/^"|"$/g, '').trim() : "1";
        const priority = parseInt(priorityStr);
        
        if (question && answer) {
          await fetch(getApiUrl("/admin/faqs"), {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify({ 
              question, 
              answer, 
              priority: isNaN(priority) ? 1 : priority, 
              is_active: true 
            }),
          });
          addedCount++;
        }
      }
      
      alert(`Successfully imported ${addedCount} FAQs!`);
      fetchFaqs();
    } catch (err) {
      console.error(err);
      alert("Failed to import CSV. Please check the file format.");
    } finally {
      setIsImporting(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const downloadCsvTemplate = () => {
    const csvContent = `question,answer,category,priority
"How to apply for NOC?","You can apply for NOC through the MITS One Desk portal under the NOC section.",General,10
"What are the library timings?","The library is open from 9 AM to 8 PM on all working days.",Campus Life,5`;
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.setAttribute("href", url);
    link.setAttribute("download", "faq_template.csv");
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">FAQ Manager</h2>
          <p className="text-slate-500 text-sm mt-1">Manage fast-path responses for common queries.</p>
        </div>
        <div className="flex items-center gap-3">
          <input 
            type="file" 
            accept=".csv" 
            ref={fileInputRef} 
            onChange={handleFileUpload} 
            className="hidden" 
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={isImporting}
            className="bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 px-4 py-2 rounded-lg font-medium text-sm flex items-center gap-2 shadow-sm transition-colors disabled:opacity-50"
          >
            {isImporting ? <Loader2 className="w-4 h-4 animate-spin" /> : <UploadCloud className="w-4 h-4" />}
            {isImporting ? "Importing..." : "Import CSV"}
          </button>
          <button
            onClick={downloadCsvTemplate}
            className="bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 px-4 py-2 rounded-lg font-medium text-sm flex items-center gap-2 shadow-sm transition-colors"
            title="Download CSV Template"
          >
            <Download className="w-4 h-4" />
            Template
          </button>
          <button
            onClick={() => setIsAdding(true)}
            className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg font-medium text-sm flex items-center gap-2 shadow-sm transition-colors"
          >
            <Plus className="w-4 h-4" />
            Add New FAQ
          </button>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex items-center bg-slate-50">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
            <input
              type="text"
              placeholder="Search FAQs..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full pl-9 pr-4 py-2 rounded-lg border border-slate-200 text-sm focus:border-blue-500 focus:ring-1 focus:ring-blue-500 outline-none"
            />
          </div>
        </div>

        {isAdding && (
          <div className="p-6 border-b border-slate-200 bg-blue-50/50">
            <h3 className="text-sm font-bold text-blue-900 mb-4">Add New Fast-Path Response</h3>
            <div className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Question (Trigger)</label>
                <input
                  type="text"
                  value={newFaq.question}
                  onChange={(e) => setNewFaq({ ...newFaq, question: e.target.value })}
                  className="w-full px-3 py-2 border border-slate-200 rounded-md text-sm"
                  placeholder="e.g. How to apply for NOC?"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Exact Answer</label>
                <textarea
                  value={newFaq.answer}
                  onChange={(e) => setNewFaq({ ...newFaq, answer: e.target.value })}
                  className="w-full px-3 py-2 border border-slate-200 rounded-md text-sm h-24 resize-none"
                  placeholder="Provide the exact text you want the bot to stream..."
                />
              </div>
              <div className="flex gap-4">
                <div className="flex-1">
                  <label className="block text-xs font-medium text-slate-700 mb-1">Priority (Higher = checked first)</label>
                  <input
                    type="number"
                    value={newFaq.priority}
                    onChange={(e) => setNewFaq({ ...newFaq, priority: parseInt(e.target.value) || 0 })}
                    className="w-full px-3 py-2 border border-slate-200 rounded-md text-sm"
                  />
                </div>
              </div>
              <div className="flex items-center gap-3 justify-end mt-4">
                <button
                  onClick={() => setIsAdding(false)}
                  className="px-4 py-2 text-slate-600 hover:text-slate-900 text-sm font-medium"
                >
                  Cancel
                </button>
                <button
                  onClick={handleAddFaq}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700"
                >
                  Save FAQ
                </button>
              </div>
            </div>
          </div>
        )}

        <div className="divide-y divide-slate-100 max-h-[600px] overflow-y-auto">
          {loading ? (
            <div className="p-8 text-center text-slate-400">Loading FAQs...</div>
          ) : filteredFaqs.length === 0 ? (
            <div className="p-8 text-center text-slate-400">No FAQs found.</div>
          ) : (
            filteredFaqs.map((faq) => (
              <div key={faq.id} className="p-5 hover:bg-slate-50 transition-colors group flex gap-4">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <h4 className="font-medium text-slate-900 text-sm">{faq.question}</h4>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 border border-slate-200">
                      P{faq.priority}
                    </span>
                    {!faq.is_active && (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-red-100 text-red-600">
                        Inactive
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-slate-500 whitespace-pre-wrap">{faq.answer}</p>
                </div>
                <div className="flex items-start opacity-0 group-hover:opacity-100 transition-opacity gap-2">
                  <button
                    onClick={() => handleDelete(faq.id)}
                    className="p-1.5 text-red-400 hover:text-red-600 hover:bg-red-50 rounded"
                    title="Delete"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
