import { Archive, ArchiveRestore, Clock, Coins, Database, FileText, MessageSquare, Pencil, Trash2 } from "lucide-react";
import { formatCost, formatDate, formatRelative, formatTokens, statusLabel } from "../utils.js";

export default function OverviewTab({ project, onEdit, onArchive, onDelete }) {
  const stats = project.stats || {};
  return (
    <div className="overview-grid">
      <div className="stat-row">
        <div className="stat-card">
          <span className="stat-icon"><MessageSquare size={18} /></span>
          <div>
            <strong>{project.thread_count}</strong>
            <span>Threads</span>
          </div>
        </div>
        <div className="stat-card">
          <span className="stat-icon"><FileText size={18} /></span>
          <div>
            <strong>{project.message_count}</strong>
            <span>Nachrichten</span>
          </div>
        </div>
        <div className="stat-card">
          <span className="stat-icon"><Database size={18} /></span>
          <div>
            <strong>{formatTokens(stats.total_tokens || 0)}</strong>
            <span>Tokens</span>
          </div>
        </div>
        <div className="stat-card">
          <span className="stat-icon"><Coins size={18} /></span>
          <div>
            <strong>{formatCost(stats.cost || 0)}</strong>
            <span>Kosten</span>
          </div>
        </div>
      </div>

      <div className="overview-cols">
        <section className="panel-card">
          <h2>Projekt</h2>
          {project.research_question && (
            <div className="overview-field">
              <span>Forschungsfrage</span>
              <p>{project.research_question}</p>
            </div>
          )}
          {project.description && (
            <div className="overview-field">
              <span>Beschreibung</span>
              <p>{project.description}</p>
            </div>
          )}
          <div className="overview-facts">
            <span><Clock size={14} /> Angelegt {formatDate(project.created_at)}</span>
            <span><Clock size={14} /> Zuletzt {formatRelative(project.last_activity_at)}</span>
          </div>
          <div className="overview-actions">
            <button type="button" className="btn btn-ghost" onClick={onEdit}><Pencil size={16} /> Bearbeiten</button>
            <button type="button" className="btn btn-ghost" onClick={onArchive}>
              {project.archived ? <ArchiveRestore size={16} /> : <Archive size={16} />}
              {project.archived ? "Wiederherstellen" : "Archivieren"}
            </button>
            <button type="button" className="btn btn-danger-soft" onClick={onDelete}><Trash2 size={16} /> Löschen</button>
          </div>
        </section>

        <section className="panel-card">
          <h2>Aktuelle Läufe</h2>
          {(project.recent_runs || []).length === 0 ? (
            <p className="muted-text">Noch keine Läufe in diesem Projekt.</p>
          ) : (
            <div className="run-list">
              {project.recent_runs.map((run) => (
                <div key={run.id} className="run-row">
                  <div className="run-main">
                    <span className="run-thread">{run.thread_title || "Thread"}</span>
                    <span className="run-prompt">{run.prompt}</span>
                  </div>
                  <div className="run-meta">
                    <span className={`badge status-${run.status}`}>{statusLabel(run.status)}</span>
                    <span>{formatRelative(run.created_at)}</span>
                    {(run.total_tokens > 0 || run.cost > 0) && (
                      <span>{formatTokens(run.total_tokens)} · {formatCost(run.cost)}</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
