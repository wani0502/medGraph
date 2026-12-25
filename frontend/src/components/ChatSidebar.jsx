import { useMemo, useState } from "react";

function formatRelative(iso) {
  if (!iso) return "";
  try {
    const diffMs = Date.now() - new Date(iso).getTime();
    const mins = Math.floor(diffMs / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins}m`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h`;
    const days = Math.floor(hrs / 24);
    if (days < 7) return `${days}d`;
    return new Date(iso).toLocaleDateString([], { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}

const PRIORITY_DOT = {
  urgent: "bg-rose-500",
  attention: "bg-amber-500",
  routine: "bg-teal-500",
};

export default function ChatSidebar({
  chats,
  activeChatId,
  mobileOpen,
  collapsed,
  isConnected,
  stats,
  memory,
  checkin,
  onCloseMobile,
  onCollapseDesktop,
  onNewChat,
  onSelectChat,
  onRenameChat,
  onDeleteChat,
  onOpenReports,
  onOpenCheckin,
  onRefreshMetadata,
}) {
  const [filterText, setFilterText] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState("");

  const filteredChats = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    if (!q) return chats || [];
    return (chats || []).filter(
      (c) =>
        (c.title || "").toLowerCase().includes(q) ||
        (c.preview || "").toLowerCase().includes(q)
    );
  }, [chats, filterText]);

  const reportCount = memory?.reports?.length || 0;
  const factCount = memory?.facts?.length || 0;
  const priorityDot = PRIORITY_DOT[checkin?.priority_level] || PRIORITY_DOT.routine;

  function startRename(event, chat) {
    event.stopPropagation();
    setEditingId(chat.id);
    setEditingTitle(chat.title || "");
  }

  async function commitRename(chatId) {
    const trimmed = editingTitle.trim();
    setEditingId(null);
    if (!trimmed) return;
    await onRenameChat?.(chatId, trimmed);
  }

  function handleDelete(event, chatId) {
    event.stopPropagation();
    onDeleteChat?.(chatId);
  }

  const sidebarClasses = [
    "mg-sidebar",
    collapsed ? "mg-sidebar-collapsed" : "",
    mobileOpen ? "mg-sidebar-mobile-open" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <>
      {mobileOpen && (
        <div
          className="mg-sidebar-backdrop"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside className={sidebarClasses} aria-label="Chat history">
        <div className="p-3.5 space-y-3 border-b border-[var(--mg-border)] shrink-0">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="h-8 w-8 rounded-xl bg-[var(--mg-primary)] text-white flex items-center justify-center font-extrabold text-xs tracking-tight shrink-0">
                MG
              </div>
              <div className="min-w-0">
                <p className="text-sm font-extrabold leading-tight truncate text-[var(--mg-text)]">
                  MedGraph
                </p>
                <p className="text-[10px] text-[var(--mg-text-muted)] truncate">
                  Agentic GraphRAG
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onCloseMobile}
              className="mg-icon-btn "
              aria-label="Close sidebar"
            >
              ✕
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              onNewChat?.();
              onCloseMobile?.();
            }}
            className="w-full rounded-xl border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] hover:bg-[var(--mg-primary-soft)] hover:border-[var(--mg-primary)] px-3 py-2 text-xs font-bold text-[var(--mg-text)] flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
          >
            <span className="text-sm leading-none">+</span>
            <span>New chat</span>
          </button>

          {(chats || []).length >= 4 && (
            <input
              type="text"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder="Search chats..."
              className="w-full rounded-lg border border-[var(--mg-border)] bg-white px-2.5 py-1.5 text-xs focus:outline-none focus:border-[var(--mg-primary)]"
            />
          )}
        </div>

        <div className="mg-sidebar-scroll space-y-1">
          <p className="px-2 pt-1 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--mg-text-muted)]">
            Chats
          </p>

          {filteredChats.length === 0 ? (
            <p className="px-2 py-4 text-xs text-[var(--mg-text-muted)]">
              {filterText.trim()
                ? "No matching chats."
                : "Your conversations will appear here."}
            </p>
          ) : (
            filteredChats.map((chat) => {
              const isActive = chat.id === activeChatId;
              const isEditing = editingId === chat.id;

              return (
                <div
                  key={chat.id}
                  role="button"
                  tabIndex={0}
                  data-active={isActive}
                  onClick={() => {
                    if (!isEditing) {
                      onSelectChat?.(chat.id);
                      onCloseMobile?.();
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !isEditing) {
                      onSelectChat?.(chat.id);
                      onCloseMobile?.();
                    }
                  }}
                  className="mg-chat-item"
                >
                  <div className="min-w-0 flex-1">
                    {isEditing ? (
                      <input
                        autoFocus
                        type="text"
                        value={editingTitle}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onBlur={() => commitRename(chat.id)}
                        onKeyDown={(e) => {
                          e.stopPropagation();
                          if (e.key === "Enter") commitRename(chat.id);
                          if (e.key === "Escape") setEditingId(null);
                        }}
                        className="w-full rounded border border-[var(--mg-primary)] bg-white px-1.5 py-0.5 text-xs focus:outline-none"
                      />
                    ) : (
                      <>
                        <p className="text-xs font-semibold text-[var(--mg-text)] truncate">
                          {chat.title || "Untitled chat"}
                        </p>
                        <p className="text-[10px] text-[var(--mg-text-muted)] mg-mono truncate">
                          {Math.ceil((chat.message_count || 0) / 2)} turn(s)
                          {chat.updated_at ? ` · ${formatRelative(chat.updated_at)}` : ""}
                        </p>
                      </>
                    )}
                  </div>

                  {!isEditing && (
                    <div className="mg-chat-item-actions">
                      <button
                        type="button"
                        onClick={(e) => startRename(e, chat)}
                        className="mg-icon-btn text-[11px]"
                        title="Rename chat"
                        aria-label="Rename chat"
                      >
                        ✎
                      </button>
                      <button
                        type="button"
                        onClick={(e) => handleDelete(e, chat.id)}
                        className="mg-icon-btn mg-icon-btn-danger text-[11px]"
                        title="Delete chat"
                        aria-label="Delete chat"
                      >
                        🗑
                      </button>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>

        <div className="p-3 border-t border-[var(--mg-border)] space-y-1.5 shrink-0 bg-white">
          <button
            type="button"
            onClick={() => {
              onOpenCheckin?.();
              onCloseMobile?.();
            }}
            className="w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs font-semibold text-[var(--mg-text)] hover:bg-[var(--mg-surface-muted)] cursor-pointer transition-colors"
          >
            <span className="inline-flex items-center gap-2">
              <span className={`h-2 w-2 rounded-full ${priorityDot}`} />
              Routine Check-In
            </span>
            <span className="text-[10px] uppercase mg-mono text-[var(--mg-text-muted)]">
              {checkin?.priority_level || "idle"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              onOpenReports?.();
              onCloseMobile?.();
            }}
            className="w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs font-semibold text-[var(--mg-text)] hover:bg-[var(--mg-surface-muted)] cursor-pointer transition-colors"
          >
            <span>Reports &amp; Memory</span>
            <span className="rounded-full border border-[var(--mg-border)] bg-[var(--mg-surface-muted)] px-1.5 py-0.5 text-[10px] mg-mono text-[var(--mg-text-muted)]">
              {reportCount}R · {factCount}F
            </span>
          </button>

          <div className="flex items-center justify-between gap-2 px-2.5 pt-1.5 text-[10px] text-[var(--mg-text-muted)]">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isConnected ? "bg-emerald-500" : "bg-slate-400"
                }`}
              />
              {isConnected
                ? `Neo4j · ${stats?.papers ?? 0} papers`
                : "Backend offline"}
            </span>
            <button
              type="button"
              onClick={onRefreshMetadata}
              className="font-semibold hover:text-[var(--mg-primary)] cursor-pointer"
            >
              Refresh
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}