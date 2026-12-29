import { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  CheckCircle2,
  Coins,
  Database,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  LockKeyhole,
  Save,
  Server,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../api.js";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import ModelChooser from "../components/ModelChooser.jsx";
import { useToast } from "../components/Toast.jsx";
import { invalidateModels, loadModels } from "../models.js";
import { formatCost, formatTokens, thinkingLabel } from "../utils.js";

const THINKING_LEVELS = ["off", "minimal", "low", "medium", "high", "xhigh", "max"];

function KeyInfo({ status }) {
  if (!status?.configured) return null;
  if (status.error) {
    return (
      <div className="notice notice-warn">
        <span>Key gespeichert, aber Prüfung fehlgeschlagen: {status.error}</span>
      </div>
    );
  }
  const info = status.key_info || {};
  return (
    <div className="key-info">
      <div className="key-info-item">
        <span className="key-info-label">Status</span>
        <span className="badge badge-green"><CheckCircle2 size={12} /> Aktiv</span>
      </div>
      {info.label && (
        <div className="key-info-item">
          <span className="key-info-label">Label</span>
          <span>{info.label}</span>
        </div>
      )}
      {info.usage !== null && info.usage !== undefined && (
        <div className="key-info-item">
          <span className="key-info-label">Verbrauch</span>
          <span>{formatCost(info.usage)}</span>
        </div>
      )}
      {info.limit !== null && info.limit !== undefined && (
        <div className="key-info-item">
          <span className="key-info-label">Limit</span>
          <span>{formatCost(info.limit)} {info.limit_remaining !== null && info.limit_remaining !== undefined ? `(noch ${formatCost(info.limit_remaining)})` : ""}</span>
        </div>
      )}
      {info.is_free_tier && <span className="badge badge-gold">Free Tier</span>}
    </div>
  );
}

export default function SettingsPage() {
  const toast = useToast();
  const [settings, setSettings] = useState(null);
  const [keyStatus, setKeyStatus] = useState(null);
  const [models, setModels] = useState([]);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [keyInput, setKeyInput] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [keyBusy, setKeyBusy] = useState(false);
  const [keyError, setKeyError] = useState("");
  const [testing, setTesting] = useState(false);
  const [confirmRemoveKey, setConfirmRemoveKey] = useState(false);

  const [defaultModel, setDefaultModel] = useState("");
  const [defaultThinking, setDefaultThinking] = useState("medium");
  const [savingGeneral, setSavingGeneral] = useState(false);

  const [openalex, setOpenalex] = useState("");
  const [semantic, setSemantic] = useState("");
  const [crossref, setCrossref] = useState("");
  const [savingKeys, setSavingKeys] = useState(false);

  const [pwCurrent, setPwCurrent] = useState("");
  const [pwNew, setPwNew] = useState("");
  const [pwConfirm, setPwConfirm] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState("");

  const loadModelsList = useCallback(async (force = false) => {
    setModelsLoading(true);
    try {
      const ms = await loadModels(force);
      setModels(ms);
    } catch {
      setModels([]);
    } finally {
      setModelsLoading(false);
    }
  }, []);

  const loadSettings = useCallback(async () => {
    try {
      const [s, ks] = await Promise.all([api("/api/settings"), api("/api/settings/openrouter").catch(() => null)]);
      setSettings(s);
      setKeyStatus(ks);
      setDefaultModel(s.default_model || "");
      setDefaultThinking(s.default_thinking || "medium");
      setCrossref(s.crossref_mailto || "");
      if (s.openrouter_configured) loadModelsList();
    } catch (err) {
      toast(err.message, "error");
    }
  }, [loadModelsList, toast]);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  const saveKey = async (e) => {
    e?.preventDefault();
    if (!keyInput.trim() || keyBusy) return;
    setKeyBusy(true);
    setKeyError("");
    try {
      await api("/api/settings", { method: "PUT", body: { openrouter_api_key: keyInput.trim() } });
      setKeyInput("");
      invalidateModels();
      toast("OpenRouter-Key gespeichert und geprüft.", "success");
      await loadSettings();
      await loadModelsList(true);
    } catch (err) {
      setKeyError(err.message || "Key konnte nicht gespeichert werden.");
    } finally {
      setKeyBusy(false);
    }
  };

  const testKey = async () => {
    setTesting(true);
    setKeyError("");
    try {
      const res = await api("/api/settings/openrouter/test", { method: "POST", body: { api_key: keyInput.trim() || undefined } });
      setKeyStatus({ configured: Boolean(settings?.openrouter_configured) || Boolean(keyInput.trim()), key_info: res.key_info });
      toast("Verbindung zu OpenRouter funktioniert.", "success");
    } catch (err) {
      setKeyError(err.message || "Test fehlgeschlagen.");
    } finally {
      setTesting(false);
    }
  };

  const removeKey = async () => {
    try {
      await api("/api/settings", { method: "PUT", body: { openrouter_api_key: "" } });
      setConfirmRemoveKey(false);
      invalidateModels();
      toast("OpenRouter-Key entfernt.", "success");
      await loadSettings();
    } catch (err) {
      toast(err.message, "error");
    }
  };

  const saveGeneral = async (patch) => {
    setSavingGeneral(true);
    try {
      const body = patch || { default_model: defaultModel, default_thinking: defaultThinking };
      const updated = await api("/api/settings", { method: "PUT", body });
      setSettings(updated);
      setDefaultModel(updated.default_model || "");
      setDefaultThinking(updated.default_thinking || "medium");
      toast("Einstellungen gespeichert.", "success");
      if (body.default_model !== undefined) loadModelsList();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setSavingGeneral(false);
    }
  };

  const saveOptionalKeys = async () => {
    setSavingKeys(true);
    try {
      const body = {};
      if (openalex.trim()) body.openalex_api_key = openalex.trim();
      if (semantic.trim()) body.semantic_scholar_api_key = semantic.trim();
      body.crossref_mailto = crossref.trim();
      const updated = await api("/api/settings", { method: "PUT", body });
      setSettings(updated);
      setOpenalex("");
      setSemantic("");
      toast("Quellen-Einstellungen gespeichert.", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setSavingKeys(false);
    }
  };

  const clearOptional = async (field) => {
    try {
      const updated = await api("/api/settings", { method: "PUT", body: { [field]: "" } });
      setSettings(updated);
      toast("Eintrag entfernt.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  };

  const changePassword = async (e) => {
    e?.preventDefault();
    setPwError("");
    if (pwNew.length < 8) {
      setPwError("Neues Passwort muss mindestens 8 Zeichen lang sein.");
      return;
    }
    if (pwNew !== pwConfirm) {
      setPwError("Die neuen Passwörter stimmen nicht überein.");
      return;
    }
    setPwBusy(true);
    try {
      await api("/api/auth/password", { method: "POST", body: { current_password: pwCurrent, new_password: pwNew } });
      setPwCurrent("");
      setPwNew("");
      setPwConfirm("");
      toast("Passwort geändert.", "success");
    } catch (err) {
      setPwError(err.message || "Passwort konnte nicht geändert werden.");
    } finally {
      setPwBusy(false);
    }
  };

  if (!settings) {
    return (
      <div className="page">
        <div className="loading-row"><Loader2 className="spin" size={20} /> Einstellungen werden geladen…</div>
      </div>
    );
  }

  return (
    <div className="page settings-page">
      <header className="page-head">
        <div>
          <h1>Einstellungen</h1>
          <p className="page-sub">OpenRouter als Gehirn, Modellwahl und optionale Quellen-Keys für bessere Rate-Limits.</p>
        </div>
      </header>

      <div className="settings-grid">
        <section className="panel-card settings-card">
          <div className="panel-head">
            <span className="panel-icon"><KeyRound size={19} /></span>
            <div>
              <h2>OpenRouter</h2>
              <p>Ein Key für alle Modelle. Er wird nur Server-seitig gespeichert und nie vollständig ans Frontend zurückgegeben.</p>
            </div>
          </div>
          {settings.openrouter_configured ? (
            <div className="key-status-row">
              <span className="key-masked"><LockKeyhole size={15} /> Gespeicherter Key: <code>{settings.openrouter_api_key_masked}</code></span>
              <button type="button" className="btn btn-small btn-danger-soft" onClick={() => setConfirmRemoveKey(true)}>
                <Trash2 size={14} /> Entfernen
              </button>
            </div>
          ) : (
            <div className="notice notice-warn">
              <span>Noch kein OpenRouter-Key hinterlegt. Ohne Key können keine Recherchen laufen.</span>
            </div>
          )}
          <KeyInfo status={keyStatus} />

          <form onSubmit={saveKey} className="form key-form">
            <label className="field">
              <span>{settings.openrouter_configured ? "Neuen Key setzen (optional)" : "OpenRouter-API-Key"}</span>
              <div className="input-with-btn">
                <input
                  type={showKey ? "text" : "password"}
                  value={keyInput}
                  onChange={(e) => setKeyInput(e.target.value)}
                  placeholder="sk-or-v1-…"
                  autoComplete="off"
                  spellCheck={false}
                />
                <button type="button" className="icon-btn" onClick={() => setShowKey((v) => !v)} title={showKey ? "Verbergen" : "Anzeigen"} aria-label="Key anzeigen oder verbergen">
                  {showKey ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </label>
            <p className="field-hint">
              Key erstellen auf <a href="https://openrouter.ai/keys" target="_blank" rel="noreferrer noopener">openrouter.ai/keys <ExternalLink size={12} /></a>. Der Key wird vor dem Speichern live geprüft.
            </p>
            {keyError && <div className="notice notice-error" role="alert"><span>{keyError}</span></div>}
            <div className="btn-row">
              <button type="submit" className="btn btn-primary" disabled={!keyInput.trim() || keyBusy}>
                {keyBusy ? <Loader2 size={17} className="spin" /> : <Save size={17} />} Key speichern
              </button>
              <button type="button" className="btn btn-ghost" onClick={testKey} disabled={testing || (!keyInput.trim() && !settings.openrouter_configured)}>
                {testing ? <Loader2 size={17} className="spin" /> : <CheckCircle2 size={17} />} Verbindung testen
              </button>
            </div>
          </form>
        </section>

        <section className="panel-card settings-card">
          <div className="panel-head">
            <span className="panel-icon"><Sparkles size={19} /></span>
            <div>
              <h2>Standardmodell</h2>
              <p>Gilt für neue Threads. Pro Thread kannst du jederzeit ein anderes Modell wählen. Alle OpenRouter-Modelle sind freigeschaltet.</p>
            </div>
          </div>
          <div className="field">
            <span>Modell</span>
            <ModelChooser
              value={defaultModel}
              onChange={(m) => {
                setDefaultModel(m);
                saveGeneral({ default_model: m });
              }}
              models={models}
              loading={modelsLoading}
              label="Modell wählen"
            />
          </div>
          {models.length > 0 && (
            <p className="field-hint">
              {models.length} Chat-Modelle von OpenRouter geladen, davon {models.filter((m) => m.recommended).length} empfohlen.
              {!settings.openrouter_configured && " Modelle werden ohne Key angezeigt; zum Ausführen ist ein Key nötig."}
            </p>
          )}
          <div className="field">
            <span>Denkaufwand (Standard)</span>
            <select className="select" value={defaultThinking} onChange={(e) => { setDefaultThinking(e.target.value); saveGeneral({ default_thinking: e.target.value }); }}>
              {THINKING_LEVELS.map((lvl) => (
                <option key={lvl} value={lvl}>{thinkingLabel(lvl)}</option>
              ))}
            </select>
          </div>
          {savingGeneral && <div className="saving-note"><Loader2 size={14} className="spin" /> Speichert…</div>}
        </section>

        <section className="panel-card settings-card">
          <div className="panel-head">
            <span className="panel-icon"><Database size={19} /></span>
            <div>
              <h2>Quellen-Keys <em>(optional)</em></h2>
              <p>Kostenlose Keys erhöhen die Rate-Limits für Paper-Datenbanken. Ohne sie nutzt Feynman den geteilten anonymen Pool.</p>
            </div>
          </div>
          <div className="form">
            <label className="field">
              <span>OpenAlex API-Key {settings.openalex_configured && <em>· gesetzt ({settings.openalex_api_key_masked})</em>}</span>
              <div className="input-with-btn">
                <input type="password" value={openalex} onChange={(e) => setOpenalex(e.target.value)} placeholder={settings.openalex_configured ? "Neuen Key setzen…" : "openalex.org/settings/api"} autoComplete="off" />
                {settings.openalex_configured && (
                  <button type="button" className="btn btn-small btn-ghost" onClick={() => clearOptional("openalex_api_key")}>Entfernen</button>
                )}
              </div>
            </label>
            <label className="field">
              <span>Semantic Scholar API-Key {settings.semantic_scholar_configured && <em>· gesetzt ({settings.semantic_scholar_api_key_masked})</em>}</span>
              <div className="input-with-btn">
                <input type="password" value={semantic} onChange={(e) => setSemantic(e.target.value)} placeholder={settings.semantic_scholar_configured ? "Neuen Key setzen…" : "semanticscholar.org/product/api"} autoComplete="off" />
                {settings.semantic_scholar_configured && (
                  <button type="button" className="btn btn-small btn-ghost" onClick={() => clearOptional("semantic_scholar_api_key")}>Entfernen</button>
                )}
              </div>
            </label>
            <label className="field">
              <span>Crossref E-Mail <em>(für den schnelleren Polite Pool)</em></span>
              <input type="email" value={crossref} onChange={(e) => setCrossref(e.target.value)} placeholder="du@example.org" autoComplete="email" />
            </label>
            <div className="btn-row">
              <button type="button" className="btn btn-primary" onClick={saveOptionalKeys} disabled={savingKeys}>
                {savingKeys ? <Loader2 size={17} className="spin" /> : <Save size={17} />} Speichern
              </button>
            </div>
          </div>
        </section>

        <section className="panel-card settings-card">
          <div className="panel-head">
            <span className="panel-icon"><LockKeyhole size={19} /></span>
            <div>
              <h2>Passwort ändern</h2>
              <p>Für das Admin-Konto <code>admin</code>. Nach der Änderung bleibst du angemeldet, andere Sitzungen werden beendet.</p>
            </div>
          </div>
          <form onSubmit={changePassword} className="form">
            <label className="field">
              <span>Aktuelles Passwort</span>
              <input type="password" value={pwCurrent} onChange={(e) => setPwCurrent(e.target.value)} autoComplete="current-password" required />
            </label>
            <div className="form-row">
              <label className="field">
                <span>Neues Passwort</span>
                <input type="password" value={pwNew} onChange={(e) => setPwNew(e.target.value)} autoComplete="new-password" minLength={8} required />
              </label>
              <label className="field">
                <span>Neues Passwort wiederholen</span>
                <input type="password" value={pwConfirm} onChange={(e) => setPwConfirm(e.target.value)} autoComplete="new-password" minLength={8} required />
              </label>
            </div>
            {pwError && <div className="notice notice-error" role="alert"><span>{pwError}</span></div>}
            <div className="btn-row">
              <button type="submit" className="btn btn-primary" disabled={pwBusy || !pwCurrent || !pwNew}>
                {pwBusy ? <Loader2 size={17} className="spin" /> : <LockKeyhole size={17} />} Passwort ändern
              </button>
            </div>
          </form>
        </section>

        <section className="panel-card settings-card system-card">
          <div className="panel-head">
            <span className="panel-icon"><Server size={19} /></span>
            <div>
              <h2>System</h2>
              <p>Versionen und Laufzeit der Installation.</p>
            </div>
          </div>
          <dl className="system-list">
            <div><dt>ForschungsWerk</dt><dd>v{settings.app_version}</dd></div>
            <div><dt>Feynman / Pi</dt><dd>{settings.feynman_version || "nicht gefunden"}</dd></div>
            <div><dt>Status</dt><dd>{settings.openrouter_configured && settings.default_model ? <span className="badge badge-green">Bereit</span> : <span className="badge badge-gold">Einrichtung nötig</span>}</dd></div>
            <div><dt>Kosten gesamt</dt><dd><Coins size={13} /> siehe Projekte</dd></div>
          </dl>
        </section>
      </div>

      {confirmRemoveKey && (
        <ConfirmDialog
          title="OpenRouter-Key entfernen?"
          message="Ohne Key können keine neuen Recherchen gestartet werden. Bestehende Projekte und Artefakte bleiben erhalten."
          confirmLabel="Key entfernen"
          danger
          onCancel={() => setConfirmRemoveKey(false)}
          onConfirm={removeKey}
        />
      )}
    </div>
  );
}
