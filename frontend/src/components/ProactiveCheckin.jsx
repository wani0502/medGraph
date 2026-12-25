const PRIORITY_BADGE = {
  routine: "bg-teal-50 text-teal-700 border-teal-200",
  attention: "bg-amber-50 text-amber-800 border-amber-200",
  urgent: "bg-rose-50 text-rose-700 border-rose-200",
};

export default function ProactiveCheckin({
  checkin,
  loading,
  error,
  onRefresh,
  onMarkReviewed,
  onSelectQuery,
}) {
  if (loading && !checkin) {
    return (
      <section className="mg-card p-5 space-y-2.5">
        <div className="mg-shimmer h-4 w-48" />
        <div className="mg-shimmer h-3 w-3/4" />
        <div className="mg-shimmer h-8 w-1/2" />
      </section>
    );
  }

  if (error) {
    return (
      <section className="mg-callout-amber px-4 py-3 text-xs flex flex-wrap items-center justify-between gap-2">
        <span>Proactive check-in unavailable: {error}</span>
        <button type="button" onClick={onRefresh} className="mg-btn-ghost py-1 text-xs">
          Retry
        </button>
      </section>
    );
  }

  if (!checkin) return null;

  const badge = PRIORITY_BADGE[checkin.priority_level] || PRIORITY_BADGE.routine;

  return (
    <section className="mg-card p-5 space-y-3 mg-fade-in">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold text-[var(--mg-text)]">
            Proactive Check-In
          </h2>
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${badge}`}
          >
            {checkin.priority_level}
          </span>
          {checkin.personalized && (
            <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-[10px] font-semibold text-indigo-700">
              Memory-aware
            </span>
          )}
          {checkin.last_checkup_days != null && (
            <span className="mg-mono text-[10px] text-[var(--mg-text-muted)]">
              last reviewed {checkin.last_checkup_days}d ago
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {checkin.personalized && (
            <button
              type="button"
              onClick={onMarkReviewed}
              className="mg-btn-ghost py-1 px-2.5 text-xs"
            >
              Mark Reviewed
            </button>
          )}
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="mg-btn-ghost py-1 px-2.5 text-xs"
          >
            {loading ? "Checking..." : "Refresh Check-In"}
          </button>
        </div>
      </div>

      <p className="text-sm text-[var(--mg-text)] leading-6">{checkin.greeting}</p>

      {checkin.routine_reminders?.length > 0 && (
        <ul className="space-y-1 text-xs text-[var(--mg-text-muted)]">
          {checkin.routine_reminders.map((item, idx) => (
            <li key={idx} className="flex items-start gap-2">
              <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-[var(--mg-primary)] shrink-0" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      )}

      {checkin.suggested_queries?.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-[11px] font-semibold text-[var(--mg-text-muted)]">
            Consult PubMed:
          </span>
          {checkin.suggested_queries.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => onSelectQuery?.(q)}
              className="mg-sample-chip text-left"
            >
              {q}
            </button>
          ))}
        </div>
      )}

      <p className="text-[11px] text-[var(--mg-text-muted)]">{checkin.disclaimer}</p>
    </section>
  );
}
