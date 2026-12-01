from datetime import datetime, timezone
from models import Complaint, Notification, AuditLog


def run_sla_escalation_check(db) -> dict:
    """
    Monitors active complaints against sla_deadline, flags breaches, escalates overdue items,
    and writes traceable escalation notifications + audit log records.
    """
    now = datetime.now(timezone.utc)
    active_statuses = {"Submitted", "Assigned", "In Progress", "Reopened", "Escalated"}
    candidates = (
        db.query(Complaint)
        .filter(Complaint.status.in_(active_statuses), Complaint.sla_deadline < now)
        .all()
    )

    newly_breached = 0
    escalated_l2 = 0

    for c in candidates:
        deadline = c.sla_deadline
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        overdue_hours = (now - deadline).total_seconds() / 3600.0
        target_level = 2 if overdue_hours >= 24.0 else 1

        changed = False
        if not c.sla_breached:
            c.sla_breached = True
            newly_breached += 1
            changed = True

        if c.escalation_level < target_level:
            c.escalation_level = target_level
            c.escalated_at = now
            if c.status not in {"Escalated"}:
                c.status = "Escalated"
            if target_level == 2:
                escalated_l2 += 1
            changed = True

            db.add(
                Notification(
                    role_target="department",
                    complaint_id=c.id,
                    title=f"SLA Escalation L{target_level}: {c.tracking_code}",
                    message=f"{c.category} complaint overdue by {round(overdue_hours, 1)}h. Priority: {c.ai_priority}.",
                    level="escalation",
                )
            )
            db.add(
                AuditLog(
                    actor_role="sla_engine",
                    action=f"SLA_ESCALATION_L{target_level}",
                    entity_type="complaint",
                    entity_id=c.tracking_code,
                    details_json={"overdue_hours": round(overdue_hours, 1), "priority": c.ai_priority},
                )
            )
        if changed:
            c.updated_at = now

    db.commit()
    return {
        "checked_overdue": len(candidates),
        "newly_breached": newly_breached,
        "escalated_level_2": escalated_l2,
        "checked_at": now.isoformat(),
    }
