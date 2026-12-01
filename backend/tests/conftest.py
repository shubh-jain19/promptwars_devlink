import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Configure isolated test environment BEFORE importing app / database
_TEST_TMP = BACKEND_DIR / ".pytest_tmp"
_TEST_TMP.mkdir(parents=True, exist_ok=True)
os.environ["FLASK_ENV"] = "test"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_TMP / 'test_suite.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TEST_TMP / "uploads")
os.environ["AI_CACHE_DIR"] = str(_TEST_TMP / "ai_cache")
os.environ["SECRET_KEY"] = "test-secret-key-for-nivaran-ai-32chars"
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret-key-for-nivaran-32chars"

from app import app as flask_app  # noqa: E402
from auth import hash_password, create_access_token  # noqa: E402
from database import Base, engine, SessionLocal  # noqa: E402
from models import (  # noqa: E402
    Department,
    Ward,
    User,
    Complaint,
    RootCauseCluster,
    PreventiveAction,
    Notification,
)
from ai.semantic import encode_texts  # noqa: E402


def _seed_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)

        depts = {
            "Water Supply": Department(
                code="DEPT-WAT",
                name="Water Supply & Jal Board",
                name_hi="जल आपूर्ति विभाग",
                category="Water Supply",
                sla_hours_default=36,
                crew_capacity=14,
            ),
            "Sanitation & Drainage": Department(
                code="DEPT-SAN",
                name="Sanitation & Drainage",
                name_hi="स्वच्छता एवं जल निकासी",
                category="Sanitation & Drainage",
                sla_hours_default=48,
                crew_capacity=16,
            ),
            "Roads & Potholes": Department(
                code="DEPT-RDS",
                name="Roads & Public Works",
                name_hi="सड़क एवं लोक निर्माण",
                category="Roads & Potholes",
                sla_hours_default=72,
                crew_capacity=12,
            ),
        }
        db.add_all(depts.values())
        db.flush()

        w4 = Ward(
            ward_code="W-04",
            name="Lajpat Nagar",
            name_hi="लाजपत नगर",
            zone="South Zone",
            latitude=28.5677,
            longitude=77.2433,
        )
        w7 = Ward(
            ward_code="W-07",
            name="Laxmi Nagar",
            name_hi="लक्ष्मी नगर",
            zone="East Zone",
            latitude=28.6304,
            longitude=77.2772,
        )
        w12 = Ward(
            ward_code="W-12",
            name="Jal Vihar Sector 4",
            name_hi="जल विहार सेक्टर 4",
            zone="South-East Zone",
            latitude=28.5742,
            longitude=77.2615,
        )
        db.add_all([w4, w7, w12])
        db.flush()

        citizen1 = User(
            email="citizen@nivaran.gov.in",
            full_name="Aarav Sharma",
            role="citizen",
            password_hash=hash_password("Citizen@123"),
        )
        citizen2 = User(
            email="priya@nivaran.gov.in",
            full_name="Priya Verma",
            role="citizen",
            password_hash=hash_password("Citizen@123"),
        )
        water_officer = User(
            email="water.officer@nivaran.gov.in",
            full_name="Rajesh Kumar",
            role="department",
            department_id=depts["Water Supply"].id,
            password_hash=hash_password("Officer@123"),
        )
        san_officer = User(
            email="sanitation.officer@nivaran.gov.in",
            full_name="Meera Nair",
            role="department",
            department_id=depts["Sanitation & Drainage"].id,
            password_hash=hash_password("Officer@123"),
        )
        admin_user = User(
            email="admin@nivaran.gov.in",
            full_name="Dr. Ananya Rao",
            role="admin",
            password_hash=hash_password("Admin@123"),
        )
        inactive_user = User(
            email="inactive@nivaran.gov.in",
            full_name="Inactive User",
            role="citizen",
            password_hash=hash_password("Citizen@123"),
            is_active=False,
        )
        db.add_all([citizen1, citizen2, water_officer, san_officer, admin_user, inactive_user])
        db.flush()

        # Precompute a single embedding batch for deterministic test speed
        water_text = "Main water feeder pipeline leaking near Sector 4 gate valve"
        san_text = "Overflowing storm drain near Laxmi Nagar market chowk"
        embs = encode_texts([water_text, san_text])

        complaints = []
        seq = 1
        # 10 baseline W-12 Water complaints ([now-55d, now-35d])
        for i in range(10):
            dt = now - timedelta(days=35 + i)
            complaints.append(
                Complaint(
                    tracking_code=f"CPG-2026-{seq:04d}",
                    title=f"Sector 4 main pipeline leak #{i}",
                    description="Continuous leakage from 300mm feeder valve causing low pressure.",
                    citizen_id=citizen1.id,
                    ward_id=w12.id,
                    location_text="Sector 4",
                    latitude=w12.latitude,
                    longitude=w12.longitude,
                    category="Water Supply",
                    ai_predicted_category="Water Supply",
                    ai_category_confidence=0.92,
                    ai_priority="High",
                    ai_priority_score=0.78,
                    department_id=depts["Water Supply"].id,
                    status="Verified Closed",
                    severity=4,
                    embedding_json=embs[0],
                    sla_deadline=dt + timedelta(hours=36),
                    resolved_at=dt + timedelta(hours=12),
                    citizen_verified=True,
                    is_synthetic=True,
                    created_at=dt,
                    updated_at=dt,
                )
            )
            seq += 1

        # 4 post-intervention W-12 Water complaints ([now-20d, now-5d]) -> 60% reduction
        for i in range(4):
            dt = now - timedelta(days=5 + i * 3)
            complaints.append(
                Complaint(
                    tracking_code=f"CPG-2026-{seq:04d}",
                    title=f"Minor meter drip in Sector 4 #{i}",
                    description="Small individual ferrule drip after main valve upgrade.",
                    citizen_id=citizen1.id,
                    ward_id=w12.id,
                    location_text="Sector 4",
                    latitude=w12.latitude,
                    longitude=w12.longitude,
                    category="Water Supply",
                    ai_predicted_category="Water Supply",
                    ai_category_confidence=0.9,
                    ai_priority="Medium",
                    ai_priority_score=0.52,
                    department_id=depts["Water Supply"].id,
                    status="Resolved" if i == 0 else "Verified Closed",
                    severity=2,
                    embedding_json=embs[0],
                    sla_deadline=dt + timedelta(hours=36),
                    resolved_at=dt + timedelta(hours=10),
                    citizen_verified=None if i == 0 else True,
                    is_synthetic=True,
                    created_at=dt,
                    updated_at=dt,
                )
            )
            seq += 1

        # 8 Sanitation complaints in W-07 (including 1 overdue active complaint for SLA check)
        for i in range(8):
            dt = now - timedelta(days=3 if i == 0 else 1)
            complaints.append(
                Complaint(
                    tracking_code=f"CPG-2026-{seq:04d}",
                    title=f"Overflowing storm drain in Laxmi Nagar #{i}",
                    description="Blocked stormwater drain overflowing onto market footpath.",
                    citizen_id=citizen2.id,
                    ward_id=w7.id,
                    location_text="Market Chowk",
                    latitude=w7.latitude,
                    longitude=w7.longitude,
                    category="Sanitation & Drainage",
                    ai_predicted_category="Sanitation & Drainage",
                    ai_category_confidence=0.91,
                    ai_priority="Critical",
                    ai_priority_score=0.94,
                    department_id=depts["Sanitation & Drainage"].id,
                    status="Assigned",
                    severity=5,
                    embedding_json=embs[1],
                    sla_deadline=(now - timedelta(hours=30)) if i == 0 else (now + timedelta(hours=24)),
                    is_synthetic=True,
                    created_at=dt,
                    updated_at=dt,
                )
            )
            seq += 1

        db.add_all(complaints)
        db.flush()

        cl_w12 = RootCauseCluster(
            cluster_code="RC-001",
            title="Jal Vihar Sector 4 — Water Supply: Valve Cluster",
            category="Water Supply",
            ward_id=w12.id,
            department_id=depts["Water Supply"].id,
            probable_root_cause="Faulty distribution gate valve",
            supporting_evidence={"top_phrases": ["valve", "leakage"], "avg_severity": 3.5},
            confidence_score=0.91,
            complaint_count=14,
            recurrence_risk_score=0.25,
            recurrence_risk_label="Low",
            status="Intervention Completed",
        )
        cl_w7 = RootCauseCluster(
            cluster_code="RC-002",
            title="Laxmi Nagar — Sanitation & Drainage: Drain Cluster",
            category="Sanitation & Drainage",
            ward_id=w7.id,
            department_id=depts["Sanitation & Drainage"].id,
            probable_root_cause="Stormwater drain silt accumulation",
            supporting_evidence={"top_phrases": ["drain", "overflow"], "avg_severity": 5.0},
            confidence_score=0.89,
            complaint_count=8,
            recurrence_risk_score=0.82,
            recurrence_risk_label="High",
            status="Detected",
        )
        db.add_all([cl_w12, cl_w7])
        db.flush()

        act_completed = PreventiveAction(
            action_code="PREV-2026-001",
            cluster_id=cl_w12.id,
            department_id=depts["Water Supply"].id,
            ward_id=w12.id,
            category="Water Supply",
            title="Replace corroded 300mm main feeder valve",
            description="Targeted valve upgrade in Ward 12 Sector 4.",
            status="Completed",
            proposed_by_id=water_officer.id,
            approved_by_id=admin_user.id,
            approved_at=now - timedelta(days=33),
            completed_at=now - timedelta(days=30, hours=12),
            baseline_start=now - timedelta(days=60),
            baseline_end=now - timedelta(days=31),
            post_start=now - timedelta(days=30),
            post_end=now,
            baseline_repeat_count=10,
            post_repeat_count=4,
            observed_reduction_pct=60.0,
        )
        act_proposed = PreventiveAction(
            action_code="PREV-2026-002",
            cluster_id=cl_w7.id,
            department_id=depts["Sanitation & Drainage"].id,
            ward_id=w7.id,
            category="Sanitation & Drainage",
            title="Laxmi Nagar drain desilting",
            description="Mechanized desilting and mesh grate upgrade.",
            status="Proposed",
            proposed_by_id=san_officer.id,
        )
        db.add_all([act_completed, act_proposed])
        db.flush()

        notif_dept = Notification(
            user_id=water_officer.id,
            role_target="department",
            title="Water Supply Alert",
            message="Test notification for water officer",
        )
        notif_c2 = Notification(
            user_id=citizen2.id,
            role_target="citizen",
            title="Citizen 2 Alert",
            message="Private notification for citizen2",
        )
        db.add_all([notif_dept, notif_c2])
        db.commit()

        return {
            "wards": {"w4": w4.id, "w7": w7.id, "w12": w12.id},
            "depts": {k: v.id for k, v in depts.items()},
            "users": {
                "citizen1": citizen1.id,
                "citizen2": citizen2.id,
                "water_officer": water_officer.id,
                "san_officer": san_officer.id,
                "admin": admin_user.id,
            },
            "tokens": {
                "citizen1": create_access_token(citizen1),
                "citizen2": create_access_token(citizen2),
                "water_officer": create_access_token(water_officer),
                "san_officer": create_access_token(san_officer),
                "admin": create_access_token(admin_user),
            },
            "resolved_citizen1_cid": complaints[10].id,
            "verified_closed_cid": complaints[0].id,
            "sanitation_cid": complaints[14].id,
            "proposed_action_id": act_proposed.id,
            "notif_c2_id": notif_c2.id,
        }
    finally:
        db.close()
        SessionLocal.remove()


@pytest.fixture()
def seeded():
    return _seed_test_db()


@pytest.fixture()
def client(seeded):
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client
