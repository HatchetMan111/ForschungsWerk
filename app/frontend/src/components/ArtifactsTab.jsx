import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ChevronRight,
  Download,
  File,
  FileCode,
  FileImage,
  FileText,
  Folder,
  FolderOpen,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { api, fileUrl } from "../api.js";
import Markdown from "./Markdown.jsx";
import { useToast } from "./Toast.jsx";
import { formatBytes, formatDate } from "../utils.js";

const ICON_BY_KIND = {
  dir: Folder,
  markdown: FileText,
  text: FileCode,
  pdf: FileText,
  image: FileImage,
  other: File,
};

export default function ArtifactsTab({ projectId }) {
  const [path, setPath] = useState("");
  const [listing, setListing] = useState({ path: "", entries: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [preview, setPreview] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const toast = useToast();

  const load = useCallback(
    async (dir = path, { silent = false } = {}) => {
      if (!silent) setLoading(true);
      try {
        const data = await api(`/api/projects/${projectId}/files?path=${encodeURIComponent(dir)}`);
        setListing(data);
        setError("");
      } catch (err) {
        setError(err.message || "Dateien konnten nicht geladen werden.");
      } finally {
        setLoading(false);
      }
    },
    [path, projectId]
  );

  useEffect(() => {
    load(path);
  }, [path, load]);

  useEffect(() => {
    const timer = setInterval(() => load(path, { silent: true }), 15000);
    return () => clearInterval(timer);
  }, [path, load]);

  const openFile = async (entry) => {
    setSelected(entry);
    setPreview(null);
    setPreviewError("");
    if (entry.kind === "markdown" || entry.kind === "text") {
      setPreviewLoading(true);
      try {
        const text = await api(`/api/projects/${projectId}/file?path=${encodeURIComponent(entry.path)}`);
        setPreview({ kind: entry.kind, text: typeof text === "string" ? text : JSON.stringify(text) });
      } catch (err) {
        setPreviewError(err.message || "Datei konnte nicht geladen werden.");
      } finally {
        setPreviewLoading(false);
      }
    } else {
      setPreview({ kind: entry.kind });
    }
  };

  const segments = useMemo(() => (path ? path.split("/") : []), [path]);
  const navigateTo = (index) => {
    const next = index < 0 ? "" : segments.slice(0, index + 1).join("/");
    setPath(next);
    setSelected(null);
    setPreview(null);
  };
  const refresh = () => {
    load(path);
    if (selected) openFile(selected);
  };

  return (
    <div className="artifacts-layout">
      <aside className={`artifact-list ${selected ? "has-selection" : ""}`}>
        <div className="artifact-list-head">
          <div className="artifact-breadcrumbs">
            <button type="button" className="crumb" onClick={() => navigateTo(-1)}>Projekt</button>
            {segments.map((seg, i) => (
              <span key={i} className="crumb-wrap">
                <ChevronRight size={14} />
                <button type="button" className="crumb" onClick={() => navigateTo(i)}>{seg}</button>
              </span>
            ))}
          </div>
          <button type="button" className="icon-btn" onClick={refresh} title="Aktualisieren" aria-label="Dateiliste aktualisieren">
            <RefreshCw size={16} />
          </button>
        </div>
        {loading ? (
          <div className="loading-row"><Loader2 className="spin" size={18} /> Lade Dateien…</div>
        ) : error ? (
          <div className="notice notice-error"><span>{error}</span></div>
        ) : listing.entries.length === 0 ? (
          <div className="artifact-empty">
            <FolderOpen size={26} />
            <p>Hier ist noch nichts. Sobald Feynman einen Bericht, Plan oder eine Provenance-Datei schreibt, erscheint sie hier.</p>
          </div>
        ) : (
          <ul className="file-list">
            {listing.entries.map((entry) => {
              const Icon = ICON_BY_KIND[entry.kind] || File;
              const isSelected = selected?.path === entry.path;
              return (
                <li key={entry.path}>
                  <button
                    type="button"
                    className={`file-row ${isSelected ? "selected" : ""} ${entry.hidden ? "hidden-entry" : ""}`}
                    onClick={() => (entry.type === "dir" ? (setPath(entry.path), setSelected(null), setPreview(null)) : openFile(entry))}
                  >
                    <Icon size={17} className={`file-icon file-icon-${entry.kind}`} />
                    <span className="file-name">{entry.name}</span>
                    <span className="file-meta">{entry.type === "dir" ? "" : formatBytes(entry.size)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </aside>

      <section className={`artifact-preview ${selected ? "visible" : ""}`}>
        {!selected ? (
          <div className="artifact-placeholder">
            <FileText size={28} />
            <h3>Artefakte ansehen</h3>
            <p>Wähle links eine Datei: Berichte unter <code>outputs/</code>, Provenance-Dateien, Pläne, PDFs oder hochgeladene Papiere.</p>
          </div>
        ) : (
          <>
            <div className="preview-head">
              <button type="button" className="btn btn-small btn-ghost preview-back" onClick={() => { setSelected(null); setPreview(null); }}>
                <ArrowLeft size={15} /> Liste
              </button>
              <div className="preview-titles">
                <h3>{selected.name}</h3>
                <span>{selected.path} · {formatBytes(selected.size)} · {formatDate(selected.mtime)}</span>
              </div>
              <a className="btn btn-small btn-ghost" href={fileUrl(projectId, selected.path, { download: true })} title="Herunterladen">
                <Download size={15} /> <span className="preview-download-label">Download</span>
              </a>
            </div>
            <div className="preview-body">
              {previewLoading && <div className="loading-row"><Loader2 className="spin" size={18} /> Vorschau wird geladen…</div>}
              {previewError && <div className="notice notice-error"><span>{previewError}</span></div>}
              {preview && preview.kind === "markdown" && (
                <div className="preview-markdown">
                  <Markdown>{preview.text}</Markdown>
                </div>
              )}
              {preview && preview.kind === "text" && <pre className="preview-code">{preview.text}</pre>}
              {preview && preview.kind === "image" && (
                <div className="preview-image-wrap">
                  <img src={fileUrl(projectId, selected.path)} alt={selected.name} />
                </div>
              )}
              {preview && preview.kind === "pdf" && (
                <iframe className="preview-pdf" src={fileUrl(projectId, selected.path)} title={selected.name} />
              )}
              {preview && preview.kind === "other" && (
                <div className="artifact-placeholder">
                  <File size={26} />
                  <p>Für diesen Dateityp gibt es keine Vorschau. Nutze den Download-Button oben.</p>
                </div>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
