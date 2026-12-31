import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getGraphSlice } from "../api/medgraph";
import {
  ENTITY_COLORS,
  ENTITY_TYPES,
  POLARITY_STYLES,
  RELATION_TYPES,
  getEntityColor,
  getPolarityStyle,
  truncateLabel,
} from "../constants/graphTheme";

const VIEW_W = 920;
const VIEW_H = 480;

function hashString(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function getEdgeTier(edge) {
  if (edge?.trust_tier === "on_the_fly") return "on_the_fly";
  if (edge?.trust_tier === "curated") return "curated";
  if (
    edge?.live_extracted ||
    edge?.extraction_source === "live_pubmed_llm" ||
    String(edge?.source || "").startsWith("live:") ||
    String(edge?.target || "").startsWith("live:")
  ) {
    return "on_the_fly";
  }
  return "curated";
}

function computeLayout(rawNodes, rawEdges) {
  const nodeMap = new Map();
  for (const node of rawNodes || []) {
    if (node?.id && !nodeMap.has(node.id)) {
      nodeMap.set(node.id, { ...node });
    }
  }

  const validEdges = (rawEdges || []).filter(
    (edge) =>
      edge?.source &&
      edge?.target &&
      edge.source !== edge.target &&
      nodeMap.has(edge.source) &&
      nodeMap.has(edge.target)
  );

  const nodes = Array.from(nodeMap.values());
  if (nodes.length === 0) {
    return { nodes: [], edges: [] };
  }

  const degree = new Map();
  for (const edge of validEdges) {
    degree.set(edge.source, (degree.get(edge.source) || 0) + 1);
    degree.set(edge.target, (degree.get(edge.target) || 0) + 1);
  }

  const cx = VIEW_W / 2;
  const cy = VIEW_H / 2;
  const baseRadius = Math.min(VIEW_W, VIEW_H) * 0.36;

  const simNodes = nodes.map((node, idx) => {
    const deg = degree.get(node.id) || 0;
    const mentionBoost = node.mention_count
      ? Math.min(4, Math.log2(node.mention_count + 1) * 0.65)
      : 0;
    const r = Math.min(
      24,
      Math.max(13, 12 + Math.sqrt(deg) * 2.1 + mentionBoost + (node.seed ? 2.5 : 0))
    );
    const angle =
      (idx / Math.max(nodes.length, 1)) * Math.PI * 2 +
      (hashString(node.id) % 31) * 0.01;
    const dist = node.seed
      ? baseRadius * 0.45
      : baseRadius * (0.72 + (hashString(node.id) % 28) / 100);
    return {
      ...node,
      r,
      degree: deg,
      x: cx + Math.cos(angle) * dist,
      y: cy + Math.sin(angle) * dist,
      vx: 0,
      vy: 0,
    };
  });

  const simById = new Map(simNodes.map((n) => [n.id, n]));
  const idealArea = VIEW_W * VIEW_H;
  const k = Math.max(68, Math.sqrt(idealArea / Math.max(simNodes.length, 1)) * 0.72);
  const iterations = Math.min(180, Math.max(90, 220 - simNodes.length));

  for (let iter = 0; iter < iterations; iter += 1) {
    const cooling = 1 - iter / iterations;

    for (let i = 0; i < simNodes.length; i += 1) {
      const a = simNodes[i];
      for (let j = i + 1; j < simNodes.length; j += 1) {
        const b = simNodes[j];
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        let dist = Math.hypot(dx, dy);
        if (dist < 0.1) {
          dx = 0.5;
          dy = 0.5;
          dist = Math.hypot(dx, dy);
        }
        const minSep = a.r + b.r + 36;
        let force = (k * k) / (dist * 1.4);
        if (dist < minSep) {
          force += (minSep - dist) * 2.2;
        }
        const fx = (dx / dist) * force * 0.035;
        const fy = (dy / dist) * force * 0.035;
        a.vx += fx;
        a.vy += fy;
        b.vx -= fx;
        b.vy -= fy;
      }
    }

    for (const edge of validEdges) {
      const s = simById.get(edge.source);
      const t = simById.get(edge.target);
      const dx = t.x - s.x;
      const dy = t.y - s.y;
      const dist = Math.max(1, Math.hypot(dx, dy));
      const targetLen = k * 1.15;
      const pull = (dist - targetLen) * 0.045;
      const fx = (dx / dist) * pull;
      const fy = (dy / dist) * pull;
      s.vx += fx;
      s.vy += fy;
      t.vx -= fx;
      t.vy -= fy;
    }

    for (const node of simNodes) {
      const centerPull = node.seed ? 0.022 : 0.011;
      node.vx += (cx - node.x) * centerPull;
      node.vy += (cy - node.y) * centerPull;
      node.vx *= 0.8;
      node.vy *= 0.8;

      const stepLimit = 18 * Math.max(0.18, cooling);
      const mag = Math.hypot(node.vx, node.vy);
      if (mag > stepLimit) {
        node.vx = (node.vx / mag) * stepLimit;
        node.vy = (node.vy / mag) * stepLimit;
      }

      const pad = node.r + 22;
      node.x = Math.min(VIEW_W - pad, Math.max(pad, node.x + node.vx));
      node.y = Math.min(VIEW_H - pad, Math.max(pad, node.y + node.vy));
    }
  }

  const pairGroups = new Map();
  for (const edge of validEdges) {
    const key =
      edge.source < edge.target
        ? `${edge.source}__${edge.target}`
        : `${edge.target}__${edge.source}`;
    if (!pairGroups.has(key)) pairGroups.set(key, []);
    pairGroups.get(key).push(edge);
  }

  const layoutEdges = [];
  for (const group of pairGroups.values()) {
    const total = group.length;
    group.forEach((edge, idx) => {
      const flip = edge.source > edge.target ? -1 : 1;
      layoutEdges.push({
        ...edge,
        key:
          edge.id ||
          `${edge.source}-${edge.relation}-${edge.target}-${edge.pmid || idx}-${edge.polarity || "pos"}-${idx}`,
        pairIndex: idx,
        pairTotal: total,
        flip,
      });
    });
  }

  return { nodes: simNodes, edges: layoutEdges };
}

function buildEdgePath(edge, srcPos, tgtPos, srcR, tgtR) {
  const dx = tgtPos.x - srcPos.x;
  const dy = tgtPos.y - srcPos.y;
  const dist = Math.hypot(dx, dy);
  if (dist < 1) return null;

  const nx = -dy / dist;
  const ny = dx / dist;
  const offset =
    edge.pairTotal === 1
      ? 0
      : (edge.pairIndex - (edge.pairTotal - 1) / 2) * 32 * edge.flip;

  const mx = (srcPos.x + tgtPos.x) / 2;
  const my = (srcPos.y + tgtPos.y) / 2;
  const ctrlX = mx + nx * offset;
  const ctrlY = my + ny * offset;

  const sDx = ctrlX - srcPos.x;
  const sDy = ctrlY - srcPos.y;
  const sLen = Math.max(1, Math.hypot(sDx, sDy));
  const sx = srcPos.x + (sDx / sLen) * (srcR + 2);
  const sy = srcPos.y + (sDy / sLen) * (srcR + 2);

  const eDx = tgtPos.x - ctrlX;
  const eDy = tgtPos.y - ctrlY;
  const eLen = Math.max(1, Math.hypot(eDx, eDy));
  const ex = tgtPos.x - (eDx / eLen) * (tgtR + 7);
  const ey = tgtPos.y - (eDy / eLen) * (tgtR + 7);

  const lx = 0.25 * sx + 0.5 * ctrlX + 0.25 * ex;
  const ly = 0.25 * sy + 0.5 * ctrlY + 0.25 * ey;

  return {
    d: `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`,
    lx,
    ly,
  };
}

export default function SubgraphViewer({
  querySubgraph,
  queryLabel,
  hasQueryResult = false,
  localRelevant = true,
  livePubmedUsed = false,
  livePubmedCount = 0,
  liveGraphUsed = false,
  stats,
  onOpenPaper,
  onOpenEntity,
}) {
  const [sourceMode, setSourceMode] = useState("explore");
  const [entityTypeFilter, setEntityTypeFilter] = useState("");
  const [relationFilter, setRelationFilter] = useState("");
  const [trustFilter, setTrustFilter] = useState("");
  const [limitFilter, setLimitFilter] = useState(50);

  const [exploreGraph, setExploreGraph] = useState({ nodes: [], edges: [] });
  const [exploreLoading, setExploreLoading] = useState(false);
  const [exploreError, setExploreError] = useState("");

  const [selectedEdgeKey, setSelectedEdgeKey] = useState(null);
  const [hoveredEdgeKey, setHoveredEdgeKey] = useState(null);
  const [focusedNodeId, setFocusedNodeId] = useState(null);

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDraggingCanvas, setIsDraggingCanvas] = useState(false);
  const [positions, setPositions] = useState({});

  const svgRef = useRef(null);
  const dragRef = useRef(null);
  const fetchReqRef = useRef(0);

  const hasQuerySubgraph = Boolean(querySubgraph?.nodes?.length);

  const loadExploreSlice = useCallback(async () => {
    const reqId = ++fetchReqRef.current;
    setExploreLoading(true);
    setExploreError("");
    try {
      const data = await getGraphSlice({
        entity_type: entityTypeFilter || undefined,
        relation: relationFilter || undefined,
        limit: limitFilter,
      });
      if (reqId === fetchReqRef.current) {
        setExploreGraph({
          nodes: data.nodes || [],
          edges: data.edges || [],
        });
      }
    } catch (err) {
      if (reqId === fetchReqRef.current) {
        setExploreError(err.message || "Failed to load graph slice.");
      }
    } finally {
      if (reqId === fetchReqRef.current) {
        setExploreLoading(false);
      }
    }
  }, [entityTypeFilter, relationFilter, limitFilter]);

  useEffect(() => {
    loadExploreSlice();
  }, [loadExploreSlice]);

  useEffect(() => {
    if (hasQueryResult) {
      setSourceMode("query");
      setTrustFilter("");
      setSelectedEdgeKey(null);
      setFocusedNodeId(null);
      setZoom(1);
      setPan({ x: 0, y: 0 });
    }
  }, [querySubgraph, hasQueryResult]);

  const rawActiveGraph =
    sourceMode === "query" && (hasQuerySubgraph || hasQueryResult)
      ? querySubgraph || { nodes: [], edges: [] }
      : exploreGraph;

  const provenanceCounts = useMemo(() => {
    const edges = rawActiveGraph.edges || [];
    let curated = 0;
    let live = 0;
    let conflicts = 0;
    for (const edge of edges) {
      if (getEdgeTier(edge) === "on_the_fly") live += 1;
      else curated += 1;
      if (edge.conflict) conflicts += 1;
    }
    return { curated, live, conflicts };
  }, [rawActiveGraph.edges]);

  const filteredGraph = useMemo(() => {
    if (!trustFilter) return rawActiveGraph;
    const edges = (rawActiveGraph.edges || []).filter((edge) => {
      if (trustFilter === "conflict") return Boolean(edge.conflict);
      return getEdgeTier(edge) === trustFilter;
    });
    const activeIds = new Set();
    for (const edge of edges) {
      activeIds.add(edge.source);
      activeIds.add(edge.target);
    }
    const nodes = (rawActiveGraph.nodes || []).filter((n) => activeIds.has(n.id));
    return { nodes, edges };
  }, [rawActiveGraph, trustFilter]);

  const layout = useMemo(
    () => computeLayout(filteredGraph.nodes, filteredGraph.edges),
    [filteredGraph]
  );

  useEffect(() => {
    const initial = {};
    for (const node of layout.nodes) {
      initial[node.id] = { x: node.x, y: node.y };
    }
    setPositions(initial);
    setSelectedEdgeKey(null);
    setHoveredEdgeKey(null);
    setFocusedNodeId(null);
  }, [layout]);

  const nodeById = useMemo(
    () => new Map(layout.nodes.map((n) => [n.id, n])),
    [layout.nodes]
  );

  const selectedEdge = useMemo(
    () => layout.edges.find((e) => e.key === selectedEdgeKey) || null,
    [layout.edges, selectedEdgeKey]
  );

  const neighborIds = useMemo(() => {
    if (!focusedNodeId) return null;
    const set = new Set([focusedNodeId]);
    for (const edge of layout.edges) {
      if (edge.source === focusedNodeId) set.add(edge.target);
      if (edge.target === focusedNodeId) set.add(edge.source);
    }
    return set;
  }, [focusedNodeId, layout.edges]);

  useEffect(() => {
    function handleMove(event) {
      const drag = dragRef.current;
      if (!drag || !svgRef.current) return;

      const rect = svgRef.current.getBoundingClientRect();
      const scaleX = VIEW_W / Math.max(rect.width, 1);
      const scaleY = VIEW_H / Math.max(rect.height, 1);
      const dxScreen = event.clientX - drag.startX;
      const dyScreen = event.clientY - drag.startY;

      if (!drag.moved && Math.hypot(dxScreen, dyScreen) >= 5) {
        drag.moved = true;
      }

      if (drag.type === "pan") {
        setPan({
          x: drag.originX + dxScreen * scaleX,
          y: drag.originY + dyScreen * scaleY,
        });
      } else if (drag.type === "node") {
        const dxWorld = (dxScreen * scaleX) / zoom;
        const dyWorld = (dyScreen * scaleY) / zoom;
        setPositions((prev) => ({
          ...prev,
          [drag.nodeId]: {
            x: drag.originX + dxWorld,
            y: drag.originY + dyWorld,
          },
        }));
      }
    }

    function handleUp() {
      const drag = dragRef.current;
      if (!drag) return;
      dragRef.current = null;
      setIsDraggingCanvas(false);

      if (!drag.moved) {
        if (drag.type === "node") {
          setFocusedNodeId(drag.nodeId);
          setSelectedEdgeKey(null);
          onOpenEntity?.(drag.nodeId);
        } else if (drag.type === "pan") {
          setSelectedEdgeKey(null);
          setFocusedNodeId(null);
        }
      }
    }

    window.addEventListener("pointermove", handleMove);
    window.addEventListener("pointerup", handleUp);
    return () => {
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
    };
  }, [zoom, onOpenEntity]);

  function handleCanvasPointerDown(event) {
    if (event.button !== 0) return;
    dragRef.current = {
      type: "pan",
      startX: event.clientX,
      startY: event.clientY,
      originX: pan.x,
      originY: pan.y,
      moved: false,
    };
    setIsDraggingCanvas(true);
  }

  function handleNodePointerDown(event, node) {
    if (event.button !== 0) return;
    event.stopPropagation();
    const pos = positions[node.id] || { x: node.x, y: node.y };
    dragRef.current = {
      type: "node",
      nodeId: node.id,
      startX: event.clientX,
      startY: event.clientY,
      originX: pos.x,
      originY: pos.y,
      moved: false,
    };
  }

  function handleWheel(event) {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    setZoom((prev) => {
      const next = event.deltaY < 0 ? prev * 1.15 : prev / 1.15;
      return Math.min(2.6, Math.max(0.5, Number(next.toFixed(2))));
    });
  }

  function resetView() {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }

  function handleFilterChange(setter, value) {
    setter(value);
    setSourceMode("explore");
  }

  const relationOptions = useMemo(() => {
    const keys = Object.keys(stats?.relations || {});
    return Array.from(new Set([...keys, ...RELATION_TYPES]));
  }, [stats]);

  const showAllEdgeLabels = layout.edges.length <= 26;
  const centerTransform = `translate(${pan.x} ${pan.y}) translate(${VIEW_W / 2} ${VIEW_H / 2}) scale(${zoom}) translate(${-VIEW_W / 2} ${-VIEW_H / 2})`;
  const selectedTier = selectedEdge ? getEdgeTier(selectedEdge) : null;

  return (
    <section id="subgraph-section" className="mg-card p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-bold text-[var(--mg-text)]">
              Interactive Knowledge Subgraph
            </h2>
            {provenanceCounts.curated > 0 && (
              <span className="rounded-full border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-[10px] font-semibold text-slate-700">
                Curated: {provenanceCounts.curated}
              </span>
            )}
            {provenanceCounts.live > 0 && (
              <span className="rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-[10px] font-semibold text-sky-800">
                Auto-extracted: {provenanceCounts.live}
              </span>
            )}
            {provenanceCounts.conflicts > 0 && (
              <span className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[10px] font-semibold text-rose-700">
                Conflicts: {provenanceCounts.conflicts}
              </span>
            )}
          </div>
          <p className="text-xs text-[var(--mg-text-muted)]">
            {sourceMode === "query" && hasQueryResult
              ? hasQuerySubgraph
                ? liveGraphUsed && !localRelevant
                  ? `Auto-extracted from ${livePubmedCount} live PubMed abstracts (saved to SQLite)${queryLabel ? ` for “${truncateLabel(queryLabel, 48)}”` : ""}`
                  : `Query evidence graph${queryLabel ? ` for “${truncateLabel(queryLabel, 58)}”` : ""}`
                : `No graph edges${queryLabel ? ` for “${truncateLabel(queryLabel, 58)}”` : ""}`
              : "Live Neo4j graph slice — click nodes for entity details or edges for PubMed evidence"}
          </p>
        </div>

        <div className="inline-flex items-center gap-1 rounded-xl border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] p-1">
          <button
            type="button"
            data-active={sourceMode === "query"}
            disabled={!hasQueryResult && !hasQuerySubgraph}
            onClick={() => setSourceMode("query")}
            className="mg-mode-pill disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Query Subgraph
            {hasQueryResult || hasQuerySubgraph
              ? ` (${querySubgraph?.edges?.length || 0})`
              : ""}
          </button>
          <button
            type="button"
            data-active={sourceMode === "explore"}
            onClick={() => setSourceMode("explore")}
            className="mg-mode-pill"
          >
            Explore Corpus
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by trust tier"
            value={trustFilter}
            onChange={(e) => setTrustFilter(e.target.value)}
            className="mg-select"
          >
            <option value="">All provenance</option>
            <option value="curated">Curated Neo4j</option>
            <option value="on_the_fly">Auto-extracted (Live)</option>
            <option value="conflict">Conflicts only</option>
          </select>

          <select
            aria-label="Filter by entity type"
            value={entityTypeFilter}
            onChange={(e) => handleFilterChange(setEntityTypeFilter, e.target.value)}
            className="mg-select"
          >
            <option value="">All entity types</option>
            {ENTITY_TYPES.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by relation type"
            value={relationFilter}
            onChange={(e) => handleFilterChange(setRelationFilter, e.target.value)}
            className="mg-select"
          >
            <option value="">All relations</option>
            {relationOptions.map((rel) => (
              <option key={rel} value={rel}>
                {rel}
                {stats?.relations?.[rel] != null ? ` (${stats.relations[rel]})` : ""}
              </option>
            ))}
          </select>

          <select
            aria-label="Edge limit"
            value={limitFilter}
            onChange={(e) => handleFilterChange(setLimitFilter, Number(e.target.value))}
            className="mg-select"
          >
            {[30, 50, 80, 120].map((val) => (
              <option key={val} value={val}>
                Limit {val}
              </option>
            ))}
          </select>

          {(entityTypeFilter || relationFilter || trustFilter) && (
            <button
              type="button"
              onClick={() => {
                setEntityTypeFilter("");
                setRelationFilter("");
                setTrustFilter("");
              }}
              className="mg-btn-ghost py-1.5 text-xs"
            >
              Clear Filters
            </button>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.5, Number((z / 1.2).toFixed(2))))}
            className="mg-btn-ghost px-2.5 py-1 text-xs"
            title="Zoom out"
          >
            −
          </button>
          <span className="mg-mono text-[11px] font-semibold text-[var(--mg-text-muted)] w-11 text-center">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2.6, Number((z * 1.2).toFixed(2))))}
            className="mg-btn-ghost px-2.5 py-1 text-xs"
            title="Zoom in"
          >
            +
          </button>
          <button
            type="button"
            onClick={resetView}
            className="mg-btn-ghost px-2.5 py-1 text-xs"
          >
            Reset
          </button>
        </div>
      </div>

      {sourceMode === "explore" && exploreError && (
        <div className="mg-callout-danger px-4 py-2.5 text-xs font-medium">
          {exploreError}
        </div>
      )}

      <div className="mg-graph-viewport">
        {sourceMode === "explore" && exploreLoading && (
          <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/70 backdrop-blur-[1px]">
            <div className="inline-flex items-center gap-2 rounded-full border border-[var(--mg-border)] bg-white px-4 py-2 text-xs font-semibold text-[var(--mg-text)] shadow-sm">
              <span className="inline-block h-3.5 w-3.5 rounded-full border-2 border-teal-200 border-t-[var(--mg-primary)] animate-spin" />
              Loading Neo4j subgraph...
            </div>
          </div>
        )}

        {layout.nodes.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center px-6 space-y-1.5">
            <p className="text-sm font-bold text-[var(--mg-text)]">
              {trustFilter
                ? "No edges match the selected provenance filter"
                : sourceMode === "query" && !localRelevant
                  ? "No extracted edges for this topic"
                  : "No matching edges"}
            </p>
            <p className="text-xs text-[var(--mg-text-muted)] max-w-md">
              {trustFilter
                ? "Switch the provenance dropdown back to All provenance to view every edge."
                : sourceMode === "explore"
                  ? "Try clearing the entity or relation filter."
                  : !localRelevant
                    ? livePubmedUsed
                      ? `Fetched ${livePubmedCount} live PubMed abstracts, but no high-confidence triples were extracted for plotting.`
                      : "This topic is outside the local Type 2 Diabetes and obesity graph. Run with Agent + Live PubMed enabled to fetch and build a live graph."
                    : "No graph subgraph was returned for this query mode. Switch to Hybrid RRF or Explore Corpus."}
            </p>
          </div>
        ) : (
          <svg
            ref={svgRef}
            viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
            className="mg-graph-svg"
            data-dragging={isDraggingCanvas}
            onPointerDown={handleCanvasPointerDown}
            onWheel={handleWheel}
          >
            <defs>
              {Object.values(POLARITY_STYLES).map((style) => (
                <marker
                  key={style.marker}
                  id={style.marker}
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6.5"
                  markerHeight="6.5"
                  orient="auto"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill={style.stroke} />
                </marker>
              ))}
            </defs>

            <g transform={centerTransform}>
              {layout.edges.map((edge) => {
                const src = nodeById.get(edge.source);
                const tgt = nodeById.get(edge.target);
                const srcPos = positions[edge.source];
                const tgtPos = positions[edge.target];
                if (!src || !tgt || !srcPos || !tgtPos) return null;

                const geom = buildEdgePath(edge, srcPos, tgtPos, src.r, tgt.r);
                if (!geom) return null;

                const polarity = getPolarityStyle(edge.polarity);
                const isLive = getEdgeTier(edge) === "on_the_fly";
                const isSelected = selectedEdgeKey === edge.key;
                const isHovered = hoveredEdgeKey === edge.key;
                const connectedToFocus =
                  !focusedNodeId ||
                  edge.source === focusedNodeId ||
                  edge.target === focusedNodeId;
                const dimmed =
                  focusedNodeId && !connectedToFocus && !isSelected && !isHovered;

                const labelText = isLive
                  ? `AUTO · ${edge.relation}`
                  : edge.relation;

                return (
                  <g
                    key={edge.key}
                    className="mg-graph-edge-group"
                    opacity={dimmed ? 0.16 : isSelected || isHovered ? 1 : isLive ? 0.72 : 0.85}
                    onPointerDown={(e) => e.stopPropagation()}
                    onMouseEnter={() => setHoveredEdgeKey(edge.key)}
                    onMouseLeave={() =>
                      setHoveredEdgeKey((prev) => (prev === edge.key ? null : prev))
                    }
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedEdgeKey(edge.key);
                      setFocusedNodeId(null);
                    }}
                  >
                    <path d={geom.d} fill="none" stroke="transparent" strokeWidth="14" />
                    {edge.conflict && (
                      <path
                        d={geom.d}
                        fill="none"
                        stroke="#e11d48"
                        strokeWidth={isSelected ? 10 : 7}
                        opacity="0.22"
                      />
                    )}
                    <path
                      d={geom.d}
                      fill="none"
                      stroke={polarity.stroke}
                      strokeWidth={isSelected ? 3 : isHovered ? 2.4 : 1.7}
                      strokeDasharray={polarity.dash}
                      markerEnd={`url(#${polarity.marker})`}
                    />
                    {(isSelected || isHovered || showAllEdgeLabels) && (
                      <text
                        x={geom.lx}
                        y={geom.ly}
                        textAnchor="middle"
                        dominantBaseline="middle"
                        className="mg-graph-edge-label"
                      >
                        {edge.conflict ? `! ${labelText}` : labelText}
                      </text>
                    )}
                  </g>
                );
              })}

              {layout.nodes.map((node) => {
                const pos = positions[node.id] || { x: node.x, y: node.y };
                const palette = getEntityColor(node.type);
                const isLiveNode =
                  node.trust_tier === "on_the_fly" || String(node.id).startsWith("live:");
                const isSelectedEdgeEnd =
                  selectedEdge &&
                  (selectedEdge.source === node.id || selectedEdge.target === node.id);
                const isFocused = focusedNodeId === node.id;
                const dimmed =
                  (neighborIds && !neighborIds.has(node.id)) ||
                  (selectedEdge && !isSelectedEdgeEnd);

                return (
                  <g
                    key={node.id}
                    className="mg-graph-node"
                    transform={`translate(${pos.x}, ${pos.y})`}
                    opacity={dimmed ? 0.25 : 1}
                    onPointerDown={(e) => handleNodePointerDown(e, node)}
                  >
                    <title>{`${node.name} (${node.type}) · ${isLiveNode ? "Auto-extracted live entity" : "Curated Neo4j entity"}`}</title>
                    {(node.seed || isLiveNode || isFocused || isSelectedEdgeEnd) && (
                      <circle
                        r={node.r + 5}
                        fill="none"
                        stroke={isLiveNode ? "#0284c7" : palette.stroke}
                        strokeWidth="1.5"
                        strokeDasharray={isLiveNode || (node.seed && !isFocused) ? "3 2.5" : undefined}
                        opacity="0.6"
                      />
                    )}
                    <circle
                      r={node.r}
                      fill={palette.fill}
                      stroke={palette.stroke}
                      strokeWidth={isFocused || isSelectedEdgeEnd ? 2.8 : 2}
                      className="mg-graph-node-circle"
                    />
                    <text
                      y={node.r + 12}
                      textAnchor="middle"
                      className="mg-graph-node-label"
                    >
                      {truncateLabel(node.name, 22)}
                    </text>
                  </g>
                );
              })}
            </g>
          </svg>
        )}

        <div className="pointer-events-none absolute bottom-2.5 left-3 rounded-lg border border-[var(--mg-border)] bg-white/90 px-2.5 py-1 text-[10px] font-medium text-[var(--mg-text-muted)] mg-mono">
          {layout.nodes.length} nodes · {layout.edges.length} edges · Drag to pan ·
          Ctrl+Scroll to zoom
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="flex flex-wrap items-center gap-1.5">
          {ENTITY_TYPES.map((type) => {
            const palette = ENTITY_COLORS[type];
            return (
              <span
                key={type}
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--mg-border)] bg-white px-2 py-0.5 text-[10px] font-semibold text-[var(--mg-text-muted)]"
              >
                <span
                  className="h-2.5 w-2.5 rounded-full border"
                  style={{ backgroundColor: palette.fill, borderColor: palette.stroke }}
                />
                {type}
              </span>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] font-semibold text-[var(--mg-text-muted)]">
          {Object.entries(POLARITY_STYLES).map(([key, style]) => (
            <span key={key} className="inline-flex items-center gap-1.5">
              <svg width="24" height="8" aria-hidden="true">
                <line
                  x1="0"
                  y1="4"
                  x2="24"
                  y2="4"
                  stroke={style.stroke}
                  strokeWidth="2.2"
                  strokeDasharray={style.dash}
                />
              </svg>
              {style.label}
            </span>
          ))}
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full border border-dashed border-sky-600 bg-sky-50" />
            Auto-extracted
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-500/35 border border-rose-500" />
            Conflict
          </span>
        </div>
      </div>

      {selectedEdge && (
        <div className="mg-subcard p-4 space-y-2.5 mg-fade-in">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <button
                type="button"
                onClick={() => onOpenEntity?.(selectedEdge.source)}
                className="mg-entity-link"
              >
                {nodeById.get(selectedEdge.source)?.name || selectedEdge.source}
              </button>
              <span className="mg-mono rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800">
                {selectedEdge.relation}
              </span>
              <button
                type="button"
                onClick={() => onOpenEntity?.(selectedEdge.target)}
                className="mg-entity-link"
              >
                {nodeById.get(selectedEdge.target)?.name || selectedEdge.target}
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                  selectedTier === "on_the_fly"
                    ? "border-sky-200 bg-sky-50 text-sky-800"
                    : "border-slate-300 bg-slate-50 text-slate-700"
                }`}
              >
                {selectedTier === "on_the_fly"
                  ? "Auto-extracted · Live PubMed"
                  : "Curated Neo4j"}
              </span>
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${
                  getPolarityStyle(selectedEdge.polarity).badge
                }`}
              >
                {selectedEdge.polarity}
              </span>
              {selectedEdge.confidence != null && (
                <span className="mg-mono text-[10px] font-semibold text-[var(--mg-text-muted)]">
                  conf {Number(selectedEdge.confidence).toFixed(2)} · uncalibrated LLM
                </span>
              )}
              {selectedEdge.pmid && (
                <button
                  type="button"
                  onClick={() => onOpenPaper?.(selectedEdge.pmid)}
                  className="citation-chip cursor-pointer"
                >
                  PMID {selectedEdge.pmid}
                </button>
              )}
              <button
                type="button"
                onClick={() => setSelectedEdgeKey(null)}
                className="mg-btn-ghost px-2 py-0.5 text-[11px]"
              >
                Close
              </button>
            </div>
          </div>

          {selectedEdge.conflict && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
              <strong>Contradictory evidence:</strong> opposite polarity (
              {(selectedEdge.conflict_polarities || []).join(", ")}) also recorded for this
              relationship
              {selectedEdge.conflict_pmids?.length
                ? ` in PMID ${selectedEdge.conflict_pmids.join(", ")}`
                : ""}
              .
            </div>
          )}

          {!selectedEdge.conflict && selectedEdge.mixed_polarity && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <strong>Mixed polarity:</strong> additional{" "}
              {(selectedEdge.conflict_polarities || []).join(", ")} evidence exists for
              this relationship.
            </div>
          )}

          <p className="text-xs leading-5 text-[var(--mg-text-muted)] italic">
            “{selectedEdge.evidence_sentence || "No evidence sentence recorded."}”
          </p>

          <p className="text-[10px] mg-mono text-[var(--mg-text-muted)]">
            source={selectedEdge.extraction_source || "curated_neo4j"}
            {selectedEdge.model_name ? ` · model=${selectedEdge.model_name}` : ""}
          </p>
        </div>
      )}
    </section>
  );
}