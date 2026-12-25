import { useCallback, useEffect, useRef, useState } from "react";
import { askAgent, askMedGraph, getEntity, getHealth, getPaper, getStats } from "./api/medgraph";
import AgentTrace from "./components/AgentTrace";
import AnswerCard from "./components/AnswerCard";
import DetailDrawer from "./components/DetailDrawer";
import QueryPanel from "./components/QueryPanel";
import RetrievalDetails from "./components/RetrievalDetails";
import StatsStrip from "./components/StatsStrip";
import SubgraphViewer from "./components/SubgraphViewer";

export default function App() {
  const [health, setHealth] = useState(null);
  const [stats, setStats] = useState(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [statsError, setStatsError] = useState("");

  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [engine, setEngine] = useState("agent");
  const [topK, setTopK] = useState(6);

  const [result, setResult] = useState(null);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");

  const [drawerStack, setDrawerStack] = useState([]);
  const [drawerData, setDrawerData] = useState(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState("");
  const drawerReqRef = useRef(0);

  const loadMetadata = useCallback(async () => {
    setStatsLoading(true);
    setStatsError("");
    const [healthRes, statsRes] = await Promise.allSettled([getHealth(), getStats()]);

    if (healthRes.status === "fulfilled") {
      setHealth(healthRes.value);
    } else {
      setHealth({ status: "offline", neo4j_connected: false });
    }

    if (statsRes.status === "fulfilled") {
      setStats(statsRes.value);
    } else {
      setStatsError(statsRes.reason?.message || "Failed to connect");
    }
    setStatsLoading(false);
  }, []);

  useEffect(() => {
    loadMetadata();
  }, [loadMetadata]);

  const loadDrawerItem = useCallback(async (target) => {
    const reqId = ++drawerReqRef.current;
    setDrawerLoading(true);
    setDrawerError("");
    setDrawerData(null);
    try {
      const payload =
        target.kind === "paper" ? await getPaper(target.id) : await getEntity(target.id);
      if (reqId === drawerReqRef.current) {
        setDrawerData(payload);
      }
    } catch (err) {
      if (reqId === drawerReqRef.current) {
        setDrawerError(err.message || "Failed to fetch details.");
      }
    } finally {
      if (reqId === drawerReqRef.current) {
        setDrawerLoading(false);
      }
    }
  }, []);

  const openPaper = useCallback(
    (pmid) => {
      const id = String(pmid || "").trim();
      if (!id) return;
      const target = { kind: "paper", id };
      setDrawerStack((prev) => {
        const top = prev[prev.length - 1];
        if (top && top.kind === target.kind && top.id === target.id) return prev;
        return [...prev, target];
      });
      loadDrawerItem(target);
    },
    [loadDrawerItem]
  );

  const openEntity = useCallback(
    (entityId) => {
      const id = String(entityId || "").trim();
      if (!id) return;
      const target = { kind: "entity", id };
      setDrawerStack((prev) => {
        const top = prev[prev.length - 1];
        if (top && top.kind === target.kind && top.id === target.id) return prev;
        return [...prev, target];
      });
      loadDrawerItem(target);
    },
    [loadDrawerItem]
  );

  const goBackDrawer = useCallback(() => {
    setDrawerStack((prev) => {
      if (prev.length <= 1) return prev;
      const next = prev.slice(0, -1);
      loadDrawerItem(next[next.length - 1]);
      return next;
    });
  }, [loadDrawerItem]);

  const closeDrawer = useCallback(() => {
    drawerReqRef.current += 1;
    setDrawerStack([]);
    setDrawerData(null);
    setDrawerError("");
    setDrawerLoading(false);
  }, []);

  async function handleAsk(promptText) {
    setAsking(true);
    setAskError("");
    try {
      const data =
        engine === "agent"
          ? await askAgent({
              query: promptText,
              mode,
              top_k_papers: topK,
              max_steps: 4,
              allow_live_pubmed: true,
            })
          : await askMedGraph({
              query: promptText,
              mode,
              top_k_papers: topK,
            });
      setResult(data);
    } catch (err) {
      setAskError(err.message || "Unexpected error while querying MedGraph.");
    } finally {
      setAsking(false);
    }
  }

  const isConnected = health?.status === "ok" && health?.neo4j_connected;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 border-b border-[var(--mg-border)] bg-white/85 backdrop-blur-md">
        <div className="mg-shell py-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-[var(--mg-primary)] text-white flex items-center justify-center font-extrabold text-sm tracking-tight">
              MG
            </div>
            <div>
              <h1 className="text-lg font-extrabold leading-tight tracking-tight text-[var(--mg-text)]">
                MedGraph
              </h1>
              <p className="text-xs text-[var(--mg-text-muted)]">
                Biomedical Knowledge Graph &amp; Agentic GraphRAG
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <span
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold ${
                isConnected
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-slate-100 text-slate-600 border-slate-200"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isConnected ? "bg-emerald-500" : "bg-slate-400"
                }`}
              />
              {isConnected ? "Neo4j Live" : "Backend Offline"}
            </span>
            <button
              type="button"
              onClick={loadMetadata}
              disabled={statsLoading}
              className="mg-btn-ghost"
            >
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="mg-shell flex-1 py-6 space-y-5 w-full">
        <StatsStrip stats={stats} loading={statsLoading} error={statsError} />
        <QueryPanel
          query={query}
          setQuery={setQuery}
          mode={mode}
          setMode={setMode}
          engine={engine}
          setEngine={setEngine}
          topK={topK}
          setTopK={setTopK}
          loading={asking}
          onSubmit={handleAsk}
        />
        <AnswerCard
          data={result}
          loading={asking}
          error={askError}
          onOpenPaper={openPaper}
        />
        <AgentTrace data={result} />
        <SubgraphViewer
          querySubgraph={result?.subgraph || null}
          queryLabel={result?.query || ""}
          stats={stats}
          onOpenPaper={openPaper}
          onOpenEntity={openEntity}
        />
        <RetrievalDetails
          data={result}
          onOpenPaper={openPaper}
          onOpenEntity={openEntity}
        />
      </main>

      <footer className="border-t border-[var(--mg-border)] bg-white/70">
        <div className="mg-shell py-4 text-xs text-[var(--mg-text-muted)] flex flex-wrap items-center justify-between gap-2">
          <span>MedGraph summarizes retrieved PubMed abstracts and is not medical advice.</span>
          <span className="mg-mono">FastAPI · Neo4j AuraDB · LangGraph · Gemini</span>
        </div>
      </footer>

      <DetailDrawer
        stack={drawerStack}
        data={drawerData}
        loading={drawerLoading}
        error={drawerError}
        onClose={closeDrawer}
        onBack={goBackDrawer}
        onOpenPaper={openPaper}
        onOpenEntity={openEntity}
      />
    </div>
  );
}
