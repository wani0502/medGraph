import { Component, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  askMedGraph,
  clearMemory,
  completeCheckup,
  deleteChat,
  getChat,
  getEntity,
  getHealth,
  getMemory,
  getPaper,
  getStats,
  listChats,
  renameChat,
  runCheckup,
  setUnauthorizedHandler,
  streamAgent,
  uploadHealthReport,
} from "./api/medgraph";
import { getCurrentUser, logoutUser } from "./authApi";
import ChatComposer from "./components/ChatComposer";
import ChatSidebar from "./components/ChatSidebar";
import ChatThread from "./components/ChatThread";
import DetailDrawer from "./components/DetailDrawer";
import GlossaryGuide from "./components/GlossaryGuide";
import HealthWorkspace from "./components/HealthWorkspace";
import LandingPage from "./components/LandingPage";
import ProactiveCheckin from "./components/ProactiveCheckin";
import RetrievalDetails from "./components/RetrievalDetails";
import SettingsPanel from "./components/SettingsPanel";
import StatsStrip from "./components/StatsStrip";
import SubgraphViewer from "./components/SubgraphViewer";
import "./styles/layout.css";

class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen flex items-center justify-center p-6 bg-slate-50">
          <div className="max-w-md w-full rounded-2xl border border-rose-200 bg-white p-6 space-y-3 shadow-sm">
            <h1 className="text-base font-bold text-rose-700">MedGraph hit a UI error</h1>
            <p className="text-xs text-slate-600 wrap-break-word">
              {this.state.error?.message || "Unexpected render error."}
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-semibold text-white cursor-pointer"
            >
              Reload App
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function hydrateTurns(messages = []) {
  const turns = [];
  for (let i = 0; i < messages.length; i += 1) {
    const msg = messages[i];
    if (msg.role !== "user") continue;
    const next = messages[i + 1];
    if (next && next.role === "assistant") {
      const meta = next.meta || {};
      const userMeta = msg.meta || {};
      const resolvedTaskMode =
        meta.result?.task_mode || meta.task_mode || userMeta.task_mode || "research";
      const fallbackResult = {
        query: msg.content,
        mode: meta.mode || userMeta.mode || "hybrid",
        task_mode: resolvedTaskMode,
        answer: next.content,
        key_findings: [],
        polarity_or_conflict_notes: [],
        evidence_strength: meta.evidence_strength || "limited",
        citations: (meta.citations || []).map((p) => ({ pmid: String(p) })),
        unverified_pmids: [],
        linked_entities: [],
        papers: [],
        evidence_edges: [],
        multi_hop_paths: [],
        subgraph: { nodes: [], edges: [] },
        trace: [],
        local_relevant: true,
        live_pubmed_used: Boolean(meta.live_pubmed_used),
        live_pubmed_count: 0,
        live_graph_used: Boolean(meta.live_graph_used),
      };
      turns.push({
        id: `turn-${msg.id}-${next.id}`,
        query: msg.content,
        engine: meta.engine || userMeta.engine || "agent",
        mode: meta.result?.mode || meta.mode || userMeta.mode || "hybrid",
        taskMode: resolvedTaskMode,
        createdAt: next.created_at || msg.created_at,
        result: meta.result || fallbackResult,
      });
      i += 1;
    }
  }
  return turns;
}

function MedGraphApp() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [health, setHealth] = useState(null);
  const [stats, setStats] = useState(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [statsError, setStatsError] = useState("");

  const [chats, setChats] = useState([]);
  const [activeChatId, setActiveChatId] = useState(null);
  const [loadingChat, setLoadingChat] = useState(false);

  const [memory, setMemory] = useState(null);
  const [checkin, setCheckin] = useState(null);
  const [checkinLoading, setCheckinLoading] = useState(false);
  const [checkinError, setCheckinError] = useState("");

  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [engine, setEngine] = useState("agent");
  const [taskMode, setTaskMode] = useState("research");
  const [topK, setTopK] = useState(6);
  const [allowLivePubmed, setAllowLivePubmed] = useState(true);

  const [turns, setTurns] = useState([]);
  const [selectedTurnId, setSelectedTurnId] = useState(null);
  const [pendingTurn, setPendingTurn] = useState(null);
  const [asking, setAsking] = useState(false);
  const [liveSteps, setLiveSteps] = useState([]);

  const [uploading, setUploading] = useState(false);
  const [uploadBanner, setUploadBanner] = useState(null);

  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [modalView, setModalView] = useState(null);

  const [drawerStack, setDrawerStack] = useState([]);
  const [drawerData, setDrawerData] = useState(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState("");
  const drawerReqRef = useRef(0);
  const chatReqRef = useRef(0);
  const userEpochRef = useRef(0);
  const inlineGraphRef = useRef(null);

  const userId = user?.id || null;

  useEffect(() => {
    if (!userId) return;
    try {
      const saved = JSON.parse(localStorage.getItem(`medgraph_prefs_${userId}`) || "null");
      if (saved && typeof saved === "object") {
        if (saved.mode) setMode(saved.mode);
        if (saved.engine) setEngine(saved.engine);
        if (typeof saved.topK === "number") setTopK(saved.topK);
        if (typeof saved.allowLivePubmed === "boolean") {
          setAllowLivePubmed(saved.allowLivePubmed);
        }
      }
    } catch {
      void 0;
    }
  }, [userId]);

  const activeChat = useMemo(
    () => chats.find((c) => c.id === activeChatId) || null,
    [chats, activeChatId]
  );

  const activeTurn = useMemo(() => {
    if (turns.length === 0) return null;
    return turns.find((t) => t.id === selectedTurnId) || turns[turns.length - 1];
  }, [turns, selectedTurnId]);

  const result = activeTurn?.result || null;
  const activeGraphEdges = result?.subgraph?.edges?.length || 0;

  const resetUserWorkspace = useCallback(() => {
    userEpochRef.current += 1;
    chatReqRef.current += 1;
    drawerReqRef.current += 1;
    setChats([]);
    setActiveChatId(null);
    setLoadingChat(false);
    setMemory(null);
    setCheckin(null);
    setCheckinLoading(false);
    setCheckinError("");
    setQuery("");
    setMode("hybrid");
    setEngine("agent");
    setTaskMode("research");
    setTopK(6);
    setAllowLivePubmed(true);
    setTurns([]);
    setSelectedTurnId(null);
    setPendingTurn(null);
    setAsking(false);
    setLiveSteps([]);
    setUploading(false);
    setUploadBanner(null);
    setMobileSidebarOpen(false);
    setInspectorOpen(false);
    setModalView(null);
    setDrawerStack([]);
    setDrawerData(null);
    setDrawerError("");
    setDrawerLoading(false);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      resetUserWorkspace();
      setUser(null);
    });
    return () => setUnauthorizedHandler(null);
  }, [resetUserWorkspace]);

  useEffect(() => {
    let cancelled = false;
    getCurrentUser()
      .then((currentUser) => {
        if (!cancelled) setUser(currentUser);
      })
      .catch(() => {
        if (!cancelled) setUser(null);
      })
      .finally(() => {
        if (!cancelled) setAuthChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const loadMetadata = useCallback(async () => {
    const epoch = userEpochRef.current;
    setStatsLoading(true);
    setStatsError("");
    const [healthRes, statsRes] = await Promise.allSettled([getHealth(), getStats()]);
    if (epoch !== userEpochRef.current) return;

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

  const refreshChats = useCallback(async () => {
    const epoch = userEpochRef.current;
    try {
      const data = await listChats();
      if (epoch !== userEpochRef.current) return [];
      const list = data?.chats || [];
      setChats(list);
      return list;
    } catch {
      return [];
    }
  }, []);

  const loadMemoryAndCheckin = useCallback(async (refreshCheckin = true) => {
    const epoch = userEpochRef.current;
    try {
      const mem = await getMemory();
      if (epoch !== userEpochRef.current) return;
      setMemory(mem);
      if (mem?.chats) setChats(mem.chats);
    } catch {
      if (epoch === userEpochRef.current) setMemory(null);
    }

    if (refreshCheckin && epoch === userEpochRef.current) {
      setCheckinLoading(true);
      setCheckinError("");
      try {
        const res = await runCheckup();
        if (epoch === userEpochRef.current) setCheckin(res);
      } catch (err) {
        if (epoch === userEpochRef.current) {
          setCheckinError(err.message || "Could not load proactive check-in.");
        }
      } finally {
        if (epoch === userEpochRef.current) setCheckinLoading(false);
      }
    }
  }, []);

  const openChat = useCallback(async (chatId) => {
    if (!chatId) {
      chatReqRef.current += 1;
      setActiveChatId(null);
      setTurns([]);
      setSelectedTurnId(null);
      setPendingTurn(null);
      setLiveSteps([]);
      return;
    }
    const reqId = ++chatReqRef.current;
    setActiveChatId(chatId);
    setLoadingChat(true);
    setPendingTurn(null);
    setLiveSteps([]);
    try {
      const payload = await getChat(chatId);
      if (reqId !== chatReqRef.current) return;
      const hydrated = hydrateTurns(payload?.messages || []);
      setTurns(hydrated);
      setSelectedTurnId(
        hydrated.length > 0 ? hydrated[hydrated.length - 1].id : null
      );
    } catch {
      if (reqId === chatReqRef.current) {
        setActiveChatId(null);
        setTurns([]);
        setSelectedTurnId(null);
      }
    } finally {
      if (reqId === chatReqRef.current) {
        setLoadingChat(false);
      }
    }
  }, []);

  useEffect(() => {
    if (!userId) return;
    loadMetadata();
    loadMemoryAndCheckin(true);
    refreshChats();
  }, [userId, loadMetadata, loadMemoryAndCheckin, refreshChats]);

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

  const handleAuthenticated = useCallback(
    (nextUser) => {
      resetUserWorkspace();
      setUser(nextUser);
    },
    [resetUserWorkspace]
  );

  const handleLogout = useCallback(async () => {
    try {
      await logoutUser();
    } catch {
      void 0;
    } finally {
      resetUserWorkspace();
      setUser(null);
    }
  }, [resetUserWorkspace]);

  async function handleAsk(promptText) {
    const clean = promptText.trim();
    if (!clean || asking || !userId) return;

    const epoch = userEpochRef.current;
    setAsking(true);
    setLiveSteps([]);
    setPendingTurn({ query: clean, engine, mode, taskMode, error: "" });
    let currentChatId = activeChatId;

    try {
      let finalData = null;
      if (engine === "agent") {
        await streamAgent({
          query: clean,
          mode,
          task_mode: taskMode,
          top_k_papers: topK,
          max_steps: 4,
          allow_live_pubmed: allowLivePubmed,
          chat_id: currentChatId,
          onMeta: (meta) => {
            if (epoch !== userEpochRef.current) return;
            if (meta?.chat_id) {
              currentChatId = meta.chat_id;
              setActiveChatId(meta.chat_id);
              refreshChats();
            }
          },
          onStep: (step) => {
            if (epoch === userEpochRef.current) {
              setLiveSteps((prev) => [...prev, step]);
            }
          },
          onDone: (data) => {
            finalData = data;
          },
        });
      } else {
        finalData = await askMedGraph({
          query: clean,
          mode,
          task_mode: taskMode,
          top_k_papers: topK,
          session_id: userId,
          chat_id: currentChatId,
        });
      }

      if (epoch !== userEpochRef.current) return;

      if (finalData) {
        const resolvedId = finalData.chat_id || currentChatId;
        if (resolvedId) setActiveChatId(resolvedId);
        const newTurn = {
          id: `turn-local-${Date.now()}`,
          query: clean,
          engine,
          mode: finalData.mode || mode,
          taskMode: finalData.task_mode || taskMode,
          createdAt: new Date().toISOString(),
          result: finalData,
        };
        setTurns((prev) => [...prev, newTurn]);
        setSelectedTurnId(newTurn.id);
        setPendingTurn(null);
        await Promise.all([refreshChats(), loadMemoryAndCheckin(false)]);
      } else {
        setPendingTurn(null);
      }
    } catch (err) {
      if (epoch === userEpochRef.current && err?.status !== 401) {
        setPendingTurn({
          query: clean,
          engine,
          mode,
          taskMode,
          error: err.message || "Unexpected error while querying MedGraph.",
        });
      }
    } finally {
      if (epoch === userEpochRef.current) {
        setAsking(false);
      }
    }
  }

  async function handleUploadFromComposer(file) {
    const epoch = userEpochRef.current;
    setUploading(true);
    setUploadBanner(null);
    try {
      const res = await uploadHealthReport(file);
      if (epoch !== userEpochRef.current) return;
      setUploadBanner({
        type: "success",
        text: `Parsed ${res.report.filename} and saved ${res.saved_facts.length} fact(s) to shared memory.`,
      });
      await loadMemoryAndCheckin(true);
    } catch (err) {
      if (epoch === userEpochRef.current && err?.status !== 401) {
        setUploadBanner({
          type: "error",
          text: err.message || "Failed to parse report.",
        });
      }
    } finally {
      if (epoch === userEpochRef.current) {
        setUploading(false);
      }
    }
  }

  function handleConsultQuery(text) {
    setModalView(null);
    setEngine("agent");
    handleAsk(text);
  }

  function handleSelectTurnGraph(turnId) {
    setSelectedTurnId(turnId);
    if (!inspectorOpen) {
      setTimeout(() => {
        inlineGraphRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 50);
    }
  }

  function handleNewChat() {
    if (asking) return;
    openChat(null);
    setQuery("");
  }

  async function handleRenameChat(chatId, title) {
    await renameChat(chatId, title);
    await refreshChats();
  }

  async function handleDeleteChat(chatId) {
    await deleteChat(chatId);
    await refreshChats();
    if (chatId === activeChatId) {
      openChat(null);
    }
  }

  async function handleMarkReviewed() {
    await completeCheckup();
    await loadMemoryAndCheckin(true);
  }

  function handleSavePreferences(nextPrefs) {
    setMode(nextPrefs.mode);
    setEngine(nextPrefs.engine);
    setTopK(nextPrefs.topK);
    setAllowLivePubmed(nextPrefs.allowLivePubmed);
    if (userId) {
      try {
        localStorage.setItem(`medgraph_prefs_${userId}`, JSON.stringify(nextPrefs));
      } catch {
        void 0;
      }
    }
  }

  async function handleClearMemory() {
    await clearMemory();
    await loadMemoryAndCheckin(true);
  }

  if (!authChecked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="text-xs font-semibold text-slate-500">Loading MedGraph...</div>
      </div>
    );
  }

  if (!user) {
    return <LandingPage onAuthenticated={handleAuthenticated} />;
  }

  const isConnected = health?.status === "ok" && health?.neo4j_connected;

  return (
    <div className="mg-app-shell">
      <ChatSidebar
        chats={chats}
        activeChatId={activeChatId}
        mobileOpen={mobileSidebarOpen}
        collapsed={sidebarCollapsed}
        isConnected={isConnected}
        stats={stats}
        memory={memory}
        checkin={checkin}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        onCollapseDesktop={() => setSidebarCollapsed(true)}
        onNewChat={handleNewChat}
        onSelectChat={openChat}
        onRenameChat={handleRenameChat}
        onDeleteChat={handleDeleteChat}
        onOpenReports={() => setModalView("reports")}
        onOpenCheckin={() => setModalView("checkin")}
        onRefreshMetadata={loadMetadata}
      />

      <div className="mg-main-column">
        <header className="mg-topbar">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              className="mg-icon-btn lg:hidden"
              aria-label="Open chat list"
            >
              ☰
            </button>
            {sidebarCollapsed && (
              <button
                type="button"
                onClick={() => setSidebarCollapsed(false)}
                className="mg-icon-btn hidden lg:inline-flex"
                title="Open sidebar"
                aria-label="Open sidebar"
              >
                ☰
              </button>
            )}
            <h1 className="text-sm font-bold truncate text-(--mg-text)">
              {activeChat?.title || "New chat"}
            </h1>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span
              className="hidden sm:inline text-xs text-(--mg-text-muted) max-w-40 truncate"
              title={user.email}
            >
              {user.full_name || user.email}
            </span>
            <button
              type="button"
              onClick={() => setInspectorOpen((v) => !v)}
              className={
                inspectorOpen
                  ? "rounded-full border border-(--mg-primary) bg-(--mg-primary-soft) px-3 py-1.5 text-xs font-semibold text-(--mg-primary) cursor-pointer"
                  : "mg-btn-ghost py-1.5 px-3 text-xs"
              }
            >
              Graph &amp; Evidence
              {activeGraphEdges > 0 ? ` (${activeGraphEdges})` : ""}
            </button>
            <button
              type="button"
              onClick={() => setModalView("help")}
              className="mg-btn-ghost py-1.5 px-3 text-xs"
            >
              ? Help
            </button>
            <button
              type="button"
              onClick={() => setModalView("settings")}
              className="mg-btn-ghost py-1.5 px-3 text-xs"
            >
              Settings
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="mg-btn-ghost py-1.5 px-3 text-xs"
            >
              Sign out
            </button>
          </div>
        </header>

        <div className="mg-workspace-row">
          <section className="mg-chat-pane">
            <div className="mg-chat-scroll">
              <ChatThread
                turns={turns}
                pendingTurn={pendingTurn}
                selectedTurnId={activeTurn?.id || null}
                liveSteps={liveSteps}
                checkin={checkin}
                loadingChat={loadingChat}
                onSelectTurnGraph={handleSelectTurnGraph}
                onOpenPaper={openPaper}
                onStarterClick={(prompt) => handleAsk(prompt)}
                onOpenCheckin={() => setModalView("checkin")}
              />

              {result && !inspectorOpen && (
                <div ref={inlineGraphRef} className="mg-chat-inner mt-6 pb-4">
                  <SubgraphViewer
                    querySubgraph={result.subgraph || null}
                    queryLabel={result.query || ""}
                    hasQueryResult={true}
                    localRelevant={result.local_relevant ?? true}
                    livePubmedUsed={Boolean(result.live_pubmed_used)}
                    livePubmedCount={result.live_pubmed_count || 0}
                    liveGraphUsed={Boolean(result.live_graph_used)}
                    stats={stats}
                    onOpenPaper={openPaper}
                    onOpenEntity={openEntity}
                  />
                </div>
              )}
            </div>

            <ChatComposer
              query={query}
              setQuery={setQuery}
              mode={mode}
              setMode={setMode}
              engine={engine}
              setEngine={setEngine}
              taskMode={taskMode}
              setTaskMode={setTaskMode}
              topK={topK}
              setTopK={setTopK}
              loading={asking}
              uploading={uploading}
              uploadBanner={uploadBanner}
              onClearUploadBanner={() => setUploadBanner(null)}
              onUploadFile={handleUploadFromComposer}
              onSubmit={handleAsk}
              onOpenReports={() => setModalView("reports")}
            />
          </section>

          {inspectorOpen && (
            <>
              <div
                className="mg-inspector-backdrop"
                onClick={() => setInspectorOpen(false)}
                aria-hidden="true"
              />
              <aside className="mg-inspector-panel" aria-label="Graph and evidence">
                <div className="flex items-center justify-between gap-2 px-4 py-3 bg-white border-b border-(--mg-border) shrink-0">
                  <div className="min-w-0">
                    <h2 className="text-sm font-bold text-(--mg-text)">
                      Graph &amp; Evidence
                    </h2>
                    <p className="text-[11px] text-(--mg-text-muted) truncate">
                      {result?.query || "Exploring local Neo4j corpus"}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setInspectorOpen(false)}
                    className="mg-icon-btn"
                    aria-label="Close panel"
                  >
                    ✕
                  </button>
                </div>

                <div className="mg-inspector-scroll">
                  <StatsStrip
                    stats={stats}
                    loading={statsLoading}
                    error={statsError}
                  />
                  <SubgraphViewer
                    querySubgraph={result?.subgraph || null}
                    queryLabel={result?.query || ""}
                    hasQueryResult={Boolean(result)}
                    localRelevant={result?.local_relevant ?? true}
                    livePubmedUsed={Boolean(result?.live_pubmed_used)}
                    livePubmedCount={result?.live_pubmed_count || 0}
                    liveGraphUsed={Boolean(result?.live_graph_used)}
                    stats={stats}
                    onOpenPaper={openPaper}
                    onOpenEntity={openEntity}
                  />
                  <RetrievalDetails
                    data={result}
                    onOpenPaper={openPaper}
                    onOpenEntity={openEntity}
                  />
                </div>
              </aside>
            </>
          )}
        </div>
      </div>

      {modalView && (
        <div
          className="mg-modal-overlay"
          onClick={() => setModalView(null)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="mg-modal-card"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-2 px-5 py-3.5 border-b border-(--mg-border) shrink-0">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setModalView("reports")}
                  className={
                    modalView === "reports"
                      ? "rounded-full bg-(--mg-primary-soft) text-(--mg-primary) px-3 py-1 text-xs font-bold cursor-pointer"
                      : "px-3 py-1 text-xs font-semibold text-(--mg-text-muted) hover:text-(--mg-text) cursor-pointer"
                  }
                >
                  Reports &amp; Memory
                </button>
                <button
                  type="button"
                  onClick={() => setModalView("checkin")}
                  className={
                    modalView === "checkin"
                      ? "rounded-full bg-(--mg-primary-soft) text-(--mg-primary) px-3 py-1 text-xs font-bold cursor-pointer"
                      : "px-3 py-1 text-xs font-semibold text-(--mg-text-muted) hover:text-(--mg-text) cursor-pointer"
                  }
                >
                  Routine Check-In
                </button>
                <button
                  type="button"
                  onClick={() => setModalView("help")}
                  className={
                    modalView === "help"
                      ? "rounded-full bg-(--mg-primary-soft) text-(--mg-primary) px-3 py-1 text-xs font-bold cursor-pointer"
                      : "px-3 py-1 text-xs font-semibold text-(--mg-text-muted) hover:text-(--mg-text) cursor-pointer"
                  }
                >
                  Help &amp; Glossary
                </button>
                <button
                  type="button"
                  onClick={() => setModalView("settings")}
                  className={
                    modalView === "settings"
                      ? "rounded-full bg-(--mg-primary-soft) text-(--mg-primary) px-3 py-1 text-xs font-bold cursor-pointer"
                      : "px-3 py-1 text-xs font-semibold text-(--mg-text-muted) hover:text-(--mg-text) cursor-pointer"
                  }
                >
                  Settings
                </button>
              </div>
              <button
                type="button"
                onClick={() => setModalView(null)}
                className="mg-icon-btn"
                aria-label="Close modal"
              >
                ✕
              </button>
            </div>

            <div className="mg-modal-body">
              {modalView === "reports" ? (
                <HealthWorkspace
                  sessionId={userId}
                  memory={memory}
                  embedded={true}
                  onMemoryChanged={() => loadMemoryAndCheckin(true)}
                  onConsultQuery={handleConsultQuery}
                />
              ) : modalView === "checkin" ? (
                <ProactiveCheckin
                  checkin={checkin}
                  loading={checkinLoading}
                  error={checkinError}
                  onRefresh={() => loadMemoryAndCheckin(true)}
                  onMarkReviewed={handleMarkReviewed}
                  onSelectQuery={handleConsultQuery}
                />
              ) : modalView === "help" ? (
                <GlossaryGuide embedded={true} />
              ) : (
                <SettingsPanel
                  user={user}
                  preferences={{ mode, engine, topK, allowLivePubmed }}
                  memoryCounts={{
                    facts: memory?.facts?.length ?? 0,
                    reports: memory?.reports?.length ?? 0,
                    chats: chats.length,
                  }}
                  onUserUpdated={(updated) => setUser(updated)}
                  onSavePreferences={handleSavePreferences}
                  onClearMemory={handleClearMemory}
                  onAccountDeleted={() => {
                    resetUserWorkspace();
                    setUser(null);
                  }}
                />
              )}
            </div>
          </div>
        </div>
      )}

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

export default function App() {
  return (
    <ErrorBoundary>
      <MedGraphApp />
    </ErrorBoundary>
  );
}