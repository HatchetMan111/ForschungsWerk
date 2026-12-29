export function formatCost(value) {
  const n = Number(value || 0);
  if (!Number.isFinite(n) || n === 0) return "$0.00";
  if (n < 0.01) return `$${n.toFixed(4)}`;
  if (n < 1) return `$${n.toFixed(3)}`;
  return `$${n.toFixed(2)}`;
}

export function formatTokens(value) {
  const n = Number(value || 0);
  if (!Number.isFinite(n) || n === 0) return "0";
  if (n < 1000) return String(Math.round(n));
  if (n < 1_000_000) return `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`;
  return `${(n / 1_000_000).toFixed(2)}M`;
}

export function formatRelative(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const diff = (Date.now() - date.getTime()) / 1000;
  if (diff < 60) return "gerade eben";
  if (diff < 3600) return `vor ${Math.round(diff / 60)} Min.`;
  if (diff < 86400) return `vor ${Math.round(diff / 3600)} Std.`;
  if (diff < 7 * 86400) return `vor ${Math.round(diff / 86400)} Tagen`;
  return date.toLocaleDateString("de-DE", { day: "2-digit", month: "short", year: "numeric" });
}

export function formatDate(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function modelLabel(modelId) {
  if (!modelId) return "Kein Modell";
  return modelId;
}

export function statusLabel(status) {
  switch (status) {
    case "queued":
      return "In Warteschlange";
    case "running":
      return "Läuft";
    case "done":
      return "Fertig";
    case "error":
      return "Fehler";
    case "aborted":
      return "Abgebrochen";
    case "streaming":
      return "Schreibt…";
    default:
      return status || "";
  }
}

export function thinkingLabel(level) {
  const labels = {
    off: "Aus",
    minimal: "Minimal",
    low: "Niedrig",
    medium: "Mittel",
    high: "Hoch",
    xhigh: "Sehr hoch",
    max: "Maximal",
  };
  return labels[level] || level || "Mittel";
}

export function classNames(...parts) {
  return parts.filter(Boolean).join(" ");
}

export function cleanToolName(name) {
  if (!name) return "Tool";
  const map = {
    web_search: "Websuche",
    fetch_content: "Seite lesen",
    bash: "Shell",
    read: "Datei lesen",
    write: "Datei schreiben",
    edit: "Datei bearbeiten",
    subagent: "Subagent",
    subagent_workflow: "Subagent-Workflow",
    subagent_wait: "Subagent warten",
    feynman_science_database_search: "Paper-Suche",
    alpha_search: "alphaXiv-Suche",
    alpha_get_paper: "Paper lesen",
  };
  return map[name] || name.replace(/_/g, " ");
}

export function toolSummary(args) {
  if (!args || typeof args !== "object") return "";
  const firstKey = ["query", "url", "path", "file_path", "command", "prompt", "topic", "message", "task"].find((k) => args[k]);
  if (firstKey) {
    const val = String(args[firstKey]);
    return val.length > 90 ? val.slice(0, 87) + "…" : val;
  }
  const keys = Object.keys(args);
  if (!keys.length) return "";
  const val = JSON.stringify(args[keys[0]]);
  return val.length > 90 ? val.slice(0, 87) + "…" : val;
}
