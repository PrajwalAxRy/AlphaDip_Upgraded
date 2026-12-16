import { useEffect, useRef, useState } from "react";

function todayIso() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function MarkBoughtModal({ symbol, defaultPrice, candidate, onCancel, onConfirm }) {
  const [price, setPrice] = useState(defaultPrice ? String(defaultPrice) : "");
  const [date, setDate] = useState(todayIso());
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const priceRef = useRef(null);

  useEffect(() => {
    if (priceRef.current) priceRef.current.focus();
  }, []);

  const submit = async (e) => {
    e?.preventDefault?.();
    const numericPrice = Number(price);
    if (!Number.isFinite(numericPrice) || numericPrice <= 0) {
      setError("Entry price must be a positive number.");
      return;
    }
    if (!date) {
      setError("Entry date is required.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      await onConfirm({ symbol, entry_price: numericPrice, entry_date: date, notes });
    } catch (e2) {
      setError(e2.message || "Could not add position.");
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onCancel} role="dialog" aria-modal="true">
      <form className="modal-card" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <h3>Mark {symbol} as Bought</h3>

        {candidate ? (
          <div className="modal-hint">
            {candidate.suggested_dollars != null && (
              <span>
                Suggested size:{" "}
                <strong>
                  {new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(candidate.suggested_dollars)}
                </strong>
                {candidate.suggested_weight != null ? ` (${(candidate.suggested_weight * 100).toFixed(1)}%)` : ""}
              </span>
            )}
            {candidate.overext_band && candidate.overext_band !== "normal" && (
              <span className={`band-badge ${candidate.overext_band === "wait" ? "band-wait" : "band-reduced"}`}>
                {candidate.overext_band === "wait" ? "Overextended — consider waiting" : "Stretched — size down"}
              </span>
            )}
            {candidate.confidence != null && (
              <span>Confidence: <strong>{Math.round(candidate.confidence * 100)}%</strong></span>
            )}
          </div>
        ) : null}

        <label htmlFor="entry-price">Entry price (USD)</label>
        <input
          id="entry-price"
          ref={priceRef}
          type="number"
          step="0.01"
          value={price}
          onChange={(e) => setPrice(e.target.value)}
          required
        />

        <label htmlFor="entry-date">Entry date</label>
        <input
          id="entry-date"
          type="date"
          value={date}
          onChange={(e) => setDate(e.target.value)}
          required
        />

        <label htmlFor="entry-notes">Notes (optional)</label>
        <textarea
          id="entry-notes"
          rows={2}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />

        {error ? <div style={{ color: "#9a1c2a", fontSize: "0.85rem", marginTop: "0.6rem" }}>{error}</div> : null}

        <div className="modal-actions">
          <button type="button" className="action-button" onClick={onCancel} disabled={submitting}>
            Cancel
          </button>
          <button type="submit" className="action-button" disabled={submitting}>
            {submitting ? "Adding..." : "Confirm"}
          </button>
        </div>
      </form>
    </div>
  );
}
