import { useMemo, useState } from "react";
import { Check, ChevronDown, Search, Sparkles } from "lucide-react";
import Modal from "./Modal.jsx";
import { formatTokens } from "../utils.js";

function formatPrice(value) {
  if (value === null || value === undefined) return "—";
  if (value === 0) return "kostenlos";
  return `$${value < 0.01 ? value.toFixed(4) : value.toFixed(2)} / 1M`;
}

export default function ModelChooser({ value, onChange, models = [], loading = false, label = "Modell wählen" }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");

  const selected = models.find((m) => m.id === value);
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return models;
    return models.filter((m) => m.id.toLowerCase().includes(q) || (m.name || "").toLowerCase().includes(q));
  }, [models, query]);
  const shown = filtered.slice(0, 150);

  return (
    <>
      <button type="button" className="model-trigger" onClick={() => setOpen(true)} title={value || label}>
        <span className="model-trigger-main">{value || label}</span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <Modal title="Modell wählen" subtitle="Alle OpenRouter-Modelle sind freigeschaltet. Empfohlene stehen oben." onClose={() => setOpen(false)} size="lg">
          <div className="model-search">
            <Search size={17} />
            <input
              autoFocus
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Modell suchen (z. B. claude, gpt, deepseek, :free)…"
              aria-label="Modelle durchsuchen"
            />
          </div>
          {loading && <div className="model-empty">Modelle werden geladen…</div>}
          {!loading && filtered.length === 0 && <div className="model-empty">Kein Modell passt zu „{query}“.</div>}
          <div className="model-list" role="listbox">
            {shown.map((m) => {
              const active = m.id === value;
              return (
                <button
                  key={m.id}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className={`model-item ${active ? "active" : ""}`}
                  onClick={() => {
                    onChange(m.id);
                    setOpen(false);
                  }}
                >
                  <div className="model-item-main">
                    <div className="model-item-title">
                      <span className="model-id">{m.id}</span>
                      {m.recommended && (
                        <span className="badge badge-gold" title={m.recommendation}>
                          <Sparkles size={12} /> Empfohlen
                        </span>
                      )}
                      {m.free && <span className="badge badge-green">Free</span>}
                    </div>
                    <div className="model-item-meta">
                      <span>{m.name}</span>
                      <span>· {formatTokens(m.context_length)} Kontext</span>
                      <span>· Eingabe {formatPrice(m.pricing?.prompt_per_m)}</span>
                      <span>· Ausgabe {formatPrice(m.pricing?.completion_per_m)}</span>
                    </div>
                    {m.recommendation && <div className="model-item-reason">{m.recommendation}</div>}
                  </div>
                  {active && <Check size={18} className="model-check" />}
                </button>
              );
            })}
          </div>
          {filtered.length > shown.length && (
            <div className="model-hint">
              {filtered.length} Treffer – erste {shown.length} angezeigt. Suche eingrenzen, um weitere zu sehen.
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
