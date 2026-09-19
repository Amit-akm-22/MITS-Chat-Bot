"use client";

import { useState } from "react";
import { Play, RotateCcw } from "lucide-react";
import { ChatComponent } from "@/components/ChatComponent";

export function SandboxPanel() {
  const [key, setKey] = useState(0);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <Play className="w-6 h-6 text-indigo-500" />
            Test AI Sandbox
          </h2>
          <p className="text-slate-500 text-sm mt-1">Test your Golden Knowledge and prompt changes without leaving the admin panel.</p>
        </div>
        <button
          onClick={() => setKey(k => k + 1)}
          className="flex items-center gap-2 px-4 py-2 bg-white border border-slate-200 text-slate-600 rounded-lg hover:bg-slate-50 transition-colors text-sm font-medium shadow-sm"
        >
          <RotateCcw className="w-4 h-4" />
          Reset Sandbox
        </button>
      </div>

      <div className="bg-[#0A0A0B] rounded-2xl border-4 border-slate-800 shadow-2xl overflow-hidden h-[calc(100vh-14rem)] relative flex flex-col">
        <div className="absolute top-4 left-4 z-50 flex gap-2">
          <div className="w-3 h-3 rounded-full bg-red-500" />
          <div className="w-3 h-3 rounded-full bg-amber-500" />
          <div className="w-3 h-3 rounded-full bg-green-500" />
        </div>
        <div className="flex-1 overflow-hidden relative">
          <ChatComponent key={key} />
        </div>
      </div>
    </div>
  );
}
