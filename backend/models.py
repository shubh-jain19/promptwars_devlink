from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (
    String,
    Integer,
    Float,
    Boolean,
    Text,
    DateTime,
    ForeignKey,
    JSON,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    head_title: Mapped[str] = mapped_column(String(120), default="Department Nodal Officer")
    sla_hours_default: Mapped[int] = mapped_column(Integer, default=48)
    crew_capacity: Mapped[int] = mapped_column(Integer, default=12)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    users = relationship("User", back_populates="department")
    complaints = relationship("Complaint", back_populates="department")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="citizen")  # citizen, department, admin
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    department = relationship("Department", back_populates="users")


class Ward(Base):
    __tablename__ = "wards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ward_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[str] = mapped_column(String(160), nullable=False)
    zone: Mapped[str] = mapped_column(String(64), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    population: Mapped[int] = mapped_column(Integer, default=45000)
    infrastructure_notes: Mapped[str] = mapped_column(Text, default="")


class RootCauseCluster(Base):
    __tablename__ = "root_cause_clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cluster_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    ward_id: Mapped[Optional[int]] = mapped_column(ForeignKey("wards.id"), nullable=True)
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"), nullable=True)
    probable_root_cause: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.75)
    complaint_count: Mapped[int] = mapped_column(Integer, default=0)
    recurrence_risk_score: Mapped[float] = mapped_column(Float, default=0.5)
    recurrence_risk_label: Mapped[str] = mapped_column(String(24), default="Medium")
    model_version: Mapped[str] = mapped_column(String(64), default="MiniLM-L6-v2+Agglomerative+RF-v1")
    status: Mapped[str] = mapped_column(String(40), default="Detected")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    ward = relationship("Ward")
    department = relationship("Department")
    complaints = relationship("Complaint", back_populates="cluster")
    preventive_actions = relationship("PreventiveAction", back_populates="cluster")


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tracking_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en")

    citizen_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    is_anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    reporter_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    ward_id: Mapped[int] = mapped_column(ForeignKey("wards.id"), nullable=False, index=True)
    location_text: Mapped[str] = mapped_column(String(240), default="")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)

    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    ai_predicted_category: Mapped[str] = mapped_column(String(80), nullable=False)
    ai_category_confidence: Mapped[float] = mapped_column(Float, default=0.8)
    ai_priority: Mapped[str] = mapped_column(String(24), default="Medium", index=True)
    ai_priority_score: Mapped[float] = mapped_column(Float, default=0.5)
    nlp_keywords_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False, index=True)
    assigned_to_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)

    status: Mapped[str] = mapped_column(String(32), default="Submitted", index=True)
    severity: Mapped[int] = mapped_column(Integer, default=3)

    is_repeat_cluster_member: Mapped[bool] = mapped_column(Boolean, default=False)
    cluster_id: Mapped[Optional[int]] = mapped_column(ForeignKey("root_cause_clusters.id"), nullable=True, index=True)
    duplicate_of_id: Mapped[Optional[int]] = mapped_column(ForeignKey("complaints.id"), nullable=True)
    duplicate_similarity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    embedding_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    attachment_path: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    attachment_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    image_analysis_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    sla_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    escalated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False)

    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolution_evidence_path: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    citizen_verified: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    reopen_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reopened_count: Mapped[int] = mapped_column(Integer, default=0)

    community_confirmations_count: Mapped[int] = mapped_column(Integer, default=0)
    anomaly_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    ward = relationship("Ward")
    department = relationship("Department", back_populates="complaints")
    cluster = relationship("RootCauseCluster", back_populates="complaints")
    feedbacks = relationship("ComplaintFeedback", back_populates="complaint")


Index("ix_complaints_cat_ward_created", Complaint.category, Complaint.ward_id, Complaint.created_at)
Index("ix_complaints_status_sla", Complaint.status, Complaint.sla_deadline)


class CommunityConfirmation(Base):
    __tablename__ = "community_confirmations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), nullable=False, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    session_token: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str] = mapped_column(String(240), default="Confirmed issue in neighborhood")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ComplaintFeedback(Base):
    __tablename__ = "complaint_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), nullable=False, index=True)
    citizen_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="")
    sentiment_label: Mapped[str] = mapped_column(String(24), default="Neutral")
    sentiment_score: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint = relationship("Complaint", back_populates="feedbacks")


class PreventiveAction(Base):
    __tablename__ = "preventive_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    action_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    cluster_id: Mapped[Optional[int]] = mapped_column(ForeignKey("root_cause_clusters.id"), nullable=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), nullable=False)
    ward_id: Mapped[Optional[int]] = mapped_column(ForeignKey("wards.id"), nullable=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False)

    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), default="Infrastructure Upgrade")
    estimated_cost_inr: Mapped[int] = mapped_column(Integer, default=250000)

    status: Mapped[str] = mapped_column(String(32), default="Proposed")  # Proposed, Approved, In Progress, Completed, Rejected
    proposed_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    baseline_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    baseline_end: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    post_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    post_end: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    baseline_repeat_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    post_repeat_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    observed_reduction_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    cluster = relationship("RootCauseCluster", back_populates="preventive_actions")
    department = relationship("Department")
    ward = relationship("Ward")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(32), default="system")
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="127.0.0.1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    role_target: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    complaint_id: Mapped[Optional[int]] = mapped_column(ForeignKey("complaints.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(String(24), default="info")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
