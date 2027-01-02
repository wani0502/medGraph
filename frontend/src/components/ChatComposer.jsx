import { useEffect, useRef } from "react";

export default function ChatComposer({
  query,
  setQuery,
  mode,
  setMode,
  engine,
  setEngine,
  taskMode,
  setTaskMode,
  topK,
  setTopK,
  loading,
  uploading,
  uploadBanner,
  onClearUploadBanner,
  onUploadFile,
  onSubmit,
  onOpenReports,
}) {
  const textareaRef = useRef(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [query]);

  function sendNow() {
    const trimmed = query.trim();
    if (trimmed.length >= 3 && !loading) {
      setQuery("");
      onSubmit?.(trimmed);
    }
  }

  function handleFormSubmit(event) {
    event.preventDefault();
    sendNow();
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendNow();
    }
  }

  function handleFilePick(event) {
    const file = event.target.files?.[0];
    if (file) {
      onUploadFile?.(file);
    }
    event.target.value = "";
  }

  const placeholderText =
    taskMode === "report_analysis"
      ? "Ask about your uploaded lab report, abnormal values, diet, or follow-up steps..."
      : "Ask MedGraph about any disease, drug, symptom, or attached report...";

  return (
    <div className="mg-composer-dock">
      {uploadBanner && (
        <div
          className={`max-w-[780px] mx-auto mb-2 px-3.5 py-2 rounded-xl border text-xs flex flex-wrap items-center justify-between gap-2 ${
            uploadBanner.type === "error"
              ? "border-rose-200 bg-rose-50 text-rose-800"
              : "border-emerald-200 bg-emerald-50 text-emerald-800"
          }`}
        >
          <span>{uploadBanner.text}</span>
          <div className="flex items-center gap-2">
            {uploadBanner.type === "success" && (
              <button
                type="button"
                onClick={onOpenReports}
                className="font-bold underline cursor-pointer"
              >
                View Report
              </button>
            )}
            <button
              type="button"
              onClick={onClearUploadBanner}
              className="opacity-70 hover:opacity-100 cursor-pointer"
              aria-label="Dismiss"
            >
              ✕
            </button>
          </div>
        </div>
      )}

      <form onSubmit={handleFormSubmit} className="mg-composer-box">
        <textarea
          ref={textareaRef}
          rows={1}
          maxLength={500}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={loading}
          placeholder={placeholderText}
          className="mg-composer-input"
        />

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-[var(--mg-border)]/60">
          <div className="flex flex-wrap items-center gap-1.5">
            <label
              title="Attach health report, lab PDF, or prescription"
              className={`inline-flex items-center gap-1 rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] hover:border-[var(--mg-primary)] px-2.5 py-1 text-[11px] font-semibold text-[var(--mg-text)] cursor-pointer transition-colors ${
                uploading ? "opacity-60 pointer-events-none" : ""
              }`}
            >
              {uploading ? (
                <span className="inline-block h-3 w-3 rounded-full border-2 border-teal-200 border-t-[var(--mg-primary)] animate-spin" />
              ) : (
                <span aria-hidden="true">📎</span>
              )}
              <span className="hidden sm:inline">
                {uploading ? "Parsing..." : "Report"}
              </span>
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.md,.csv"
                className="sr-only"
                disabled={uploading}
                onChange={handleFilePick}
              />
            </label>

            <div className="inline-flex items-center rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] p-0.5 text-[11px] font-semibold">
              <button
                type="button"
                onClick={() => setTaskMode?.("research")}
                className={`px-2.5 py-0.5 rounded-full cursor-pointer transition-colors ${
                  taskMode === "research"
                    ? "bg-white text-[var(--mg-primary)] shadow-xs"
                    : "text-[var(--mg-text-muted)]"
                }`}
              >
                Research
              </button>
              <button
                type="button"
                onClick={() => setTaskMode?.("report_analysis")}
                className={`px-2.5 py-0.5 rounded-full cursor-pointer transition-colors ${
                  taskMode === "report_analysis"
                    ? "bg-white text-[var(--mg-primary)] shadow-xs"
                    : "text-[var(--mg-text-muted)]"
                }`}
              >
                Report Analysis
              </button>
            </div>

            <div className="inline-flex items-center rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] p-0.5 text-[11px] font-semibold">
              <button
                type="button"
                onClick={() => setEngine("agent")}
                className={`px-2.5 py-0.5 rounded-full cursor-pointer transition-colors ${
                  engine === "agent"
                    ? "bg-white text-[var(--mg-primary)] shadow-xs"
                    : "text-[var(--mg-text-muted)]"
                }`}
              >
                Agent
              </button>
              <button
                type="button"
                onClick={() => setEngine("standard")}
                className={`px-2.5 py-0.5 rounded-full cursor-pointer transition-colors ${
                  engine === "standard"
                    ? "bg-white text-[var(--mg-primary)] shadow-xs"
                    : "text-[var(--mg-text-muted)]"
                }`}
              >
                GraphRAG
              </button>
            </div>

            <select
              aria-label="Retrieval mode"
              value={mode}
              onChange={(e) => setMode(e.target.value)}
              className="rounded-full border border-[var(--mg-border)] bg-white px-2.5 py-1 text-[11px] font-semibold text-[var(--mg-text-muted)] focus:outline-none focus:border-[var(--mg-primary)]"
            >
              <option value="hybrid">Hybrid RRF</option>
              <option value="vector">Vector</option>
              <option value="bm25">BM25</option>
            </select>

            <select
              aria-label="Top papers"
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="hidden sm:inline-block rounded-full border border-[var(--mg-border)] bg-white px-2 py-1 text-[11px] font-semibold text-[var(--mg-text-muted)] focus:outline-none focus:border-[var(--mg-primary)]"
            >
              {[4, 6, 8, 10].map((val) => (
                <option key={val} value={val}>
                  {val} papers
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            disabled={loading || query.trim().length < 3}
            className="mg-send-btn"
            title="Send message"
            aria-label="Send message"
          >
            {loading ? (
              <span className="inline-block h-4 w-4 rounded-full border-2 border-white/40 border-t-white animate-spin" />
            ) : (
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M12 19V5" />
                <path d="m5 12 7-7 7 7" />
              </svg>
            )}
          </button>
        </div>
      </form>

      <p className="mt-1.5 text-center text-[10px] text-[var(--mg-text-muted)]">
        MedGraph summarizes PubMed literature &amp; uploaded reports for discussion only, not medical advice.
      </p>
    </div>
  );
}