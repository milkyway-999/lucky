"""기준 초안에 정의된 가중치를 적용해 문서 임베딩을 만들고 클러스터링한다.

- 임베딩: sentence-transformers 설치 시 다국어 모델 사용, 미설치 시 TF-IDF fallback
- 클러스터링: hdbscan 설치 시 우선 사용, 아니면 KMeans + Silhouette 자동 k 탐색
- 클러스터 대표 키워드: c-TF-IDF (클러스터 내 문서를 합쳐 TF-IDF)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score
from sklearn.metrics.pairwise import cosine_similarity

from .extractor import ExtractedDoc


SIGNAL_WEIGHTS = {
    "T1_cover": 3.0,
    "T2_heading": 2.0,
    "T3_toc": 2.5,
    "T4_body": 1.0,
    "T5_repeated": -1.0,
    "M1_filename": 1.5,
    "M2_meta_title": 1.0,
    "M3_meta_author": 0.5,
    "M4_meta_quarter": 0.3,
}


@dataclass
class ClusterResult:
    labels: list[int]
    keywords: dict[int, list[str]]
    silhouette: float
    method: str
    embedding_backend: str


def _weighted_doc(doc: ExtractedDoc) -> str:
    """가중치만큼 신호 텍스트를 반복하여 TF-IDF 가중을 자연스럽게 반영.

    음수 가중치(T5)는 텍스트에서 차감해 잡음을 제거한다.
    """
    parts: list[str] = []
    repeated = (doc.repeated_text or "").lower()
    repeated_tokens = set(re.findall(r"\w+", repeated))

    for key, text in doc.signals().items():
        weight = SIGNAL_WEIGHTS.get(key, 0)
        if weight <= 0 or not text:
            continue
        tokens = [t for t in re.findall(r"\w+", text.lower()) if t not in repeated_tokens]
        if not tokens:
            continue
        reps = max(1, int(round(weight * 2)))
        parts.append((" ".join(tokens) + " ") * reps)
    return " ".join(parts).strip()


def _embed(corpus: Sequence[str]) -> tuple[np.ndarray, str]:
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
        vecs = model.encode(list(corpus), normalize_embeddings=True)
        return np.asarray(vecs), "sentence-transformers"
    except Exception:
        vec = TfidfVectorizer(max_features=4096, ngram_range=(1, 2), min_df=1)
        mat = vec.fit_transform(corpus).toarray()
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return mat / norms, "tfidf"


def _cluster(vectors: np.ndarray, force_k: int | None) -> tuple[list[int], float, str]:
    n = len(vectors)
    if n < 2:
        return [0] * n, 1.0, "single"

    if force_k is None:
        try:
            import hdbscan

            distance = 1.0 - cosine_similarity(vectors)
            distance = np.clip(distance, 0, None)
            clusterer = hdbscan.HDBSCAN(
                min_cluster_size=max(2, n // 10),
                metric="precomputed",
                allow_single_cluster=True,
            )
            labels = clusterer.fit_predict(distance.astype(np.float64))
            if len(set(labels)) > 1 and -1 not in set(labels):
                sil = float(silhouette_score(vectors, labels, metric="cosine"))
                return labels.tolist(), sil, "hdbscan"
        except Exception:
            pass

    k_range = [force_k] if force_k else list(range(2, min(n, 10) + 1))
    best = (None, -1.0)
    for k in k_range:
        if k >= n:
            continue
        km = KMeans(n_clusters=k, n_init=10, random_state=42)
        labels = km.fit_predict(vectors)
        if len(set(labels)) < 2:
            continue
        sil = float(silhouette_score(vectors, labels, metric="cosine"))
        if sil > best[1]:
            best = (labels.tolist(), sil)
    if best[0] is None:
        return [0] * n, 0.0, "fallback"
    return best[0], best[1], f"kmeans(k={len(set(best[0]))})"


def _keywords_per_cluster(
    corpus: Sequence[str], labels: Sequence[int], top_k: int = 6
) -> dict[int, list[str]]:
    by_cluster: dict[int, list[str]] = {}
    for label, text in zip(labels, corpus):
        by_cluster.setdefault(label, []).append(text)

    cluster_ids = sorted(by_cluster)
    joined = [" ".join(by_cluster[c]) for c in cluster_ids]
    if not any(joined):
        return {c: [] for c in cluster_ids}

    vec = TfidfVectorizer(max_features=2048, ngram_range=(1, 2), min_df=1)
    mat = vec.fit_transform(joined).toarray()
    vocab = np.array(vec.get_feature_names_out())
    out: dict[int, list[str]] = {}
    for i, cid in enumerate(cluster_ids):
        idx = mat[i].argsort()[::-1][:top_k]
        out[cid] = [vocab[j] for j in idx if mat[i, j] > 0]
    return out


def classify(docs: Sequence[ExtractedDoc], k: int | None = None) -> ClusterResult:
    corpus = [_weighted_doc(d) or d.path.stem for d in docs]
    vectors, backend = _embed(corpus)
    labels, sil, method = _cluster(vectors, force_k=k)
    keywords = _keywords_per_cluster(corpus, labels)
    return ClusterResult(
        labels=list(labels),
        keywords=keywords,
        silhouette=sil,
        method=method,
        embedding_backend=backend,
    )
