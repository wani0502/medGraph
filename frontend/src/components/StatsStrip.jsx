const ENTITY_TYPE_COLORS = {
  DISEASE: "bg-rose-50 text-rose-700 border-rose-200",
  DRUG: "bg-teal-50 text-teal-700 border-teal-200",
  SYMPTOM: "bg-amber-50 text-amber-700 border-amber-200",
  RISK_FACTOR: "bg-orange-50 text-orange-700 border-orange-200",
  GENE: "bg-indigo-50 text-indigo-700 border-indigo-200",
  PROTEIN: "bg-purple-50 text-purple-700 border-purple-200",
  PROCEDURE: "bg-sky-50 text-sky-700 border-sky-200",
  TREATMENT: "bg-emerald-50 text-emerald-700 border-emerald-200",
};

export default function StatsStrip({ stats, loading, error }) {
  if (loading) {
    return (
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {[1, 2, 3, 4].map((item) => (
          <div key={item} className="mg-stat-card space-y-2">
            <div className="mg-shimmer h-3 w-24" />
            <div className="mg-shimmer h-7 w-16" />
          </div>
        ))}
      </section>
    );
  }

  if (error) {
    return (
      <section className="mg-callout-danger px-4 py-3 text-sm flex flex-wrap items-center justify-between gap-2">
        <span>Unable to load graph stats from FastAPI: {error}</span>
        <span className="mg-mono text-xs">Check uvicorn on port 8000</span>
      </section>
    );
  }

  if (!stats) return null;

  const relationTypeCount = Object.keys(stats.relations || {}).length;
  const entityEntries = Object.entries(stats.entity_types || {});

  const cards = [
    { label: "PubMed Papers", value: stats.papers, hint: "Indexed abstracts" },
    { label: "Canonical Entities", value: stats.entities, hint: `${entityEntries.length} node types` },
    { label: "Biomedical Relations", value: stats.total_relations, hint: "Evidence-backed edges" },
    { label: "Relation Types", value: relationTypeCount, hint: "Typed graph schema" },
  ];

  return (
    <section className="space-y-3">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {cards.map((card) => (
          <div key={card.label} className="mg-stat-card">
            <p className="text-xs font-semibold uppercase tracking-wide text-[var(--mg-text-muted)]">
              {card.label}
            </p>
            <p className="mt-1 text-2xl font-extrabold tracking-tight text-[var(--mg-text)]">
              {card.value}
            </p>
            <p className="mt-0.5 text-xs text-[var(--mg-text-muted)]">{card.hint}</p>
          </div>
        ))}
      </div>

      {entityEntries.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 px-1">
          <span className="text-xs font-semibold text-[var(--mg-text-muted)]">Entities:</span>
          {entityEntries.map(([type, count]) => (
            <span
              key={type}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                ENTITY_TYPE_COLORS[type] || "bg-slate-50 text-slate-700 border-slate-200"
              }`}
            >
              <span>{type}</span>
              <span className="mg-mono opacity-80">{count}</span>
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
