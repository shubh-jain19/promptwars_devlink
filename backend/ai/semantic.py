import hashlib
import os
from typing import List, Tuple, Optional
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

_MODEL = None
_MODEL_CHECKED = False
_MODEL_NAME = "all-MiniLM-L6-v2"
_USING_FALLBACK = False


def _get_model():
    global _MODEL, _MODEL_CHECKED, _USING_FALLBACK
    if _MODEL_CHECKED:
        return _MODEL
    _MODEL_CHECKED = True
    try:
        from sentence_transformers import SentenceTransformer

        offline = (
            os.getenv("FLASK_ENV", "").lower() == "test"
            or os.getenv("HF_HUB_OFFLINE", "0") == "1"
        )
        try:
            _MODEL = SentenceTransformer(_MODEL_NAME, local_files_only=True)
            _USING_FALLBACK = False
        except Exception:
            if offline:
                _MODEL = None
                _USING_FALLBACK = True
            else:
                _MODEL = SentenceTransformer(_MODEL_NAME)
                _USING_FALLBACK = False
    except Exception:
        _MODEL = None
        _USING_FALLBACK = True
    return _MODEL


def _fallback_hash_embedding(text: str, dim: int = 384) -> List[float]:
    """Deterministic unit-normalized character/word n-gram projection if model download fails offline."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = (text or "").lower().split()
    for tok in tokens:
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        vec[h % dim] += 1.0
        for i in range(len(tok) - 2):
            tri = tok[i : i + 3]
            h2 = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16)
            vec[h2 % dim] += 0.5
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


def encode_texts(texts: List[str]) -> List[List[float]]:
    model = _get_model()
    if model is not None:
        embeddings = model.encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
        return [emb.tolist() for emb in embeddings]
    return [_fallback_hash_embedding(t) for t in texts]


def encode_text(text: str) -> List[float]:
    return encode_texts([text])[0]


def find_similar_complaints(
    query_text: str,
    candidate_records: List[dict],
    threshold: float = 0.68,
    top_k: int = 5,
    ward_id: Optional[int] = None,
) -> dict:
    """
    Compare query_text embedding against candidate DB complaints (each with 'id', 'tracking_code',
    'title', 'category', 'ward_id', 'status', 'embedding_json', 'created_at').
    """
    q_vec = np.array(encode_text(query_text), dtype=np.float32).reshape(1, -1)
    q_dim = q_vec.shape[1]

    valid = [
        c
        for c in candidate_records
        if isinstance(c.get("embedding_json"), list) and len(c["embedding_json"]) == q_dim
    ]
    if not valid:
        return {
            "matches": [],
            "highest_similarity": 0.0,
            "is_potential_duplicate": False,
            "model": _MODEL_NAME if not _USING_FALLBACK else "ngram-fallback",
        }

    mat = np.array([c["embedding_json"] for c in valid], dtype=np.float32)
    sims = cosine_similarity(q_vec, mat)[0]

    ranked: List[Tuple[float, dict]] = []
    for sim, rec in zip(sims, valid):
        score = float(sim)
        # Mild contextual boost if in the exact same ward
        if ward_id is not None and rec.get("ward_id") == ward_id:
            score = min(0.999, score + 0.04)
        if score >= threshold:
            ranked.append((score, rec))

    ranked.sort(key=lambda x: x[0], reverse=True)
    matches = [
        {
            "id": rec["id"],
            "tracking_code": rec["tracking_code"],
            "title": rec["title"],
            "category": rec["category"],
            "ward_id": rec["ward_id"],
            "status": rec["status"],
            "similarity": round(score, 3),
            "same_ward": ward_id is not None and rec.get("ward_id") == ward_id,
        }
        for score, rec in ranked[:top_k]
    ]

    top_sim = matches[0]["similarity"] if matches else round(float(np.max(sims)), 3)
    return {
        "matches": matches,
        "highest_similarity": top_sim,
        "is_potential_duplicate": len(matches) > 0 and matches[0]["similarity"] >= 0.74,
        "model": _MODEL_NAME if not _USING_FALLBACK else "ngram-fallback",
    }
