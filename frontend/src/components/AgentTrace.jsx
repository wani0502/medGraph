const NODE_BADGES = {
  plan: "bg-indigo-50 text-indigo-700 border-indigo-200",
  retrieve: "bg-sky-50 text-sky-700 border-sky-200",
  grade_evidence: "bg-amber-50 text-amber-800 border-amber-200",
  expand: "bg-purple-50 text-purple-700 border-purple-200",
  live_pubmed: "bg-teal-50 text-teal-700 border-teal-200",
  synthesize: "bg-slate-100 text-slate-700 border-slate-300",
  verify: "bg-emerald-50 text-emerald-700 border-emerald-200",
};

export default function AgentTrace({ data, liveSteps = [], streaming = false }) {
  const steps = streaming ? liveSteps : data?.trace || [];
  if (!streaming && steps.length === 0) return null;

  return (
    <section className="mg-card p-5 space-y-3 mg-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--mg-border)]">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold text-[var(--mg-text)]">Agent Trace</h2>
          {streaming ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-semibold text-teal-700">
              <span className="inline-block h-3 w-3 rounded-full border-2 border-teal-200 border-t-teal-700 animate-spin" />
              Streaming live...
            </span>
          ) : (
            <span className="rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-2.5 py-0.5 text-[11px] font-semibold mg-mono text-[var(--mg-text-muted)]">
              {data?.steps_taken ?? steps.length} steps
            </span>
          )}
          {!streaming && data?.live_pubmed_used && (
            <span className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-semibold text-teal-700">
              +{data.live_pubmed_count} live PubMed papers
            </span>
          )}
          {!streaming && data && data.local_relevant === false && (
            <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
              Out-of-corpus fallback
            </span>
          )}
        </div>
        {!streaming && data?.pubmed_query && (
          <span className="mg-mono text-[11px] text-[var(--mg-text-muted)]">
            PubMed: “{data.pubmed_query}”
          </span>
        )}
      </div>

      {steps.length === 0 ? (
        <p className="text-xs text-[var(--mg-text-muted)]">
          Planning sub-queries and checking the local Neo4j graph...
        </p>
      ) : (
        <ol className="space-y-2">
          {steps.map((item, idx) => (
            <li
              key={`${item.node}-${idx}`}
              className="mg-subcard px-3 py-2 flex flex-wrap items-start gap-2.5 text-xs mg-fade-in"
            >
              <span
                className={`rounded-md border px-2 py-0.5 mg-mono text-[10px] font-bold uppercase shrink-0 ${
                  NODE_BADGES[item.node] || "bg-slate-50 text-slate-700 border-slate-200"
                }`}
              >
                {item.node}
              </span>
              <span className="text-[var(--mg-text)] leading-5 flex-1 min-w-[200px]">
                {item.detail}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
