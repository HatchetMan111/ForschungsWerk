import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowDown,
  Brain,
  ChevronDown,
  Clock,
  Coins,
  Database,
  FileText,
  FlaskRound,
  GitCompare,
  Library,
  Loader2,
  MessageSquareText,
  Microscope,
  Paperclip,
  Pencil,
  PenLine,
  Plus,
  Repeat2,
  Send,
  Settings,
  ShieldCheck,
  Sparkles,
  Square,
  Telescope,
  Trash2,
  Wrench,
} from "lucide-react";
import { api, threadEventsUrl, uploadFile } from "../api.js";
import { loadModels } from "../models.js";
import ConfirmDialog from "./ConfirmDialog.jsx";
import Markdown from "./Markdown.jsx";
import Modal from "./Modal.jsx";
import ModelChooser from "./ModelChooser.jsx";
import WorkflowModal from "./WorkflowModal.jsx";
import { useToast } from "./Toast.jsx";
import { classNames, cleanToolName, formatCost, formatRelative, formatTokens, modelLabel, statusLabel, thinkingLabel, toolSummary } from "../utils.js";

const WORKFLOWS = [
  { id: "deepresearch", command: "/deepresearch", label: "Deep Research", description: "Geplante, quellenreiche Untersuchung mit parallelen Researcher-Agenten und Zitatprüfung.", placeholder: "Thema oder Forschungsfrage, z. B. mechanistische Interpretierbarkeit in LLMs", needs_confirmation: false },
  { id: "lit", command: "/lit", label: "Literaturreview", description: "Literaturüberblick mit Konsens, Widersprüchen und offenen Fragen.", placeholder: "Thema, Labor, PI oder Autor, z. B. RLHF-Alternativen", needs_confirmation: false },
  { id: "summarize", command: "/summarize", label: "Zusammenfassen", description: "Zusammenfassung eines Papers, Repos, PDFs oder einer URL.", placeholder: "arXiv-ID, URL oder Datei im Projekt (z. B. uploads/paper.pdf)", needs_confirmation: false },
  { id: "review", command: "/review", label: "Review", description: "Kritik mit Schweregraden und konkretem Überarbeitungsplan.", placeholder: "Paper, Entwurf, arXiv-ID oder Datei im Projekt", needs_confirmation: false },
  { id: "audit", command: "/audit", label: "Code-Audit", description: "Behauptungen eines Papers gegen den öffentlichen Code prüfen.", placeholder: "arXiv-ID, Paper-URL oder Repo", needs_confirmation: false },
  { id: "compare", command: "/compare", label: "Quellenvergleich", description: "Vergleichsmatrix mehrerer Quellen zu einem Thema.", placeholder: "Thema oder zu vergleichende Quellen", needs_confirmation: false },
  { id: "draft", command: "/draft", label: "Paper-Draft", description: "Paper-artiger Entwurf aus vorhandenen Rechercheergebnissen.", placeholder: "Thema oder Fragestellung des Drafts", needs_confirmation: false },
  { id: "recipe", command: "/recipe", label: "ML-Rezept", description: "Rangfolge umsetzbarer Trainingsrezepte mit Datensätzen und Code.", placeholder: "Aufgabe, z. B. kleines Modell für Mathe-Reasoning finetunen", needs_confirmation: false },
  { id: "replicate", command: "/replicate", label: "Replikation", description: "Replikationsplan für ein Paper, einen Claim oder Benchmark.", placeholder: "Paper, Claim oder Benchmark", needs_confirmation: true, note: "Feynman fragt vor der Ausführung nach Bestätigung und Umgebung." },
  { id: "autoresearch", command: "/autoresearch", label: "Autoresearch", description: "Begrenzte Experiment-Schleife gegen einen Benchmark.", placeholder: "Idee oder Hypothese", needs_confirmation: true, note: "Feynman fragt vor dem Start der Experiment-Schleife nach Bestätigung." },
];

const WF_ICON = {
  deepresearch: Telescope,
  lit: Library,
  summarize: FileText,
  review: MessageSquareText,
  audit: ShieldCheck,
  compare: GitCompare,
  draft: PenLine,
  recipe: FlaskRound,
  replicate: Repeat2,
  autoresearch: Microscope,
};

const THINKING_OPTIONS = ["off", "minimal", "low", "medium", "high", "xhigh", "max"];

function mergeMessage(list, incoming) {
  const idx = list.findIndex((m) => m.id === incoming.id);
  if (idx === -1) return [...list, incoming];
  const copy = list.slice();
  copy[idx] = { ...list[idx], ...incoming };
  return copy;
}

function mergeToolCall(message, incoming) {
  const calls = message.tool_calls || [];
  const idx = calls.findIndex((c) => c.call_id === incoming.call_id);
  if (idx === -1) return { ...message, tool_calls: [...calls, incoming] };
  const copy = calls.slice();
  copy[idx] = { ...calls[idx], ...incoming };
  return { ...message, tool_calls: copy };
}

function applyEvent(detail, ev) {
  if (!detail) return detail;
  switch (ev.type) {
    case "user_message": {
      const msg = { ...ev.message, tool_calls: ev.message?.tool_calls || [] };
      if (detail.messages.some((m) => m.id === msg.id)) return detail;
      return { ...detail, messages: [...detail.messages, msg] };
    }
    case "assistant_start": {
      if (detail.messages.some((m) => m.id === ev.message_id)) return detail;
      return {
        ...detail,
        messages: [
          ...detail.messages,
          {
            id: ev.message_id,
            role: "assistant",
            run_id: ev.run_id,
            content: "",
            thinking: "",
            status: "streaming",
            tool_calls: [],
            created_at: new Date().toISOString(),
          },
        ],
      };
    }
    case "message_delta":
      return {
        ...detail,
        messages: detail.messages.map((m) =>
          m.id === ev.message_id ? { ...m, content: (m.content || "") + (ev.delta || ""), status: m.status === "streaming" ? "streaming" : m.status } : m
        ),
      };
    case "thinking_delta":
      return {
        ...detail,
        messages: detail.messages.map((m) => (m.id === ev.message_id ? { ...m, thinking: (m.thinking || "") + (ev.delta || "") } : m)),
      };
    case "message_final": {
      const existing = detail.messages.find((m) => m.id === ev.message.id);
      const merged = {
        ...(existing || {}),
        ...ev.message,
        tool_calls: existing?.tool_calls || ev.message.tool_calls || [],
      };
      return { ...detail, messages: mergeMessage(detail.messages, merged) };
    }
    case "tool_start": {
      const call = {
        id: ev.id,
        call_id: ev.call_id,
        run_id: ev.run_id,
        message_id: ev.message_id,
        name: ev.name,
        args: ev.args,
        status: "running",
        result_text: "",
        is_error: 0,
        started_at: ev.started_at,
      };
      let messages = detail.messages;
      let target = messages.find((m) => m.id === ev.message_id);
      if (!target) {
        const assistants = messages.filter((m) => m.role === "assistant");
        target = assistants[assistants.length - 1];
      }
      if (target) {
        messages = messages.map((m) => (m.id === target.id ? mergeToolCall(m, call) : m));
      }
      return { ...detail, messages };
    }
    case "tool_update":
      return {
        ...detail,
        messages: detail.messages.map((m) =>
          (m.tool_calls || []).some((c) => c.call_id === ev.call_id)
            ? { ...m, tool_calls: m.tool_calls.map((c) => (c.call_id === ev.call_id ? { ...c, partial: ev.output } : c)) }
            : m
        ),
      };
    case "tool_end":
      return {
        ...detail,
        messages: detail.messages.map((m) =>
          (m.tool_calls || []).some((c) => c.call_id === ev.call_id)
            ? {
                ...m,
                tool_calls: m.tool_calls.map((c) =>
                  c.call_id === ev.call_id ? { ...c, status: ev.status, is_error: ev.is_error ? 1 : 0, result_text: ev.result_text || "" } : c
                ),
              }
            : m
        ),
      };
    case "run_update": {
      const run = ev.run;
      const active = run && ["queued", "running"].includes(run.status);
      const runs = [run, ...(detail.runs || []).filter((r) => r.id !== run.id)];
      return { ...detail, runs, active_run: active ? run : null };
    }
    case "ui_request": {
      const { type, ...ui } = ev;
      if ((detail.pending_ui || []).some((u) => u.id === ui.id)) return detail;
      return { ...detail, pending_ui: [...(detail.pending_ui || []), ui] };
    }
    case "thread_updated":
      return { ...detail, thread: { ...detail.thread, ...ev.thread } };
    default:
      return detail;
  }
}

function ToolCard({ call }) {
  const running = call.status === "running";
  const failed = call.status === "error" || call.is_error;
  const summary = toolSummary(call.args);
  const result = call.result_text || call.partial || "";
  return (
    <details className={`tool-card ${running ? "running" : failed ? "failed" : ""}`}>
      <summary>
        <span className="tool-icon">
          {running ? <Loader2 size={15} className="spin" /> : failed ? <AlertCircle size={15} /> : <Wrench size={15} />}
        </span>
        <span className="tool-name">{cleanToolName(call.name)}</span>
        {summary && <span className="tool-summary">{summary}</span>}
        <span className="tool-state">{running ? "läuft…" : failed ? "Fehler" : "fertig"}</span>
        <ChevronDown size={15} className="tool-chevron" />
      </summary>
      <div className="tool-body">
        {call.args && Object.keys(call.args).length > 0 && (
          <div className="tool-section">
            <span className="tool-label">Argumente</span>
            <pre>{JSON.stringify(call.args, null, 2)}</pre>
          </div>
        )}
        {result && (
          <div className="tool-section">
            <span className="tool-label">Ergebnis</span>
            <pre>{result.length > 4000 ? result.slice(0, 4000) + "\n…" : result}</pre>
          </div>
        )}
      </div>
    </details>
  );
}

function MessageBubble({ message }) {
  const isUser = message.role === "user";
  const streaming = message.status === "streaming";
  if (isUser) {
    return (
      <div className="msg msg-user">
        <div className="msg-user-bubble">
          <Markdown>{message.content}</Markdown>
        </div>
      </div>
    );
  }
  const usage = message.usage || {};
  const tokens = usage.totalTokens || 0;
  const cost = usage.cost?.total || 0;
  return (
    <div className="msg msg-assistant">
      <div className="msg-avatar" aria-hidden="true">
        <Sparkles size={15} />
      </div>
      <div className={`msg-card ${message.status === "error" ? "msg-error" : ""} ${message.status === "aborted" ? "msg-aborted" : ""}`}>
        {message.thinking && (
          <details className="thinking-block">
            <summary>
              <Brain size={15} /> Denkprozess {streaming && <span className="thinking-live">läuft…</span>}
            </summary>
            <div className="thinking-text">{message.thinking}</div>
          </details>
        )}
        {message.content ? (
          <Markdown>{message.content}</Markdown>
        ) : streaming ? (
          <div className="typing-line">
            <span className="typing-dots"><i /><i /><i /></span> Feynman denkt nach…
          </div>
        ) : null}
        {(message.tool_calls || []).map((call) => (
          <ToolCard key={call.call_id} call={call} />
        ))}
        {message.status === "error" && (
          <div className="msg-error-box">
            <AlertCircle size={16} />
            <span>{message.error || "Dieser Schritt ist fehlgeschlagen."}</span>
          </div>
        )}
        {message.status === "aborted" && (
          <div className="msg-aborted-note">Lauf abgebrochen{message.error ? `: ${message.error}` : "."}</div>
        )}
        {(tokens > 0 || cost > 0) && !streaming && (
          <div className="msg-meta">
            <span><Database size={13} /> {formatTokens(tokens)} Tokens</span>
            <span><Coins size={13} /> {formatCost(cost)}</span>
          </div>
        )}
      </div>
    </div>
  );
}

function RenameModal({ thread, onClose, onSaved }) {
  const [title, setTitle] = useState(thread.title || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (e) => {
    e?.preventDefault();
    if (!title.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api(`/api/threads/${thread.id}`, { method: "PATCH", body: { title: title.trim() } });
      onSaved(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title="Thread umbenennen"
      onClose={busy ? undefined : onClose}
      size="sm"
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>Abbrechen</button>
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy || !title.trim()}>Speichern</button>
        </>
      }
    >
      <form onSubmit={submit} className="form">
        <label className="field">
          <span>Titel</span>
          <input autoFocus value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} />
        </label>
        {error && <div className="notice notice-error"><span>{error}</span></div>}
      </form>
    </Modal>
  );
}

function UIRequestModal({ ui, threadId, onDone, onDismiss }) {
  const [text, setText] = useState(ui.prefill || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const respond = async (payload) => {
    setBusy(true);
    setError("");
    try {
      await api(`/api/threads/${threadId}/ui-response`, { method: "POST", body: { id: ui.id, ...payload } });
      onDone(ui.id);
    } catch (err) {
      setError(err.message || "Antwort konnte nicht gesendet werden.");
      setBusy(false);
    }
  };

  let body = null;
  if (ui.method === "confirm") {
    body = (
      <>
        <p className="confirm-text">{ui.message || ui.title}</p>
        <div className="ui-request-actions">
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => respond({ confirmed: true })}>Bestätigen</button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => respond({ confirmed: false })}>Ablehnen</button>
        </div>
      </>
    );
  } else if (ui.method === "select") {
    body = (
      <div className="ui-request-options">
        {(ui.options || []).map((opt) => (
          <button key={opt} type="button" className="btn btn-ghost btn-block" disabled={busy} onClick={() => respond({ value: opt })}>{opt}</button>
        ))}
      </div>
    );
  } else {
    const multi = ui.method === "editor";
    body = (
      <form onSubmit={(e) => { e.preventDefault(); respond({ value: text }); }} className="form">
        {multi ? (
          <textarea autoFocus rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder={ui.placeholder} />
        ) : (
          <input autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={ui.placeholder} />
        )}
        <div className="ui-request-actions">
          <button type="submit" className="btn btn-primary" disabled={busy}>Senden</button>
        </div>
      </form>
    );
  }

  return (
    <Modal
      title={ui.title || "Feynman fragt nach"}
      onClose={busy ? undefined : () => onDismiss(ui.id)}
      size="sm"
      footer={<button type="button" className="btn btn-ghost" disabled={busy} onClick={() => respond({ cancelled: true })}>Abbrechen</button>}
    >
      {body}
      {error && <div className="notice notice-error" role="alert"><span>{error}</span></div>}
    </Modal>
  );
}

export default function ResearchTab({ project, meta, onProjectChanged }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();
  const threads = project.threads || [];
  const requestedThread = searchParams.get("thread");
  const selectedThreadId = threads.some((t) => t.id === requestedThread) ? requestedThread : threads[0]?.id || null;

  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [connected, setConnected] = useState(false);
  const [models, setModels] = useState([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [workflowModal, setWorkflowModal] = useState(null);
  const [renaming, setRenaming] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const [busyDelete, setBusyDelete] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [showJump, setShowJump] = useState(false);

  const fileInputRef = useRef(null);
  const scrollRef = useRef(null);
  const bottomRef = useRef(null);
  const autoScrollRef = useRef(true);
  const detailRef = useRef(null);
  detailRef.current = detail;

  const configured = Boolean(meta?.configured);
  const effectiveModel = detail?.thread?.model || meta?.default_model || "";

  useEffect(() => {
    let alive = true;
    loadModels()
      .then((ms) => alive && setModels(ms))
      .catch(() => {})
      .finally(() => alive && setModelsLoading(false));
    return () => {
      alive = false;
    };
  }, []);

  const selectThread = (id) => {
    const next = new URLSearchParams(searchParams);
    next.set("thread", id);
    setSearchParams(next, { replace: true });
  };

  // Snapshot laden + SSE verbinden
  useEffect(() => {
    if (!selectedThreadId) {
      setDetail(null);
      return undefined;
    }
    let alive = true;
    let es = null;
    let hadError = false;
    setLoading(true);
    setDetail(null);
    setConnected(false);

    const reload = () => {
      api(`/api/threads/${selectedThreadId}`)
        .then((data) => {
          if (!alive) return;
          setDetail(data);
        })
        .catch(() => {});
    };

    es = new EventSource(threadEventsUrl(selectedThreadId));
    es.onopen = () => {
      if (!alive) return;
      setConnected(true);
      if (hadError) {
        hadError = false;
        reload();
      }
    };
    es.onerror = () => {
      if (!alive) return;
      hadError = true;
      setConnected(false);
    };
    es.onmessage = (e) => {
      if (!alive) return;
      let ev;
      try {
        ev = JSON.parse(e.data);
      } catch {
        return;
      }
      if (ev.type === "done") {
        reload();
        onProjectChanged?.();
        return;
      }
      if (ev.type === "thread_updated") {
        setDetail((prev) => applyEvent(prev, ev));
        return;
      }
      setDetail((prev) => applyEvent(prev, ev));
    };

    api(`/api/threads/${selectedThreadId}`)
      .then((data) => {
        if (!alive) return;
        setDetail(data);
      })
      .catch((err) => {
        if (alive) toast(err.message, "error");
      })
      .finally(() => alive && setLoading(false));

    return () => {
      alive = false;
      es?.close();
    };
  }, [selectedThreadId, onProjectChanged, toast]);

  const activeRun = detail?.active_run;
  const isRunning = Boolean(activeRun);
  const messages = detail?.messages || [];

  // Auto-Scroll ans Ende bei neuen Nachrichten/Streaming
  useEffect(() => {
    if (autoScrollRef.current && bottomRef.current) {
      bottomRef.current.scrollIntoView({ block: "end", behavior: "smooth" });
    }
  }, [messages, isRunning]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    autoScrollRef.current = distance < 140;
    setShowJump(distance > 260);
  };

  const jumpToBottom = () => {
    autoScrollRef.current = true;
    bottomRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
    setShowJump(false);
  };

  const sendPrompt = async (raw) => {
    const message = (raw ?? draft).trim();
    if (!message || !selectedThreadId) return;
    if (!configured) {
      const err = new Error("OpenRouter-Key und Standardmodell fehlen noch. Bitte in den Einstellungen einrichten.");
      toast(err.message, "error");
      throw err;
    }
    if (isRunning) {
      const err = new Error("In diesem Thread läuft bereits eine Recherche.");
      toast(err.message, "error");
      throw err;
    }
    setSending(true);
    try {
      const res = await api(`/api/threads/${selectedThreadId}/prompt`, { method: "POST", body: { message } });
      autoScrollRef.current = true;
      setDraft("");
      setDetail((prev) =>
        prev
          ? applyEvent(
              applyEvent(prev, {
                type: "user_message",
                message: {
                  id: res.message_id,
                  thread_id: selectedThreadId,
                  run_id: res.run_id,
                  role: "user",
                  content: message,
                  thinking: "",
                  status: "done",
                  created_at: new Date().toISOString(),
                  tool_calls: [],
                },
              }),
              {
                type: "run_update",
                run: { id: res.run_id, thread_id: selectedThreadId, status: "queued", created_at: new Date().toISOString(), prompt: message },
              }
            )
          : prev
      );
    } catch (err) {
      toast(err.message, "error");
      throw err;
    } finally {
      setSending(false);
    }
  };

  const abort = async () => {
    try {
      await api(`/api/threads/${selectedThreadId}/abort`, { method: "POST" });
      toast("Abbruch angefordert.", "info");
    } catch (err) {
      toast(err.message, "error");
    }
  };

  const patchThread = async (fields, { silent = false } = {}) => {
    try {
      const updated = await api(`/api/threads/${selectedThreadId}`, { method: "PATCH", body: fields });
      setDetail((prev) => (prev ? { ...prev, thread: { ...prev.thread, ...updated } } : prev));
      if (!silent) toast("Gespeichert.", "success");
      return updated;
    } catch (err) {
      toast(err.message, "error");
      throw err;
    }
  };

  const newThread = async () => {
    try {
      const t = await api(`/api/projects/${project.id}/threads`, { method: "POST", body: {} });
      await onProjectChanged?.();
      selectThread(t.id);
    } catch (err) {
      toast(err.message, "error");
    }
  };

  const confirmDeleteThread = async () => {
    if (!deleting) return;
    setBusyDelete(true);
    try {
      await api(`/api/threads/${deleting.id}`, { method: "DELETE" });
      toast("Thread gelöscht.", "success");
      setDeleting(null);
      await onProjectChanged?.();
      if (threads.length <= 1) {
        const t = await api(`/api/projects/${project.id}/threads`, { method: "POST", body: {} });
        await onProjectChanged?.();
        selectThread(t.id);
      } else if (selectedThreadId === deleting.id) {
        const next = threads.find((t) => t.id !== deleting.id);
        if (next) selectThread(next.id);
      }
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusyDelete(false);
    }
  };

  const onPickFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    try {
      const entry = await uploadFile(project.id, file);
      const rel = entry.path;
      setDraft((prev) => {
        const trimmed = prev.trimEnd();
        return trimmed ? `${trimmed}\n${rel}` : `${rel} `;
      });
      toast(`Datei hochgeladen: ${rel}`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setUploading(false);
    }
  };

  const submitUiResponse = (id) => {
    setDetail((prev) => (prev ? { ...prev, pending_ui: (prev.pending_ui || []).filter((u) => u.id !== id) } : prev));
  };
  const dismissUi = async (id) => {
    try {
      await api(`/api/threads/${selectedThreadId}/ui-response`, { method: "POST", body: { id, cancelled: true } });
    } catch {
      /* egal */
    }
    setDetail((prev) => (prev ? { ...prev, pending_ui: (prev.pending_ui || []).filter((u) => u.id !== id) } : prev));
  };

  const thread = detail?.thread;
  const pendingUi = detail?.pending_ui || [];
  const isEmptyThread = !loading && messages.length === 0 && !isRunning;
  const lastRun = detail?.runs?.[0];
  const showRunBanner = isRunning || (lastRun && ["queued", "running"].includes(lastRun.status));

  const sortedThreads = useMemo(() => threads, [threads]);

  return (
    <div className="research-layout">
      <aside className="thread-sidebar">
        <div className="thread-sidebar-head">
          <span>Threads</span>
          <button type="button" className="btn btn-small btn-ghost" onClick={newThread} title="Neuen Thread anlegen">
            <Plus size={15} /> Neu
          </button>
        </div>
        <div className="thread-list">
          {sortedThreads.map((t) => {
            const active = t.id === selectedThreadId;
            return (
              <div key={t.id} className={`thread-item ${active ? "active" : ""}`}>
                <button type="button" className="thread-item-main" onClick={() => selectThread(t.id)}>
                  <span className="thread-title">{t.title || "Neue Recherche"}</span>
                  <span className="thread-meta">
                    {t.active && <Loader2 size={12} className="spin" />}
                    <Clock size={12} /> {formatRelative(t.last_activity_at)}
                    {t.cost > 0 && <><Coins size={12} /> {formatCost(t.cost)}</>}
                  </span>
                </button>
                <button
                  type="button"
                  className="icon-btn thread-delete"
                  title="Thread löschen"
                  aria-label="Thread löschen"
                  onClick={(e) => {
                    e.stopPropagation();
                    setDeleting(t);
                  }}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            );
          })}
        </div>
      </aside>

      <section className="chat-panel">
        {thread && (
          <div className="chat-head">
            <div className="chat-title-row">
              <h2 title={thread.title || "Neue Recherche"}>{thread.title || "Neue Recherche"}</h2>
              <button type="button" className="icon-btn" onClick={() => setRenaming(thread)} title="Thread umbenennen" aria-label="Thread umbenennen">
                <Pencil size={15} />
              </button>
            </div>
            <div className="chat-controls">
              <div className="control-group">
                <span className="control-label">Modell</span>
                <ModelChooser value={effectiveModel} onChange={(m) => patchThread({ model: m }, { silent: true })} models={models} loading={modelsLoading} />
              </div>
              <div className="control-group">
                <span className="control-label">Denken</span>
                <select
                  className="select"
                  value={thread.thinking_level || ""}
                  onChange={(e) => patchThread({ thinking_level: e.target.value || null }, { silent: true })}
                  aria-label="Thinking-Level"
                >
                  <option value="">Standard ({thinkingLabel(meta?.default_thinking || "medium")})</option>
                  {THINKING_OPTIONS.map((lvl) => (
                    <option key={lvl} value={lvl}>{thinkingLabel(lvl)}</option>
                  ))}
                </select>
              </div>
              <div className="chat-usage" title="Tokens und Kosten dieses Threads">
                <Database size={14} /> {formatTokens(detail?.totals?.total_tokens || 0)}
                <Coins size={14} /> {formatCost(detail?.totals?.cost || 0)}
              </div>
            </div>
          </div>
        )}

        {!configured && (
          <div className="setup-inline">
            <AlertCircle size={18} />
            <span>OpenRouter-Key und Standardmodell fehlen noch – ohne sie kann keine Recherche starten.</span>
            <Link to="/settings" className="btn btn-small btn-primary"><Settings size={14} /> Einrichten</Link>
          </div>
        )}

        <div className="chat-scroll" ref={scrollRef} onScroll={onScroll}>
          {loading && (
            <div className="loading-row"><Loader2 className="spin" size={20} /> Thread wird geladen…</div>
          )}
          {!loading && detail && isEmptyThread && (
            <div className="chat-empty">
              <div className="chat-empty-icon"><Sparkles size={26} /></div>
              <h3>Womit soll Feynman starten?</h3>
              <p>Wähle einen Workflow oder stelle direkt eine Frage. Feynman sucht in Papers, Web und Datenbanken, prüft Quellen und legt Berichte im Projekt ab.</p>
              <div className="workflow-grid">
                {WORKFLOWS.slice(0, 6).map((wf) => {
                  const Icon = WF_ICON[wf.id] || Sparkles;
                  return (
                    <button key={wf.id} type="button" className="workflow-card" onClick={() => setWorkflowModal(wf)} disabled={!configured}>
                      <span className="workflow-card-icon"><Icon size={19} /></span>
                      <span className="workflow-card-title">{wf.label}</span>
                      <span className="workflow-card-desc">{wf.description}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {!loading && messages.length > 0 && (
            <div className="message-list">
              {messages.map((m) => (
                <MessageBubble key={m.id} message={m} />
              ))}
              {showRunBanner && (
                <div className="run-banner">
                  <Loader2 size={17} className="spin" />
                  <span>{activeRun?.status === "queued" ? "Wartet auf freien Platz…" : "Feynman recherchiert…"}</span>
                  <button type="button" className="btn btn-small btn-danger-soft" onClick={abort}><Square size={13} /> Stopp</button>
                </div>
              )}
            </div>
          )}

          {!loading && detail && isEmptyThread && showRunBanner && (
            <div className="run-banner">
              <Loader2 size={17} className="spin" />
              <span>Feynman startet…</span>
              <button type="button" className="btn btn-small btn-danger-soft" onClick={abort}><Square size={13} /> Stopp</button>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {showJump && (
          <button type="button" className="jump-bottom" onClick={jumpToBottom}>
            <ArrowDown size={16} /> Zum Ende
          </button>
        )}

        {detail && (
          <div className="composer-area">
            <div className="workflow-bar" aria-label="Workflows">
              {WORKFLOWS.map((wf) => {
                const Icon = WF_ICON[wf.id] || Sparkles;
                return (
                  <button key={wf.id} type="button" className="wf-chip" onClick={() => setWorkflowModal(wf)} disabled={!configured || isRunning} title={wf.description}>
                    <Icon size={15} /> {wf.label}
                  </button>
                );
              })}
            </div>
            <div className="composer">
              <textarea
                rows={1}
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value);
                  e.target.style.height = "auto";
                  e.target.style.height = Math.min(e.target.scrollHeight, 220) + "px";
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (!isRunning && configured && draft.trim() && !sending) sendPrompt().catch(() => {});
                  }
                }}
                placeholder={configured ? (isRunning ? "Feynman arbeitet – du kannst gleich weiterschreiben…" : "Frage stellen oder Anweisung geben… (Enter senden, Shift+Enter neue Zeile)") : "Bitte zuerst OpenRouter-Key in den Einstellungen hinterlegen"}
                disabled={!configured || isRunning}
                aria-label="Nachricht an Feynman"
              />
              <div className="composer-actions">
                <input ref={fileInputRef} type="file" hidden onChange={onPickFile} />
                <button
                  type="button"
                  className="icon-btn composer-attach"
                  title="Datei ins Projekt hochladen (PDF, Bild, Text)"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={!configured || uploading || isRunning}
                  aria-label="Datei hochladen"
                >
                  {uploading ? <Loader2 size={19} className="spin" /> : <Paperclip size={19} />}
                </button>
                {isRunning ? (
                  <button type="button" className="btn btn-danger-soft composer-stop" onClick={abort}>
                    <Square size={16} /> Stopp
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-primary composer-send"
                    onClick={() => sendPrompt().catch(() => {})}
                    disabled={!configured || !draft.trim() || sending}
                    title="Senden (Enter)"
                  >
                    {sending ? <Loader2 size={18} className="spin" /> : <Send size={18} />}
                    <span>Senden</span>
                  </button>
                )}
              </div>
            </div>
            <div className="composer-hint">
              {isRunning ? (
                <><Loader2 size={12} className="spin" /> Feynman arbeitet – Antwort erscheint live.</>
              ) : connected ? (
                <><span className="live-dot" /> Live verbunden</>
              ) : (
                <>Verbindung wird hergestellt…</>
              )}
              {thread?.session_id && <span className="session-id">· Session {thread.session_id.slice(0, 8)}</span>}
            </div>
          </div>
        )}
      </section>

      {workflowModal && (
        <WorkflowModal
          workflow={workflowModal}
          onClose={() => setWorkflowModal(null)}
          onSubmit={async (prompt) => {
            if (!configured) throw new Error("OpenRouter-Key und Standardmodell fehlen noch.");
            await sendPrompt(prompt);
          }}
        />
      )}
      {renaming && (
        <RenameModal
          thread={renaming}
          onClose={() => setRenaming(null)}
          onSaved={async (updated) => {
            setRenaming(null);
            setDetail((prev) => (prev ? { ...prev, thread: { ...prev.thread, ...updated } } : prev));
            await onProjectChanged?.();
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title="Thread löschen?"
          message={`„${deleting.title || "Neue Recherche"}“ und sein Chatverlauf werden gelöscht. Artefakte im Projekt bleiben erhalten.`}
          confirmLabel="Thread löschen"
          danger
          busy={busyDelete}
          onCancel={() => setDeleting(null)}
          onConfirm={confirmDeleteThread}
        />
      )}
      {pendingUi.length > 0 && (
        <UIRequestModal
          key={pendingUi[0].id}
          ui={pendingUi[0]}
          threadId={selectedThreadId}
          onDone={submitUiResponse}
          onDismiss={dismissUi}
        />
      )}
    </div>
  );
}
