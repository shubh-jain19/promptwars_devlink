from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Iterable
import numpy as np
from sklearn.ensemble import RandomForestClassifier


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or offset-aware datetime to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class RecurrencePredictor:
    """
    Scikit-learn RandomForest model estimating repeat-complaint recurrence probability.
    Explicitly distinguishes statistical predictions from confirmed historical facts.
    """

    def __init__(self):
        self.model: RandomForestClassifier | None = None
        self._init_model()

    def _init_model(self):
        # Deterministic training without pickle deserialization.
        # Feature schema:
        # [complaints_30d, complaints_7d, avg_severity, sla_breach_ratio, reopened_ratio, has_completed_prevention, community_confirmations_avg]
        rng = np.random.default_rng(42)
        X = []
        y = []
        for _ in range(300):
            c30 = rng.integers(1, 110)
            c7 = min(c30, rng.integers(0, max(2, c30 // 2 + 2)))
            sev = rng.uniform(1.5, 5.0)
            breach = rng.uniform(0.0, 0.75)
            reopen = rng.uniform(0.0, 0.45)
            prev_done = rng.integers(0, 2)
            comm = rng.uniform(0.0, 18.0)

            risk_score = (
                0.008 * c30
                + 0.015 * c7
                + 0.08 * (sev - 2.0)
                + 0.35 * breach
                + 0.40 * reopen
                + 0.01 * comm
                - 0.38 * prev_done
            )
            label = 1 if risk_score > 0.55 else 0
            X.append([c30, c7, sev, breach, reopen, prev_done, comm])
            y.append(label)

        self.model = RandomForestClassifier(n_estimators=120, max_depth=6, random_state=42)
        self.model.fit(np.array(X), np.array(y))

    def predict_cluster_risk(self, features: Dict[str, float]) -> Dict[str, Any]:
        vec = np.array(
            [
                [
                    float(features.get("complaints_30d", 5)),
                    float(features.get("complaints_7d", 2)),
                    float(features.get("avg_severity", 3.0)),
                    float(features.get("sla_breach_ratio", 0.1)),
                    float(features.get("reopened_ratio", 0.05)),
                    float(features.get("has_completed_prevention", 0)),
                    float(features.get("community_confirmations_avg", 1.0)),
                ]
            ]
        )
        probs = self.model.predict_proba(vec)[0]
        # Class 1 probability = recurrence risk
        risk_prob = float(probs[1]) if len(probs) > 1 else float(probs[0])
        # Confidence reflects distance from 0.5 uncertainty boundary + sample support
        sample_boost = min(0.22, float(features.get("complaints_30d", 5)) / 120.0)
        confidence = round(min(0.95, 0.55 + abs(risk_prob - 0.5) * 0.55 + sample_boost), 3)

        if risk_prob >= 0.72:
            label = "High"
        elif risk_prob >= 0.45:
            label = "Medium"
        else:
            label = "Low"

        return {
            "prediction_type": "MODEL_ESTIMATE",
            "recurrence_probability": round(risk_prob, 3),
            "recurrence_risk_pct": round(risk_prob * 100, 1),
            "risk_label": label,
            "model_confidence": confidence,
            "model_name": "Scikit-learn RandomForestClassifier",
            "disclaimer": "Statistical recurrence estimate derived from historical complaint velocity, SLA breaches, and reopen rates — not a confirmed future event.",
        }

    def predict_for_members(
        self,
        member_records: Iterable[Any],
        avg_severity: float,
        has_completed_prevention: bool,
        now: datetime | None = None,
    ) -> Dict[str, Any]:
        """Compute cluster-level features from complaint objects and predict recurrence risk."""
        members = list(member_records)
        ref_now = ensure_utc(now or datetime.now(timezone.utc))
        cutoff_30 = ref_now - timedelta(days=30)
        cutoff_7 = ref_now - timedelta(days=7)

        count = max(1, len(members))
        c30 = sum(1 for m in members if ensure_utc(m.created_at) >= cutoff_30)
        c7 = sum(1 for m in members if ensure_utc(m.created_at) >= cutoff_7)
        breach_ratio = sum(1 for m in members if m.sla_breached) / count
        reopen_ratio = sum(1 for m in members if (m.reopened_count or 0) > 0) / count
        comm_avg = sum((m.community_confirmations_count or 0) for m in members) / count

        return self.predict_cluster_risk(
            {
                "complaints_30d": c30 or len(members),
                "complaints_7d": c7,
                "avg_severity": avg_severity,
                "sla_breach_ratio": breach_ratio,
                "reopened_ratio": reopen_ratio,
                "has_completed_prevention": 1 if has_completed_prevention else 0,
                "community_confirmations_avg": comm_avg,
            }
        )


recurrence_predictor = RecurrencePredictor()
