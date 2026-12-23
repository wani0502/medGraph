import math
import re
from collections import Counter

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "what",
    "which", "who", "whom", "how", "why", "when", "where", "can", "could",
    "should", "would", "may", "might", "that", "this", "these", "those",
    "it", "its", "their", "there", "between", "into", "about", "than",
    "then", "also", "more", "most", "other", "some", "such", "no", "not",
}

TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9\-]*")


def tokenize(text: str) -> list[str]:
    if not text:
        return []
    tokens = TOKEN_PATTERN.findall(text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


class PureBM25Index:
    def __init__(
        self,
        documents: list[dict],
        k1: float = 1.5,
        b: float = 0.75,
    ):
        self.documents = documents
        self.k1 = k1
        self.b = b
        self.doc_freqs: list[Counter] = []
        self.doc_lengths: list[int] = []
        self.idf: dict[str, float] = {}
        self.num_docs = len(documents)
        self.avg_doc_len = 0.0
        self._build()

    def _build(self):
        if self.num_docs == 0:
            return
        df = Counter()
        total_len = 0
        for doc in self.documents:
            raw_text = f"{doc.get('title', '')}. {doc.get('abstract', '')}"
            tokens = tokenize(raw_text)
            counts = Counter(tokens)
            self.doc_freqs.append(counts)
            doc_len = len(tokens)
            self.doc_lengths.append(doc_len)
            total_len += doc_len
            for term in counts.keys():
                df[term] += 1
        self.avg_doc_len = total_len / self.num_docs if self.num_docs else 0.0
        for term, freq in df.items():
            self.idf[term] = math.log(
                (self.num_docs - freq + 0.5) / (freq + 0.5) + 1.0
            )

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        q_tokens = tokenize(query)
        if not q_tokens or self.num_docs == 0 or self.avg_doc_len == 0.0:
            return []
        unique_q = list(dict.fromkeys(q_tokens))
        scored = []
        for idx in range(self.num_docs):
            tf_map = self.doc_freqs[idx]
            doc_len = self.doc_lengths[idx]
            score = 0.0
            for term in unique_q:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = tf + self.k1 * (
                    1.0 - self.b + self.b * (doc_len / self.avg_doc_len)
                )
                score += idf * ((tf * (self.k1 + 1.0)) / denom)
            if score > 0.0:
                scored.append((score, idx))
        scored.sort(key=lambda item: item[0], reverse=True)
        results = []
        for score, idx in scored[:top_k]:
            doc = self.documents[idx]
            results.append({**doc, "score": round(score, 4)})
        return results
