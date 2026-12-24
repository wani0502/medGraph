export const ENTITY_TYPES = [
  "DISEASE",
  "DRUG",
  "SYMPTOM",
  "RISK_FACTOR",
  "GENE",
  "PROTEIN",
  "PROCEDURE",
  "TREATMENT",
];

export const RELATION_TYPES = [
  "ASSOCIATED_WITH",
  "RISK_FACTOR_FOR",
  "TREATS",
  "CAUSES",
  "HAS_SYMPTOM",
  "INTERACTS_WITH",
  "CONTRAINDICATED_FOR",
];

export const ENTITY_COLORS = {
  DISEASE: {
    fill: "#ffe4e6",
    stroke: "#e11d48",
    text: "#881337",
    badge: "bg-rose-50 text-rose-700 border-rose-200",
  },
  DRUG: {
    fill: "#ccfbf1",
    stroke: "#0f766e",
    text: "#115e59",
    badge: "bg-teal-50 text-teal-700 border-teal-200",
  },
  SYMPTOM: {
    fill: "#fef3c7",
    stroke: "#d97706",
    text: "#92400e",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
  },
  RISK_FACTOR: {
    fill: "#ffedd5",
    stroke: "#ea580c",
    text: "#9a3412",
    badge: "bg-orange-50 text-orange-700 border-orange-200",
  },
  GENE: {
    fill: "#e0e7ff",
    stroke: "#4f46e5",
    text: "#3730a3",
    badge: "bg-indigo-50 text-indigo-700 border-indigo-200",
  },
  PROTEIN: {
    fill: "#f3e8ff",
    stroke: "#9333ea",
    text: "#6b21a8",
    badge: "bg-purple-50 text-purple-700 border-purple-200",
  },
  PROCEDURE: {
    fill: "#e0f2fe",
    stroke: "#0284c7",
    text: "#075985",
    badge: "bg-sky-50 text-sky-700 border-sky-200",
  },
  TREATMENT: {
    fill: "#d1fae5",
    stroke: "#059669",
    text: "#065f46",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
};

export const DEFAULT_ENTITY_COLOR = {
  fill: "#f1f5f9",
  stroke: "#64748b",
  text: "#334155",
  badge: "bg-slate-50 text-slate-700 border-slate-200",
};

export const POLARITY_STYLES = {
  positive: {
    stroke: "#0f766e",
    dash: undefined,
    marker: "mg-arrow-positive",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
    label: "Positive",
  },
  negative: {
    stroke: "#e11d48",
    dash: "6 4",
    marker: "mg-arrow-negative",
    badge: "bg-rose-50 text-rose-700 border-rose-200",
    label: "Negative",
  },
  uncertain: {
    stroke: "#d97706",
    dash: "3 4",
    marker: "mg-arrow-uncertain",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
    label: "Uncertain",
  },
};

export function getEntityColor(type) {
  return ENTITY_COLORS[type] || DEFAULT_ENTITY_COLOR;
}

export function getPolarityStyle(polarity) {
  return POLARITY_STYLES[String(polarity || "").toLowerCase()] || POLARITY_STYLES.positive;
}

export function truncateLabel(text, max = 20) {
  if (!text) return "";
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}
