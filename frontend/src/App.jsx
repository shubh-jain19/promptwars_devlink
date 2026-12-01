import React, { useState, useEffect } from "react";
import { TRANSLATIONS } from "./i18n";
import { apiRequest, getToken, setToken } from "./api";
import Navbar from "./components/Navbar";
import CitizenPortal from "./components/CitizenPortal";
import DepartmentPortal from "./components/DepartmentPortal";
import AdminPortal from "./components/AdminPortal";
import AuthModal from "./components/AuthModal";

export default function App() {
  const [lang, setLang] = useState("en");
  const [activePortal, setActivePortal] = useState("citizen"); // citizen | department | admin
  const [lowBandwidth, setLowBandwidth] = useState(false);
  const [isOnline, setIsOnline] = useState(navigator.onLine);

  const [user, setUser] = useState(null);
  const [authOpen, setAuthOpen] = useState(false);
  const [meta, setMeta] = useState({ wards: [], departments: [], categories: [] });
  const [notifications, setNotifications] = useState([]);
  const [showNotifs, setShowNotifs] = useState(false);
  const [bootError, setBootError] = useState("");

  const t = TRANSLATIONS[lang] || TRANSLATIONS.en;

  useEffect(() => {
    const onOnline = () => setIsOnline(true);
    const onOffline = () => setIsOnline(false);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  useEffect(() => {
    async function bootstrap() {
      try {
        const m = await apiRequest("/meta");
        setMeta(m);
        if (getToken()) {
          try {
            const me = await apiRequest("/auth/me");
            setUser(me);
          } catch {
            setToken("");
          }
        }
      } catch (err) {
        setBootError(err.message);
      }
    }
    bootstrap();
  }, []);

  useEffect(() => {
    if (!user) {
      setNotifications([]);
      return;
    }
    apiRequest("/notifications")
      .then((res) => setNotifications(res.items || []))
      .catch(() => {});
  }, [user, activePortal]);

  function handleAuthSuccess(loggedInUser) {
    setUser(loggedInUser);
    if (loggedInUser.role === "admin") setActivePortal("admin");
    else if (loggedInUser.role === "department") setActivePortal("department");
    else setActivePortal("citizen");
  }

  function handleLogout() {
    setToken("");
    setUser(null);
    setActivePortal("citizen");
  }

  async function handleMarkRead(id) {
    try {
      await apiRequest(`/notifications/${id}/read`, { method: "PATCH" });
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    } catch {
      // ignore
    }
  }

  return (
    <div className={`min-h-screen bg-slate-50 ${lowBandwidth ? "low-bandwidth" : ""}`}>
      <Navbar
        t={t}
        lang={lang}
        setLang={setLang}
        activePortal={activePortal}
        setActivePortal={setActivePortal}
        user={user}
        onOpenAuth={() => setAuthOpen(true)}
        onLogout={handleLogout}
        lowBandwidth={lowBandwidth}
        setLowBandwidth={setLowBandwidth}
        isOnline={isOnline}
        notifications={notifications}
        showNotifs={showNotifs}
        setShowNotifs={setShowNotifs}
        onMarkRead={handleMarkRead}
      />

      <main className="mx-auto max-w-7xl px-4 py-6">
        {bootError && (
          <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
            Backend connection warning: {bootError}. Ensure Flask API is running on port 5000.
          </div>
        )}

        {activePortal === "citizen" && (
          <CitizenPortal
            t={t}
            lang={lang}
            wards={meta.wards}
            categories={meta.categories}
            user={user}
            isOnline={isOnline}
            onRequireAuth={() => setAuthOpen(true)}
          />
        )}

        {activePortal === "department" && (
          <DepartmentPortal
            departments={meta.departments}
            wards={meta.wards}
            user={user}
            onRequireAuth={() => setAuthOpen(true)}
          />
        )}

        {activePortal === "admin" && (
          <AdminPortal
            wards={meta.wards}
            categories={meta.categories}
            user={user}
            lowBandwidth={lowBandwidth}
            onRequireAuth={() => setAuthOpen(true)}
          />
        )}
      </main>

      <footer className="mt-10 border-t border-slate-200 bg-white px-4 py-4 text-center text-[11px] text-slate-500">
        {t.syntheticNotice}
      </footer>

      <AuthModal
        isOpen={authOpen}
        onClose={() => setAuthOpen(false)}
        onAuthSuccess={handleAuthSuccess}
      />
    </div>
  );
}
