const SAMPLE_QUERIES = [
  "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?",
  "How is obesity linked to insulin resistance and cardiovascular disease?",
  "What role does gut microbiota or short sleep duration play in metabolic risk?",
];

const MODES = [
  { id: "hybrid", label: "Hybrid RRF" },
  { id: "vector", label: "Vector" },
  { id: "bm25", label: "BM25" },
];

export default function QueryPanel({
  query,
  setQuery,
  mode,
  setMode,
  topK,
  setTopK,
  loading,
  onSubmit,
}) {
  function handleFormSubmit(event) {
    event.preventDefault();
    if (query.trim().length >= 3 && !loading) {
      onSubmit(query.trim());
    }
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (query.trim().length >= 3 && !loading) {
        onSubmit(query.trim());
      }
    }
  }

  function handleSampleClick(sample) {
    setQuery(sample);
    onSubmit(sample);
  }

  return (
    <section className="mg-card p-5 space-y-4">
      <form onSubmit={handleFormSubmit} className="space-y-3">
        <label
          htmlFor="medgraph-query"
          className="block text-sm font-semibold text-[var(--mg-text)]"
        >
          Ask a biomedical question
        </label>
        <textarea
          id="medgraph-query"
          rows={3}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="e.g., Which drugs treat Type 2 Diabetes Mellitus or obesity-related fractures?"
          className="mg-textarea"
          disabled={loading}
        />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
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
            {loading ? "Retrieving & grounding..." : "Ask MedGraph"}
          </button>
        </div>
      </form>

      <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[var(--mg-border)]">
        <span className="text-xs font-semibold text-[var(--mg-text-muted)]">Try:</span>
        {SAMPLE_QUERIES.map((sample) => (
          <button
            key={sample}
            type="button"
            disabled={loading}
            onClick={() => handleSampleClick(sample)}
            className="mg-sample-chip text-left"
          >
            {sample}
          </button>
        ))}
      </div>
    </section>
  );
}
