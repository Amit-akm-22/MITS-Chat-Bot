"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import { createPortal } from "react-dom";
import {
  X, Sparkles, GraduationCap,
  CheckCircle2, AlertCircle, Loader2,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { getApiUrl } from "@/lib/api-config";
import { claimGuestConversations } from "@/lib/chat-api";

export interface StudentUser {
  email: string;
  name: string;
  picture?: string;
  role: string;
  is_mits_student?: boolean;
}

interface StudentAuthModalProps {
  isOpen: boolean;
  onClose: () => void;
  onLoginSuccess: (user: StudentUser, token: string) => void;
}

export function StudentAuthModal({ isOpen, onClose, onLoginSuccess }: StudentAuthModalProps) {
  const [mounted, setMounted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // gisReady: true once Google GSI has rendered its own button into the container
  const [gisReady, setGisReady] = useState(false);

  // This div is handed entirely to the Google SDK — React will never render
  // children into it, so innerHTML="" won't conflict with React's reconciler.
  const gisContainerRef = useRef<HTMLDivElement>(null);

  const googleClientId =
    process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ||
    "53214235700-h3jgcmjnuvhvj6ernpgpqh3qiu19rjnv.apps.googleusercontent.com";

  useEffect(() => {
    setMounted(true);
  }, []);

  // Handle Google GIS credential response
  const handleCredentialResponse = useCallback(
    async (response: { credential?: string }) => {
      if (!response.credential) return;
      setLoading(true);
      setError("");

      try {
        const res = await fetch(getApiUrl("/chat/auth/student/google"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ credential: response.credential }),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          throw new Error(errData.detail || "Student Google authentication failed");
        }

        const data = await res.json();
        localStorage.setItem("mits_student_token", data.token);
        localStorage.setItem("mits_student_user", JSON.stringify(data.user));
        await claimGuestConversations().catch(() => {});
        onLoginSuccess(data.user, data.token);
        onClose();
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Authentication failed";
        setError(msg);
      } finally {
        setLoading(false);
      }
    },
    [onLoginSuccess, onClose]
  );

  // Setup GIS button — only runs when modal opens and container is mounted
  useEffect(() => {
    if (!isOpen || typeof window === "undefined") return;

    const renderGis = () => {
      // @ts-expect-error window.google is injected by gsi script
      if (window.google?.accounts?.id && gisContainerRef.current) {
        try {
          // @ts-expect-error window.google is injected
          window.google.accounts.id.initialize({
            client_id: googleClientId,
            callback: handleCredentialResponse,
            auto_select: false,
            cancel_on_tap_outside: true,
          });

          // Safe: gisContainerRef has no React children — Google fully owns it
          gisContainerRef.current.innerHTML = "";
          const buttonWidth = String(Math.min(320, Math.max(220, window.innerWidth - 88)));
          // @ts-expect-error window.google is injected
          window.google.accounts.id.renderButton(gisContainerRef.current, {
            type: "standard",
            theme: "outline",
            size: "large",
            text: "continue_with",
            shape: "pill",
            logo_alignment: "left",
            width: buttonWidth,
          });
          setGisReady(true);
        } catch (e) {
          console.warn("Failed to render Google Sign-In button:", e);
        }
      }
    };

    // Small delay to allow gisContainerRef to attach after AnimatePresence enter
    const timer = setTimeout(() => {
      if (document.getElementById("google-gsi-client")) {
        renderGis();
      } else {
        const script = document.createElement("script");
        script.id = "google-gsi-client";
        script.src = "https://accounts.google.com/gsi/client";
        script.async = true;
        script.defer = true;
        script.onload = renderGis;
        document.body.appendChild(script);
      }
    }, 50);

    return () => clearTimeout(timer);
  }, [isOpen, googleClientId, handleCredentialResponse]);

  // Reset gisReady when modal closes so fallback shows next open
  useEffect(() => {
    if (!isOpen) setGisReady(false);
  }, [isOpen]);

  // Handle escape key
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!mounted) return null;

  const modal = (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          key="student-auth-backdrop"
          className="fixed inset-0 z-[9999] flex items-center justify-center p-3 sm:p-6 bg-black/80 backdrop-blur-md"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          onClick={onClose}
        >
          <motion.div
            className="relative w-full max-w-md max-h-[92dvh] bg-[#0c0d16] border border-white/10 rounded-2xl shadow-2xl overflow-hidden flex flex-col"
            initial={{ opacity: 0, scale: 0.95, y: 16 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 16 }}
            transition={{ duration: 0.2 }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Glow Top Accent */}
            <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-violet-600 via-indigo-500 to-purple-500" />

            {/* Header */}
            <div className="flex items-center justify-between px-4 sm:px-6 pt-5 pb-3 shrink-0">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-violet-600/20 border border-violet-500/30 flex items-center justify-center shadow-lg shadow-violet-950/40 shrink-0">
                  <GraduationCap className="w-5 h-5 text-violet-300" />
                </div>
                <div>
                  <h2 className="text-base sm:text-lg font-bold text-white tracking-tight">Student Sign In</h2>
                  <p className="text-xs text-white/50">MITS AI Assistant</p>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                className="w-8 h-8 rounded-lg flex items-center justify-center text-white/40 hover:text-white hover:bg-white/10 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Content Body */}
            <div className="px-4 sm:px-6 py-2 space-y-3.5 overflow-y-auto">
              {/* Main User Value Callout */}
              <div className="p-3.5 rounded-xl bg-violet-600/[0.08] border border-violet-500/20 text-xs text-white/80 leading-relaxed">
                <div className="font-semibold text-violet-300 flex items-center gap-1.5 mb-1 text-sm">
                  <Sparkles className="w-3.5 h-3.5" />
                  Why sign in with your student account?
                </div>
                <p className="text-white/70">
                  If you log in, your <strong className="text-white font-medium">chat history will be stored</strong> across sessions, and you get direct access to official <strong className="text-white font-medium">MITS platforms</strong> (IMS ERP, MOODLE, Exam Cell &amp; Placements).
                </p>
              </div>

              {/* Feature List */}
              <div className="space-y-2 py-1">
                <div className="flex items-start gap-2.5 text-xs text-white/75">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <span><strong>Save Chat History:</strong> Revisit past answers, course inquiries &amp; fee questions anytime.</span>
                </div>
                <div className="flex items-start gap-2.5 text-xs text-white/75">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <span><strong>MITS Platform Hub:</strong> Fast shortcuts to IMS attendance, Moodle LMS notes, and results.</span>
                </div>
                <div className="flex items-start gap-2.5 text-xs text-white/75">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <span><strong>MITS NbN Integration:</strong> Securely connect via OAuth 2.0 PKCE to check live No-Dues, NOC, and Bonafide application status.</span>
                </div>
                <div className="flex items-start gap-2.5 text-xs text-white/75">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <span><strong>Open to All Students:</strong> Sign in with personal Google (@gmail.com) or MITS email (@mitsgwalior.in).</span>
                </div>
              </div>

              {/* Error Message */}
              {error && (
                <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/25 flex items-center gap-2 text-xs text-rose-300">
                  <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                  <span>{error}</span>
                </div>
              )}

              {/* Google Sign-In Area */}
              <div className="pt-2 pb-1 flex flex-col items-center gap-3">
                {loading ? (
                  <div className="w-full py-3 flex items-center justify-center gap-2 rounded-full bg-white/10 border border-white/20 text-white text-sm">
                    <Loader2 className="w-4 h-4 animate-spin text-violet-400" />
                    <span>Authenticating student...</span>
                  </div>
                ) : (
                  <>
                    {/* React-owned fallback button — shown only when GIS hasn't rendered yet */}
                    {!gisReady && (
                      <button
                        type="button"
                        onClick={() => {
                          // @ts-expect-error window.google is injected
                          if (window.google?.accounts?.id) {
                            // @ts-expect-error window.google is injected
                            window.google.accounts.id.prompt();
                          }
                        }}
                        className="w-full max-w-[320px] py-2.5 px-4 rounded-full bg-white text-gray-900 font-semibold text-sm flex items-center justify-center gap-2.5 hover:bg-gray-100 transition-colors shadow-md"
                      >
                        <svg className="w-4 h-4" viewBox="0 0 24 24">
                          <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                          <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                          <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                          <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
                        </svg>
                        <span>Continue with Google</span>
                      </button>
                    )}

                    {/*
                      ⚠️ IMPORTANT: This div has NO React children.
                      It is fully owned by the Google Identity Services SDK.
                      React will never render into it, so innerHTML="" is safe.
                      suppressHydrationWarning prevents SSR mismatch warnings.
                    */}
                    <div
                      id="student-google-btn-container"
                      ref={gisContainerRef}
                      suppressHydrationWarning
                      className="w-full flex justify-center min-h-[44px]"
                    />
                  </>
                )}
              </div>

              {/* Guest Mode Assurance */}
              <div className="text-center pt-2 pb-4 border-t border-white/10">
                <button
                  type="button"
                  onClick={onClose}
                  className="text-xs text-white/50 hover:text-white underline underline-offset-4 transition-colors"
                >
                  No thanks, continue chatting as guest
                </button>
              </div>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );

  return createPortal(modal, document.body);
}
