import { useMemo, useState } from "react";
import { GLOSSARY_CATEGORIES, GLOSSARY_TERMS } from "../constants/glossary";

export default function GlossaryGuide({ embedded = false, defaultCategory = "All" }) {
  const [category, setCategory] = useState(defaultCategory);
  const [search, setSearch] = useState("");
  const [openMap, setOpenMap] = useState(() => ({ multi_hop: true, hybrid: true }));

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return GLOSSARY_TERMS.filter((item) => {
      if (category !== "All" && item.category !== category) return false;
      if (!q) return true;
      return (
        item.term.toLowerCase().includes(q) ||
        item.short.toLowerCase().includes(q) ||
        item.detail.toLowerCase().includes(q) ||
        (item.example || "").toLowerCase().includes(q)
      );
    });
  }, [category, search]);

  function toggleItem(id) {
    setOpenMap((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  function clearFilters() {
    setCategory("All");
    setSearch("");
  }

  return (
    <div className={embedded ? "space-y-4" : "space-y-5"}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {GLOSSARY_CATEGORIES.map((cat) => {
            const active = category === cat;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => setCategory(cat)}
                className={
                  active
                    ? "rounded-full bg-(--mg-primary) px-3 py-1 text-xs font-semibold text-white cursor-pointer"
                    : "rounded-full border border-(--mg-border) bg-white px-3 py-1 text-xs font-semibold text-(--mg-text-muted) hover:text-(--mg-text) cursor-pointer"
                }
              >
                {cat}
              </button>
            );
          })}
        </div>

        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search terms (e.g. PMID, hybrid)..."
          aria-label="Search glossary terms"
          className="w-full sm:w-64 rounded-xl border border-(--mg-border) bg-white px-3 py-1.5 text-xs text-(--mg-text) outline-none focus:border-(--mg-primary)"
        />
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-(--mg-border) bg-white p-6 text-center space-y-2">
          <p className="text-xs font-semibold text-(--mg-text)">
            No glossary terms match "{search.trim()}".
          </p>
          <button
            type="button"
            onClick={clearFilters}
            className="text-xs font-semibold text-(--mg-primary) hover:underline cursor-pointer"
          >
            Clear filters
          </button>
        </div>
      ) : (
        <div className={embedded ? "space-y-2.5" : "grid grid-cols-1 md:grid-cols-2 gap-3"}>
          {filtered.map((item) => {
            const isOpen = Boolean(openMap[item.id]);
            return (
              <div
                key={item.id}
                className="rounded-2xl border border-(--mg-border) bg-white overflow-hidden"
              >
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={() => toggleItem(item.id)}
                  className="w-full text-left px-4 py-3.5 flex items-start justify-between gap-3 hover:bg-slate-50/70 transition-colors cursor-pointer"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-(--mg-text)">
                        {item.term}
                      </span>
                      <span className="rounded-full bg-(--mg-primary-soft) px-2 py-0.5 text-[10px] font-bold text-(--mg-primary)">
                        {item.category}
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-(--mg-text-muted)">
                      {item.short}
                    </p>
                  </div>
                  <span
                    aria-hidden="true"
                    className="shrink-0 text-xs font-bold text-(--mg-text-muted) pt-0.5"
                  >
                    {isOpen ? "−" : "+"}
                  </span>
                </button>

                {isOpen && (
                  <div className="border-t border-(--mg-border) bg-slate-50/70 px-4 py-3 space-y-2">
                    <p className="text-xs leading-relaxed text-(--mg-text)">
                      {item.detail}
                    </p>
                    {item.example && (
                      <p className="rounded-lg border border-(--mg-border) bg-white px-3 py-2 text-[11px] font-mono text-(--mg-text-muted) wrap-break-word">
                        Example: {item.example}
                      </p>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}