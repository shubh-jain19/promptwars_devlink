import io
import cv2
import numpy as np

from database import SessionLocal
from models import Complaint
from sla_engine import run_sla_escalation_check


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _make_png_bytes() -> bytes:
    img = np.full((64, 64, 3), (180, 120, 80), dtype=np.uint8)
    cv2.rectangle(img, (8, 8), (56, 56), (255, 255, 255), 2)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_full_complaint_lifecycle_with_image_and_verify(client, seeded):
    t_c1 = seeded["tokens"]["citizen1"]
    t_water = seeded["tokens"]["water_officer"]

    # 1. Live AI Preview
    prev = client.post(
        "/api/ai/preview",
        json={
            "title": "Main water feeder pipeline leaking near Sector 4 gate valve",
            "description": "Continuous clean water leakage flooding lane with zero tap pressure",
            "ward_id": seeded["wards"]["w12"],
        },
    )
    assert prev.status_code == 200
    prev_data = prev.get_json()
    assert prev_data["classification"]["category"] == "Water Supply"
    assert len(prev_data["duplicate_detection"]["matches"]) >= 1

    # 2. Lodge complaint with valid PNG attachment
    png_bytes = _make_png_bytes()
    created = client.post(
        "/api/complaints",
        headers=_auth(t_c1),
        data={
            "title": "Leaking water pipeline near Sector 4 block C",
            "description": "Heavy water wastage from underground valve joint since morning",
            "ward_id": str(seeded["wards"]["w12"]),
            "location_text": "Block C Pump House",
            "language": "en",
            "is_anonymous": "false",
            "attachment": (io.BytesIO(png_bytes), "pipe_leak.png"),
        },
        content_type="multipart/form-data",
    )
    assert created.status_code == 201
    c_body = created.get_json()
    comp = c_body["complaint"]
    cid = comp["id"]
    assert comp["tracking_code"].startswith("CPG-2026-")
    assert comp["category"] == "Water Supply"
    assert comp["image_analysis"]["analyzed"] is True
    assert comp["attachment_url"].startswith("/api/uploads/")

    # Uploaded image is safely served
    upload_res = client.get(comp["attachment_url"])
    assert upload_res.status_code == 200
    assert upload_res.headers.get("X-Content-Type-Options") == "nosniff"

    # 3. Department updates status to Resolved with evidence
    upd = client.patch(
        f"/api/complaints/{cid}/status",
        headers=_auth(t_water),
        data={
            "status": "Resolved",
            "resolution_notes": "Replaced leaking rubber gasket and pressure tested.",
            "evidence": (io.BytesIO(png_bytes), "fixed_valve.png"),
        },
        content_type="multipart/form-data",
    )
    assert upd.status_code == 200
    assert upd.get_json()["status"] == "Resolved"
    assert upd.get_json()["resolution_evidence_url"] is not None

    # 4. Citizen verifies & closes
    ver = client.post(
        f"/api/complaints/{cid}/verify",
        headers=_auth(t_c1),
        json={"verified": True},
    )
    assert ver.status_code == 200
    assert ver.get_json()["status"] == "Verified Closed"
    assert ver.get_json()["citizen_verified"] is True

    # 5. Citizen submits voluntary feedback
    fb = client.post(
        f"/api/complaints/{cid}/feedback",
        headers=_auth(t_c1),
        json={"rating": 5, "comment": "Very quick and permanent valve repair, thank you!"},
    )
    assert fb.status_code == 201
    assert fb.get_json()["sentiment"]["sentiment_label"] == "Positive"

    # 6. Community confirmation deduplication
    conf1 = client.post(
        f"/api/complaints/{cid}/confirm",
        headers=_auth(t_c1),
        json={"session_token": "spoof-1"},
    )
    conf2 = client.post(
        f"/api/complaints/{cid}/confirm",
        headers=_auth(t_c1),
        json={"session_token": "spoof-2"},  # authenticated user-id dedup blocks double-count
    )
    assert conf1.status_code == 200
    assert conf2.status_code == 200
    assert conf1.get_json()["community_confirmations_count"] == 1
    assert conf2.get_json()["community_confirmations_count"] == 1
    assert "Already confirmed" in conf2.get_json()["message"]


def test_citizen_reopen_resets_sla_and_increments_counter(client, seeded):
    t_c1 = seeded["tokens"]["citizen1"]
    cid = seeded["resolved_citizen1_cid"]

    reopen = client.post(
        f"/api/complaints/{cid}/verify",
        headers=_auth(t_c1),
        json={"verified": False, "reopen_reason": "Meter joint started dripping again"},
    )
    assert reopen.status_code == 200
    data = reopen.get_json()
    assert data["status"] == "Reopened"
    assert data["reopened_count"] == 1
    assert data["citizen_verified"] is False


def test_prevention_kpi_and_action_approval_workflow(client, seeded):
    t_admin = seeded["tokens"]["admin"]
    t_san = seeded["tokens"]["san_officer"]

    # Verify seeded Ward 12 Water Supply KPI: 10 baseline -> 4 post = 60.0%
    kpi_res = client.get(
        f"/api/analytics/prevention-kpi?ward_id={seeded['wards']['w12']}&category=Water%20Supply"
    )
    assert kpi_res.status_code == 200
    kpi = kpi_res.get_json()
    assert kpi["available"] is True
    assert kpi["baseline_repeat_count"] == 10
    assert kpi["post_repeat_count"] == 4
    assert kpi["observed_reduction_pct"] == 60.0

    # Department proposes preventive action -> Admin approves -> Dept completes
    prop = client.post(
        "/api/actions",
        headers=_auth(t_san),
        json={
            "ward_id": seeded["wards"]["w7"],
            "category": "Sanitation & Drainage",
            "title": "Install silt traps in Laxmi Nagar market drain",
            "description": "Prevents plastic blockage during monsoon runoff.",
            "estimated_cost_inr": 450000,
        },
    )
    assert prop.status_code == 201
    act_id = prop.get_json()["id"]
    assert prop.get_json()["status"] == "Proposed"

    # Cannot jump directly from Proposed -> Completed
    bad_jump = client.patch(
        f"/api/actions/{act_id}/decision",
        headers=_auth(t_admin),
        json={"status": "Completed"},
    )
    assert bad_jump.status_code == 400

    # Admin approves, then sanitation completes
    assert client.patch(
        f"/api/actions/{act_id}/decision",
        headers=_auth(t_admin),
        json={"status": "Approved"},
    ).status_code == 200

    assert client.patch(
        f"/api/actions/{act_id}/decision",
        headers=_auth(t_san),
        json={"status": "Completed"},
    ).status_code == 200


def test_sla_escalation_and_cluster_recompute(client, seeded):
    t_admin = seeded["tokens"]["admin"]

    sla_res = client.post("/api/sla/run-check", headers=_auth(t_admin))
    assert sla_res.status_code == 200
    sla_data = sla_res.get_json()
    assert sla_data["checked_overdue"] >= 1
    assert sla_data["newly_breached"] >= 1
    assert sla_data["escalated_level_2"] >= 1

    # Re-running immediately should not double-breach the same item
    db = SessionLocal()
    try:
        second_run = run_sla_escalation_check(db)
        assert second_run["newly_breached"] == 0
    finally:
        db.close()

    # Cluster recompute
    recomp = client.post("/api/clusters/recompute", headers=_auth(t_admin))
    assert recomp.status_code == 200
    assert recomp.get_json()["clusters_processed"] >= 1


def test_analytics_and_innovation_endpoints(client, seeded):
    ov = client.get("/api/analytics/overview")
    assert ov.status_code == 200
    ov_data = ov.get_json()
    assert ov_data["summary"]["total_complaints"] >= 22
    assert len(ov_data["department_performance"]) == 3

    hs = client.get("/api/analytics/hotspots")
    assert hs.status_code == 200
    assert len(hs.get_json()["items"]) == 3

    dt = client.get("/api/innovation/digital-twin")
    assert dt.status_code == 200
    assert dt.get_json()["is_simulation"] is True

    kg = client.get("/api/innovation/knowledge-graph")
    assert kg.status_code == 200
    assert kg.get_json()["is_simulation"] is True

    pm = client.get("/api/innovation/predictive-maintenance")
    assert pm.status_code == 200
    assert pm.get_json()["is_simulation"] is True

    wi = client.post(
        "/api/innovation/what-if",
        json={
            "ward_id": seeded["wards"]["w7"],
            "category": "Sanitation & Drainage",
            "crew_boost_pct": 25,
            "budget_lakhs": 6,
            "preventive_upgrade": True,
        },
    )
    assert wi.status_code == 200
    assert wi.get_json()["is_simulation"] is True
    assert wi.get_json()["simulated_repeat_reduction_pct"] > 0

    cp = client.post(
        "/api/innovation/copilot",
        json={"question": "Summarize Ward 12 water supply KPI and 100% check"},
    )
    assert cp.status_code == 200
    cp_data = cp.get_json()
    assert cp_data["grounded_in_db"] is True
    assert "60.0%" in cp_data["answer"]
