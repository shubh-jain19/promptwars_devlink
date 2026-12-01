import React from "react";
import {
  ShieldCheck,
  Wifi,
  WifiOff,
  Languages,
  Bell,
  LogOut,
  UserCheck,
  Zap,
} from "lucide-react";

export default function Navbar({
  t,
  lang,
  setLang,
  activePortal,
  setActivePortal,
  user,
  onOpenAuth,
  onLogout,
  lowBandwidth,
  setLowBandwidth,
  isOnline,
  notifications,
  showNotifs,
  setShowNotifs,
  onMarkRead,
}) {
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      {/* Top civic strip */}
      <div className="bg-slate-900 px-4 py-1.5 text-xs text-slate-200">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-medium tracking-wide">
            <span className="inline-flex h-2 w-2 rounded-full bg-emerald-400" />
            <span>{t.workflow}</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-amber-300 md:inline">
              {t.syntheticNotice}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-semibold ${
                isOnline ? "bg-emerald-900/60 text-emerald-300" : "bg-rose-900/70 text-rose-200"
              }`}
            >
              {isOnline ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {isOnline ? t.controls.online : t.controls.offline}
            </span>
          </div>
        </div>
      </div>

      {/* Main header */}
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-700 text-white shadow-sm">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-extrabold tracking-tight text-slate-900 leading-tight">
              {t.appName}
            </h1>
            <p className="text-xs text-slate-500">{t.appSubtitle}</p>
          </div>
        </div>

        {/* Portal Switcher */}
        <nav className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
          {["citizen", "department", "admin"].map((key) => {
            const active = activePortal === key;
            return (
              <button
                key={key}
                onClick={() => setActivePortal(key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "bg-indigo-700 text-white shadow-sm"
                    : "text-slate-600 hover:bg-white hover:text-slate-900"
                }`}
              >
                {t.portals[key]}
              </button>
            );
          })}
        </nav>

        {/* Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setLowBandwidth(!lowBandwidth)}
            title="Toggle Low-Bandwidth Compact Mode"
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
              lowBandwidth
                ? "border-amber-400 bg-amber-50 text-amber-800"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <Zap className="h-3.5 w-3.5" />
            {t.controls.lowBandwidth}
          </button>

          <button
            onClick={() => setLang(lang === "en" ? "hi" : "en")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Languages className="h-3.5 w-3.5 text-indigo-600" />
            {lang === "en" ? "हिन्दी" : "English"}
          </button>

          {user && (
            <div className="relative">
              <button
                onClick={() => setShowNotifs(!showNotifs)}
                className="relative inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Bell className="h-3.5 w-3.5" />
                {unreadCount > 0 && (
                  <span className="rounded-full bg-rose-600 px-1.5 py-0.2 text-[10px] font-bold text-white">
                    {unreadCount}
                  </span>
                )}
              </button>

              {showNotifs && (
                <div className="absolute right-0 mt-2 w-80 rounded-xl border border-slate-200 bg-white p-3 shadow-xl z-50">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      {t.controls.notifications}
                    </span>
                    <button
                      onClick={() => setShowNotifs(false)}
                      className="text-xs text-slate-400 hover:text-slate-600"
                    >
                      Close
                    </button>
                  </div>
                  <div className="max-h-64 space-y-2 overflow-y-auto">
                    {notifications.length === 0 ? (
                      <p className="text-xs text-slate-500">No alerts yet.</p>
                    ) : (
                      notifications.map((n) => (
                        <div
                          key={n.id}
                          onClick={() => onMarkRead(n.id)}
                          className={`cursor-pointer rounded-lg border p-2 text-xs ${
                            n.is_read
                              ? "border-slate-100 bg-slate-50 text-slate-500"
                              : "border-indigo-200 bg-indigo-50/70 text-slate-800"
                          }`}
                        >
                          <div className="font-semibold">{n.title}</div>
                          <div className="mt-0.5 text-[11px]">{n.message}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {user ? (
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1">
              <div className="text-right">
                <div className="text-xs font-semibold text-slate-800 max-w-[140px] truncate">
                  {user.full_name}
                </div>
                <div className="text-[10px] font-bold uppercase text-indigo-700">
                  {user.role}
                </div>
              </div>
              <button
                onClick={onOpenAuth}
                title="Switch Account"
                className="rounded p-1 text-slate-500 hover:bg-slate-200 hover:text-slate-800"
              >
                <UserCheck className="h-3.5 w-3.5" />
              </button>
              <button
                onClick={onLogout}
                title={t.controls.signOut}
                className="rounded p-1 text-slate-500 hover:bg-rose-100 hover:text-rose-700"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <button
              onClick={onOpenAuth}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-800"
            >
              <UserCheck className="h-3.5 w-3.5" />
              {t.controls.signIn}
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
