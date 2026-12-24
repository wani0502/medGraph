const STRENGTH_STYLES = {
  strong: "bg-emerald-50 text-emerald-700 border-emerald-200",
  moderate: "bg-sky-50 text-sky-700 border-sky-200",
  limited: "bg-amber-50 text-amber-800 border-amber-200",
  insufficient: "bg-rose-50 text-rose-700 border-rose-200",
};

function renderWithCitations(text, citationMap, onOpenPaper) {
  if (!text) return null;
  const segments = text.split(/(\[[^\]]*PMID:\s*\d+[^\]]*\])/g);
  return segments.map((segment, index) => {
    if (/^\[[^\]]*PMID:\s*\d+[^\]]*\]$/.test(segment)) {
      const pmids = [...segment.matchAll(/PMID:\s*(\d+)/g)].map((m) => m[1]);
      if (pmids.length > 0) {
        return (
          <span key={index} className="citation-inline-group">
            {pmids.map((pmid) => {
              const info = citationMap[pmid];
              return (
                <button
                  key={`${index}-${pmid}`}
                  type="button"
                  onClick={() => onOpenPaper?.(pmid)}
                  className="citation-chip cursor-pointer"
                  title={info?.title || `Inspect PMID ${pmid}`}
                >
                  PMID {pmid}
                </button>
              );
            })}
          </span>
        );
      }
    }
    return <span key={index}>{segment}</span>;
  });
}

export default function AnswerCard({ data, loading, error, onOpenPaper }) {
  if (loading) {
    return (
      <section className="mg-card p-6 space-y-4">
        <div className="flex items-center gap-3">
          <div className="mg-shimmer h-5 w-32" />
          <div className="mg-shimmer h-5 w-20" />
        </div>
        <div className="space-y-2.5">
          <div className="mg-shimmer h-4 w-full" />
          <div className="mg-shimmer h-4 w-11/12" />
          <div className="mg-shimmer h-4 w-4/5" />
          <div className="mg-shimmer h-4 w-2/3" />
        </div>
        <div className="grid sm:grid-cols-2 gap-3 pt-2">
          <div className="mg-shimmer h-20 w-full" />
          <div className="mg-shimmer h-20 w-full" />
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="mg-callout-danger p-5 space-y-1">
        <h2 className="text-sm font-bold">Query failed</h2>
        <p className="text-sm">{error}</p>
      </section>
    );
  }

  if (!data) {
    return (
      <section className="mg-card p-8 text-center space-y-2">
        <h2 className="text-base font-bold text-[var(--mg-text)]">
          Evidence-grounded biomedical answers
        </h2>
        <p className="text-sm text-[var(--mg-text-muted)] max-w-xl mx-auto">
          Submit a question above to retrieve fused PubMed abstracts, Neo4j knowledge-graph
          evidence edges, and clickable inline PMID citations.
        </p>
      </section>
    );
  }

  const citationMap = Object.fromEntries(
    (data.citations || []).map((c) => [String(c.pmid), c])
  );
  const strength = data.evidence_strength || "limited";

  return (
    <section className="mg-card p-6 space-y-5 mg-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--mg-border)]">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-base font-bold text-[var(--mg-text)]">Grounded Answer</h2>
          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${
              STRENGTH_STYLES[strength] || STRENGTH_STYLES.limited
            }`}
          >
            {strength} evidence
          </span>
          <span className="rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-2.5 py-0.5 text-xs font-semibold uppercase text-[var(--mg-text-muted)]">
            {data.mode}
          </span>
        </div>
        {data.model && (
          <span className="mg-mono text-xs text-[var(--mg-text-muted)]">{data.model}</span>
        )}
      </div>

      {data.unverified_pmids?.length > 0 && (
        <div className="mg-callout-danger px-4 py-2.5 text-xs font-medium">
          Unverified PMID tags detected and excluded from verified citations:{" "}
          <span className="mg-mono">{data.unverified_pmids.join(", ")}</span>
        </div>
      )}

      <div className="text-[0.95rem] leading-7 text-[var(--mg-text)]">
        {renderWithCitations(data.answer, citationMap, onOpenPaper)}
      </div>

      {data.key_findings?.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
            Key Findings
          </h3>
          <ul className="space-y-2">
            {data.key_findings.map((finding, idx) => (
              <li
                key={idx}
                className="flex gap-2.5 text-sm leading-6 text-[var(--mg-text)]"
              >
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--mg-primary)]" />
                <span>{renderWithCitations(finding, citationMap, onOpenPaper)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {data.polarity_or_conflict_notes?.length > 0 && (
        <div className="mg-callout-amber p-4 space-y-1.5">
          <h3 className="text-xs font-bold uppercase tracking-wide">
            Polarity &amp; Conflict Notes
          </h3>
          <ul className="space-y-1 text-sm leading-6">
            {data.polarity_or_conflict_notes.map((note, idx) => (
              <li key={idx}>{renderWithCitations(note, citationMap, onOpenPaper)}</li>
            ))}
          </ul>
        </div>
      )}

      {data.citations?.length > 0 && (
        <div className="space-y-2.5 pt-2 border-t border-[var(--mg-border)]">
          <h3 className="text-xs font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
            Verified Citations ({data.citations.length})
          </h3>
          <div className="grid sm:grid-cols-2 gap-2.5">
            {data.citations.map((citation) => (
              <button
                key={citation.pmid}
                type="button"
                onClick={() => onOpenPaper?.(citation.pmid)}
                className="mg-subcard p-3 block w-full text-left hover:border-[var(--mg-primary)] transition-colors cursor-pointer"
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="citation-chip">PMID {citation.pmid}</span>
                  <div className="flex flex-wrap gap-1">
                    {(citation.sources || []).map((src) => (
                      <span
                        key={src}
                        className="rounded bg-slate-200/70 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-700"
                      >
                        {src}
                      </span>
                    ))}
                  </div>
                </div>
                <p className="text-xs font-semibold text-[var(--mg-text)] line-clamp-2">
                  {citation.title || "Inspect paper abstract & relations"}
                </p>
                {(citation.journal || citation.publication_date) && (
                  <p className="mt-1 text-[11px] text-[var(--mg-text-muted)] truncate">
                    {[citation.journal, citation.publication_date]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                )}
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
