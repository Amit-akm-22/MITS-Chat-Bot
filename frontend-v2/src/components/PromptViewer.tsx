"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp, SearchCode, ShieldAlert } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

interface PromptDebug {
  system: string;
  user_query: string;
  full_prompt?: string;
  retrieved_chunks: string[];
}

export function PromptViewer({
  messageId,
  chatSessionId,
  initialDebugData,
  question,
}: {
  messageId: string;
  chatSessionId: string;
  initialDebugData?: PromptDebug;
  question: string;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [debugData, setDebugData] = useState<PromptDebug | null>(
    initialDebugData || null
  );

  const togglePrompt = async () => {
    if (isOpen) {
      setIsOpen(false);
      return;
    }

    setIsOpen(true);
    
    if (!debugData && !loading) {
      setLoading(true);
      try {
        const res = await fetch(getApiUrl(`/chat/${messageId}/debug`), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            question: question,
            session_id: chatSessionId,
          }),
        });
        const data = await res.json();
        if (data.prompt_debug) {
          setDebugData(data.prompt_debug);
        }
      } catch (err) {
        console.error("Failed to load prompt debug:", err);
      } finally {
        setLoading(false);
      }
    }
  };

  return (
    <div className="mt-3 flex flex-col items-start w-full">
      <button
        onClick={togglePrompt}
        className="flex items-center gap-1.5 text-xs font-medium text-white/50 hover:text-white/90 transition-colors py-1 px-2 rounded hover:bg-white/10"
      >
        <SearchCode className="w-3.5 h-3.5" />
        {isOpen ? "Hide Expert Prompt" : "Show Expert Prompt"}
        {isOpen ? (
          <ChevronUp className="w-3 h-3 ml-0.5" />
        ) : (
          <ChevronDown className="w-3 h-3 ml-0.5" />
        )}
      </button>

      {isOpen && (
        <div className="mt-2 w-full text-left bg-black/40 backdrop-blur-md border border-white/10 rounded-lg overflow-hidden animate-in fade-in slide-in-from-top-2 duration-200">
          <div className="bg-white/5 border-b border-white/10 px-3 py-2 flex items-center justify-between text-white/80">
            <span className="text-xs font-semibold uppercase tracking-wider flex items-center gap-2">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-500" />
              Transparency Inspector
            </span>
          </div>

          <div className="p-4 max-h-[400px] overflow-y-auto space-y-4">
            {loading ? (
              <div className="text-sm text-white/60 flex items-center gap-2">
                <div className="w-3 h-3 border-2 border-white/40 border-t-transparent rounded-full animate-spin" />
                Fetching LLM context...
              </div>
            ) : debugData ? (
              <>
                <section>
                  <h4 className="text-xs font-semibold text-blue-400 mb-1.5 uppercase tracking-wide">
                    System Prompt
                  </h4>
                  <pre className="text-[11px] font-mono text-white/80 bg-white/5 p-3 rounded overflow-x-auto whitespace-pre-wrap">
                    {debugData.system}
                  </pre>
                </section>

                <section>
                  <h4 className="text-xs font-semibold text-blue-400 mb-1.5 uppercase tracking-wide">
                    Rewritten User Query
                  </h4>
                  <pre className="text-[11px] font-mono text-amber-300 bg-white/5 p-3 rounded overflow-x-auto whitespace-pre-wrap">
                    {debugData.user_query}
                  </pre>
                </section>

                <section>
                  <h4 className="text-xs font-semibold text-emerald-400 mb-1.5 uppercase tracking-wide">
                    Retrieved Chunks ({debugData.retrieved_chunks?.length || 0})
                  </h4>
                  <div className="space-y-2">
                    {debugData.retrieved_chunks?.map((chunk, i) => (
                      <blockquote
                        key={i}
                        className="text-[11px] text-white/80 border-l-2 border-emerald-500 bg-white/5 p-2.5 rounded-r"
                      >
                        {chunk}
                      </blockquote>
                    ))}
                  </div>
                </section>
              </>
            ) : (
              <div className="text-sm text-red-400">
                Debug data not available for this message.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
