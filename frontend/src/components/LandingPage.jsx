import { useEffect, useState } from "react";
import AuthScreen from "./AuthScreen";

const FEATURES = [
  {
    badge: "Retrieval",
    title: "Hybrid + GraphRAG Search",
    description:
      "Combines dense embeddings, BM25 keyword search, Reciprocal Rank Fusion, and Neo4j graph expansion to surface relevant biomedical literature.",
  },
  {
    badge: "Multi-Hop",
    title: "Hidden Bridge Discovery",
    description:
      "Traverses curated biomedical relationships to connect indirect entities—even when intermediate biological mechanisms never appear in your prompt.",
  },
  {
    badge: "Verification",
    title: "Claim & PMID Auditing",
    description:
      "Checks generated claims against source abstracts, flags unverified PMIDs, and surfaces polarity or conflicting study findings directly alongside answers.",
  },
  {
    badge: "Live Literature",
    title: "PubMed Fallback & Caching",
    description:
      "Automatically queries live PubMed when the local graph lacks coverage, extracting fresh entities and edges while clearly labeling trust tiers.",
  },
  {
    badge: "Personal Workspace",
    title: "Lab Report Parsing & Memory",
    description:
      "Upload PDF, image, CSV, TXT, or Markdown reports to extract structured lab values, medications, abnormal flags, and doctor follow-up questions.",
  },
  {
    badge: "Privacy",
    title: "Encrypted & Isolated Sessions",
    description:
      "Each account gets a dedicated workspace with encrypted health records, chats, and check-ins—completely isolated from other users on the server.",
  },
];

const STEPS = [
  {
    number: "01",
    title: "Create your private account",
    description:
      "Sign up with email and password. Sessions use signed HttpOnly cookies and every query is scoped strictly to your account ID on the server.",
  },
  {
    number: "02",
    title: "Ask questions or upload reports",
    description:
      "Run agentic multi-hop literature queries or upload lab panels and prescriptions to build durable, searchable health context.",
  },
  {
    number: "03",
    title: "Inspect evidence and subgraphs",
    description:
      "Explore interactive Neo4j subgraphs, click any entity or PMID drawer, review claim-check badges, and track routine check-ins.",
  },
];

const BENCHMARK_ROWS = [
  { mode: "bm25", recall10: "0.883", mrr10: "0.790", hit5: "0.938", latency: "1.3 ms" },
  { mode: "vector", recall10: "0.844", mrr10: "0.812", hit5: "0.938", latency: "120.0 ms" },
  { mode: "hybrid_rrf", recall10: "0.859", mrr10: "0.861", hit5: "0.938", latency: "150.5 ms" },
  {
    mode: "full_graphrag",
    recall10: "0.914",
    mrr10: "0.808",
    hit5: "1.000",
    latency: "636.9 ms",
    highlight: true,
  },
];

const SECURITY_ITEMS = [
  {
    label: "Password Hashing",
    detail: "Argon2id via pwdlib with constant-time login failure checks.",
  },
  {
    label: "Session Cookies",
    detail: "Signed HS256 JWTs stored in HttpOnly, SameSite=Lax cookies.",
  },
  {
    label: "Encryption at Rest",
    detail: "Fernet symmetric encryption for stored chats, facts, lab reports, and check-ins.",
  },
  {
    label: "Upload Validation",
    detail: "Magic-byte signature verification and 10 MB limits on PDF, image, CSV, TXT, and MD files.",
  },
];

export default function LandingPage({ onAuthenticated }) {
  const [authModal, setAuthModal] = useState(null);

  useEffect(() => {
    if (!authModal) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    function onKeyDown(e) {
      if (e.key === "Escape") setAuthModal(null);
    }

    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [authModal]);

  return (
    <div className="min-h-screen bg-slate-50 text-(--mg-text) flex flex-col">
      <header className="sticky top-0 z-30 border-b border-(--mg-border) bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <a href="#top" className="flex items-center gap-2.5">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-(--mg-primary) text-white text-xs font-extrabold shadow-sm">
              MG
            </span>
            <span className="text-base font-extrabold tracking-tight text-(--mg-text)">
              MedGraph
            </span>
          </a>

          <nav className="hidden md:flex items-center gap-6 text-sm font-medium text-(--mg-text-muted)">
            <a href="#features" className="hover:text-(--mg-text) transition-colors">
              Features
            </a>
            <a href="#how-it-works" className="hover:text-(--mg-text) transition-colors">
              How It Works
            </a>
            <a href="#benchmarks" className="hover:text-(--mg-text) transition-colors">
              Benchmarks
            </a>
            <a href="#security" className="hover:text-(--mg-text) transition-colors">
              Security
            </a>
          </nav>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setAuthModal("login")}
              className="rounded-xl border border-(--mg-border) bg-white px-3.5 py-2 text-xs sm:text-sm font-semibold text-(--mg-text) hover:bg-slate-50 transition-colors cursor-pointer"
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => setAuthModal("register")}
              className="rounded-xl bg-(--mg-primary) px-3.5 py-2 text-xs sm:text-sm font-semibold text-white hover:opacity-95 transition-opacity cursor-pointer"
            >
              Create account
            </button>
          </div>
        </div>
      </header>

      <main id="top" className="flex-1">
        <section className="mx-auto max-w-6xl px-4 sm:px-6 pt-14 pb-16 lg:pt-20 lg:pb-24">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
            <div className="lg:col-span-6 space-y-6">
              <div className="inline-flex items-center gap-2 rounded-full border border-(--mg-border) bg-white px-3 py-1 text-xs font-semibold text-(--mg-primary) shadow-xs">
                <span className="h-2 w-2 rounded-full bg-(--mg-primary)" />
                Biomedical Knowledge Graph + Agentic GraphRAG
              </div>

              <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight leading-tight text-(--mg-text)">
                Research answers traced back to every paper and graph path.
              </h1>

              <p className="text-base leading-relaxed text-(--mg-text-muted) max-w-xl">
                MedGraph pairs a Neo4j biomedical knowledge graph with hybrid retrieval,
                live PubMed discovery, and claim-level verification—alongside encrypted
                personal chat history and lab report analysis.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => setAuthModal("register")}
                  className="rounded-xl bg-(--mg-primary) px-6 py-3 text-sm font-semibold text-white shadow-sm hover:opacity-95 transition-opacity cursor-pointer"
                >
                  Get started free
                </button>
                <button
                  type="button"
                  onClick={() => setAuthModal("login")}
                  className="rounded-xl border border-(--mg-border) bg-white px-6 py-3 text-sm font-semibold text-(--mg-text) hover:bg-slate-50 transition-colors cursor-pointer"
                >
                  Sign in to workspace
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs font-medium text-(--mg-text-muted)">
                <span>0.914 Recall@10 (GraphRAG)</span>
                <span>1.000 Hit@5 across 32 queries</span>
                <span>Fernet-encrypted health memory</span>
              </div>
            </div>

            <div className="lg:col-span-6">
              <div className="rounded-2xl border border-(--mg-border) bg-white p-5 sm:p-6 shadow-sm space-y-5">
                <div className="flex items-center justify-between gap-2 border-b border-(--mg-border) pb-3">
                  <div className="min-w-0">
                    <p className="text-[11px] font-bold uppercase tracking-wider text-(--mg-primary)">
                      Worked Multi-Hop Trace · mh09
                    </p>
                    <p className="text-xs sm:text-sm font-semibold text-(--mg-text) mt-0.5">
                      What mechanism connects M1 macrophages and Metabolic Syndrome?
                    </p>
                  </div>
                  <span className="shrink-0 rounded-full bg-(--mg-primary-soft) px-2.5 py-1 text-[11px] font-bold text-(--mg-primary)">
                    2-hop
                  </span>
                </div>

                <div className="rounded-xl border border-(--mg-border) bg-slate-50 p-4 space-y-3">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="rounded-lg border border-(--mg-border) bg-white px-3 py-2 text-xs font-bold text-(--mg-text)">
                      M1 macrophages
                    </div>
                    <div className="flex items-center gap-1.5 text-[11px] font-mono text-(--mg-text-muted)">
                      <span>→</span>
                      <span className="rounded bg-white border border-(--mg-border) px-1.5 py-0.5">
                        CAUSES
                      </span>
                      <span>→</span>
                    </div>
                    <div className="rounded-lg border border-(--mg-primary) bg-(--mg-primary-soft) px-3 py-2 text-xs font-bold text-(--mg-primary)">
                      Insulin Resistance
                    </div>
                  </div>

                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 sm:pl-6">
                    <div className="flex items-center gap-1.5 text-[11px] font-mono text-(--mg-text-muted)">
                      <span>↳</span>
                      <span className="rounded bg-white border border-(--mg-border) px-1.5 py-0.5">
                        RISK_FACTOR_FOR
                      </span>
                      <span>→</span>
                    </div>
                    <div className="rounded-lg border border-(--mg-border) bg-white px-3 py-2 text-xs font-bold text-(--mg-text)">
                      Metabolic Syndrome
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-(--mg-border) text-[11px] text-(--mg-text-muted)">
                    <span className="rounded-full bg-white border border-(--mg-border) px-2.5 py-0.5 font-mono">
                      PMID 25092994
                    </span>
                    <span className="rounded-full bg-white border border-(--mg-border) px-2.5 py-0.5 font-mono">
                      PMID 35277073
                    </span>
                    <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 font-semibold text-emerald-800">
                      Bridge recovered: 0.500 → 1.000 Recall@10
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3 text-center">
                  <div className="rounded-xl border border-(--mg-border) bg-slate-50 px-3 py-2.5">
                    <p className="text-lg font-extrabold text-(--mg-text)">+12.5</p>
                    <p className="text-[11px] text-(--mg-text-muted)">
                      Multi-hop pts vs RRF
                    </p>
                  </div>
                  <div className="rounded-xl border border-(--mg-border) bg-slate-50 px-3 py-2.5">
                    <p className="text-lg font-extrabold text-(--mg-text)">32 / 32</p>
                    <p className="text-[11px] text-(--mg-text-muted)">
                      Claims entailed (n=12)
                    </p>
                  </div>
                  <div className="rounded-xl border border-(--mg-border) bg-slate-50 px-3 py-2.5">
                    <p className="text-lg font-extrabold text-(--mg-text)">4 / 4</p>
                    <p className="text-[11px] text-(--mg-text-muted)">
                      Gap abstentions
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="features" className="border-t border-(--mg-border) bg-white py-16 lg:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 space-y-10">
            <div className="max-w-2xl space-y-2">
              <p className="text-xs font-bold uppercase tracking-wider text-(--mg-primary)">
                Capabilities
              </p>
              <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-(--mg-text)">
                Built for traceable biomedical exploration
              </h2>
              <p className="text-sm text-(--mg-text-muted)">
                Move from open-ended health and literature questions to structured evidence,
                verifiable citations, and personalized follow-up context.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {FEATURES.map((item) => (
                <article
                  key={item.title}
                  className="rounded-2xl border border-(--mg-border) bg-slate-50 p-5 space-y-3"
                >
                  <span className="inline-block rounded-full bg-(--mg-primary-soft) px-2.5 py-0.5 text-[11px] font-bold text-(--mg-primary)">
                    {item.badge}
                  </span>
                  <h3 className="text-sm font-bold text-(--mg-text)">{item.title}</h3>
                  <p className="text-xs leading-relaxed text-(--mg-text-muted)">
                    {item.description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section id="how-it-works" className="border-t border-(--mg-border) bg-slate-50 py-16 lg:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 space-y-10">
            <div className="max-w-2xl space-y-2">
              <p className="text-xs font-bold uppercase tracking-wider text-(--mg-primary)">
                Workflow
              </p>
              <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-(--mg-text)">
                From sign-in to grounded evidence in three steps
              </h2>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
              {STEPS.map((step) => (
                <div
                  key={step.number}
                  className="rounded-2xl border border-(--mg-border) bg-white p-6 space-y-3 shadow-xs"
                >
                  <span className="font-mono text-xs font-bold text-(--mg-primary)">
                    STEP {step.number}
                  </span>
                  <h3 className="text-base font-bold text-(--mg-text)">{step.title}</h3>
                  <p className="text-xs leading-relaxed text-(--mg-text-muted)">
                    {step.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section id="benchmarks" className="border-t border-(--mg-border) bg-white py-16 lg:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 space-y-8">
            <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
              <div className="max-w-2xl space-y-2">
                <p className="text-xs font-bold uppercase tracking-wider text-(--mg-primary)">
                  Evaluation
                </p>
                <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-(--mg-text)">
                  4-way retrieval ablation across 32 in-corpus queries
                </h2>
                <p className="text-sm text-(--mg-text-muted)">
                  Cached query embeddings are shared across dense modes (`top_k=10`). Graph
                  expansion leads recall and Hit@5, while hybrid RRF keeps higher single-hop MRR.
                </p>
              </div>
              <span className="inline-flex w-fit rounded-full border border-(--mg-border) bg-slate-50 px-3 py-1 text-xs font-mono text-(--mg-text-muted)">
                Avg agent latency: ~25.8 s
              </span>
            </div>

            <div className="overflow-x-auto rounded-2xl border border-(--mg-border)">
              <table className="w-full text-left text-xs sm:text-sm">
                <thead className="bg-slate-50 border-b border-(--mg-border) text-(--mg-text-muted)">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Mode</th>
                    <th className="px-4 py-3 font-semibold">Recall@10</th>
                    <th className="px-4 py-3 font-semibold">MRR@10</th>
                    <th className="px-4 py-3 font-semibold">Hit@5</th>
                    <th className="px-4 py-3 font-semibold">Retrieval Latency</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-(--mg-border)">
                  {BENCHMARK_ROWS.map((row) => (
                    <tr
                      key={row.mode}
                      className={row.highlight ? "bg-(--mg-primary-soft)/45" : "bg-white"}
                    >
                      <td className="px-4 py-3 font-mono font-semibold text-(--mg-text)">
                        {row.mode}
                      </td>
                      <td className="px-4 py-3 font-semibold text-(--mg-text)">
                        {row.recall10}
                      </td>
                      <td className="px-4 py-3 text-(--mg-text)">{row.mrr10}</td>
                      <td className="px-4 py-3 font-semibold text-(--mg-text)">{row.hit5}</td>
                      <td className="px-4 py-3 text-(--mg-text-muted)">{row.latency}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <p className="text-[11px] leading-relaxed text-(--mg-text-muted)">
              Agent claim-verification check covers a stratified sample of 12 queries (32 audited
              claims entailed, 0 unverified PMIDs, 4/4 offline abstentions). Because the sample is
              small and uses the same model family for generation and entailment checking, treat
              the result as an internal regression benchmark rather than a clinical guarantee.
            </p>
          </div>
        </section>

        <section id="security" className="border-t border-(--mg-border) bg-slate-50 py-16 lg:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 space-y-10">
            <div className="max-w-2xl space-y-2">
              <p className="text-xs font-bold uppercase tracking-wider text-(--mg-primary)">
                Security &amp; Isolation
              </p>
              <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-(--mg-text)">
                Private health context stays encrypted per user
              </h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {SECURITY_ITEMS.map((item) => (
                <div
                  key={item.label}
                  className="rounded-2xl border border-(--mg-border) bg-white p-5 space-y-1.5"
                >
                  <h3 className="text-sm font-bold text-(--mg-text)">{item.label}</h3>
                  <p className="text-xs leading-relaxed text-(--mg-text-muted)">
                    {item.detail}
                  </p>
                </div>
              ))}
            </div>

            <div className="rounded-2xl border border-(--mg-border) bg-white p-7 sm:p-9 flex flex-col md:flex-row md:items-center justify-between gap-6 shadow-xs">
              <div className="space-y-1.5 max-w-xl">
                <h3 className="text-xl font-extrabold tracking-tight text-(--mg-text)">
                  Ready to explore MedGraph?
                </h3>
                <p className="text-sm text-(--mg-text-muted)">
                  Sign in or create an account to open your isolated GraphRAG chat, report
                  workspace, and interactive evidence inspector.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3 shrink-0">
                <button
                  type="button"
                  onClick={() => setAuthModal("login")}
                  className="rounded-xl border border-(--mg-border) bg-white px-5 py-2.5 text-sm font-semibold text-(--mg-text) hover:bg-slate-50 transition-colors cursor-pointer"
                >
                  Sign in
                </button>
                <button
                  type="button"
                  onClick={() => setAuthModal("register")}
                  className="rounded-xl bg-(--mg-primary) px-5 py-2.5 text-sm font-semibold text-white hover:opacity-95 transition-opacity cursor-pointer"
                >
                  Create account
                </button>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-(--mg-border) bg-white">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 py-6 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-(--mg-text-muted)">
          <div className="flex items-center gap-2">
            <span className="font-bold text-(--mg-text)">MedGraph</span>
            <span>·</span>
            <span>Biomedical research support only, not medical advice.</span>
          </div>
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => setAuthModal("login")}
              className="hover:text-(--mg-text) transition-colors cursor-pointer"
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => setAuthModal("register")}
              className="hover:text-(--mg-text) transition-colors cursor-pointer"
            >
              Create account
            </button>
          </div>
        </div>
      </footer>

      {authModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 backdrop-blur-xs p-4"
          role="dialog"
          aria-modal="true"
          aria-label={authModal === "register" ? "Create account" : "Sign in"}
          onClick={() => setAuthModal(null)}
        >
          <div
            className="w-full max-w-md"
            onClick={(e) => e.stopPropagation()}
          >
            <AuthScreen
              key={authModal}
              initialMode={authModal}
              modal={true}
              onClose={() => setAuthModal(null)}
              onAuthenticated={onAuthenticated}
            />
          </div>
        </div>
      )}
    </div>
  );
}