import { useState } from "react";

const VERDICT_META = {
  ENTAILED: {
    label: "Entailed",
    badge: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  CONTRADICTED: {
    label: "Contradicted",
    badge: "border-rose-200 bg-rose-50 text-rose-800",
  },
  UNSUPPORTED: {
    label: "Unsupported",
    badge: "border-amber-200 bg-amber-50 text-amber-800",
  },
  INSUFFICIENT_SCOPE: {
    label: "Partial scope",
    badge: "border-slate-300 bg-slate-50 text-slate-700",
  },
};

export default function ClaimVerificationPanel({ claimVerification, onOpenPaper }) {
  const [open, setOpen] = useState(false);

  if (!claimVerification || claimVerification.status === "skipped_no_sources") {
    return null;
  }

  if (claimVerification.status === "fallback_pmid_only") {
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-1.5 text-[11px] text-amber-800">
        Claim entailment check temporarily unavailable — fell back to PMID membership check.
      </div>
    );
  }

  const claims = claimVerification.claims || [];
  if (claims.length === 0) return null;

  const total = claimVerification.total_claims ?? claims.length;
  const entailed = claimVerification.entailed_count || 0;
  const contradicted = claimVerification.contradicted_count || 0;
  const unsupported = claimVerification.unsupported_count || 0;
  const pct =
    claimVerification.claim_support_rate != null
      ? Math.round(claimVerification.claim_support_rate * 100)
      : null;

  const hasIssues = contradicted > 0 || unsupported > 0;

  return (
    <div className="rounded-xl border border-[var(--mg-border)] bg-white/80 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="w-full flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-left hover:bg-slate-50/70 transition-colors cursor-pointer"
      >
        <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold">
          <span className="text-[var(--mg-text)]">
            {open ? "▾" : "▸"} Claim verification
          </span>
          <span
            className={`mg-mono rounded-full border px-2 py-0.5 text-[10px] ${
              hasIssues
                ? "border-amber-200 bg-amber-50 text-amber-800"
                : "border-emerald-200 bg-emerald-50 text-emerald-800"
            }`}
          >
            {entailed}/{total} entailed{pct != null ? ` (${pct}%)` : ""}
          </span>
          {contradicted > 0 && (
            <span className="mg-mono rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-[10px] text-rose-800">
              {contradicted} contradicted
            </span>
          )}
          {unsupported > 0 && (
            <span className="mg-mono rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] text-amber-800">
              {unsupported} unsupported
            </span>
          )}
        </div>
        <span className="text-[10px] text-[var(--mg-text-muted)]">
          {open ? "Hide evidence" : "Inspect claims"}
        </span>
      </button>

      {open && (
        <div className="border-t border-[var(--mg-border)] divide-y divide-[var(--mg-border)]">
          {claims.map((item, idx) => {
            const meta = VERDICT_META[item.verdict] || VERDICT_META.UNSUPPORTED;
            return (
              <div key={`${idx}-${item.claim.slice(0, 18)}`} className="px-3 py-2.5 space-y-1.5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="text-xs leading-5 text-[var(--mg-text)] flex-1 min-w-[200px]">
                    {item.claim}
                  </p>
                  <span
                    className={`mg-mono shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${meta.badge}`}
                  >
                    {meta.label}
                  </span>
                </div>

                {item.evidence_quote && (
                  <p className="text-[11px] leading-4 text-[var(--mg-text-muted)] italic border-l-2 border-slate-200 pl-2">
                    “{item.evidence_quote}”{" "}
                    <span className="not-italic mg-mono text-[10px] opacity-80">
                      ({item.quote_grounded ? "exact match" : "paraphrased"})
                    </span>
                  </p>
                )}

                <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--mg-text-muted)]">
                  <span>{item.reason}</span>
                  {(item.cited_pmids || []).map((pmid) => (
                    <button
                      key={pmid}
                      type="button"
                      onClick={() => onOpenPaper?.(pmid)}
                      className="citation-chip cursor-pointer text-[10px]"
                    >
                      PMID {pmid}
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}