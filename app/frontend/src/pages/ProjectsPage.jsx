import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  BookOpen,
  Coins,
  Database,
  FileText,
  Loader2,
  MessageSquare,
  Plus,
  Settings,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { api } from "../api.js";
import Modal from "../components/Modal.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import { useToast } from "../components/Toast.jsx";
import { formatCost, formatRelative, formatTokens } from "../utils.js";

function NewProjectModal({ onClose, onCreated }) {
  const [name, setName] = useState("");
  const [question, setQuestion] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e?.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const project = await api("/api/projects", {
        method: "POST",
        body: { name: name.trim(), research_question: question.trim(), description: description.trim() },
      });
      onCreated(project);
    } catch (err) {
      setError(err.message || "Projekt konnte nicht angelegt werden.");
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Neues Projekt"
      subtitle="Ein Projekt bündelt Threads, Artefakte und die gesamte Recherche zu einer Frage."
      onClose={busy ? undefined : onClose}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
            Abbrechen
          </button>
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy || !name.trim()}>
            {busy ? <Loader2 size={17} className="spin" /> : <Plus size={17} />}
            Projekt anlegen
          </button>
        </>
      }
    >
      <form onSubmit={submit} className="form">
        <label className="field">
          <span>Projektname</span>
          <input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="z. B. Mechanistische Interpretierbarkeit" maxLength={120} />
        </label>
        <label className="field">
          <span>Forschungsfrage</span>
          <textarea rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Was soll das Projekt klären?" />
        </label>
        <label className="field">
          <span>Beschreibung <em>(optional)</em></span>
          <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Kontext, Scope, Notizen" />
        </label>
        {error && <div className="notice notice-error"><span>{error}</span></div>}
      </form>
    </Modal>
  );
}

function ProjectCard({ project, onArchive, onDelete }) {
  return (
    <article className={`project-card ${project.archived ? "archived" : ""}`}>
      <div className="project-card-top">
        <Link to={`/p/${project.id}`} className="project-card-link">
          <div className="project-card-icon">
            <BookOpen size={20} />
          </div>
          <div className="project-card-titles">
            <h3>{project.name}</h3>
            <span className="project-card-time">{formatRelative(project.last_activity_at)}</span>
          </div>
        </Link>
        <div className="project-card-actions">
          <button type="button" className="icon-btn" title={project.archived ? "Wiederherstellen" : "Archivieren"} onClick={() => onArchive(project)}>
            {project.archived ? <ArchiveRestore size={17} /> : <Archive size={17} />}
          </button>
          <button type="button" className="icon-btn danger" title="Löschen" onClick={() => onDelete(project)}>
            <Trash2 size={17} />
          </button>
        </div>
      </div>
      <Link to={`/p/${project.id}`} className="project-card-body">
        {project.research_question && <p className="project-question">{project.research_question}</p>}
        {!project.research_question && project.description && <p className="project-question muted">{project.description}</p>}
        {!project.research_question && !project.description && <p className="project-question muted">Noch keine Forschungsfrage hinterlegt.</p>}
        <div className="project-stats">
          <span title="Threads"><MessageSquare size={14} /> {project.thread_count}</span>
          <span title="Nachrichten"><FileText size={14} /> {project.message_count}</span>
          <span title="Tokens"><Database size={14} /> {formatTokens(project.total_tokens)}</span>
          <span title="Kosten"><Coins size={14} /> {formatCost(project.cost)}</span>
        </div>
      </Link>
      <Link to={`/p/${project.id}`} className="project-open">
        Öffnen <ArrowRight size={15} />
      </Link>
    </article>
  );
}

export default function ProjectsPage() {
  const [projects, setProjects] = useState([]);
  const [meta, setMeta] = useState(null);
  const [loading, setLoading] = useState(true);
  const [showArchived, setShowArchived] = useState(false);
  const [creating, setCreating] = useState(false);
  const [toDelete, setToDelete] = useState(null);
  const [busyDelete, setBusyDelete] = useState(false);
  const toast = useToast();
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try {
      const [p, m] = await Promise.all([
        api(`/api/projects?include_archived=${showArchived ? "true" : "false"}`),
        api("/api/meta"),
      ]);
      setProjects(p.projects || []);
      setMeta(m);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setLoading(false);
    }
  }, [showArchived, toast]);

  useEffect(() => {
    load();
  }, [load]);

  const archive = async (project) => {
    try {
      await api(`/api/projects/${project.id}`, { method: "PATCH", body: { archived: !project.archived } });
      window.dispatchEvent(new Event("fw-projects-changed"));
      await load();
    } catch (err) {
      toast(err.message, "error");
    }
  };

  const confirmDelete = async () => {
    if (!toDelete) return;
    setBusyDelete(true);
    try {
      await api(`/api/projects/${toDelete.id}`, { method: "DELETE" });
      toast("Projekt gelöscht.", "success");
      setToDelete(null);
      window.dispatchEvent(new Event("fw-projects-changed"));
      await load();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusyDelete(false);
    }
  };

  return (
    <div className="page projects-page">
      <header className="page-head">
        <div>
          <h1>Projekte</h1>
          <p className="page-sub">Jede Forschungsfrage bekommt ihr eigenes Projekt mit Threads, Quellen und Artefakten.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
          <Plus size={18} /> Neues Projekt
        </button>
      </header>

      {meta && !meta.configured && (
        <div className="setup-banner">
          <div className="setup-banner-icon">
            <TriangleAlert size={22} />
          </div>
          <div className="setup-banner-text">
            <strong>OpenRouter-Key und Standardmodell fehlen noch</strong>
            <span>Bevor die erste Recherche starten kann, braucht ForschungsWerk Zugang zu OpenRouter.</span>
          </div>
          <Link to="/settings" className="btn btn-primary">
            <Settings size={17} /> Jetzt einrichten
          </Link>
        </div>
      )}

      <div className="projects-toolbar">
        <span className="projects-count">{projects.length} {projects.length === 1 ? "Projekt" : "Projekte"}</span>
        <label className="check-label">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          Archivierte anzeigen
        </label>
      </div>

      {loading ? (
        <div className="loading-row"><Loader2 className="spin" size={20} /> Projekte werden geladen…</div>
      ) : projects.length === 0 ? (
        <div className="empty-card">
          <div className="empty-icon"><BookOpen size={28} /></div>
          <h2>Starte deine erste Recherche</h2>
          <p>Lege ein Projekt an, wähle einen Workflow wie Deep Research oder Literaturreview und lass Feynman Quellen finden, prüfen und zu einem Bericht verdichten.</p>
          <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
            <Plus size={18} /> Neues Projekt
          </button>
        </div>
      ) : (
        <div className="projects-grid">
          {projects.map((p) => (
            <ProjectCard key={p.id} project={p} onArchive={archive} onDelete={setToDelete} />
          ))}
        </div>
      )}

      {creating && (
        <NewProjectModal
          onClose={() => setCreating(false)}
          onCreated={(project) => {
            setCreating(false);
            window.dispatchEvent(new Event("fw-projects-changed"));
            navigate(`/p/${project.id}`);
          }}
        />
      )}
      {toDelete && (
        <ConfirmDialog
          title="Projekt löschen?"
          message={`„${toDelete.name}“ wird mit allen Threads, Nachrichten und Artefakten unwiderruflich gelöscht.`}
          confirmLabel="Endgültig löschen"
          danger
          busy={busyDelete}
          onCancel={() => setToDelete(null)}
          onConfirm={confirmDelete}
        />
      )}
    </div>
  );
}
