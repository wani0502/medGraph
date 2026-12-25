const STARTER_QUERIES = [
  "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?",
  "How is obesity linked to insulin resistance and cardiovascular disease?",
  "Which drug treats pneumonia?",
  "Which drugs are contraindicated for Type 2 Diabetes Mellitus?",
];

const FOLLOW_UP_CHIPS = [
  "What are the main side effects or contraindications?",
  "Summarize the strongest evidence in plain language",
  "How does this connect to my saved reports or medications?",
  "What questions should I ask my doctor about this?",
];

const MODES = [
  { id: "hybrid", label: "Hybrid RRF" },
  { id: "vector", label: "Vector" },
  { id: "bm25", label: "BM25" },
];

const ENGINES = [
  { id: "standard", label: "GraphRAG" },
  { id: "agent", label: "Agent + Live PubMed" },
];

export default function QueryPanel({
  query,
  setQuery,
  mode,
  setMode,
  engine,
  setEngine,
  topK,
  setTopK,
  loading,
  hasTurns = false,
  onSubmit,
  onNewChat,
}) {
  function sendPrompt(text) {
    const trimmed = text.trim();
    if (trimmed.length >= 3 && !loading) {
      setQuery("");
      onSubmit(trimmed);
    }
  }

  function handleFormSubmit(event) {
    event.preventDefault();
    sendPrompt(query);
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendPrompt(query);
    }
  }

  const chips = hasTurns ? FOLLOW_UP_CHIPS : STARTER_QUERIES;

  return (
    <section className={`mg-card p-4 sm:p-5 space-y-3 ${hasTurns ? "mg-composer-sticky" : ""}`}>
      <form onSubmit={handleFormSubmit} className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label
            htmlFor="medgraph-query"
            className="text-sm font-semibold text-[var(--mg-text)]"
          >
            {hasTurns ? "Ask a follow-up question" : "Ask a biomedical question"}
          </label>
          <div className="flex items-center gap-2.5">
            {hasTurns && (
              <button
                type="button"
                onClick={onNewChat}
                disabled={loading}
                className="mg-btn-ghost py-1 px-2.5 text-xs"
              >
                New Chat
              </button>
            )}
            <span className="mg-mono text-[11px] text-[var(--mg-text-muted)]">
              {query.length}/500
            </span>
          </div>
        </div>

        <textarea
          id="medgraph-query"
          rows={hasTurns ? 2 : 3}
          maxLength={500}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            hasTurns
              ? "Ask a follow-up, compare another drug, or enter a new disease..."
              : "e.g., Which drug treats pneumonia? or Which drugs treat Type 2 Diabetes Mellitus?"
          }
          className="mg-textarea"
          disabled={loading}
        />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex items-center gap-1 rounded-xl border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] p-1">
              {ENGINES.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  data-active={engine === item.id}
                  onClick={() => setEngine(item.id)}
                  className="mg-mode-pill"
                >
                  {item.label}
                </button>
              ))}
            </div>

            <div className="inline-flex items-center gap-1 rounded-xl border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] p-1">
              {MODES.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  data-active={mode === item.id}
                  onClick={() => setMode(item.id)}
                  className="mg-mode-pill"
                >
                  {item.label}
                </button>
              ))}
            </div>

            <label className="inline-flex items-center gap-2 text-xs font-medium text-[var(--mg-text-muted)]">
              <span>Top papers</span>
              <select
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                className="rounded-lg border border-[var(--mg-border)] bg-white px-2 py-1 text-xs font-semibold text-[var(--mg-text)] focus:outline-none focus:border-[var(--mg-primary)]"
              >
                {[4, 6, 8, 10].map((val) => (
                  <option key={val} value={val}>
                    {val}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <button
            type="submit"
            disabled={loading || query.trim().length < 3}
            className="mg-btn-primary inline-flex items-center gap-2"
          >
            {loading && (
              <span className="inline-block h-4 w-4 rounded-full border-2 border-white/40 border-t-white animate-spin" />
            )}
            {loading
              ? engine === "agent"
                ? "Planning & verifying..."
                : "Retrieving & grounding..."
              : hasTurns
                ? "Send Follow-Up"
                : engine === "agent"
                  ? "Run Agent"
                  : "Ask MedGraph"}
          </button>
        </div>
      </form>

      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-[var(--mg-border)]">
        <span className="text-xs font-semibold text-[var(--mg-text-muted)]">
          {hasTurns ? "Follow up:" : "Try:"}
        </span>
        {chips.map((sample) => (
          <button
            key={sample}
            type="button"
            disabled={loading}
            onClick={() => sendPrompt(sample)}
            className="mg-sample-chip text-left"
          >
            {sample}
          </button>
        ))}
      </div>
    </section>
  );
}
