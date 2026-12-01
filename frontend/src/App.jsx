import React, { useState, useEffect, lazy, Suspense } from "react";
import { TRANSLATIONS } from "./i18n";
import { apiRequest, getToken, setToken } from "./api";
import Navbar from "./components/Navbar";
import CitizenPortal from "./components/CitizenPortal";
import AuthModal from "./components/AuthModal";

const DepartmentPortal = lazy(() => import("./components/DepartmentPortal"));
const AdminPortal = lazy(() => import("./components/AdminPortal"));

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
  const visibleNotifications = user ? notifications : [];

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
    if (!user) return;
    let cancelled = false;
    apiRequest("/notifications")
      .then((res) => {
        if (!cancelled) setNotifications(res.items || []);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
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
    setNotifications([]);
    setShowNotifs(false);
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
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-indigo-700 focus:px-4 focus:py-2 focus:text-xs focus:font-bold focus:text-white focus:shadow-lg"
      >
        Skip to main content
      </a>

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
        notifications={visibleNotifications}
        showNotifs={showNotifs}
        setShowNotifs={setShowNotifs}
        onMarkRead={handleMarkRead}
      />

      <main id="main-content" tabIndex={-1} className="mx-auto max-w-7xl px-4 py-6 focus:outline-none">
        {bootError && (
          <div
            role="alert"
            className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800"
          >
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
          <Suspense
            fallback={
              <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
                Loading Department Portal...
              </div>
            }
          >
            <DepartmentPortal
              departments={meta.departments}
              wards={meta.wards}
              user={user}
              onRequireAuth={() => setAuthOpen(true)}
            />
          </Suspense>
        )}

        {activePortal === "admin" && (
          <Suspense
            fallback={
              <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
                Loading Admin Command Center...
              </div>
            }
          >
            <AdminPortal
              wards={meta.wards}
              categories={meta.categories}
              user={user}
              lowBandwidth={lowBandwidth}
              onRequireAuth={() => setAuthOpen(true)}
            />
          </Suspense>
        )}
      </main>

      <footer className="mt-10 border-t border-slate-200 bg-white px-4 py-4 text-center text-xs text-slate-600">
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
