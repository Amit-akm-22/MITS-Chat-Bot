"use client";

import { useState } from "react";
import { ThumbsUp, ThumbsDown, Star, CheckCircle2, XCircle, Loader2, Send, AlertTriangle } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";
import { getAuthHeaders } from "@/lib/chat-api";

interface FeedbackPanelProps {
  chatId: string;
  onClose?: () => void;
}

type FeedbackCategory = "good" | "excellent" | "wrong_info" | "incomplete" | null;
type FeedbackStage = "idle" | "rating" | "detail" | "submitting" | "done";

export function FeedbackPanel({ chatId, onClose }: FeedbackPanelProps) {
  const [stage, setStage] = useState<FeedbackStage>("idle");
  const [rating, setRating] = useState<number>(0);
  const [hoveredRating, setHoveredRating] = useState<number>(0);
  const [wasSolved, setWasSolved] = useState<boolean | null>(null);
  const [category, setCategory] = useState<FeedbackCategory>(null);
  const [feedbackText, setFeedbackText] = useState("");
  const [result, setResult] = useState<{ message: string; suggestions_enabled: boolean } | null>(null);

  const handleQuickFeedback = (isGood: boolean) => {
    if (isGood) {
      setRating(5);
      setWasSolved(true);
      setCategory("good");
    } else {
      setRating(1);
      setWasSolved(false);
    }
    setStage("rating");
  };

  const handleStarClick = (star: number) => {
    setRating(star);
    setStage("detail");
  };

  const handleSubmit = async () => {
    if (rating === 0) return;
    setStage("submitting");

    try {
      const res = await fetch(getApiUrl(`/chat/${chatId}/feedback`), {
        method: "POST",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        credentials: "include",
        body: JSON.stringify({
          rating,
          feedback_text: feedbackText || null,
          was_solved: wasSolved,
          category,
        }),
      });

      const data = await res.json();
      setResult(data);
      setStage("done");
    } catch (err) {
      setResult({ message: "Failed to submit feedback. Please try again.", suggestions_enabled: false });
      setStage("done");
    }
  };

  if (stage === "done") {
    return (
      <div className="mt-3 flex items-start gap-3 rounded-xl border border-white/10 bg-white/5 px-4 py-3 text-sm shadow-sm animate-in fade-in backdrop-blur-md">
        {result?.suggestions_enabled ? (
          <AlertTriangle className="w-4 h-4 text-amber-500 mt-0.5 shrink-0" />
        ) : (
          <CheckCircle2 className="w-4 h-4 text-emerald-500 mt-0.5 shrink-0" />
        )}
        <div>
          <p className="font-medium text-white/90">{result?.message}</p>
          {result?.suggestions_enabled && (
            <p className="text-white/60 mt-1 text-xs">
              You can try rephrasing your question, or check our{" "}
              <a href="/admin" className="text-blue-400 hover:text-blue-300 underline">knowledge base</a> directly.
            </p>
          )}
        </div>
      </div>
    );
  }

  if (stage === "idle") {
    return (
      <div className="mt-1 flex flex-wrap items-center gap-1.5 sm:gap-2">
        <span className="text-[11px] sm:text-xs text-white/50 mr-0.5 whitespace-nowrap">Was this helpful?</span>
        <button
          onClick={() => handleQuickFeedback(true)}
          title="Yes, helpful"
          className="flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-white/60 hover:bg-emerald-500/20 hover:text-emerald-400 border border-white/10 hover:border-emerald-500/50 transition-all whitespace-nowrap"
        >
          <ThumbsUp className="w-3.5 h-3.5" /> Yes
        </button>
        <button
          onClick={() => handleQuickFeedback(false)}
          title="No, not helpful"
          className="flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-white/60 hover:bg-red-500/20 hover:text-red-400 border border-white/10 hover:border-red-500/50 transition-all whitespace-nowrap"
        >
          <ThumbsDown className="w-3.5 h-3.5" /> No
        </button>
        <button
          onClick={() => setStage("rating")}
          className="ml-0.5 text-[11px] sm:text-xs text-white/50 hover:text-blue-400 underline transition-colors whitespace-nowrap"
        >
          Rate in detail
        </button>
      </div>
    );
  }

  if (stage === "rating") {
    return (
      <div className="mt-3 rounded-xl border border-white/10 bg-white/5 backdrop-blur-md p-4 shadow-sm space-y-4 animate-in slide-in-from-bottom-2">
        <p className="text-sm font-semibold text-white/90">Rate this answer</p>
        <div className="flex gap-1">
          {[1, 2, 3, 4, 5].map((star) => (
            <button
              key={star}
              onMouseEnter={() => setHoveredRating(star)}
              onMouseLeave={() => setHoveredRating(0)}
              onClick={() => handleStarClick(star)}
              className="transition-transform hover:scale-110"
            >
              <Star
                className={`w-7 h-7 transition-colors ${
                  star <= (hoveredRating || rating)
                    ? "fill-amber-400 text-amber-400"
                    : "text-white/20"
                }`}
              />
            </button>
          ))}
        </div>
        {rating > 0 && (
          <p className="text-xs text-white/60">
            {rating === 1 ? "Very poor — tell us more" :
             rating === 2 ? "Poor — what went wrong?" :
             rating === 3 ? "Average — could be better" :
             rating === 4 ? "Good answer!" :
             "Excellent! 🎉"}
          </p>
        )}
      </div>
    );
  }

  if (stage === "detail") {
    const isNegative = rating <= 2;
    return (
      <div className="mt-3 rounded-xl border border-white/10 bg-white/5 backdrop-blur-md p-4 shadow-sm space-y-4 animate-in slide-in-from-bottom-2">
        <div className="flex items-center justify-between">
          <p className="text-sm font-semibold text-white/90">
            {isNegative ? "Help us improve this answer" : "Thanks! Any additional feedback?"}
          </p>
          <div className="flex gap-0.5">
            {[1,2,3,4,5].map(s => (
              <Star key={s} className={`w-4 h-4 ${s <= rating ? "fill-amber-400 text-amber-400" : "text-white/20"}`} />
            ))}
          </div>
        </div>

        {/* Was it solved? */}
        <div className="space-y-2">
          <label className="text-xs font-semibold uppercase tracking-wider text-white/50">Did this resolve your question?</label>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setWasSolved(true)}
              className={`flex items-center gap-2 px-3 py-1.5 sm:py-2 rounded-lg text-xs sm:text-sm border transition-all font-medium ${
                wasSolved === true
                  ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-400"
                  : "border-white/10 text-white/60 hover:bg-white/10"
              }`}
            >
              <CheckCircle2 className="w-4 h-4" /> Yes, resolved
            </button>
            <button
              onClick={() => setWasSolved(false)}
              className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm border transition-all font-medium ${
                wasSolved === false
                  ? "bg-red-500/20 border-red-500/50 text-red-400"
                  : "border-white/10 text-white/60 hover:bg-white/10"
              }`}
            >
              <XCircle className="w-4 h-4" /> Still unsolved
            </button>
          </div>
        </div>

        {/* Category */}
        {isNegative && (
          <div className="space-y-2">
            <label className="text-xs font-semibold uppercase tracking-wider text-white/50">What was the issue?</label>
            <div className="flex flex-wrap gap-2">
              {[
                { key: "wrong_info", label: "Wrong information" },
                { key: "incomplete", label: "Incomplete answer" },
                { key: "off_topic", label: "Off-topic" },
                { key: "too_vague", label: "Too vague" },
              ].map((opt) => (
                <button
                  key={opt.key}
                  onClick={() => setCategory(opt.key as FeedbackCategory)}
                  className={`px-3 py-1.5 rounded-lg text-xs border font-medium transition-all ${
                    category === opt.key
                      ? "bg-red-500/20 border-red-500/50 text-red-400"
                      : "border-white/10 text-white/60 hover:bg-white/10"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Text */}
        <div className="space-y-1">
          <label className="text-xs font-semibold uppercase tracking-wider text-white/50">
            {isNegative ? "Describe the issue (optional)" : "Additional comments (optional)"}
          </label>
          <textarea
            value={feedbackText}
            onChange={(e) => setFeedbackText(e.target.value)}
            placeholder={isNegative ? "e.g. The placement package mentioned is outdated..." : "e.g. This was exactly what I needed!"}
            className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white/90 resize-none h-20 outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-400/50 transition-all placeholder-white/30"
          />
        </div>

        <div className="flex gap-3 justify-end">
          <button
            onClick={() => setStage("idle")}
            className="px-3 py-2 text-sm text-white/60 hover:text-white/90 transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={handleSubmit}
            className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 text-white text-sm font-medium px-4 py-2 rounded-lg transition-all shadow-sm disabled:opacity-60"
          >
            <Send className="w-4 h-4" />
            Submit Feedback
          </button>
        </div>
      </div>
    );
  }

  if (stage === "submitting") {
    return (
      <div className="mt-3 flex items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-4 py-3 text-sm text-white/60 shadow-sm backdrop-blur-md">
        <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
        Submitting your feedback...
      </div>
    );
  }

  return null;
}
