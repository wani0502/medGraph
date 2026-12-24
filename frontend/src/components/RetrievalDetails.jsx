import { useState } from "react";
import { getPolarityStyle } from "../constants/graphTheme";

const TABS = [
  { id: "papers", label: "Papers" },
  { id: "edges", label: "Evidence Edges" },
  { id: "paths", label: "Multi-Hop" },
  { id: "entities", label: "Entities" },
];

export default function RetrievalDetails({ data, onOpenPaper, onOpenEntity }) {
  const [activeTab, setActiveTab] = useState("papers");

  if (!data) return null;

  const papers = data.papers || [];
  const edges = data.evidence_edges || [];
  const paths = data.multi_hop_paths || [];
  const entities = data.linked_entities || [];
  const nodeCount = data.subgraph?.nodes?.length || 0;
  const edgeCount = data.subgraph?.edges?.length || 0;

  return (
    <section className="mg-card p-5 space-y-4 mg-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--mg-border)]">
        <div className="flex flex-wrap items-center gap-1">
          {TABS.map((tab) => {
            const counts = {
              papers: papers.length,
              edges: edges.length,
              paths: paths.length,
              entities: entities.length,
            };
            return (
              <button
                key={tab.id}
                type="button"
                data-active={activeTab === tab.id}
                onClick={() => setActiveTab(tab.id)}
                className="mg-tab"
              >
                {tab.label} ({counts[tab.id]})
              </button>
            );
          })}
        </div>

        <span className="pb-2 text-xs font-medium text-[var(--mg-text-muted)]">
          Subgraph payload: <span className="mg-mono">{nodeCount}</span> nodes ·{" "}
          <span className="mg-mono">{edgeCount}</span> edges
        </span>
      </div>

      {activeTab === "papers" && (
        <div className="space-y-2.5">
          {papers.length === 0 ? (
            <p className="text-sm text-[var(--mg-text-muted)]">No papers retrieved.</p>
          ) : (
            papers.map((paper) => (
              <div key={paper.pmid} className="mg-subcard p-3.5 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => onOpenPaper?.(paper.pmid)}
                    className="citation-chip cursor-pointer"
                  >
                    PMID {paper.pmid}
                  </button>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] mg-mono text-[var(--mg-text-muted)]">
                    <span>RRF {paper.rrf_score}</span>
                    {paper.vector_rank && <span>vec#{paper.vector_rank}</span>}
                    {paper.bm25_rank && <span>bm25#{paper.bm25_rank}</span>}
                    {paper.graph_hits > 0 && <span>graph×{paper.graph_hits}</span>}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onOpenPaper?.(paper.pmid)}
                  className="text-sm font-semibold text-[var(--mg-text)] hover:text-[var(--mg-primary)] text-left cursor-pointer"
                >
                  {paper.title}
                </button>
                <p className="text-xs text-[var(--mg-text-muted)] line-clamp-2">
                  {paper.abstract}
                </p>
              </div>
            ))
          )}
        </div>
      )}

      {activeTab === "edges" && (
        <div className="space-y-2.5">
          {edges.length === 0 ? (
            <p className="text-sm text-[var(--mg-text-muted)]">
              No graph edges returned (switch to Hybrid RRF mode for graph traversal).
            </p>
          ) : (
            edges.map((edge, idx) => (
              <div key={edge.evidence_id || idx} className="mg-subcard p-3.5 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5 text-xs font-semibold">
                    <button
                      type="button"
                      onClick={() => onOpenEntity?.(edge.source_id)}
                      className="mg-entity-link"
                    >
                      {edge.source_name}
                    </button>
                    <span className="mg-mono rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] text-teal-800">
                      {edge.relation}
                    </span>
                    <button
                      type="button"
                      onClick={() => onOpenEntity?.(edge.target_id)}
                      className="mg-entity-link"
                    >
                      {edge.target_name}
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
                    <button
                      type="button"
                      onClick={() => onOpenPaper?.(edge.pmid)}
                      className="citation-chip cursor-pointer"
                    >
                      PMID {edge.pmid}
                    </button>
                  </div>
                </div>
                <p className="text-xs leading-5 text-[var(--mg-text-muted)] italic">
                  “{edge.evidence_sentence}”
                </p>
              </div>
            ))
          )}
        </div>
      )}

      {activeTab === "paths" && (
        <div className="space-y-2">
          {paths.length === 0 ? (
            <p className="text-sm text-[var(--mg-text-muted)]">
              No multi-hop paths found for this query mode.
            </p>
          ) : (
            paths.map((path, idx) => (
              <div
                key={idx}
                className="mg-subcard p-3 flex flex-wrap items-center justify-between gap-2"
              >
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="font-semibold">{path.start_name}</span>
                  <span className="mg-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-200/70">
                    {path.rel1}
                  </span>
                  <span className="font-semibold text-[var(--mg-primary)]">
                    {path.bridge_name}
                  </span>
                  <span className="mg-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-200/70">
                    {path.rel2}
                  </span>
                  <span className="font-semibold">{path.end_name}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {path.pmid1 && (
                    <button
                      type="button"
                      onClick={() => onOpenPaper?.(path.pmid1)}
                      className="citation-chip cursor-pointer"
                    >
                      {path.pmid1}
                    </button>
                  )}
                  {path.pmid2 && path.pmid2 !== path.pmid1 && (
                    <button
                      type="button"
                      onClick={() => onOpenPaper?.(path.pmid2)}
                      className="citation-chip cursor-pointer"
                    >
                      {path.pmid2}
                    </button>
                  )}
                  <span className="rounded-full border border-[var(--mg-border)] bg-white px-2 py-0.5 text-[10px] font-semibold text-[var(--mg-text-muted)]">
                    {path.cross_paper ? "cross-paper" : "same-paper"}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {activeTab === "entities" && (
        <div className="flex flex-wrap gap-2">
          {entities.length === 0 ? (
            <p className="text-sm text-[var(--mg-text-muted)]">
              No linked entities returned (switch to Hybrid RRF mode for entity linking).
            </p>
          ) : (
            entities.map((entity) => (
              <button
                key={entity.id}
                type="button"
                onClick={() => onOpenEntity?.(entity.id)}
                className="mg-subcard px-3 py-2 space-y-0.5 text-left hover:border-[var(--mg-primary)] transition-colors cursor-pointer"
              >
                <p className="text-xs font-bold text-[var(--mg-text)]">{entity.name}</p>
                <p className="text-[11px] text-[var(--mg-text-muted)] mg-mono">
                  {entity.type} · {(entity.match_sources || []).join("+")} ·{" "}
                  {entity.paper_count} papers
                </p>
              </button>
            ))
          )}
        </div>
      )}
    </section>
  );
}
