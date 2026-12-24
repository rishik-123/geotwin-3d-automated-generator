import { FormEvent, useState } from "react";
import { ArrowLeft, Eye, EyeOff, Lock, MapPin } from "lucide-react";
import { apiClient, setStoredAuthToken } from "../api/client";
import type { AuthUser } from "../types/api";

interface AdminLoginProps {
  onSuccess: (user: AuthUser) => void;
  onBackToPublic: () => void;
}

/**
 * Clean, human-designed sign-in screen gating the /admin studio.
 */
export function AdminLogin({ onSuccess, onBackToPublic }: AdminLoginProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
