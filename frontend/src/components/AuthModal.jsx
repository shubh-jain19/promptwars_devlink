import React, { useState } from "react";
import { X, Shield, KeyRound } from "lucide-react";
import { apiRequest, setToken } from "../api";

const DEMO_ACCOUNTS = [
  {
    label: "Citizen (Aarav Sharma)",
    email: "citizen@nivaran.gov.in",
    password: "Citizen@123",
    role: "citizen",
    badge: "bg-sky-100 text-sky-800",
  },
  {
    label: "Water Dept Nodal Officer",
    email: "water.officer@nivaran.gov.in",
    password: "Officer@123",
    role: "department",
    badge: "bg-amber-100 text-amber-800",
  },
  {
    label: "Sanitation Dept Nodal Officer",
    email: "sanitation.officer@nivaran.gov.in",
    password: "Officer@123",
    role: "department",
    badge: "bg-amber-100 text-amber-800",
  },
  {
    label: "Civic Admin Commissioner",
    email: "admin@nivaran.gov.in",
    password: "Admin@123",
    role: "admin",
    badge: "bg-indigo-100 text-indigo-800",
  },
];

export default function AuthModal({ isOpen, onClose, onAuthSuccess }) {
  const [mode, setMode] = useState("login"); // login | register
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!isOpen) return null;

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const endpoint = mode === "login" ? "/auth/login" : "/auth/register";
      const body =
        mode === "login"
          ? { email, password }
          : { email, password, full_name: fullName, phone };
      const res = await apiRequest(endpoint, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setToken(res.access_token);
      onAuthSuccess(res.user);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function quickLogin(acc) {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: acc.email, password: acc.password }),
      });
      setToken(res.access_token);
      onAuthSuccess(res.user);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Shield className="h-5 w-5 text-indigo-700" />
            <h2 className="text-base font-bold text-slate-900">
              {mode === "login" ? "Role-Based Portal Sign In" : "Citizen Registration"}
            </h2>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100">
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* One-Click Demo Role Switcher */}
        <div className="mb-5 rounded-xl border border-indigo-100 bg-indigo-50/50 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-indigo-900">
            <KeyRound className="h-3.5 w-3.5" />
            Quick Demo Role Login (Real JWT Auth)
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.email}
                type="button"
                disabled={loading}
                onClick={() => quickLogin(acc)}
                className="flex flex-col items-start rounded-lg border border-white bg-white p-2 text-left text-xs shadow-xs hover:border-indigo-300"
              >
                <span className="font-semibold text-slate-800">{acc.label}</span>
                <span className={`mt-1 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${acc.badge}`}>
                  {acc.role}
                </span>
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3">
          {mode === "register" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Full Name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  placeholder="Enter full name"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">Phone (Optional)</label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  placeholder="+91-..."
                />
              </div>
            </>
          )}
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="name@nivaran.gov.in"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Password</label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="••••••••"
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-indigo-700 py-2 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-50"
          >
            {loading ? "Authenticating..." : mode === "login" ? "Sign In" : "Create Citizen Account"}
          </button>
        </form>

        <div className="mt-4 text-center text-xs text-slate-500">
          {mode === "login" ? (
            <button onClick={() => setMode("register")} className="font-semibold text-indigo-700 hover:underline">
              New citizen? Register an account
            </button>
          ) : (
            <button onClick={() => setMode("login")} className="font-semibold text-indigo-700 hover:underline">
              Already have an account? Sign in
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
