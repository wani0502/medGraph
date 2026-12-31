import { useEffect } from "react";
import { getEntityColor, getPolarityStyle } from "../constants/graphTheme";

export default function DetailDrawer({
  stack,
  data,
  loading,
  error,
  onClose,
  onBack,
  onOpenPaper,
  onOpenEntity,
}) {
  const current = stack.length > 0 ? stack[stack.length - 1] : null;

  useEffect(() => {
    if (!current) return undefined;
    function handleKey(event) {
      if (event.key === "Escape") onClose();
    }
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", handleKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKey);
    };
  }, [current, onClose]);

  if (!current) return null;

  const isPaper = current.kind === "paper";
  const paper = isPaper ? data?.paper : null;
  const paperRelations = isPaper ? data?.relations || [] : [];
  const entity = !isPaper ? data?.entity : null;
  const entityEdges = !isPaper ? data?.edges || [] : [];

  return (
    <>
      <div className="mg-drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside
        className="mg-drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-label={isPaper ? `Paper PMID ${current.id}` : `Entity ${current.id}`}
      >
        <div className="flex items-center justify-between gap-2 border-b border-[var(--mg-border)] px-5 py-4">
          <div className="flex items-center gap-2 min-w-0">
            {stack.length > 1 && (
              <button
                type="button"
                onClick={onBack}
                className="mg-btn-ghost px-2.5 py-1 text-xs shrink-0"
              >
                ← Back
              </button>
            )}
            <div className="min-w-0">
              <p className="text-[11px] font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
                {isPaper ? "PubMed Evidence Drawer" : "Entity Detail Drawer"}
              </p>
              <p className="mg-mono text-xs font-semibold text-[var(--mg-primary)] truncate">
                {isPaper ? `PMID ${current.id}` : current.id}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="mg-btn-ghost px-2.5 py-1 text-xs shrink-0"
            aria-label="Close drawer"
          >
            ✕ Close
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {loading && (
            <div className="space-y-3">
              <div className="mg-shimmer h-6 w-3/4" />
              <div className="mg-shimmer h-4 w-1/2" />
              <div className="mg-shimmer h-28 w-full" />
              <div className="mg-shimmer h-20 w-full" />
              <div className="mg-shimmer h-20 w-full" />
            </div>
          )}

          {!loading && error && (
            <div className="mg-callout-danger p-4 text-sm space-y-1">
              <p className="font-bold">Could not load details</p>
              <p>{error}</p>
            </div>
          )}

          {!loading && !error && paper && (
            <div className="space-y-4 mg-fade-in">
              <div className="space-y-2">
                <h3 className="text-base font-extrabold leading-snug text-[var(--mg-text)]">
                  {paper.title || `PMID ${paper.pmid}`}
                </h3>
                <p className="text-xs text-[var(--mg-text-muted)]">
                  {[paper.journal, paper.publication_date].filter(Boolean).join(" · ")}
                </p>

                <div className="flex flex-wrap items-center gap-1.5">
                  <a
                    href={paper.source_url || `https://pubmed.ncbi.nlm.nih.gov/${paper.pmid}/`}
                    target="_blank"
                    rel="noreferrer"
                    className="citation-chip"
                  >
                    Open on PubMed ↗
                  </a>
                  {data?.live_fetched && (
                    <span className="rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-[10px] font-semibold text-teal-700">
                      Auto-extracted · Live PubMed (Saved)
                    </span>
                  )}
                  {paper.pmcid && (
                    <span className="rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-2 py-0.5 text-[10px] mg-mono font-semibold text-[var(--mg-text-muted)]">
                      {paper.pmcid}
                    </span>
                  )}
                  {paper.doi && (
                    <a
                      href={`https://doi.org/${paper.doi}`}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-2 py-0.5 text-[10px] mg-mono font-semibold text-[var(--mg-text-muted)] hover:border-[var(--mg-primary)]"
                    >
                      DOI: {paper.doi}
                    </a>
                  )}
                  {(paper.publication_types || []).map((pt) => (
                    <span
                      key={pt}
                      className="rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-700"
                    >
                      {pt}
                    </span>
                  ))}
                </div>
              </div>

              {paper.authors?.length > 0 && (
                <div className="space-y-1">
                  <h4 className="text-[11px] font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
                    Authors
                  </h4>
                  <p className="text-xs leading-5 text-[var(--mg-text-muted)]">
                    {paper.authors.join(", ")}
                  </p>
                </div>
              )}

              <div className="space-y-1.5">
                <h4 className="text-[11px] font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
                  Abstract
                </h4>
                <div className="mg-subcard p-3.5 text-xs leading-6 text-[var(--mg-text)]">
                  {paper.abstract || "No abstract stored for this paper."}
                </div>
              </div>

              <div className="space-y-2">
                <h4 className="text-[11px] font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
                  Extracted Graph Relations ({paperRelations.length})
                </h4>
                {paperRelations.length === 0 ? (
                  <p className="text-xs text-[var(--mg-text-muted)]">
                    No extracted triples are linked to this paper.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {paperRelations.map((rel, idx) => (
                      <div key={rel.id || idx} className="mg-subcard p-3 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5 text-xs">
                            <button
                              type="button"
                              onClick={() => onOpenEntity(rel.source_id)}
                              className="mg-entity-link"
                            >
                              {rel.source_name}
                            </button>
                            <span className="mg-mono rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800">
                              {rel.relation}
                            </span>
                            <button
                              type="button"
                              onClick={() => onOpenEntity(rel.target_id)}
                              className="mg-entity-link"
                            >
                              {rel.target_name}
                            </button>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <span
                              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${
                                getPolarityStyle(rel.polarity).badge
                              }`}
                            >
                              {rel.polarity}
                            </span>
                            {rel.confidence != null && (
                              <span className="mg-mono text-[10px] text-[var(--mg-text-muted)]">
                                {Number(rel.confidence).toFixed(2)}
                              </span>
                            )}
                          </div>
                        </div>
                        <p className="text-xs leading-5 text-[var(--mg-text-muted)] italic">
                          “{rel.evidence_sentence}”
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {!loading && !error && entity && (
            <div className="space-y-4 mg-fade-in">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-lg font-extrabold text-[var(--mg-text)]">
                    {entity.name}
                  </h3>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                      getEntityColor(entity.type).badge
                    }`}
                  >
                    {entity.type}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <div className="mg-subcard px-3 py-2">
                    <p className="text-[10px] font-bold uppercase text-[var(--mg-text-muted)]">
                      Mentions
                    </p>
                    <p className="text-lg font-extrabold text-[var(--mg-text)]">
                      {entity.mention_count ?? 0}
                    </p>
                  </div>
                  <div className="mg-subcard px-3 py-2">
                    <p className="text-[10px] font-bold uppercase text-[var(--mg-text-muted)]">
                      Papers
                    </p>
                    <p className="text-lg font-extrabold text-[var(--mg-text)]">
                      {entity.paper_count ?? 0}
                    </p>
                  </div>
                </div>

                {entity.all_types?.length > 1 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-semibold text-[var(--mg-text-muted)]">
                      All types:
                    </span>
                    {entity.all_types.map((t) => (
                      <span
                        key={t}
                        className="rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-2 py-0.5 text-[10px] font-semibold text-[var(--mg-text-muted)]"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                )}

                {entity.aliases?.length > 0 && (
                  <div className="space-y-1">
                    <h4 className="text-[11px] font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
                      Aliases
                    </h4>
                    <div className="flex flex-wrap gap-1.5">
                      {entity.aliases.map((alias) => (
                        <span
                          key={alias}
                          className="rounded-md border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-2 py-0.5 text-[11px] text-[var(--mg-text-muted)]"
                        >
                          {alias}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-2">
                <h4 className="text-[11px] font-bold uppercase tracking-wide text-[var(--mg-text-muted)]">
                  Connected Biomedical Edges ({entityEdges.length})
                </h4>
                {entityEdges.length === 0 ? (
                  <p className="text-xs text-[var(--mg-text-muted)]">
                    No biomedical edges found for this entity.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {entityEdges.map((edge, idx) => {
                      const isOutgoing = edge.source_id === entity.id;
                      const neighborId = isOutgoing ? edge.target_id : edge.source_id;
                      const neighborName = isOutgoing ? edge.target_name : edge.source_name;
                      return (
                        <div key={edge.id || idx} className="mg-subcard p-3 space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5 text-xs">
                              <span className="mg-mono text-[10px] font-semibold text-[var(--mg-text-muted)]">
                                {isOutgoing ? "OUT" : "IN"}
                              </span>
                              <span className="mg-mono rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800">
                                {edge.relation}
                              </span>
                              <button
                                type="button"
                                onClick={() => onOpenEntity(neighborId)}
                                className="mg-entity-link"
                              >
                                {neighborName}
                              </button>
                            </div>
                            <div className="flex items-center gap-1.5">
                              <span
                                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${
                                  getPolarityStyle(edge.polarity).badge
                                }`}
                              >
                                {edge.polarity}
                              </span>
                              {edge.pmid && (
                                <button
                                  type="button"
                                  onClick={() => onOpenPaper(edge.pmid)}
                                  className="citation-chip cursor-pointer"
                                >
                                  PMID {edge.pmid}
                                </button>
                              )}
                            </div>
                          </div>
                          <p className="text-xs leading-5 text-[var(--mg-text-muted)] italic">
                            “{edge.evidence_sentence}”
                          </p>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
