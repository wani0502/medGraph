import { useState } from "react";
import {
  addMemoryFact,
  clearMemory,
  deleteHealthReport,
  deleteMemoryFact,
  uploadHealthReport,
} from "../api/medgraph";

const CATEGORIES = [
  "condition",
  "medication",
  "allergy",
  "symptom",
  "lab_flag",
  "vital",
  "lifestyle",
  "goal",
  "history",
];

const STATUS_BADGE = {
  normal: "bg-emerald-50 text-emerald-700 border-emerald-200",
  high: "bg-rose-50 text-rose-700 border-rose-200",
  low: "bg-sky-50 text-sky-700 border-sky-200",
  borderline: "bg-amber-50 text-amber-800 border-amber-200",
  unknown: "bg-slate-50 text-slate-600 border-slate-200",
};

export default function HealthWorkspace({
  sessionId = "default",
  memory,
  embedded = false,
  onMemoryChanged,
  onConsultQuery,
}) {
  const [open, setOpen] = useState(embedded);
  const [tab, setTab] = useState("reports");

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploadSuccess, setUploadSuccess] = useState("");

  const [newCategory, setNewCategory] = useState("condition");
  const [newFact, setNewFact] = useState("");
  const [factBusy, setFactBusy] = useState(false);

  const facts = memory?.facts || [];
  const reports = memory?.reports || [];
  const isOpen = embedded || open;

  async function handleFileChange(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setUploadError("");
    setUploadSuccess("");
    try {
      const res = await uploadHealthReport(file, sessionId);
      setUploadSuccess(
        `Parsed ${res.report.filename} (${res.report.report_type}) and saved ${res.saved_facts.length} fact(s) to memory.`
      );
      setTab("reports");
      await onMemoryChanged?.();
    } catch (err) {
      setUploadError(err.message || "Failed to upload report.");
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  }

  async function handleAddFact(event) {
    event.preventDefault();
    if (newFact.trim().length < 3 || factBusy) return;
    setFactBusy(true);
    try {
      await addMemoryFact({
        session_id: sessionId,
        category: newCategory,
        fact: newFact.trim(),
      });
      setNewFact("");
      await onMemoryChanged?.();
    } finally {
      setFactBusy(false);
    }
  }

  async function handleDeleteFact(id) {
    await deleteMemoryFact(id, sessionId);
    await onMemoryChanged?.();
  }

  async function handleDeleteReport(id) {
    await deleteHealthReport(id, sessionId);
    await onMemoryChanged?.();
  }

  async function handleClearAll() {
    await clearMemory(sessionId);
    await onMemoryChanged?.();
  }

  const content = (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--mg-border)]">
        <div className="flex items-center gap-1">
          {[
            { id: "reports", label: `Reports (${reports.length})` },
            { id: "memory", label: `Profile Memory (${facts.length})` },
            { id: "upload", label: "Upload File" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              data-active={tab === t.id}
              onClick={() => setTab(t.id)}
              className="mg-tab"
            >
              {t.label}
            </button>
          ))}
        </div>

        {(facts.length > 0 || reports.length > 0) && (
          <button
            type="button"
            onClick={handleClearAll}
            className="mb-1 text-[11px] font-semibold text-rose-700 hover:underline cursor-pointer"
          >
            Clear All Data
          </button>
        )}
      </div>

      {uploadError && (
        <div className="mg-callout-danger px-4 py-2.5 text-xs">{uploadError}</div>
      )}
      {uploadSuccess && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          {uploadSuccess}
        </div>
      )}

      {tab === "upload" && (
        <div className="mg-subcard p-5 text-center space-y-3 border-dashed border-2">
          <p className="text-sm font-semibold text-[var(--mg-text)]">
            Upload a lab report, prescription, or medical summary
          </p>
          <p className="text-xs text-[var(--mg-text-muted)] max-w-lg mx-auto">
            Accepts PDF, PNG, JPG, WEBP, TXT, MD, or CSV up to 10 MB. Shared across all
            your chats; raw files are not saved to disk.
          </p>
          <label className="mg-btn-primary inline-flex items-center gap-2 cursor-pointer">
            {uploading && (
              <span className="inline-block h-4 w-4 rounded-full border-2 border-white/40 border-t-white animate-spin" />
            )}
            {uploading ? "Analyzing report..." : "Choose Health File"}
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md,.csv"
              className="sr-only"
              disabled={uploading}
              onChange={handleFileChange}
            />
          </label>
        </div>
      )}

      {tab === "reports" && (
        <div className="space-y-3">
          {reports.length === 0 ? (
            <div className="mg-subcard p-5 text-center space-y-2">
              <p className="text-xs text-[var(--mg-text-muted)]">
                No reports uploaded yet. Use the 📎 button in the chat box or upload here.
              </p>
              <button
                type="button"
                onClick={() => setTab("upload")}
                className="mg-btn-ghost py-1.5 text-xs"
              >
                Upload a Report
              </button>
            </div>
          ) : (
            reports.map((rep) => (
              <div key={rep.id} className="mg-subcard p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-bold text-[var(--mg-text)]">
                      {rep.filename}
                    </p>
                    <p className="text-[11px] mg-mono text-[var(--mg-text-muted)]">
                      {rep.report_type}
                      {rep.report_date ? ` · ${rep.report_date}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        onConsultQuery?.(
                          `Review my uploaded report ${rep.filename} against PubMed literature and explain any abnormal findings or medications.`
                        )
                      }
                      className="mg-btn-ghost py-1 px-2.5 text-xs"
                    >
                      Consult in Chat
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteReport(rep.id)}
                      className="mg-btn-ghost py-1 px-2.5 text-xs text-rose-700"
                    >
                      Delete
                    </button>
                  </div>
                </div>

                <p className="text-xs leading-5 text-[var(--mg-text)]">{rep.summary}</p>

                {rep.urgent_signs?.length > 0 && (
                  <div className="mg-callout-danger p-3 text-xs space-y-1">
                    <p className="font-bold">Urgent flags — consult a clinician promptly:</p>
                    <ul className="list-disc pl-4">
                      {rep.urgent_signs.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {rep.findings?.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-[var(--mg-border)] text-[var(--mg-text-muted)]">
                          <th className="py-1.5 pr-3">Marker</th>
                          <th className="py-1.5 pr-3">Value</th>
                          <th className="py-1.5 pr-3">Range</th>
                          <th className="py-1.5">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rep.findings.map((f, i) => (
                          <tr key={i} className="border-b border-[var(--mg-border)]/60">
                            <td className="py-1.5 pr-3 font-medium">{f.name}</td>
                            <td className="py-1.5 pr-3 mg-mono">
                              {f.value} {f.unit || ""}
                            </td>
                            <td className="py-1.5 pr-3 text-[var(--mg-text-muted)]">
                              {f.reference_range || "—"}
                            </td>
                            <td className="py-1.5">
                              <span
                                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${
                                  STATUS_BADGE[f.status] || STATUS_BADGE.unknown
                                }`}
                              >
                                {f.status}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {rep.medications?.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {rep.medications.map((m, i) => (
                      <span
                        key={i}
                        className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-medium text-teal-800"
                      >
                        {[m.name, m.dose, m.frequency].filter(Boolean).join(" · ")}
                      </span>
                    ))}
                  </div>
                )}

                {rep.questions_for_doctor?.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-[11px] font-bold uppercase text-[var(--mg-text-muted)]">
                      Questions for your doctor
                    </p>
                    <ul className="list-disc pl-4 text-xs text-[var(--mg-text-muted)] space-y-0.5">
                      {rep.questions_for_doctor.map((q, i) => (
                        <li key={i}>{q}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "memory" && (
        <div className="space-y-3">
          <form onSubmit={handleAddFact} className="flex flex-wrap gap-2">
            <select
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              className="mg-select"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={newFact}
              onChange={(e) => setNewFact(e.target.value)}
              placeholder="e.g., Taking metformin 500mg daily or allergic to penicillin"
              maxLength={280}
              className="flex-1 min-w-[220px] rounded-lg border border-[var(--mg-border)] bg-white px-3 py-1.5 text-xs focus:outline-none focus:border-[var(--mg-primary)]"
            />
            <button
              type="submit"
              disabled={factBusy || newFact.trim().length < 3}
              className="mg-btn-primary py-1.5 px-3 text-xs"
            >
              Save Fact
            </button>
          </form>

          {facts.length === 0 ? (
            <p className="text-xs text-[var(--mg-text-muted)]">
              Durable health facts shared in chat or extracted from reports are remembered across every conversation here.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {facts.map((fact) => (
                <li
                  key={fact.id}
                  className="mg-subcard px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded border border-[var(--mg-border)] bg-white px-1.5 py-0.5 mg-mono text-[10px] font-semibold uppercase text-[var(--mg-primary)]">
                      {fact.category}
                    </span>
                    <span className="text-[var(--mg-text)]">{fact.fact}</span>
                    <span className="text-[10px] text-[var(--mg-text-muted)]">
                      ({fact.source})
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDeleteFact(fact.id)}
                    className="text-[11px] font-semibold text-rose-700 hover:underline cursor-pointer"
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );

  if (embedded) return content;

  return (
    <section className="mg-card p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-[var(--mg-text)]">
          Health Reports &amp; Memory
        </h2>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="mg-btn-ghost py-1.5 text-xs"
        >
          {open ? "Hide" : "Open"}
        </button>
      </div>
      {isOpen && content}
    </section>
  );
}