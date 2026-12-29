import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { BookOpen, FlaskConical, LogOut, Menu, Plus, Settings, WifiOff, X } from "lucide-react";
import { api } from "./api.js";
import { ToastProvider } from "./components/Toast.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import ProjectsPage from "./pages/ProjectsPage.jsx";
import ProjectPage from "./pages/ProjectPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";

function useAuth() {
  const [user, setUser] = useState(undefined);
  useEffect(() => {
    let alive = true;
    api("/api/auth/me")
      .then((d) => alive && setUser(d.authenticated ? { id: d.id, username: d.username } : null))
      .catch(() => alive && setUser(null));
    const onUnauthorized = () => setUser(null);
    window.addEventListener("fw-unauthorized", onUnauthorized);
    return () => {
      alive = false;
      window.removeEventListener("fw-unauthorized", onUnauthorized);
    };
  }, []);
  return [user, setUser];
}

function Sidebar({ user, onLogout, open, onClose }) {
  const location = useLocation();
  const [projects, setProjects] = useState([]);

  const loadProjects = useCallback(() => {
    api("/api/projects")
      .then((d) => setProjects(d.projects || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadProjects();
  }, [location.pathname, loadProjects]);

  useEffect(() => {
    const handler = () => loadProjects();
    window.addEventListener("fw-projects-changed", handler);
    return () => window.removeEventListener("fw-projects-changed", handler);
  }, [loadProjects]);

  const activeProjectId = location.pathname.match(/^\/p\/([^/]+)/)?.[1];

  return (
    <>
      {open && <div className="sidebar-overlay" onClick={onClose} aria-hidden="true" />}
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <BookOpen size={21} />
          </span>
          <div className="brand-text">
            <strong>ForschungsWerk</strong>
            <span>Research Studio</span>
          </div>
          <button type="button" className="icon-btn sidebar-close" onClick={onClose} aria-label="Menü schließen">
            <X size={19} />
          </button>
        </div>

        <nav className="side-nav" aria-label="Hauptnavigation">
          <Link to="/" className={`side-link ${location.pathname === "/" ? "active" : ""}`} onClick={onClose}>
            <FlaskConical size={18} />
            <span>Projekte</span>
          </Link>
          <Link to="/settings" className={`side-link ${location.pathname === "/settings" ? "active" : ""}`} onClick={onClose}>
            <Settings size={18} />
            <span>Einstellungen</span>
          </Link>
        </nav>

        <div className="side-section">
          <div className="side-section-head">
            <span>Meine Projekte</span>
            <span className="side-count">{projects.length}</span>
          </div>
          <div className="side-projects">
            {projects.length === 0 && <div className="side-empty">Noch keine Projekte</div>}
            {projects.slice(0, 30).map((p) => (
              <Link
                key={p.id}
                to={`/p/${p.id}`}
                className={`side-project ${activeProjectId === p.id ? "active" : ""}`}
                onClick={onClose}
                title={p.name}
              >
                <span className="side-project-dot" />
                <span className="side-project-name">{p.name}</span>
              </Link>
            ))}
          </div>
        </div>

        <div className="sidebar-foot">
          <Link to="/" className="btn btn-sidebar-new" onClick={onClose}>
            <Plus size={17} /> Neues Projekt
          </Link>
          <div className="side-user">
            <span className="side-avatar">{(user?.username || "?").slice(0, 1).toUpperCase()}</span>
            <span className="side-user-name">{user?.username}</span>
            <button type="button" className="icon-btn side-logout" onClick={onLogout} title="Abmelden" aria-label="Abmelden">
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}

function Layout({ user, onLogout }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [location.pathname]);

  return (
    <div className="app-shell">
      <Sidebar user={user} onLogout={onLogout} open={menuOpen} onClose={() => setMenuOpen(false)} />
      <div className="main-shell">
        <header className="mobile-topbar">
          <button type="button" className="icon-btn" onClick={() => setMenuOpen(true)} aria-label="Menü öffnen">
            <Menu size={22} />
          </button>
          <span className="mobile-brand">
            <BookOpen size={17} /> ForschungsWerk
          </span>
          <span className="mobile-spacer" />
        </header>
        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function OfflineBanner() {
  const [offline, setOffline] = useState(typeof navigator !== "undefined" && navigator.onLine === false);
  useEffect(() => {
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  if (!offline) return null;
  return (
    <div className="offline-banner" role="status">
      <WifiOff size={16} /> Offline – ForschungsWerk benötigt den Server im Heimnetz.
    </div>
  );
}

function RequireAuth({ user, children }) {
  if (!user) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  const [user, setUser] = useAuth();
  const navigate = useNavigate();

  const logout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      /* egal */
    }
    setUser(null);
    navigate("/login", { replace: true });
  };

  if (user === undefined) {
    return (
      <div className="boot-screen">
        <div className="boot-mark">
          <BookOpen size={28} />
        </div>
        <p>ForschungsWerk wird geladen…</p>
      </div>
    );
  }

  return (
    <ToastProvider>
      <OfflineBanner />
      <Routes>
        <Route path="/login" element={user ? <Navigate to="/" replace /> : <LoginPage onLogin={setUser} />} />
        <Route
          element={
            <RequireAuth user={user}>
              <Layout user={user} onLogout={logout} />
            </RequireAuth>
          }
        >
          <Route path="/" element={<ProjectsPage />} />
          <Route path="/p/:projectId" element={<ProjectPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </ToastProvider>
  );
}
