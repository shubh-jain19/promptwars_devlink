import re
from typing import Dict, Any
from sqlalchemy import func, case
from models import Complaint, Ward, Department, RootCauseCluster, PreventiveAction

_CLOSED_STATUSES = ("Resolved", "Verified Closed")


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_digital_twin_state(db) -> Dict[str, Any]:
    """
    [SIMULATION] Ward-level virtual infrastructure twin driven by real PostgreSQL counts.
    """
    wards = db.query(Ward).order_by(Ward.id).all()
    comp_stats = {
        row.ward_id: row
        for row in db.query(
            Complaint.ward_id,
            func.count(Complaint.id).label("total"),
            func.sum(case((Complaint.status.notin_(_CLOSED_STATUSES), 1), else_=0)).label("open_cnt"),
            func.sum(case((Complaint.sla_breached.is_(True), 1), else_=0)).label("breached"),
        )
        .group_by(Complaint.ward_id)
        .all()
    }
    cluster_counts = {
        row.ward_id: int(row.cnt or 0)
        for row in db.query(RootCauseCluster.ward_id, func.count(RootCauseCluster.id).label("cnt"))
        .group_by(RootCauseCluster.ward_id)
        .all()
    }

    nodes = []
    for w in wards:
        st = comp_stats.get(w.id)
        total = int(st.total or 0) if st else 0
        open_cnt = int(st.open_cnt or 0) if st else 0
        breached = int(st.breached or 0) if st else 0
        clusters = cluster_counts.get(w.id, 0)

        stress_index = round(min(98.0, (open_cnt * 1.6) + (breached * 2.5) + (clusters * 8.0)), 1)
        health_score = round(max(12.0, 100.0 - stress_index), 1)
        nodes.append(
            {
                "ward_id": w.id,
                "ward_code": w.ward_code,
                "name": w.name,
                "name_hi": w.name_hi,
                "zone": w.zone,
                "latitude": w.latitude,
                "longitude": w.longitude,
                "total_complaints": total,
                "active_backlog": open_cnt,
                "sla_breaches": breached,
                "active_clusters": clusters,
                "simulated_stress_index": stress_index,
                "simulated_infra_health": health_score,
                "status_band": "Critical Stress" if stress_index >= 65 else ("Elevated" if stress_index >= 35 else "Nominal"),
            }
        )

    return {
        "is_simulation": True,
        "badge": "SIMULATED DIGITAL TWIN (Driven by Live PostgreSQL Ward Telemetry)",
        "wards": nodes,
    }


def build_knowledge_graph(db) -> Dict[str, Any]:
    """
    [SIMULATION / GRAPH] Cross-department issue & root-cause dependency graph derived from DB co-occurrence.
    """
    depts = db.query(Department).all()
    clusters = db.query(RootCauseCluster).order_by(RootCauseCluster.complaint_count.desc()).limit(8).all()
    wards = {w.id: w for w in db.query(Ward).all()}
    dept_counts = {
        row.department_id: int(row.cnt or 0)
        for row in db.query(Complaint.department_id, func.count(Complaint.id).label("cnt"))
        .group_by(Complaint.department_id)
        .all()
    }

    nodes = []
    edges = []

    for d in depts:
        nodes.append({"id": f"dept-{d.id}", "label": d.name, "type": "department", "weight": dept_counts.get(d.id, 0)})

    for cl in clusters:
        w_name = wards[cl.ward_id].name if cl.ward_id in wards else "Citywide"
        cl_node = f"cluster-{cl.id}"
        nodes.append(
            {
                "id": cl_node,
                "label": f"{cl.category} ({w_name})",
                "type": "root_cause",
                "weight": cl.complaint_count,
                "risk": cl.recurrence_risk_label,
            }
        )
        if cl.department_id:
            edges.append({"source": cl_node, "target": f"dept-{cl.department_id}", "relation": "OWNED_BY"})

    # Cross-department physical infrastructure dependencies observed across shared wards
    cross_links = [
        ("Water Supply", "Roads & Potholes", "Pipeline leaks erode road sub-base"),
        ("Roads & Potholes", "Transport & Traffic", "Surface craters trigger peak bottlenecks"),
        ("Sanitation & Drainage", "Public Health", "Blocked drains increase vector-borne risk"),
        ("Sanitation & Drainage", "Water Supply", "Sewer overflow risks potable line contamination"),
        ("Electricity & Streetlights", "Transport & Traffic", "Dark junctions & dead signals slow commute"),
    ]
    dept_by_cat = {d.category: d for d in depts}
    for c1, c2, reason in cross_links:
        if c1 in dept_by_cat and c2 in dept_by_cat:
            edges.append(
                {
                    "source": f"dept-{dept_by_cat[c1].id}",
                    "target": f"dept-{dept_by_cat[c2].id}",
                    "relation": "CASCADES_TO",
                    "reason": reason,
                }
            )

    return {
        "is_simulation": True,
        "badge": "SIMULATED CROSS-DEPARTMENT KNOWLEDGE GRAPH",
        "nodes": nodes,
        "edges": edges,
    }


def run_what_if_simulation(db, ward_id: int | None, category: str | None, crew_boost_pct: int, budget_lakhs: int, preventive_upgrade: bool) -> Dict[str, Any]:
    """
    [SIMULATION] Parameterized projection estimating potential outcome of preventive actions.
    """
    q = db.query(Complaint)
    if ward_id:
        q = q.filter(Complaint.ward_id == ward_id)
    if category:
        q = q.filter(Complaint.category == category)
    current_count = q.count()
    open_count = q.filter(Complaint.status.notin_(_CLOSED_STATUSES)).count()

    # Heuristic impact simulation (clearly flagged as simulated)
    upgrade_factor = 0.42 if preventive_upgrade else 0.12
    crew_factor = min(0.25, crew_boost_pct * 0.004)
    budget_factor = min(0.18, budget_lakhs * 0.008)

    projected_reduction_pct = round(min(78.0, (upgrade_factor + crew_factor + budget_factor) * 100.0), 1)
    projected_post_complaints = max(0, round(current_count * (1.0 - projected_reduction_pct / 100.0)))
    sla_recovery_days = max(3, round((open_count / max(1, 4 + crew_boost_pct * 0.12))))

    return {
        "is_simulation": True,
        "badge": "WHAT-IF SIMULATION (Not a Real Prediction or Guarantee)",
        "baseline_complaints_in_scope": current_count,
        "open_backlog_in_scope": open_count,
        "parameters": {
            "ward_id": ward_id,
            "category": category or "All Categories",
            "crew_boost_pct": crew_boost_pct,
            "budget_lakhs": budget_lakhs,
            "preventive_upgrade": preventive_upgrade,
        },
        "simulated_repeat_reduction_pct": projected_reduction_pct,
        "simulated_post_window_complaints": projected_post_complaints,
        "simulated_sla_recovery_days": sla_recovery_days,
        "disclaimer": "Simulated scenario using heuristic elasticity coefficients applied to current PostgreSQL baseline counts.",
    }


def build_predictive_maintenance_and_resources(db) -> Dict[str, Any]:
    """
    [SIMULATION / RECOMMENDATION] Combines live DB clusters & department backlogs to recommend crew allocation.
    """
    clusters = (
        db.query(RootCauseCluster)
        .order_by(RootCauseCluster.recurrence_risk_score.desc(), RootCauseCluster.complaint_count.desc())
        .limit(6)
        .all()
    )
    wards = {w.id: w.name for w in db.query(Ward).all()}
    depts = db.query(Department).all()

    dept_open_rows = (
        db.query(Complaint.department_id, func.count(Complaint.id).label("cnt"))
        .filter(Complaint.status.notin_(_CLOSED_STATUSES))
        .group_by(Complaint.department_id)
        .all()
    )
    dept_open = {row.department_id: int(row.cnt or 0) for row in dept_open_rows}

    maintenance_alerts = []
    for cl in clusters:
        maintenance_alerts.append(
            {
                "cluster_code": cl.cluster_code,
                "asset_area": f"{wards.get(cl.ward_id, 'Citywide')} — {cl.category}",
                "probable_root_cause": cl.probable_root_cause,
                "complaint_volume": cl.complaint_count,
                "recurrence_risk_pct": round(cl.recurrence_risk_score * 100, 1),
                "recommended_window": "Immediate (Next 72h)" if cl.recurrence_risk_score >= 0.7 else "Scheduled (14 Days)",
            }
        )

    total_open = sum(dept_open.get(d.id, 0) for d in depts)
    allocations = []
    for d in depts:
        open_cnt = dept_open.get(d.id, 0)
        share = open_cnt / max(1, total_open)
        recommended_crews = max(2, round(share * 80))
        delta = recommended_crews - d.crew_capacity
        allocations.append(
            {
                "department_id": d.id,
                "department_name": d.name,
                "active_backlog": open_cnt,
                "current_crews": d.crew_capacity,
                "recommended_crews": recommended_crews,
                "shift_delta": delta,
            }
        )

    return {
        "is_simulation": True,
        "badge": "SIMULATED PREDICTIVE MAINTENANCE & RESOURCE ALLOCATION",
        "maintenance_alerts": maintenance_alerts,
        "resource_allocations": allocations,
    }


def answer_copilot_query(db, question: str) -> Dict[str, Any]:
    """
    Database-grounded AI Copilot: retrieves live PostgreSQL metrics, clusters, Ward 12 demo KPI,
    and matching complaints to answer administrator/officer questions factually.
    """
    q_lower = (question or "").lower()

    summary = (
        db.query(
            func.count(Complaint.id).label("total"),
            func.sum(case((Complaint.status.notin_(_CLOSED_STATUSES), 1), else_=0)).label("open_cnt"),
            func.sum(case((Complaint.sla_breached.is_(True), 1), else_=0)).label("breached"),
        )
        .one()
    )
    total_complaints = int(summary.total or 0)
    open_complaints = int(summary.open_cnt or 0)
    breached_count = int(summary.breached or 0)

    clusters = db.query(RootCauseCluster).order_by(RootCauseCluster.complaint_count.desc()).limit(5).all()
    actions = db.query(PreventiveAction).order_by(PreventiveAction.id).all()
    wards = {w.id: w for w in db.query(Ward).all()}

    facts = []
    # Check specific ward mentions
    matched_ward = None
    for w in wards.values():
        if w.name.lower() in q_lower or w.ward_code.lower() in q_lower or f"ward {w.id}" in q_lower:
            matched_ward = w
            break

    if matched_ward:
        w_stats = (
            db.query(
                func.count(Complaint.id).label("total"),
                func.sum(case((Complaint.status.notin_(_CLOSED_STATUSES), 1), else_=0)).label("open_cnt"),
            )
            .filter(Complaint.ward_id == matched_ward.id)
            .one()
        )
        facts.append(
            f"{matched_ward.name} ({matched_ward.ward_code}) has {int(w_stats.total or 0)} recorded complaints ({int(w_stats.open_cnt or 0)} currently active)."
        )

    if any(k in q_lower for k in ["prevent", "kpi", "reduction", "100", "40", "60", "water", "ward 12", "success"]):
        for a in actions:
            if a.baseline_repeat_count and a.post_repeat_count is not None:
                facts.append(
                    f"Action {a.action_code} ({a.title}): baseline={a.baseline_repeat_count}, post-action={a.post_repeat_count}, observed reduction={a.observed_reduction_pct}%."
                )

    if any(k in q_lower for k in ["root", "cluster", "cause", "repeat", "hotspot", "top", "priority"]):
        for cl in clusters[:3]:
            w_name = wards[cl.ward_id].name if cl.ward_id in wards else "Citywide"
            facts.append(
                f"Cluster {cl.cluster_code} in {w_name} ({cl.category}): {cl.complaint_count} complaints, confidence {round(cl.confidence_score*100,1)}%, recurrence risk {cl.recurrence_risk_label} ({round(cl.recurrence_risk_score*100,1)}%). Probable cause: {cl.probable_root_cause}."
            )

    if any(k in q_lower for k in ["sla", "escalat", "overdue", "breach"]):
        facts.append(f"Current SLA breaches across database: {breached_count} out of {total_complaints} total complaints.")

    # Keyword search on complaint titles/descriptions
    words = [w for w in re.findall(r"[a-zA-Z]{4,}", q_lower) if w not in {"what", "which", "where", "show", "tell", "about", "many", "complaints", "issues"}]
    cited_records = []
    if words:
        term = f"%{_escape_like(words[0])}%"
        matches = (
            db.query(Complaint)
            .filter((Complaint.title.ilike(term, escape="\\")) | (Complaint.description.ilike(term, escape="\\")))
            .order_by(Complaint.created_at.desc())
            .limit(4)
            .all()
        )
        for m in matches:
            cited_records.append(
                {
                    "tracking_code": m.tracking_code,
                    "title": m.title,
                    "status": m.status,
                    "category": m.category,
                    "ward": wards[m.ward_id].name if m.ward_id in wards else f"Ward {m.ward_id}",
                }
            )

    if not facts:
        top_cl = clusters[0] if clusters else None
        facts.append(
            f"Live database summary: {total_complaints} total complaints ({open_complaints} open, {breached_count} SLA breached), {len(clusters)} active root-cause clusters."
        )
        if top_cl:
            facts.append(f"Largest cluster: {top_cl.title} ({top_cl.complaint_count} complaints) — {top_cl.probable_root_cause}.")

    answer = " ".join(facts)
    return {
        "answer": answer,
        "grounded_in_db": True,
        "db_snapshot": {
            "total_complaints": total_complaints,
            "open_complaints": open_complaints,
            "sla_breached": breached_count,
        },
        "cited_records": cited_records,
        "note": "Grounded in live PostgreSQL records (synthetic CPGRAMS-style dataset + live submissions).",
    }
