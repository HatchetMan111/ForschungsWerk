import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AlertCircle, BookOpen, FolderOpen, LayoutDashboard, Loader2, MessageSquareText, Pencil, Trash2 } from "lucide-react";
import { api } from "../api.js";
import ArtifactsTab from "../components/ArtifactsTab.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import Modal from "../components/Modal.jsx";
import OverviewTab from "../components/OverviewTab.jsx";
import ResearchTab from "../components/ResearchTab.jsx";
import { useToast } from "../components/Toast.jsx";

function ProjectEditModal({ project, onClose, onSaved }) {
  const [name, setName] = useState(project.name || "");
  const [question, setQuestion] = useState(project.research_question || "");
  const [description, setDescription] = useState(project.description || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async (e) => {
    e?.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api(`/api/projects/${project.id}`, {
        method: "PATCH",
        body: { name: name.trim(), research_question: question.trim(), description: description.trim() },
      });
      onSaved(updated);
    } catch (err) {
      setError(err.message || "Speichern fehlgeschlagen.");
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Projekt bearbeiten"
      onClose={busy ? undefined : onClose}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>Abbrechen</button>
          <button type="button" className="btn btn-primary" onClick={save} disabled={busy || !name.trim()}>Speichern</button>
        </>
      }
    >
      <form onSubmit={save} className="form">
        <label className="field">
          <span>Projektname</span>
          <input autoFocus value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
        </label>
        <label className="field">
          <span>Forschungsfrage</span>
          <textarea rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} />
        </label>
        <label className="field">
          <span>Beschreibung</span>
          <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        {error && <div className="notice notice-error"><span>{error}</span></div>}
      </form>
    </Modal>
  );
}

const TABS = [
  { id: "chat", label: "Recherche", icon: MessageSquareText },
  { id: "artifacts", label: "Artefakte", icon: FolderOpen },
  { id: "overview", label: "Übersicht", icon: LayoutDashboard },
];

export default function ProjectPage() {
  const { projectId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const tab = TABS.some((t) => t.id === tabParam) ? tabParam : "chat";

  const [project, setProject] = useState(null);
  const [meta, setMeta] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busyDelete, setBusyDelete] = useState(false);
  const initRef = useRef(false);

  const reloadProject = useCallback(
    async ({ silent = true } = {}) => {
      try {
        const data = await api(`/api/projects/${projectId}`);
        if (data.threads && data.threads.length === 0 && !data.archived && !initRef.current) {
          initRef.current = true;
          await api(`/api/projects/${projectId}/threads`, { method: "POST", body: {} });
          const refreshed = await api(`/api/projects/${projectId}`);
          setProject(refreshed);
        } else {
          setProject(data);
        }
        setError("");
      } catch (err) {
        if (!silent) setError(err.message || "Projekt konnte nicht geladen werden.");
        else toast(err.message, "error");
      }
    },
    [projectId, toast]
  );

  useEffect(() => {
    let alive = true;
    initRef.current = false;
    setLoading(true);
    setProject(null);
    Promise.all([reloadProject({ silent: true }), api("/api/meta").catch(() => null)])
      .then(([, m]) => {
        if (alive && m) setMeta(m);
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const setTab = (id) => {
    const next = new URLSearchParams(searchParams);
    if (id === "chat") next.delete("tab");
    else next.set("tab", id);
    setSearchParams(next, { replace: true });
  };

  const archive = async () => {
    try {
      await api(`/api/projects/${projectId}`, { method: "PATCH", body: { archived: !project.archived } });
      window.dispatchEvent(new Event("fw-projects-changed"));
      await reloadProject();
      toast(project.archived ? "Projekt wiederhergestellt." : "Projekt archiviert.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  };

  const confirmDelete = async () => {
    setBusyDelete(true);
    try {
      await api(`/api/projects/${projectId}`, { method: "DELETE" });
      window.dispatchEvent(new Event("fw-projects-changed"));
      toast("Projekt gelöscht.", "success");
      navigate("/");
    } catch (err) {
      toast(err.message, "error");
      setBusyDelete(false);
    }
  };

  if (loading) {
    return (
      <div className="page">
        <div className="loading-row"><Loader2 className="spin" size={20} /> Projekt wird geladen…</div>
      </div>
    );
  }

  if (error || !project) {
    return (
      <div className="page">
        <div className="empty-card">
          <div className="empty-icon"><AlertCircle size={26} /></div>
          <h2>Projekt nicht gefunden</h2>
          <p>{error || "Das Projekt existiert nicht oder wurde gelöscht."}</p>
          <Link to="/" className="btn btn-primary">Zu den Projekten</Link>
        </div>
      </div>
    );
  }

  return (
    <div className="page project-page">
      <header className="project-head">
        <div className="project-head-main">
          <Link to="/" className="project-back" aria-label="Zurück zu Projekten">
            <BookOpen size={16} />
          </Link>
          <div className="project-head-titles">
            <h1>{project.name}</h1>
            {project.research_question ? (
              <p>{project.research_question}</p>
            ) : project.description ? (
              <p>{project.description}</p>
            ) : (
              <p className="muted-text">Noch keine Forschungsfrage hinterlegt.</p>
            )}
          </div>
        </div>
        <div className="project-head-actions">
          <button type="button" className="btn btn-ghost" onClick={() => setEditing(true)}>
            <Pencil size={16} /> <span>Bearbeiten</span>
          </button>
          <button type="button" className="btn btn-ghost danger-hover" onClick={() => setDeleting(true)} title="Projekt löschen">
            <Trash2 size={16} />
          </button>
        </div>
      </header>

      {project.archived && (
        <div className="archived-banner">
          <AlertCircle size={17} /> Dieses Projekt ist archiviert. Du kannst es weiter ansehen oder in der Übersicht wiederherstellen.
        </div>
      )}

      <nav className="project-tabs" aria-label="Projektbereiche">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" className={`project-tab ${tab === id ? "active" : ""}`} onClick={() => setTab(id)}>
            <Icon size={17} /> {label}
          </button>
        ))}
      </nav>

      <div className="project-content">
        {tab === "chat" && <ResearchTab project={project} meta={meta} onProjectChanged={reloadProject} />}
        {tab === "artifacts" && <ArtifactsTab projectId={projectId} />}
        {tab === "overview" && (
          <OverviewTab project={project} onEdit={() => setEditing(true)} onArchive={archive} onDelete={() => setDeleting(true)} />
        )}
      </div>

      {editing && (
        <ProjectEditModal
          project={project}
          onClose={() => setEditing(false)}
          onSaved={async () => {
            setEditing(false);
            window.dispatchEvent(new Event("fw-projects-changed"));
            toast("Projekt gespeichert.", "success");
            await reloadProject();
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title="Projekt löschen?"
          message={`„${project.name}“ wird mit allen Threads, Nachrichten und Artefakten unwiderruflich gelöscht.`}
          confirmLabel="Endgültig löschen"
          danger
          busy={busyDelete}
          onCancel={() => setDeleting(false)}
          onConfirm={confirmDelete}
        />
      )}
    </div>
  );
}
