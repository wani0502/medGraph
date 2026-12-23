import math
import os
import re
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()


def l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return vector
    return [v / norm for v in vector]


def _extract_retry_delay(error_text: str, attempt: int) -> float:
    match = re.search(r"retry in\s+([\d.]+)s", error_text, re.IGNORECASE)
    if match:
        return min(65.0, float(match.group(1)) + 2.0)
    match = re.search(
        r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s",
        error_text,
        re.IGNORECASE,
    )
    if match:
        return min(65.0, float(match.group(1)) + 2.0)
    return min(65.0, 5.0 * (attempt + 1))


class GeminiEmbedder:
    def __init__(
        self,
        model_name: str | None = None,
        dimensions: int | None = None,
        timeout_ms: int = 30000,
    ):
        self.model_name = model_name or os.getenv(
            "GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"
        )
        self.dimensions = int(dimensions or os.getenv("EMBEDDING_DIM", "768"))
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("Missing GEMINI_API_KEY in .env file.")
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
        max_retries: int = 5,
    ) -> list[list[float]]:
        if not texts:
            return []
        for attempt in range(max_retries):
            try:
                response = self.client.models.embed_content(
                    model=self.model_name,
                    contents=texts,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=self.dimensions,
                    ),
                )
                vectors = [l2_normalize(list(item.values)) for item in response.embeddings]
                if len(vectors) != len(texts):
                    raise ValueError(
                        f"Expected {len(texts)} embeddings, received {len(vectors)}."
                    )
                return vectors
            except Exception as exc:
                err_str = str(exc)
                print(
                    f"Embedding error (attempt {attempt + 1}/{max_retries}): {exc}"
                )
                if attempt < max_retries - 1:
                    delay = _extract_retry_delay(err_str, attempt)
                    print(f"Waiting {delay:.1f}s before retrying...")
                    time.sleep(delay)
        raise RuntimeError("Failed to generate embeddings after retries.")

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query], task_type="RETRIEVAL_QUERY")[0]
