import { useEffect, useRef } from "react";
import AgentTrace from "./AgentTrace";
import AnswerCard from "./AnswerCard";
import ClaimVerificationPanel from "./ClaimVerificationPanel";
import BrandLogo from "./BrandLogo";

const STARTER_QUERIES = [
  "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?",
  "How is obesity linked to insulin resistance and cardiovascular disease?",
  "Which drug treats pneumonia?",
  "Which drugs are contraindicated for Type 2 Diabetes Mellitus?",
];

function formatTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

export default function ChatThread({
  turns,
  pendingTurn,
  selectedTurnId,
  liveSteps,
  checkin,
  loadingChat,
  onSelectTurnGraph,
  onOpenPaper,
  onStarterClick,
  onOpenCheckin,
}) {
  const bottomRef = useRef(null);
  const prevCountRef = useRef(turns.length);

  useEffect(() => {
    const grew = turns.length > prevCountRef.current;
    prevCountRef.current = turns.length;
    if (grew || pendingTurn) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [turns.length, pendingTurn]);

  if (loadingChat) {
    return (
      <div className="mg-chat-inner py-16 space-y-4">
        <div className="mg-shimmer h-10 w-2/3 ml-auto rounded-2xl" />
        <div className="mg-shimmer h-36 w-full rounded-2xl" />
      </div>
    );
  }

  if (turns.length === 0 && !pendingTurn) {
    return (
      <div className="mg-chat-inner min-h-full flex flex-col justify-center py-8 space-y-6">
        <div className="text-center space-y-2">
          <BrandLogo size="lg" />
          <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[var(--mg-text)]">
            What biomedical question can we research?
          </h2>
          <p className="text-sm text-[var(--mg-text-muted)] max-w-lg mx-auto">
            Grounded in your local Type 2 Diabetes &amp; obesity graph, with live PubMed
            search, dynamic subgraphs, and shared health-report memory.
          </p>
        </div>

        {checkin?.personalized && (
          <div className="rounded-2xl border border-indigo-200 bg-indigo-50/70 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0 flex-1">
              <p className="text-[11px] font-bold uppercase tracking-wide text-indigo-700">
                Proactive Check-In · {checkin.priority_level}
              </p>
              <p className="text-xs text-indigo-950 truncate">{checkin.greeting}</p>
            </div>
            <button
              type="button"
              onClick={onOpenCheckin}
              className="rounded-full border border-indigo-200 bg-white px-3 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 cursor-pointer shrink-0"
            >
              Review
            </button>
          </div>
        )}

        <div className="mg-starter-grid">
          {STARTER_QUERIES.map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => onStarterClick?.(prompt)}
              className="mg-starter-card"
            >
              {prompt}
            </button>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="mg-chat-inner mg-chat-thread">
      {turns.map((turn, idx) => {
        const isSelected = turn.id === selectedTurnId;
        const graphEdges = turn.result?.subgraph?.edges?.length || 0;
        const hasTrace = Boolean(turn.result?.trace?.length);
        const isReportTurn =
          turn.taskMode === "report_analysis" ||
          turn.result?.task_mode === "report_analysis";

        return (
          <div key={turn.id} className="space-y-2.5 mg-fade-in">
            <div className="mg-chat-user-row">
              <div className="mg-chat-user-bubble space-y-1">
                <p className="text-sm leading-6 whitespace-pre-wrap">{turn.query}</p>
                <div className="flex flex-wrap items-center justify-end gap-2 text-[10px] opacity-80 mg-mono">
                  <span>{turn.engine === "agent" ? "Agent" : "GraphRAG"}</span>
                  {isReportTurn && <span>Report Analysis</span>}
                  <span>{turn.mode}</span>
                  {turn.createdAt && <span>{formatTime(turn.createdAt)}</span>}
                </div>
              </div>
            </div>

            <div className="mg-chat-assistant-wrap">
              <AnswerCard
                data={turn.result}
                loading={false}
                error=""
                onOpenPaper={onOpenPaper}
              />

              <div className="flex flex-wrap items-center justify-between gap-2 px-1">
                <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold mg-mono">
                  <span className="text-[var(--mg-text-muted)] font-medium">
                    Turn {idx + 1}
                  </span>
                  {turn.result?.local_graph_available === false && (
                    <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-amber-800">
                      Neo4j offline · Live fallback
                    </span>
                  )}
                  {turn.result?.live_pubmed_used && (
                    <span className="rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-teal-800">
                      {turn.result.live_pubmed_count} live PubMed
                    </span>
                  )}
                  {(turn.result?.curated_edge_count || 0) > 0 && (
                    <span className="rounded-full border border-slate-300 bg-slate-50 px-2 py-0.5 text-slate-700">
                      {turn.result.curated_edge_count} curated
                    </span>
                  )}
                  {(turn.result?.live_edge_count || 0) > 0 && (
                    <span className="rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-sky-800">
                      {turn.result.live_edge_count} auto-extracted
                    </span>
                  )}
                  {(turn.result?.conflict_count || 0) > 0 && (
                    <span className="rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-rose-700">
                      {turn.result.conflict_count} conflict
                      {turn.result.conflict_count === 1 ? "" : "s"}
                    </span>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => onSelectTurnGraph?.(turn.id)}
                  className={
                    isSelected
                      ? "rounded-full border border-[var(--mg-primary)] bg-[var(--mg-primary-soft)] px-3 py-1 text-[11px] font-semibold text-[var(--mg-primary)] cursor-pointer"
                      : "mg-btn-ghost py-1 px-3 text-[11px]"
                  }
                >
                  Graph &amp; Sources ({graphEdges})
                </button>
              </div>

              <ClaimVerificationPanel
                claimVerification={turn.result?.claim_verification}
                onOpenPaper={onOpenPaper}
              />

              {hasTrace && (
                <details className="px-1">
                  <summary className="text-[11px] font-semibold text-[var(--mg-text-muted)] cursor-pointer hover:text-[var(--mg-primary)]">
                    Agent trace ({turn.result.trace.length} steps)
                  </summary>
                  <div className="mt-2">
                    <AgentTrace data={turn.result} liveSteps={[]} streaming={false} />
                  </div>
                </details>
              )}
            </div>
          </div>
        );
      })}

      {pendingTurn && (
        <div className="space-y-2.5 mg-fade-in">
          <div className="mg-chat-user-row">
            <div className="mg-chat-user-bubble space-y-1">
              <p className="text-sm leading-6 whitespace-pre-wrap">{pendingTurn.query}</p>
              <div className="flex items-center justify-end gap-2 text-[10px] opacity-80 mg-mono">
                <span>{pendingTurn.engine === "agent" ? "Agent" : "GraphRAG"}</span>
                {pendingTurn.taskMode === "report_analysis" && (
                  <span>Report Analysis</span>
                )}
                <span>{pendingTurn.mode}</span>
              </div>
            </div>
          </div>

          {pendingTurn.engine === "agent" && !pendingTurn.error && (
            <AgentTrace data={null} liveSteps={liveSteps} streaming={true} />
          )}

          <AnswerCard
            data={null}
            loading={!pendingTurn.error}
            error={pendingTurn.error || ""}
            onOpenPaper={onOpenPaper}
          />
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
}