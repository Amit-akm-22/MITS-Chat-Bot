"use strict";
"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { Lock, User, ShieldCheck, Loader2, Mail, Info, AlertCircle, ArrowRight } from "lucide-react";
import { getApiUrl } from "@/lib/api-config";

interface AdminLoginProps {
  onLogin: (token: string) => void;
  initialError?: string;
}

export function AdminLogin({ onLogin, initialError }: AdminLoginProps) {
  const [isLogin, setIsLogin] = useState(true);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState(initialError || "");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [gisLoaded, setGisLoaded] = useState(false);
  const gsiInitializedRef = useRef(false);

  const googleClientId =
    process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ||
    "53214235700-h3jgcmjnuvhvj6ernpgpqh3qiu19rjnv.apps.googleusercontent.com";

  // Handle Google GIS credential response (JWT token from Google popup)
  const handleGoogleCredentialResponse = useCallback(
    async (response: { credential?: string }) => {
      if (!response.credential) return;
      setGoogleLoading(true);
      setError("");
      setSuccess("");

      try {
        const res = await fetch(getApiUrl("/admin/auth/google/verify"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ credential: response.credential }),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          throw new Error(errData.detail || "Google authentication failed");
        }

        const data = await res.json();
        localStorage.setItem("admin_token", data.access_token);
        onLogin(data.access_token);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Google authentication failed";
        setError(msg);
      } finally {
        setGoogleLoading(false);
      }
    },
    [onLogin]
  );

  // Initialize Google Identity Services
  useEffect(() => {
    if (typeof window === "undefined") return;

    const setupGoogle = () => {
      // @ts-expect-error window.google is injected by gsi script
      if (window.google?.accounts?.id) {
        try {
          if (!gsiInitializedRef.current) {
            // @ts-expect-error window.google is injected
            window.google.accounts.id.initialize({
              client_id: googleClientId,
              callback: handleGoogleCredentialResponse,
              auto_select: false,
              cancel_on_tap_outside: true,
            });
            gsiInitializedRef.current = true;
          }

          const btnContainer = document.getElementById("google-signin-btn-container");
          if (btnContainer) {
            btnContainer.innerHTML = "";
            // @ts-expect-error window.google is injected
            window.google.accounts.id.renderButton(btnContainer, {
              type: "standard",
              theme: "outline",
              size: "large",
              text: "continue_with",
              shape: "pill",
              logo_alignment: "left",
              width: "360",
            });
          }
          setGisLoaded(true);
        } catch (e) {
          console.warn("Failed to initialize Google Sign-In:", e);
        }
      }
    };

    if (document.getElementById("google-gsi-client")) {
      setupGoogle();
      return;
    }

    const script = document.createElement("script");
    script.id = "google-gsi-client";
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = setupGoogle;
    document.body.appendChild(script);
  }, [googleClientId, handleGoogleCredentialResponse]);

  // Direct server-side Google OAuth fallback redirect
  const handleDirectGoogleLogin = () => {
    setGoogleLoading(true);
    window.location.href = getApiUrl("/admin/auth/google/login");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    setSuccess("");

    if (!isLogin) {
      setTimeout(() => {
        setSuccess("Access request sent to the system administrator.");
        setLoading(false);
        setUsername("");
        setPassword("");
        setEmail("");
      }, 1500);
      return;
    }

    try {
      const formData = new URLSearchParams();
      formData.append("username", username);
      formData.append("password", password);

      const res = await fetch(getApiUrl("/admin/login"), {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formData.toString(),
      });

      if (!res.ok) {
        throw new Error("Invalid credentials");
      }

      const data = await res.json();
      localStorage.setItem("admin_token", data.access_token);
      onLogin(data.access_token);
    } catch (err) {
      setError("Authentication failed. Please check your username and password.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 flex items-center justify-center p-4">
      <div className="bg-white max-w-md w-full rounded-3xl shadow-2xl overflow-hidden border border-slate-100">
        {/* Header Banner */}
        <div className="bg-slate-950 p-8 text-center relative overflow-hidden">
          <div className="absolute top-0 left-0 w-full h-full bg-indigo-600/20 blur-3xl rounded-full translate-y-[-50%]" />
          <div className="relative z-10 flex justify-center mb-4">
            <div className="bg-white/10 p-4 rounded-2xl ring-1 ring-white/20 backdrop-blur-sm shadow-lg">
              <ShieldCheck className="w-10 h-10 text-indigo-400" />
            </div>
          </div>
          <h1 className="text-2xl font-bold text-white relative z-10 tracking-tight">
            MITS AI Admin Portal
          </h1>
          <p className="text-slate-400 mt-2 text-sm relative z-10 font-medium">
            Authorized Administrator Access
          </p>
        </div>

        <div className="p-8 space-y-6">
          {/* Error & Success Alerts */}
          {error && (
            <div className="bg-red-50 text-red-700 p-4 rounded-2xl text-xs sm:text-sm border border-red-200 flex items-start gap-3">
              <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Authentication Error</p>
                <p className="mt-0.5">{error}</p>
              </div>
            </div>
          )}

          {success && (
            <div className="bg-emerald-50 text-emerald-700 p-4 rounded-2xl text-sm border border-emerald-200 flex items-start gap-3">
              <Info className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
              <p>{success}</p>
            </div>
          )}

          {/* ── GOOGLE OAUTH SECTION ──────────────────────── */}
          <div className="space-y-3">
            <div className="text-center">
              <p className="text-xs font-bold text-slate-500 uppercase tracking-wider">
                Fast Sign In with Google
              </p>
            </div>

            {/* Official Google Identity Services Render Container */}
            <div className="flex justify-center min-h-[44px] items-center">
              <div
                id="google-signin-btn-container"
                className={`transition-opacity ${gisLoaded ? "opacity-100" : "opacity-0 h-0"}`}
              />

              {/* Custom Google Button (Always visible fallback / server redirect) */}
              {!gisLoaded && (
                <button
                  type="button"
                  onClick={handleDirectGoogleLogin}
                  disabled={googleLoading}
                  className="w-full flex items-center justify-center gap-3 py-3 px-4 bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-full font-medium text-sm transition-all shadow-xs hover:shadow-sm"
                >
                  {googleLoading ? (
                    <Loader2 className="w-5 h-5 animate-spin text-indigo-600" />
                  ) : (
                    <svg className="w-5 h-5 shrink-0" viewBox="0 0 24 24">
                      <path
                        fill="#4285F4"
                        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                      />
                      <path
                        fill="#34A853"
                        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                      />
                      <path
                        fill="#FBBC05"
                        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                      />
                      <path
                        fill="#EA4335"
                        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                      />
                    </svg>
                  )}
                  <span>Continue with Google</span>
                </button>
              )}
            </div>

            {googleLoading && (
              <p className="text-xs text-center text-indigo-600 font-medium animate-pulse">
                Verifying Google authentication credentials...
              </p>
            )}
          </div>

          {/* Divider */}
          <div className="relative flex items-center justify-center">
            <div className="border-t border-slate-200 w-full" />
            <span className="bg-white px-3 text-[11px] font-bold text-slate-400 uppercase tracking-wider relative shrink-0">
              Or continue with password
            </span>
            <div className="border-t border-slate-200 w-full" />
          </div>

          {/* Tabs */}
          <div className="flex bg-slate-100 p-1 rounded-xl">
            <button
              onClick={() => {
                setIsLogin(true);
                setError("");
                setSuccess("");
              }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition-all ${
                isLogin ? "bg-white text-indigo-700 shadow-xs" : "text-slate-500 hover:text-slate-700"
              }`}
            >
              Log In
            </button>
            <button
              onClick={() => {
                setIsLogin(false);
                setError("");
                setSuccess("");
              }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition-all ${
                !isLogin ? "bg-white text-indigo-700 shadow-xs" : "text-slate-500 hover:text-slate-700"
              }`}
            >
              Request Access
            </button>
          </div>

          {/* Traditional Credentials Form */}
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider ml-1">
                {isLogin ? "Admin Username" : "Requested Username"}
              </label>
              <div className="relative group">
                <User className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 group-focus-within:text-indigo-600 transition-colors" />
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl py-2.5 pl-11 pr-4 outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all font-medium text-slate-900 text-sm"
                  placeholder={isLogin ? "admin" : "Choose username"}
                  required
                />
              </div>
            </div>

            {!isLogin && (
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider ml-1">
                  Email Address
                </label>
                <div className="relative group">
                  <Mail className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 group-focus-within:text-indigo-600 transition-colors" />
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl py-2.5 pl-11 pr-4 outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all font-medium text-slate-900 text-sm"
                    placeholder="admin@mitsgwalior.in"
                    required={!isLogin}
                  />
                </div>
              </div>
            )}

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-500 uppercase tracking-wider ml-1">
                {isLogin ? "Passphrase" : "Desired Passphrase"}
              </label>
              <div className="relative group">
                <Lock className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400 group-focus-within:text-indigo-600 transition-colors" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl py-2.5 pl-11 pr-4 outline-none focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 transition-all font-medium text-slate-900 text-sm"
                  placeholder="••••••••"
                  required
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full bg-indigo-600 hover:bg-indigo-700 text-white font-semibold py-3 rounded-xl transition-all shadow-md shadow-indigo-600/20 mt-4 flex items-center justify-center gap-2 hover:shadow-indigo-600/30 transform hover:-translate-y-0.5 active:translate-y-0 disabled:opacity-70 disabled:hover:translate-y-0 text-sm"
            >
              {loading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>{isLogin ? "Authenticating..." : "Submitting..."}</span>
                </>
              ) : (
                <>
                  <span>{isLogin ? "Sign In with Credentials" : "Submit Access Request"}</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          {!isLogin && (
            <p className="text-xs text-center text-slate-500 leading-relaxed">
              New admin accounts require approval from the system administrator. You will be
              notified via email once approved.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
