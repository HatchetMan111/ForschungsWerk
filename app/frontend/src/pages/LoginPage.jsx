import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { BookOpen, Loader2, LockKeyhole } from "lucide-react";
import { api } from "../api.js";

export default function LoginPage({ onLogin }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const user = await api("/api/auth/login", { method: "POST", body: { username, password } });
      onLogin(user);
      navigate(location.state?.from || "/", { replace: true });
    } catch (err) {
      setError(err.message || "Anmeldung fehlgeschlagen.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-brand">
          <span className="login-mark">
            <BookOpen size={28} />
          </span>
          <div>
            <h1>ForschungsWerk</h1>
            <p>Dein Research Studio für Projekte, Quellen und belastbare Ergebnisse.</p>
          </div>
        </div>
        <form onSubmit={submit} className="form login-form">
          <label className="field">
            <span>Benutzername</span>
            <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </label>
          <label className="field">
            <span>Passwort</span>
            <input autoComplete="current-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoFocus />
          </label>
          {error && (
            <div className="notice notice-error" role="alert">
              <span>{error}</span>
            </div>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={busy || !password}>
            {busy ? <Loader2 size={18} className="spin" /> : <LockKeyhole size={18} />}
            {busy ? "Melde an…" : "Anmelden"}
          </button>
        </form>
        <p className="login-foot">Zugangsdaten stehen in der Installations-Zusammenfassung deines Proxmox-Installers.</p>
      </div>
    </div>
  );
}
