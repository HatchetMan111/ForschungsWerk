import { useState } from "react";
import { Loader2, Play, TriangleAlert } from "lucide-react";
import Modal from "./Modal.jsx";

export default function WorkflowModal({ workflow, onClose, onSubmit }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e?.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      await onSubmit(`${workflow.command} ${text.trim()}`);
      onClose();
    } catch (err) {
      setError(err.message || "Konnte nicht gestartet werden.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={workflow.label}
      subtitle={workflow.description}
      onClose={busy ? undefined : onClose}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
            Abbrechen
          </button>
          <button type="button" className="btn btn-primary" onClick={submit} disabled={!text.trim() || busy}>
            {busy ? <Loader2 size={17} className="spin" /> : <Play size={17} />}
            {busy ? "Startet…" : "Recherche starten"}
          </button>
        </>
      }
    >
      <form onSubmit={submit} className="form">
        <label className="field">
          <span>Eingabe für {workflow.command}</span>
          <textarea
            autoFocus
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={workflow.placeholder}
            disabled={busy}
          />
        </label>
        {workflow.needs_confirmation && (
          <div className="notice notice-warn">
            <TriangleAlert size={18} />
            <span>{workflow.note || "Feynman fragt vor der Ausführung nach einer Bestätigung – du antwortest einfach im Chat."}</span>
          </div>
        )}
        {error && (
          <div className="notice notice-error" role="alert">
            <span>{error}</span>
          </div>
        )}
      </form>
    </Modal>
  );
}
