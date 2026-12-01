from collections import Counter
from typing import List, Dict, Any
import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


ROOT_CAUSE_PATTERNS = {
    ("Water Supply", "pipe"): "Corroded feeder pipeline joints & pressure surges causing recurring leaks and dry taps",
    ("Water Supply", "valve"): "Faulty distribution gate valve & unbalanced zone pressure causing intermittent supply",
    ("Water Supply", "dirty"): "Cross-contamination between aged water line and adjacent sewer trench",
    ("Sanitation & Drainage", "drain"): "Stormwater drain silt accumulation & plastic blockage restricting runoff",
    ("Sanitation & Drainage", "garbage"): "Irregular secondary waste collection vehicle routing & undersized bin capacity",
    ("Sanitation & Drainage", "sewer"): "Collapsed/choked main sewer trunk segment causing residential backflow",
    ("Roads & Potholes", "pothole"): "Sub-base water seepage & heavy axle load degrading asphalt wearing course",
    ("Roads & Potholes", "manhole"): "Missing or sunken cast-iron manhole covers on high-traffic carriageway",
    ("Electricity & Streetlights", "streetlight"): "Failed dusk-to-dawn relay timers & moisture ingress in feeder junction boxes",
    ("Electricity & Streetlights", "transformer"): "Overloaded distribution transformer & loose overhead jumper connections",
    ("Public Health", "mosquito"): "Persistent stagnant water pockets without larvicidal fogging cycle",
    ("Transport & Traffic", "signal"): "Controller board fault & uncoordinated peak-hour junction timing",
    ("Revenue & Civic Docs", "certificate"): "Manual verification backlog & missing digitized ward registry index",
    ("Environment & Noise", "smoke"): "Unmonitored night-time open waste burning along peripheral plots",
}


def infer_probable_root_cause(category: str, top_terms: List[str], ward_name: str) -> str:
    joined = " ".join(top_terms).lower()
    for (cat, kw), diagnosis in ROOT_CAUSE_PATTERNS.items():
        if cat == category and kw in joined:
            return f"{diagnosis} ({ward_name})"
    return f"Recurring {category.lower()} infrastructure failure pattern detected in {ward_name} around: {', '.join(top_terms[:4])}"


def _has_nonzero_norm(embedding: Any) -> bool:
    if not isinstance(embedding, list) or not embedding:
        return False
    arr = np.asarray(embedding, dtype=np.float32)
    return float(np.linalg.norm(arr)) > 1e-8


def discover_clusters_from_complaints(complaints: List[dict], min_cluster_size: int = 4) -> List[Dict[str, Any]]:
    """
    Group recent/active complaints by (ward_id, category) and refine sub-clusters using
    SentenceTransformer embeddings + Scikit-learn AgglomerativeClustering + TF-IDF evidence.
    """
    grouped: Dict[tuple, List[dict]] = {}
    for c in complaints:
        if not _has_nonzero_norm(c.get("embedding_json")):
            continue
        key = (c["ward_id"], c["category"])
        grouped.setdefault(key, []).append(c)

    discovered = []
    for (ward_id, category), items in grouped.items():
        if len(items) < min_cluster_size:
            continue

        embeddings = np.array([it["embedding_json"] for it in items], dtype=np.float32)

        # If enough items, run AgglomerativeClustering with cosine distance threshold
        if len(items) >= 8:
            clustering = AgglomerativeClustering(
                n_clusters=None,
                distance_threshold=0.72,
                metric="cosine",
                linkage="average",
            )
            labels = clustering.fit_predict(embeddings)
        else:
            labels = np.zeros(len(items), dtype=int)

        label_counts = Counter(labels)
        for lbl, cnt in label_counts.items():
            if cnt < min_cluster_size:
                continue
            sub_items = [it for it, l in zip(items, labels) if l == lbl]
            sub_embs = np.array([it["embedding_json"] for it in sub_items], dtype=np.float32)

            # Cohesion score = average cosine similarity to centroid
            centroid = np.mean(sub_embs, axis=0, keepdims=True)
            norm = np.linalg.norm(centroid)
            if norm > 0:
                centroid /= norm
            sims = cosine_similarity(sub_embs, centroid).flatten()
            cohesion = float(np.mean(sims))

            # Supporting n-gram phrases via TF-IDF
            texts = [f"{it['title']} {it['description']}" for it in sub_items]
            try:
                vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=20)
                mat = vec.fit_transform(texts)
                scores = np.asarray(mat.mean(axis=0)).flatten()
                terms = vec.get_feature_names_out()
                top_idx = scores.argsort()[::-1][:6]
                top_terms = [str(terms[i]) for i in top_idx]
            except Exception:
                top_terms = [category.lower(), "recurring"]

            ward_name = sub_items[0].get("ward_name", f"Ward {ward_id}")
            confidence = round(min(0.97, max(0.55, cohesion * 0.85 + min(0.18, len(sub_items) / 120.0))), 3)

            discovered.append(
                {
                    "ward_id": ward_id,
                    "ward_name": ward_name,
                    "department_id": sub_items[0]["department_id"],
                    "category": category,
                    "title": f"{ward_name} — {category}: {top_terms[0].title()} Cluster",
                    "probable_root_cause": infer_probable_root_cause(category, top_terms, ward_name),
                    "supporting_evidence": {
                        "top_phrases": top_terms,
                        "sample_tracking_codes": [it["tracking_code"] for it in sub_items[:5]],
                        "cohesion_cosine": round(cohesion, 3),
                        "avg_severity": round(float(np.mean([it["severity"] for it in sub_items])), 2),
                    },
                    "confidence_score": confidence,
                    "complaint_ids": [it["id"] for it in sub_items],
                    "complaint_count": len(sub_items),
                }
            )

    discovered.sort(key=lambda d: d["complaint_count"], reverse=True)
    return discovered
