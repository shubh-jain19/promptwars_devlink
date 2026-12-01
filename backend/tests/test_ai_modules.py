from pathlib import Path
import cv2
import numpy as np

from ai.classifier import classifier_service, extract_nlp_keywords
from ai.clustering import discover_clusters_from_complaints
from ai.predictor import recurrence_predictor
from ai.semantic import encode_texts, find_similar_complaints
from ai.sentiment import analyze_feedback_sentiment
from ai.vision import analyze_uploaded_image


def test_classifier_english_and_hindi_predictions():
    res_water = classifier_service.predict(
        "Main pipeline burst flooding street",
        "Drinking water tap supply stopped for three days due to pipe leakage",
    )
    assert res_water["category"] == "Water Supply"
    assert res_water["priority"] in {"Critical", "High"}
    assert 0.0 < res_water["category_confidence"] <= 0.99
    assert len(res_water["keywords"]) > 0

    res_hi = classifier_service.predict(
        "पानी की पाइपलाइन फटी है",
        "सड़क पर पानी बह रहा है और नल में सप्लाई नहीं है",
    )
    assert res_hi["category"] == "Water Supply"


def test_classifier_uses_json_cache_without_pickle():
    assert classifier_service.corpus_path.name == "classifier_corpus.json"
    assert classifier_service.corpus_path.exists()
    assert not list(Path(classifier_service.cache_dir).glob("*.pkl"))


def test_extract_nlp_keywords_handles_empty():
    assert extract_nlp_keywords("") == []
    kws = extract_nlp_keywords("Transformer sparking near primary school gate")
    assert any(k in {"transformer", "sparking", "school", "spark"} for k in kws)


def test_semantic_similarity_and_dimension_mismatch_safety():
    texts = [
        "Main water supply pipeline leaking near Sector 4 valve",
        "Streetlights not working on Park Road for ten days",
    ]
    embs = encode_texts(texts)
    candidates = [
        {
            "id": 1,
            "tracking_code": "CPG-2026-0001",
            "title": texts[0],
            "category": "Water Supply",
            "ward_id": 12,
            "status": "Assigned",
            "embedding_json": embs[0],
            "created_at": "2026-11-30T10:00:00Z",
        },
        {
            "id": 2,
            "tracking_code": "CPG-2026-0002",
            "title": texts[1],
            "category": "Electricity & Streetlights",
            "ward_id": 5,
            "status": "Assigned",
            "embedding_json": embs[1],
            "created_at": "2026-11-30T10:00:00Z",
        },
        {
            "id": 3,
            "tracking_code": "CPG-2026-BAD",
            "title": "Bad dimension",
            "category": "Water Supply",
            "ward_id": 12,
            "status": "Assigned",
            "embedding_json": [0.1, 0.2],  # mismatched dim should be skipped safely
            "created_at": "2026-11-30T10:00:00Z",
        },
    ]

    res = find_similar_complaints(
        "Water pipeline leaking at Sector 4 gate valve",
        candidates,
        threshold=0.5,
        top_k=3,
        ward_id=12,
    )
    assert len(res["matches"]) >= 1
    assert res["matches"][0]["tracking_code"] == "CPG-2026-0001"
    assert res["matches"][0]["same_ward"] is True

    empty_res = find_similar_complaints("Any query", [], threshold=0.6)
    assert empty_res["matches"] == []
    assert empty_res["highest_similarity"] == 0.0


def test_clustering_discovers_groups_and_skips_zero_vectors():
    embs = encode_texts(["Storm drain overflowing near market"] * 9)
    records = [
        {
            "id": i + 1,
            "tracking_code": f"CPG-2026-{i+1:04d}",
            "title": "Storm drain overflowing near market",
            "description": "Blocked drain causing sewage stagnation on road",
            "category": "Sanitation & Drainage",
            "ward_id": 7,
            "ward_name": "Laxmi Nagar",
            "department_id": 2,
            "severity": 5,
            "embedding_json": embs[i],
        }
        for i in range(9)
    ]
    # Add zero-norm vector that previously could cause cosine NaN errors
    records.append(
        {
            "id": 999,
            "tracking_code": "CPG-2026-0999",
            "title": "Empty",
            "description": "",
            "category": "Sanitation & Drainage",
            "ward_id": 7,
            "ward_name": "Laxmi Nagar",
            "department_id": 2,
            "severity": 3,
            "embedding_json": [0.0] * len(embs[0]),
        }
    )

    clusters = discover_clusters_from_complaints(records, min_cluster_size=4)
    assert len(clusters) == 1
    assert clusters[0]["complaint_count"] == 9
    assert clusters[0]["ward_id"] == 7
    assert "top_phrases" in clusters[0]["supporting_evidence"]


def test_recurrence_predictor_model_estimate_behavior():
    high_risk = recurrence_predictor.predict_cluster_risk(
        {
            "complaints_30d": 85,
            "complaints_7d": 28,
            "avg_severity": 4.8,
            "sla_breach_ratio": 0.65,
            "reopened_ratio": 0.35,
            "has_completed_prevention": 0,
            "community_confirmations_avg": 12.0,
        }
    )
    low_risk = recurrence_predictor.predict_cluster_risk(
        {
            "complaints_30d": 8,
            "complaints_7d": 1,
            "avg_severity": 2.0,
            "sla_breach_ratio": 0.0,
            "reopened_ratio": 0.0,
            "has_completed_prevention": 1,
            "community_confirmations_avg": 1.0,
        }
    )
    assert high_risk["prediction_type"] == "MODEL_ESTIMATE"
    assert high_risk["risk_label"] == "High"
    assert low_risk["recurrence_probability"] < high_risk["recurrence_probability"]


def test_sentiment_analyzer_positive_negative_and_neutral():
    pos = analyze_feedback_sentiment("Water pressure restored quickly, thank you!", rating=5)
    neg = analyze_feedback_sentiment("Broken road delayed and ignored completely, worst work", rating=1)
    neu = analyze_feedback_sentiment("Processed", rating=3)
    assert pos["sentiment_label"] == "Positive"
    assert neg["sentiment_label"] == "Negative"
    assert neu["sentiment_label"] == "Neutral"


def test_vision_image_inspection(tmp_path):
    # Clear bright bluish image
    img_clear = np.full((120, 120, 3), (180, 120, 90), dtype=np.uint8)
    cv2.rectangle(img_clear, (20, 20), (100, 100), (255, 255, 255), 3)
    clear_path = tmp_path / "clear.png"
    cv2.imwrite(str(clear_path), img_clear)

    res_clear = analyze_uploaded_image(str(clear_path))
    assert res_clear["analyzed"] is True
    assert res_clear["is_image"] is True
    assert res_clear["resolution"] == "120x120"

    # Dark underexposed image
    img_dark = np.full((80, 80, 3), 15, dtype=np.uint8)
    dark_path = tmp_path / "dark.png"
    cv2.imwrite(str(dark_path), img_dark)
    res_dark = analyze_uploaded_image(str(dark_path))
    assert res_dark["quality_flag"] in {"Blurry / Low Sharpness", "Underexposed / Dark"}

    # Missing & non-image files
    assert analyze_uploaded_image(str(tmp_path / "missing.png"))["analyzed"] is False
    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("hello", encoding="utf-8")
    assert analyze_uploaded_image(str(txt_path))["is_image"] is False
