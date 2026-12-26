import { FormEvent, useEffect, useState } from "react";
import { ArrowLeft, Eye, EyeOff, Lock, MapPin } from "lucide-react";
import { apiClient, setStoredAuthToken } from "../api/client";
import type { AuthUser } from "../types/api";

interface AdminLoginProps {
  onSuccess: (user: AuthUser) => void;
  onBackToPublic: () => void;
  initialError?: string | null;
  onNavigateExternal?: (url: string) => void;
}

function MicrosoftLogo() {
  return (
    <svg
      aria-hidden="true"
      className="h-4 w-4 shrink-0"
      viewBox="0 0 21 21"
      fill="none"
    >
      <rect x="1" y="1" width="9" height="9" fill="#F25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
      <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
      <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
    </svg>
  );
}

/**
 * Clean, human-designed sign-in screen gating the /admin studio.
 */
export function AdminLogin({
  onSuccess,
  onBackToPublic,
  initialError = null,
  onNavigateExternal = (url) => window.location.assign(url),
}: AdminLoginProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [microsoftSsoUrl, setMicrosoftSsoUrl] = useState<string | null>(null);

  useEffect(() => {
    setError(initialError);
  }, [initialError]);

  useEffect(() => {
    let active = true;
    apiClient
      .getAuthProviders()
      .then((res) => {
        if (!active) return;
        if (
          res &&
          typeof res === "object" &&
          !Array.isArray(res) &&
          res.microsoft_sso_enabled === true &&
          typeof res.microsoft_login_url === "string" &&
          res.microsoft_login_url.length > 0
        ) {
          setMicrosoftSsoUrl(res.microsoft_login_url);
        } else {
          setMicrosoftSsoUrl(null);
        }
      })
      .catch(() => {
        if (active) setMicrosoftSsoUrl(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError("Please enter both your username and password.");
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.login({ username: username.trim(), password });
      setStoredAuthToken(res.access_token);
      onSuccess(res.user);
    } catch (err) {
      const raw = err instanceof Error ? err.message : "Sign-in failed";
      if (raw.includes("Invalid username or password") || raw.includes("401")) {
        setError("Incorrect username or password. Please try again.");
      } else {
        setError("Unable to reach the authentication server.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F6F7F9] flex flex-col justify-between px-4 py-8">
      <div className="mx-auto w-full max-w-md">
        <button
          type="button"
          onClick={onBackToPublic}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 transition"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to GeoTwin
        </button>
      </div>

      <main className="mx-auto w-full max-w-md my-auto py-8">
        <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-elevated">
          <div className="flex items-center gap-3 mb-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-teal-700 text-white">
              <MapPin className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-slate-900">
                GeoTwin Admin
              </h1>
              <p className="text-xs text-slate-500">
                Sign in to manage projects, uploads, and 3D builds
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label
                htmlFor="admin-username"
                className="block text-sm font-medium text-slate-700 mb-1.5"
              >
                Username
              </label>
              <input
                id="admin-username"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(e) => {
                  setUsername(e.target.value);
                  if (error) setError(null);
                }}
                disabled={loading}
                placeholder="admin"
                className="studio-input"
                autoFocus
              />
            </div>

            <div>
              <label
                htmlFor="admin-password"
                className="block text-sm font-medium text-slate-700 mb-1.5"
              >
                Password
              </label>
              <div className="relative">
                <input
                  id="admin-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (error) setError(null);
                  }}
                  disabled={loading}
                  placeholder="Enter your password"
                  className="studio-input pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-600"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="studio-btn-primary w-full py-2.5"
            >
              <Lock className="h-4 w-4" />
              {loading ? "Signing in..." : "Sign in to Studio"}
            </button>
          </form>

          {microsoftSsoUrl && (
            <div className="mt-5">
              <div className="relative flex items-center justify-center mb-4">
                <div className="w-full border-t border-slate-200" />
                <span className="absolute bg-white px-2.5 text-xs text-slate-400">
                  or continue with
                </span>
              </div>
              <button
                type="button"
                disabled={loading}
                onClick={() => onNavigateExternal(apiClient.getSsoLoginUrl(microsoftSsoUrl))}
                className="studio-btn-secondary w-full py-2.5"
              >
                <MicrosoftLogo />
                Sign in with Microsoft
              </button>
            </div>
          )}
        </div>

        <p className="mt-5 text-center text-xs text-slate-400">
          Protected workspace · Authorized administrators only
        </p>
      </main>

      <div className="text-center text-xs text-slate-400">
        GeoTwin 3D Spatial Platform
      </div>
    </div>
  );
}
