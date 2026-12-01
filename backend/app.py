import os
import time
import uuid
import hashlib
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, request, jsonify, send_from_directory, g
from flask_cors import CORS
from sqlalchemy import func, desc, case
from werkzeug.exceptions import HTTPException

from config import Config
from database import SessionLocal, init_db, engine
from models import (
    Department,
    User,
    Ward,
    Complaint,
    RootCauseCluster,
    PreventiveAction,
    CommunityConfirmation,
    ComplaintFeedback,
    AuditLog,
    Notification,
)
from auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user_optional,
    require_auth,
    log_audit,
)
from validators import (
    SUPPORTED_LANGUAGES,
    ValidationError,
    require_str,
    optional_str,
    parse_int,
    validate_email,
    validate_phone,
    validate_coordinates,
    validate_upload_content,
    safe_resolve_child,
)
from ai.classifier import classifier_service, CATEGORIES
from ai.semantic import encode_text, find_similar_complaints
from ai.clustering import discover_clusters_from_complaints
from ai.predictor import recurrence_predictor, ensure_utc
from ai.vision import analyze_uploaded_image
from ai.sentiment import analyze_feedback_sentiment
from ai.innovation import (
    build_digital_twin_state,
    build_knowledge_graph,
    run_what_if_simulation,
    build_predictive_maintenance_and_resources,
    answer_copilot_query,
)
from sla_engine import run_sla_escalation_check

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = Config.MAX_CONTENT_LENGTH
app.config["TESTING"] = Config.TESTING
CORS(
    app,
    resources={
        r"/api/*": {
            "origins": Config.CORS_ORIGINS,
            "methods": ["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
            "allow_headers": ["Content-Type", "Authorization"],
        }
    },
)

Path(Config.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
Path(Config.AI_CACHE_DIR).mkdir(parents=True, exist_ok=True)

_CLOSED_STATUSES = ("Resolved", "Verified Closed")
_ALLOWED_COMPLAINT_STATUSES = {"Submitted", "Assigned", "In Progress", "Resolved", "Escalated"}
_ACTION_TRANSITIONS = {
    "Proposed": {"Approved", "Rejected"},
    "Approved": {"In Progress", "Completed"},
    "In Progress": {"Completed"},
    "Completed": set(),
    "Rejected": set(),
}

# Lightweight in-memory failed login throttling (per IP + email over 5 min window)
_LOGIN_FAILURES: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_LOGIN_WINDOW_SEC = 300.0
_LOGIN_MAX_FAILURES = 15


@contextmanager
def _db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _is_login_throttled(ip: str, email: str) -> bool:
    if app.config.get("TESTING"):
        return False
    now_ts = time.monotonic()
    q = _LOGIN_FAILURES[(ip, email)]
    while q and now_ts - q[0] > _LOGIN_WINDOW_SEC:
        q.popleft()
    return len(q) >= _LOGIN_MAX_FAILURES


def _record_login_failure(ip: str, email: str) -> None:
    if app.config.get("TESTING"):
        return
    now_ts = time.monotonic()
    q = _LOGIN_FAILURES[(ip, email)]
    q.append(now_ts)
    while q and now_ts - q[0] > _LOGIN_WINDOW_SEC:
        q.popleft()


def _clear_login_failures(ip: str, email: str) -> None:
    _LOGIN_FAILURES.pop((ip, email), None)


@app.after_request
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), microphone=(self)")
    if request.path.startswith("/api/auth/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.errorhandler(ValidationError)
def handle_validation_error(err: ValidationError):
    return jsonify({"error": err.message}), err.status_code


@app.errorhandler(413)
def payload_too_large(_err):
    return jsonify({"error": "Uploaded file exceeds 10 MB limit"}), 413


@app.errorhandler(404)
def handle_not_found(err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Endpoint or resource not found"}), 404
    return err


@app.errorhandler(405)
def handle_method_not_allowed(err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Method not allowed"}), 405
    return err


@app.errorhandler(Exception)
def handle_unexpected_error(err):
    if isinstance(err, HTTPException):
        if request.path.startswith("/api/"):
            return jsonify({"error": err.description}), err.code
        return err
    app.logger.exception("Unhandled server exception")
    return jsonify({"error": "Internal server error"}), 500


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise ValidationError("Request JSON payload must be an object")
    return body


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _save_upload(file_storage) -> tuple[str | None, str | None, dict | None]:
    if not file_storage or not file_storage.filename:
        return None, None, None
    orig, ext = validate_upload_content(file_storage, Config.ALLOWED_EXTENSIONS)
    unique_name = f"{uuid.uuid4().hex}_{orig}"
    upload_root = Path(Config.UPLOAD_DIR)
    upload_root.mkdir(parents=True, exist_ok=True)
    dest = upload_root / unique_name
    file_storage.save(str(dest))
    analysis = None
    if ext in {"png", "jpg", "jpeg", "webp"}:
        analysis = analyze_uploaded_image(str(dest))
    return unique_name, ext, analysis


def _serialize_user(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "department_id": u.department_id,
        "preferred_language": u.preferred_language,
    }


def _get_ward_dept_maps(db) -> tuple[dict[int, Ward], dict[int, Department]]:
    ward_map = {w.id: w for w in db.query(Ward).all()}
    dept_map = {d.id: d for d in db.query(Department).all()}
    return ward_map, dept_map


def _get_embedding_candidates(db, limit: int = 350) -> list[dict]:
    recent = (
        db.query(
            Complaint.id,
            Complaint.tracking_code,
            Complaint.title,
            Complaint.category,
            Complaint.ward_id,
            Complaint.status,
            Complaint.embedding_json,
            Complaint.created_at,
        )
        .filter(Complaint.embedding_json.isnot(None))
        .order_by(Complaint.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "tracking_code": r.tracking_code,
            "title": r.title,
            "category": r.category,
            "ward_id": r.ward_id,
            "status": r.status,
            "embedding_json": r.embedding_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in recent
    ]


def _serialize_complaint(c: Complaint, ward_map: dict, dept_map: dict, include_embedding: bool = False) -> dict:
    w = ward_map.get(c.ward_id)
    d = dept_map.get(c.department_id)
    now = datetime.now(timezone.utc)
    deadline = ensure_utc(c.sla_deadline)
    remaining_hours = round((deadline - now).total_seconds() / 3600.0, 1)

    data = {
        "id": c.id,
        "tracking_code": c.tracking_code,
        "title": c.title,
        "description": c.description,
        "language": c.language,
        "is_anonymous": c.is_anonymous,
        "citizen_id": None if c.is_anonymous else c.citizen_id,
        "ward_id": c.ward_id,
        "ward_name": w.name if w else f"Ward {c.ward_id}",
        "ward_name_hi": w.name_hi if w else "",
        "ward_code": w.ward_code if w else "",
        "location_text": c.location_text,
        "latitude": c.latitude,
        "longitude": c.longitude,
        "category": c.category,
        "ai_predicted_category": c.ai_predicted_category,
        "ai_category_confidence": c.ai_category_confidence,
        "ai_priority": c.ai_priority,
        "ai_priority_score": c.ai_priority_score,
        "nlp_keywords": c.nlp_keywords_json or [],
        "department_id": c.department_id,
        "department_name": d.name if d else "",
        "department_name_hi": d.name_hi if d else "",
        "status": c.status,
        "severity": c.severity,
        "is_repeat_cluster_member": c.is_repeat_cluster_member,
        "cluster_id": c.cluster_id,
        "duplicate_of_id": c.duplicate_of_id,
        "duplicate_similarity": c.duplicate_similarity,
        "attachment_url": f"/api/uploads/{c.attachment_path}" if c.attachment_path else None,
        "attachment_type": c.attachment_type,
        "image_analysis": c.image_analysis_json,
        "sla_deadline": c.sla_deadline.isoformat(),
        "sla_remaining_hours": remaining_hours,
        "sla_breached": c.sla_breached,
        "escalation_level": c.escalation_level,
        "escalated_at": c.escalated_at.isoformat() if c.escalated_at else None,
        "resolution_notes": c.resolution_notes,
        "resolution_evidence_url": f"/api/uploads/{c.resolution_evidence_path}" if c.resolution_evidence_path else None,
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "citizen_verified": c.citizen_verified,
        "reopen_reason": c.reopen_reason,
        "reopened_count": c.reopened_count,
        "community_confirmations_count": c.community_confirmations_count,
        "anomaly_flag": c.anomaly_flag,
        "anomaly_reason": c.anomaly_reason,
        "is_synthetic": c.is_synthetic,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }
    if include_embedding:
        data["embedding_json"] = c.embedding_json
    return data


@app.route("/api/health", methods=["GET"])
def health():
    with _db_session() as db:
        try:
            cnt = db.query(func.count(Complaint.id)).scalar() or 0
            return jsonify({"status": "ok", "database": engine.dialect.name, "complaints_count": cnt})
        except Exception:
            app.logger.exception("Health check database query failed")
            return jsonify({"status": "error", "detail": "Database connection unavailable"}), 500


@app.route("/api/uploads/<path:filename>", methods=["GET"])
def serve_upload(filename):
    upload_root = Path(Config.UPLOAD_DIR)
    resolved = safe_resolve_child(upload_root, filename)
    if not resolved or not resolved.is_file():
        return jsonify({"error": "File not found"}), 404
    rel = str(resolved.relative_to(upload_root.resolve())).replace("\\", "/")
    return send_from_directory(upload_root.resolve(), rel)


# ---------------- AUTH ----------------
@app.route("/api/auth/register", methods=["POST"])
def register():
    data = _json_body()
    email = validate_email(data.get("email"))
    password = require_str(data.get("password"), "password", min_len=6, max_len=128, strip=False)
    full_name = require_str(data.get("full_name"), "full_name", min_len=2, max_len=120)
    phone = validate_phone(data.get("phone"))
    lang = optional_str(data.get("preferred_language"), "preferred_language", max_len=16, default="en") or "en"
    if lang not in SUPPORTED_LANGUAGES:
        raise ValidationError(f"Unsupported language. Allowed: {', '.join(sorted(SUPPORTED_LANGUAGES))}")

    with _db_session() as db:
        if db.query(User).filter(User.email == email).first():
            return jsonify({"error": "Email already registered"}), 409
        user = User(
            email=email,
            phone=phone,
            full_name=full_name,
            role="citizen",
            password_hash=hash_password(password),
            preferred_language=lang,
        )
        db.add(user)
        db.flush()
        log_audit(db, "USER_REGISTERED", "user", str(user.id), {"email": email}, user=user)
        db.commit()
        token = create_access_token(user)
        return jsonify({"access_token": token, "user": _serialize_user(user)}), 201


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = _json_body()
    email = validate_email(data.get("email"))
    password = require_str(data.get("password"), "password", min_len=1, max_len=128, strip=False)
    client_ip = request.remote_addr or "127.0.0.1"

    if _is_login_throttled(client_ip, email):
        return jsonify({"error": "Too many failed login attempts. Please try again later."}), 429

    with _db_session() as db:
        user = db.query(User).filter(User.email == email).first()
        if not user or not verify_password(password, user.password_hash):
            _record_login_failure(client_ip, email)
            return jsonify({"error": "Invalid credentials"}), 401
        if not user.is_active:
            return jsonify({"error": "Account deactivated"}), 403
        _clear_login_failures(client_ip, email)
        token = create_access_token(user)
        log_audit(db, "USER_LOGIN", "user", str(user.id), {"role": user.role}, user=user)
        db.commit()
        return jsonify({"access_token": token, "user": _serialize_user(user)})


@app.route("/api/auth/me", methods=["GET"])
@require_auth()
def auth_me():
    return jsonify(_serialize_user(g.current_user))


# ---------------- META ----------------
@app.route("/api/meta", methods=["GET"])
def get_meta():
    with _db_session() as db:
        wards = db.query(Ward).order_by(Ward.id).all()
        depts = db.query(Department).order_by(Department.id).all()
        return jsonify(
            {
                "categories": CATEGORIES,
                "wards": [
                    {
                        "id": w.id,
                        "ward_code": w.ward_code,
                        "name": w.name,
                        "name_hi": w.name_hi,
                        "zone": w.zone,
                        "latitude": w.latitude,
                        "longitude": w.longitude,
                        "population": w.population,
                        "infrastructure_notes": w.infrastructure_notes,
                    }
                    for w in wards
                ],
                "departments": [
                    {
                        "id": d.id,
                        "code": d.code,
                        "name": d.name,
                        "name_hi": d.name_hi,
                        "category": d.category,
                        "head_title": d.head_title,
                        "sla_hours_default": d.sla_hours_default,
                        "crew_capacity": d.crew_capacity,
                    }
                    for d in depts
                ],
                "data_disclosure": "Seeded records are a synthetic CPGRAMS-style dataset for demonstration and do not represent official government statistics.",
            }
        )


# ---------------- LIVE AI PREVIEW (CLASSIFY + SEMANTIC DUPLICATE) ----------------
@app.route("/api/ai/preview", methods=["POST"])
def ai_preview():
    data = _json_body()
    title = optional_str(data.get("title"), "title", max_len=240)
    description = optional_str(data.get("description"), "description", max_len=5000)
    ward_id = parse_int(data.get("ward_id"), "ward_id", min_val=1)
    if not title and not description:
        raise ValidationError("Provide title or description for AI preview")

    cls_res = classifier_service.predict(title, description)

    with _db_session() as db:
        candidates = _get_embedding_candidates(db, limit=350)
        dup_res = find_similar_complaints(
            f"{title}. {description}",
            candidates,
            threshold=0.68,
            top_k=5,
            ward_id=ward_id,
        )
        return jsonify({"classification": cls_res, "duplicate_detection": dup_res})


# ---------------- COMPLAINTS ----------------
@app.route("/api/complaints", methods=["GET"])
def list_complaints():
    with _db_session() as db:
        user = get_current_user_optional(db)
        q = db.query(Complaint)

        status = request.args.get("status")
        category = request.args.get("category")
        ward_id = request.args.get("ward_id")
        department_id = request.args.get("department_id")
        cluster_id = request.args.get("cluster_id")
        priority = request.args.get("priority")
        search = optional_str(request.args.get("search"), "search", max_len=120)
        mine = request.args.get("mine") == "true"
        limit = parse_int(request.args.get("limit"), "limit", min_val=1, max_val=200, default=60)
        offset = parse_int(request.args.get("offset"), "offset", min_val=0, default=0)

        if mine:
            if not user:
                return jsonify({"error": "Authentication required for personal complaints"}), 401
            q = q.filter(Complaint.citizen_id == user.id)
        if status and status != "All":
            q = q.filter(Complaint.status == status)
        if category and category != "All":
            q = q.filter(Complaint.category == category)
        if ward_id and ward_id != "All":
            q = q.filter(Complaint.ward_id == parse_int(ward_id, "ward_id", min_val=1))
        if department_id and department_id != "All":
            q = q.filter(Complaint.department_id == parse_int(department_id, "department_id", min_val=1))
        if cluster_id:
            q = q.filter(Complaint.cluster_id == parse_int(cluster_id, "cluster_id", min_val=1))
        if priority and priority != "All":
            q = q.filter(Complaint.ai_priority == priority)
        if search:
            like = f"%{_escape_like(search)}%"
            q = q.filter(
                (Complaint.tracking_code.ilike(like, escape="\\"))
                | (Complaint.title.ilike(like, escape="\\"))
                | (Complaint.description.ilike(like, escape="\\"))
                | (Complaint.location_text.ilike(like, escape="\\"))
            )

        total = q.count()
        items = q.order_by(Complaint.created_at.desc()).offset(offset).limit(limit).all()

        ward_map, dept_map = _get_ward_dept_maps(db)

        return jsonify(
            {
                "total": total,
                "items": [_serialize_complaint(c, ward_map, dept_map) for c in items],
            }
        )


@app.route("/api/complaints/<ident>", methods=["GET"])
def get_complaint(ident):
    if len(ident) > 64:
        raise ValidationError("Invalid complaint identifier")
    with _db_session() as db:
        if ident.isdigit():
            c = db.get(Complaint, int(ident))
        else:
            c = db.query(Complaint).filter(Complaint.tracking_code == ident.upper()).first()
        if not c:
            return jsonify({"error": "Complaint not found"}), 404

        ward_map, dept_map = _get_ward_dept_maps(db)
        payload = _serialize_complaint(c, ward_map, dept_map)
        payload["feedbacks"] = [
            {
                "id": f.id,
                "rating": f.rating,
                "comment": f.comment,
                "sentiment_label": f.sentiment_label,
                "sentiment_score": f.sentiment_score,
                "created_at": f.created_at.isoformat(),
            }
            for f in c.feedbacks
        ]
        if c.cluster_id:
            cl = db.get(RootCauseCluster, c.cluster_id)
            if cl:
                payload["cluster"] = {
                    "id": cl.id,
                    "cluster_code": cl.cluster_code,
                    "title": cl.title,
                    "probable_root_cause": cl.probable_root_cause,
                    "confidence_score": cl.confidence_score,
                    "complaint_count": cl.complaint_count,
                }
        return jsonify(payload)


def _extract_complaint_fields():
    if request.content_type and "multipart/form-data" in request.content_type:
        src = request.form
        is_anon_raw = src.get("is_anonymous", "false")
        is_anonymous = str(is_anon_raw).lower() == "true"
        upload_file = request.files.get("attachment")
    else:
        src = _json_body()
        is_anon_raw = src.get("is_anonymous", False)
        if not isinstance(is_anon_raw, bool):
            is_anonymous = str(is_anon_raw).lower() == "true"
        else:
            is_anonymous = is_anon_raw
        upload_file = None

    title = require_str(src.get("title"), "title", min_len=4, max_len=240)
    description = require_str(src.get("description"), "description", min_len=8, max_len=5000)
    ward_id = parse_int(src.get("ward_id"), "ward_id", min_val=1, default=1)
    location_text = optional_str(src.get("location_text"), "location_text", max_len=240)
    language = optional_str(src.get("language"), "language", max_len=16, default="en") or "en"
    if language not in SUPPORTED_LANGUAGES:
        raise ValidationError(f"Unsupported language. Allowed: {', '.join(sorted(SUPPORTED_LANGUAGES))}")
    user_category = optional_str(src.get("category"), "category", max_len=80)
    if user_category and user_category not in CATEGORIES:
        raise ValidationError("Invalid complaint category selected")

    return {
        "title": title,
        "description": description,
        "ward_id": ward_id,
        "location_text": location_text,
        "language": language,
        "is_anonymous": is_anonymous,
        "user_category": user_category,
        "lat_raw": src.get("latitude"),
        "lng_raw": src.get("longitude"),
        "upload_file": upload_file,
    }


@app.route("/api/complaints", methods=["POST"])
def create_complaint():
    fields = _extract_complaint_fields()

    with _db_session() as db:
        user = get_current_user_optional(db)
        ward = db.get(Ward, fields["ward_id"])
        if not ward:
            return jsonify({"error": "Invalid ward selected"}), 400

        latitude, longitude = validate_coordinates(
            fields["lat_raw"], fields["lng_raw"], ward.latitude, ward.longitude
        )

        attachment_path = None
        attachment_type = None
        image_analysis = None
        if fields["upload_file"] and fields["upload_file"].filename:
            attachment_path, attachment_type, image_analysis = _save_upload(fields["upload_file"])

        # 1. Real AI Classification & Priority
        cls_res = classifier_service.predict(fields["title"], fields["description"])
        final_category = fields["user_category"] or cls_res["category"]
        dept = db.query(Department).filter(Department.category == final_category).first()
        if not dept:
            dept = db.query(Department).first()

        # 2. Real SentenceTransformer Embedding & Semantic Duplicate Detection
        full_text = f"{fields['title']}. {fields['description']}"
        emb = encode_text(full_text)
        candidates = _get_embedding_candidates(db, limit=350)
        dup_res = find_similar_complaints(full_text, candidates, threshold=0.72, top_k=3, ward_id=ward.id)
        top_match = dup_res["matches"][0] if dup_res["matches"] else None

        # 3. Non-accusatory anomaly check (velocity / near-duplicate phrasing without rejecting citizen)
        reporter_seed = f"user:{user.id}" if (user and not fields["is_anonymous"]) else f"ip:{request.remote_addr}"
        reporter_hash = hashlib.sha256(reporter_seed.encode()).hexdigest()[:16]
        ten_mins_ago = datetime.now(timezone.utc) - timedelta(minutes=10)
        burst_count = (
            db.query(func.count(Complaint.id))
            .filter(Complaint.reporter_hash == reporter_hash, Complaint.created_at >= ten_mins_ago)
            .scalar()
            or 0
        )
        anomaly_flag = False
        anomaly_reason = None
        if burst_count >= 4 or (top_match and top_match["similarity"] >= 0.94):
            anomaly_flag = True
            anomaly_reason = (
                "High submission velocity or near-identical phrasing detected — flagged for neutral human review (submission accepted)."
            )

        # 4. Link to matching active cluster in same ward + category if exists
        matching_cluster = (
            db.query(RootCauseCluster)
            .filter(RootCauseCluster.ward_id == ward.id, RootCauseCluster.category == final_category)
            .order_by(RootCauseCluster.complaint_count.desc())
            .first()
        )

        now = datetime.now(timezone.utc)
        sla_hours = dept.sla_hours_default
        if cls_res["priority"] == "Critical":
            sla_hours = max(12, sla_hours // 2)

        sev_map = {"Critical": 5, "High": 4, "Medium": 3, "Low": 2}
        comp = Complaint(
            tracking_code=f"TMP-{uuid.uuid4().hex[:12]}",
            title=fields["title"],
            description=fields["description"],
            language=fields["language"],
            citizen_id=None if fields["is_anonymous"] else (user.id if user else None),
            is_anonymous=fields["is_anonymous"],
            reporter_hash=reporter_hash,
            ward_id=ward.id,
            location_text=fields["location_text"] or ward.name,
            latitude=latitude,
            longitude=longitude,
            category=final_category,
            ai_predicted_category=cls_res["category"],
            ai_category_confidence=cls_res["category_confidence"],
            ai_priority=cls_res["priority"],
            ai_priority_score=cls_res["priority_score"],
            nlp_keywords_json=cls_res["keywords"],
            department_id=dept.id,
            status="Assigned",
            severity=sev_map.get(cls_res["priority"], 3),
            is_repeat_cluster_member=bool(matching_cluster),
            cluster_id=matching_cluster.id if matching_cluster else None,
            duplicate_of_id=top_match["id"] if (top_match and top_match["similarity"] >= 0.78) else None,
            duplicate_similarity=top_match["similarity"] if top_match else None,
            embedding_json=emb,
            attachment_path=attachment_path,
            attachment_type=attachment_type,
            image_analysis_json=image_analysis,
            sla_deadline=now + timedelta(hours=sla_hours),
            anomaly_flag=anomaly_flag,
            anomaly_reason=anomaly_reason,
            is_synthetic=False,
        )
        db.add(comp)
        db.flush()
        tracking_code = f"CPG-2026-{comp.id:04d}"
        comp.tracking_code = tracking_code

        if matching_cluster:
            matching_cluster.complaint_count += 1
            matching_cluster.updated_at = now

        db.add(
            Notification(
                role_target="department",
                complaint_id=comp.id,
                title=f"New {cls_res['priority']} Grievance: {tracking_code}",
                message=f"{final_category} in {ward.name}: {fields['title']}",
                level="warning" if cls_res["priority"] in {"Critical", "High"} else "info",
            )
        )
        log_audit(
            db,
            "COMPLAINT_CREATED",
            "complaint",
            tracking_code,
            {
                "category": final_category,
                "ai_priority": cls_res["priority"],
                "is_anonymous": fields["is_anonymous"],
                "anomaly_flag": anomaly_flag,
            },
            user=user,
        )
        db.commit()

        ward_map = {ward.id: ward}
        dept_map = {dept.id: dept}
        return jsonify(
            {
                "complaint": _serialize_complaint(comp, ward_map, dept_map),
                "ai_classification": cls_res,
                "duplicate_detection": dup_res,
            }
        ), 201


@app.route("/api/complaints/<int:cid>/status", methods=["PATCH"])
@require_auth(["department", "admin"])
def update_complaint_status(cid):
    db = g.db
    user = g.current_user
    c = db.get(Complaint, cid)
    if not c:
        return jsonify({"error": "Complaint not found"}), 404

    if user.role == "department" and user.department_id and c.department_id != user.department_id:
        return jsonify({"error": "Cannot modify complaints assigned to another department"}), 403

    if request.content_type and "multipart/form-data" in request.content_type:
        new_status = request.form.get("status")
        resolution_notes = optional_str(request.form.get("resolution_notes"), "resolution_notes", max_len=2000)
        ev_file = request.files.get("evidence")
    else:
        body = _json_body()
        new_status = body.get("status")
        resolution_notes = optional_str(body.get("resolution_notes"), "resolution_notes", max_len=2000)
        ev_file = None

    if new_status not in _ALLOWED_COMPLAINT_STATUSES:
        return jsonify(
            {"error": f"Invalid status. Allowed: {', '.join(sorted(_ALLOWED_COMPLAINT_STATUSES))}"}
        ), 400

    if ev_file and ev_file.filename:
        ev_path, _, _ = _save_upload(ev_file)
        c.resolution_evidence_path = ev_path

    now = datetime.now(timezone.utc)
    c.status = new_status
    if resolution_notes:
        c.resolution_notes = resolution_notes
    if new_status == "Resolved":
        c.resolved_at = now
        if c.citizen_id:
            db.add(
                Notification(
                    user_id=c.citizen_id,
                    role_target="citizen",
                    complaint_id=c.id,
                    title=f"Complaint Resolved: {c.tracking_code}",
                    message="Department uploaded resolution details. Please verify and close or reopen if unresolved.",
                    level="success",
                )
            )
    c.updated_at = now

    log_audit(
        db,
        "COMPLAINT_STATUS_UPDATED",
        "complaint",
        c.tracking_code,
        {"status": new_status, "has_evidence": bool(c.resolution_evidence_path)},
        user=user,
    )
    db.commit()

    ward_map, dept_map = _get_ward_dept_maps(db)
    return jsonify(_serialize_complaint(c, ward_map, dept_map))


@app.route("/api/complaints/<int:cid>/confirm", methods=["POST"])
def confirm_community_issue(cid):
    with _db_session() as db:
        user = get_current_user_optional(db)
        c = db.get(Complaint, cid)
        if not c:
            return jsonify({"error": "Complaint not found"}), 404
        body = _json_body()
        if user:
            token = f"user-{user.id}"
        else:
            raw_token = optional_str(body.get("session_token"), "session_token", max_len=64)
            token = raw_token or f"anon-{request.remote_addr or 'unknown'}"[:64]
        note = (
            optional_str(
                body.get("note"),
                "note",
                max_len=240,
                default="Confirmed issue affects nearby residents",
            )
            or "Confirmed issue affects nearby residents"
        )

        existing = (
            db.query(CommunityConfirmation)
            .filter(CommunityConfirmation.complaint_id == cid, CommunityConfirmation.session_token == token)
            .first()
        )
        if existing:
            return jsonify(
                {
                    "message": "Already confirmed by this citizen/session",
                    "community_confirmations_count": c.community_confirmations_count,
                }
            )

        db.add(
            CommunityConfirmation(
                complaint_id=cid,
                user_id=user.id if user else None,
                session_token=token,
                note=note,
            )
        )
        c.community_confirmations_count += 1
        log_audit(
            db,
            "COMMUNITY_CONFIRMATION",
            "complaint",
            c.tracking_code,
            {"count": c.community_confirmations_count},
            user=user,
        )
        db.commit()
        return jsonify({"community_confirmations_count": c.community_confirmations_count})


@app.route("/api/complaints/<int:cid>/verify", methods=["POST"])
@require_auth(["citizen", "admin"])
def verify_or_reopen_complaint(cid):
    db = g.db
    user = g.current_user
    c = db.get(Complaint, cid)
    if not c:
        return jsonify({"error": "Complaint not found"}), 404

    if user.role == "citizen" and c.citizen_id != user.id:
        return jsonify({"error": "Forbidden: you can only verify or reopen your own complaints"}), 403

    body = _json_body()
    verified = body.get("verified")
    if not isinstance(verified, bool):
        raise ValidationError("verified must be a boolean (true or false)")

    reason = optional_str(body.get("reopen_reason"), "reopen_reason", max_len=1000)

    now = datetime.now(timezone.utc)
    if verified:
        if c.status != "Resolved":
            return jsonify({"error": "Only complaints in Resolved status can be verified closed"}), 400
        c.citizen_verified = True
        c.status = "Verified Closed"
        action_name = "CITIZEN_VERIFIED_CLOSED"
    else:
        if c.status not in {"Resolved", "Verified Closed"}:
            return jsonify({"error": "Only resolved or closed complaints can be reopened"}), 400
        if len(reason) < 3:
            return jsonify({"error": "Please provide a reason for reopening the complaint (min 3 chars)"}), 400
        c.citizen_verified = False
        c.status = "Reopened"
        c.reopen_reason = reason
        c.reopened_count += 1
        c.sla_deadline = now + timedelta(hours=24)
        c.sla_breached = False
        action_name = "CITIZEN_REOPENED_COMPLAINT"
        db.add(
            Notification(
                role_target="department",
                complaint_id=c.id,
                title=f"Complaint Reopened: {c.tracking_code}",
                message=f"Citizen rejected closure: {reason}",
                level="warning",
            )
        )

    c.updated_at = now
    log_audit(db, action_name, "complaint", c.tracking_code, {"reason": reason}, user=user)
    db.commit()

    ward_map, dept_map = _get_ward_dept_maps(db)
    return jsonify(_serialize_complaint(c, ward_map, dept_map))


@app.route("/api/complaints/<int:cid>/feedback", methods=["POST"])
def submit_feedback(cid):
    with _db_session() as db:
        user = get_current_user_optional(db)
        c = db.get(Complaint, cid)
        if not c:
            return jsonify({"error": "Complaint not found"}), 404
        body = _json_body()
        rating = parse_int(body.get("rating"), "rating", min_val=1, max_val=5, default=5)
        comment = optional_str(body.get("comment"), "comment", max_len=2000)

        sent = analyze_feedback_sentiment(comment, rating)
        fb = ComplaintFeedback(
            complaint_id=c.id,
            citizen_id=user.id if user else None,
            rating=rating,
            comment=comment,
            sentiment_label=sent["sentiment_label"],
            sentiment_score=sent["sentiment_score"],
        )
        db.add(fb)
        log_audit(db, "FEEDBACK_SUBMITTED", "complaint", c.tracking_code, sent, user=user)
        db.commit()
        return jsonify(
            {
                "id": fb.id,
                "rating": fb.rating,
                "comment": fb.comment,
                "sentiment": sent,
            }
        ), 201


# ---------------- ROOT-CAUSE CLUSTERS & PREDICTION ----------------
@app.route("/api/clusters", methods=["GET"])
def list_clusters():
    with _db_session() as db:
        clusters = db.query(RootCauseCluster).order_by(RootCauseCluster.complaint_count.desc()).all()
        wards = {w.id: w for w in db.query(Ward).all()}
        depts = {d.id: d for d in db.query(Department).all()}
        actions = db.query(PreventiveAction).all()
        actions_by_cluster = {}
        for a in actions:
            if a.cluster_id:
                actions_by_cluster.setdefault(a.cluster_id, []).append(
                    {
                        "id": a.id,
                        "action_code": a.action_code,
                        "title": a.title,
                        "status": a.status,
                        "observed_reduction_pct": a.observed_reduction_pct,
                    }
                )

        items = []
        for cl in clusters:
            w = wards.get(cl.ward_id)
            d = depts.get(cl.department_id)
            items.append(
                {
                    "id": cl.id,
                    "cluster_code": cl.cluster_code,
                    "title": cl.title,
                    "category": cl.category,
                    "ward_id": cl.ward_id,
                    "ward_name": w.name if w else "Citywide",
                    "ward_code": w.ward_code if w else "",
                    "department_id": cl.department_id,
                    "department_name": d.name if d else "",
                    "probable_root_cause": cl.probable_root_cause,
                    "supporting_evidence": cl.supporting_evidence or {},
                    "confidence_score": cl.confidence_score,
                    "complaint_count": cl.complaint_count,
                    "recurrence_prediction": {
                        "prediction_type": "MODEL_ESTIMATE",
                        "risk_score": cl.recurrence_risk_score,
                        "risk_pct": round(cl.recurrence_risk_score * 100, 1),
                        "risk_label": cl.recurrence_risk_label,
                        "disclaimer": "Statistical prediction from Scikit-learn RandomForest; not a guaranteed future outcome.",
                    },
                    "model_version": cl.model_version,
                    "status": cl.status,
                    "linked_actions": actions_by_cluster.get(cl.id, []),
                    "is_synthetic": cl.is_synthetic,
                    "updated_at": cl.updated_at.isoformat(),
                }
            )
        return jsonify({"items": items})


@app.route("/api/clusters/recompute", methods=["POST"])
@require_auth(["admin", "department"])
def recompute_clusters():
    db = g.db
    user = g.current_user
    now = datetime.now(timezone.utc)

    wards = {w.id: w.name for w in db.query(Ward).all()}
    all_comps = db.query(Complaint).filter(Complaint.embedding_json.isnot(None)).all()
    recs = [
        {
            "id": c.id,
            "tracking_code": c.tracking_code,
            "title": c.title,
            "description": c.description,
            "category": c.category,
            "ward_id": c.ward_id,
            "ward_name": wards.get(c.ward_id, f"Ward {c.ward_id}"),
            "department_id": c.department_id,
            "severity": c.severity,
            "embedding_json": c.embedding_json,
        }
        for c in all_comps
    ]

    discovered = discover_clusters_from_complaints(recs, min_cluster_size=6)
    comp_map = {c.id: c for c in all_comps}
    completed_pairs = {
        (row.ward_id, row.category)
        for row in db.query(PreventiveAction.ward_id, PreventiveAction.category)
        .filter(PreventiveAction.status == "Completed")
        .all()
    }

    updated_count = 0
    matched_cluster_ids: set[int] = set()
    for cl_data in discovered:
        member_objs = [comp_map[cid] for cid in cl_data["complaint_ids"]]
        done_prev = (cl_data["ward_id"], cl_data["category"]) in completed_pairs
        pred = recurrence_predictor.predict_for_members(
            member_objs,
            avg_severity=cl_data["supporting_evidence"]["avg_severity"],
            has_completed_prevention=done_prev,
            now=now,
        )

        candidates_q = db.query(RootCauseCluster).filter(
            RootCauseCluster.ward_id == cl_data["ward_id"],
            RootCauseCluster.category == cl_data["category"],
        )
        if matched_cluster_ids:
            candidates_q = candidates_q.filter(RootCauseCluster.id.notin_(matched_cluster_ids))
        existing = candidates_q.first()

        if existing:
            existing.title = cl_data["title"]
            existing.probable_root_cause = cl_data["probable_root_cause"]
            existing.supporting_evidence = cl_data["supporting_evidence"]
            existing.confidence_score = cl_data["confidence_score"]
            existing.complaint_count = cl_data["complaint_count"]
            existing.recurrence_risk_score = pred["recurrence_probability"]
            existing.recurrence_risk_label = pred["risk_label"]
            existing.updated_at = now
            target_cl = existing
        else:
            target_cl = RootCauseCluster(
                cluster_code=f"TMP-{uuid.uuid4().hex[:10]}",
                title=cl_data["title"],
                category=cl_data["category"],
                ward_id=cl_data["ward_id"],
                department_id=cl_data["department_id"],
                probable_root_cause=cl_data["probable_root_cause"],
                supporting_evidence=cl_data["supporting_evidence"],
                confidence_score=cl_data["confidence_score"],
                complaint_count=cl_data["complaint_count"],
                recurrence_risk_score=pred["recurrence_probability"],
                recurrence_risk_label=pred["risk_label"],
                status="Detected",
                is_synthetic=False,
            )
            db.add(target_cl)
            db.flush()
            target_cl.cluster_code = f"RC-{target_cl.id:03d}"

        matched_cluster_ids.add(target_cl.id)
        for m in member_objs:
            m.cluster_id = target_cl.id
            m.is_repeat_cluster_member = True
        updated_count += 1

    log_audit(db, "CLUSTERS_RECOMPUTED", "cluster", "batch", {"clusters_updated": updated_count}, user=user)
    db.commit()
    return jsonify({"clusters_processed": updated_count, "computed_at": now.isoformat()})


# ---------------- PREVENTIVE ACTIONS & PREVENTION KPI ----------------
def _compute_action_30d_kpi(db, action: PreventiveAction) -> dict:
    ref_end = ensure_utc(action.completed_at or datetime.now(timezone.utc))

    if action.baseline_start and action.baseline_end and action.post_start and action.post_end:
        b_start, b_end = action.baseline_start, action.baseline_end
        p_start, p_end = action.post_start, action.post_end
    else:
        b_start = ref_end - timedelta(days=30)
        b_end = ref_end
        p_start = ref_end
        p_end = ref_end + timedelta(days=30)

    def _count_window(start_dt, end_dt):
        q = db.query(func.count(Complaint.id)).filter(
            Complaint.category == action.category,
            Complaint.created_at >= start_dt,
            Complaint.created_at <= end_dt,
        )
        if action.ward_id:
            q = q.filter(Complaint.ward_id == action.ward_id)
        return q.scalar() or 0

    baseline_cnt = _count_window(b_start, b_end)
    post_cnt = _count_window(p_start, p_end) if action.status == "Completed" else None
    reduction = None
    if baseline_cnt > 0 and post_cnt is not None:
        reduction = round(((baseline_cnt - post_cnt) / baseline_cnt) * 100.0, 1)

    return {
        "baseline_start": b_start.isoformat(),
        "baseline_end": b_end.isoformat(),
        "post_start": p_start.isoformat(),
        "post_end": p_end.isoformat(),
        "baseline_repeat_count": baseline_cnt,
        "post_repeat_count": post_cnt,
        "observed_reduction_pct": reduction,
        "sample_size": baseline_cnt + (post_cnt or 0),
    }


@app.route("/api/actions", methods=["GET"])
def list_actions():
    with _db_session() as db:
        actions = db.query(PreventiveAction).order_by(PreventiveAction.id).all()
        wards = {w.id: w.name for w in db.query(Ward).all()}
        depts = {d.id: d.name for d in db.query(Department).all()}

        res = []
        for a in actions:
            live_kpi = _compute_action_30d_kpi(db, a)
            res.append(
                {
                    "id": a.id,
                    "action_code": a.action_code,
                    "cluster_id": a.cluster_id,
                    "department_id": a.department_id,
                    "department_name": depts.get(a.department_id, ""),
                    "ward_id": a.ward_id,
                    "ward_name": wards.get(a.ward_id, "Citywide") if a.ward_id else "Citywide",
                    "category": a.category,
                    "title": a.title,
                    "description": a.description,
                    "action_type": a.action_type,
                    "estimated_cost_inr": a.estimated_cost_inr,
                    "status": a.status,
                    "approved_at": a.approved_at.isoformat() if a.approved_at else None,
                    "completed_at": a.completed_at.isoformat() if a.completed_at else None,
                    "kpi_30d": live_kpi,
                    "is_synthetic": a.is_synthetic,
                }
            )
        return jsonify({"items": res})


@app.route("/api/actions", methods=["POST"])
@require_auth(["department", "admin"])
def create_action():
    db = g.db
    user = g.current_user
    body = _json_body()
    title = require_str(body.get("title"), "title", min_len=3, max_len=220)
    description = require_str(body.get("description"), "description", min_len=5, max_len=3000)
    category = optional_str(body.get("category"), "category", max_len=80, default="Water Supply") or "Water Supply"
    if category not in CATEGORIES:
        raise ValidationError("Invalid preventive action category")

    ward_id = parse_int(body.get("ward_id"), "ward_id", min_val=1)
    if ward_id is not None and not db.get(Ward, ward_id):
        return jsonify({"error": "Invalid ward_id"}), 400

    cluster_id = parse_int(body.get("cluster_id"), "cluster_id", min_val=1)
    if cluster_id is not None and not db.get(RootCauseCluster, cluster_id):
        return jsonify({"error": "Invalid cluster_id"}), 400

    department_id = parse_int(body.get("department_id"), "department_id", min_val=1) or user.department_id
    if not department_id:
        dept = db.query(Department).filter(Department.category == category).first()
        department_id = dept.id if dept else 1
    if user.role == "department" and user.department_id and department_id != user.department_id:
        return jsonify({"error": "Cannot propose preventive actions for another department"}), 403
    if not db.get(Department, department_id):
        return jsonify({"error": "Invalid department_id"}), 400

    action_type = (
        optional_str(body.get("action_type"), "action_type", max_len=64, default="Preventive Engineering")
        or "Preventive Engineering"
    )
    estimated_cost = parse_int(
        body.get("estimated_cost_inr"),
        "estimated_cost_inr",
        min_val=0,
        max_val=1_000_000_000,
        default=300000,
    )

    act = PreventiveAction(
        action_code=f"TMP-{uuid.uuid4().hex[:10]}",
        cluster_id=cluster_id,
        department_id=department_id,
        ward_id=ward_id,
        category=category,
        title=title,
        description=description,
        action_type=action_type,
        estimated_cost_inr=estimated_cost,
        status="Approved" if user.role == "admin" else "Proposed",
        proposed_by_id=user.id,
        approved_by_id=user.id if user.role == "admin" else None,
        approved_at=datetime.now(timezone.utc) if user.role == "admin" else None,
        is_synthetic=False,
    )
    db.add(act)
    db.flush()
    act.action_code = f"PREV-2026-{act.id:03d}"
    log_audit(db, "PREVENTIVE_ACTION_PROPOSED", "preventive_action", act.action_code, {"title": title}, user=user)
    db.commit()
    return jsonify({"id": act.id, "action_code": act.action_code, "status": act.status}), 201


@app.route("/api/actions/<int:aid>/decision", methods=["PATCH"])
@require_auth(["admin", "department"])
def decide_action(aid):
    db = g.db
    user = g.current_user
    act = db.get(PreventiveAction, aid)
    if not act:
        return jsonify({"error": "Preventive action not found"}), 404

    if user.role == "department" and user.department_id and act.department_id != user.department_id:
        return jsonify({"error": "Cannot modify preventive actions owned by another department"}), 403

    body = _json_body()
    decision = body.get("status")
    if decision in {"Approved", "Rejected"} and user.role != "admin":
        return jsonify({"error": "Only Admin can approve or reject preventive actions"}), 403
    if decision not in {"Approved", "In Progress", "Completed", "Rejected"}:
        return jsonify({"error": "Invalid status"}), 400

    allowed_next = _ACTION_TRANSITIONS.get(act.status, set())
    if decision not in allowed_next:
        return jsonify({"error": f"Invalid transition from {act.status} to {decision}"}), 400

    now = datetime.now(timezone.utc)
    act.status = decision
    if decision == "Approved":
        act.approved_by_id = user.id
        act.approved_at = now
        if act.cluster_id:
            cl = db.get(RootCauseCluster, act.cluster_id)
            if cl:
                cl.status = "Action Approved"
    elif decision == "Completed":
        act.completed_at = now
        if not act.baseline_start:
            act.baseline_start = now - timedelta(days=30)
            act.baseline_end = now
            act.post_start = now
            act.post_end = now + timedelta(days=30)
        kpi = _compute_action_30d_kpi(db, act)
        act.baseline_repeat_count = kpi["baseline_repeat_count"]
        act.post_repeat_count = kpi["post_repeat_count"]
        act.observed_reduction_pct = kpi["observed_reduction_pct"]
        if act.cluster_id:
            cl = db.get(RootCauseCluster, act.cluster_id)
            if cl:
                cl.status = "Intervention Completed"

    log_audit(db, f"PREVENTIVE_ACTION_{decision.upper()}", "preventive_action", act.action_code, {}, user=user)
    db.commit()
    return jsonify({"id": act.id, "action_code": act.action_code, "status": act.status})


# ---------------- ANALYTICS & HOTSPOTS ----------------
@app.route("/api/analytics/overview", methods=["GET"])
def analytics_overview():
    with _db_session() as db:
        summary_row = db.query(
            func.count(Complaint.id).label("total"),
            func.sum(case((Complaint.status.in_(_CLOSED_STATUSES), 1), else_=0)).label("resolved"),
            func.sum(case((Complaint.sla_breached.is_(True), 1), else_=0)).label("breached"),
            func.sum(case((Complaint.is_repeat_cluster_member.is_(True), 1), else_=0)).label("repeat_members"),
            func.sum(case((Complaint.is_synthetic.is_(True), 1), else_=0)).label("synthetic_cnt"),
        ).one()

        total = int(summary_row.total or 0)
        resolved = int(summary_row.resolved or 0)
        open_cnt = total - resolved
        breached = int(summary_row.breached or 0)
        repeat_members = int(summary_row.repeat_members or 0)
        synthetic_cnt = int(summary_row.synthetic_cnt or 0)
        live_cnt = total - synthetic_cnt

        # Category breakdown
        cat_rows = (
            db.query(Complaint.category, func.count(Complaint.id))
            .group_by(Complaint.category)
            .order_by(desc(func.count(Complaint.id)))
            .all()
        )

        # Single-pass department performance aggregation
        depts = db.query(Department).all()
        dept_stats = {
            row.department_id: row
            for row in db.query(
                Complaint.department_id,
                func.count(Complaint.id).label("total"),
                func.sum(case((Complaint.status.in_(_CLOSED_STATUSES), 1), else_=0)).label("resolved"),
                func.sum(case((Complaint.sla_breached.is_(True), 1), else_=0)).label("breached"),
            )
            .group_by(Complaint.department_id)
            .all()
        }
        dept_perf = []
        for d in depts:
            st = dept_stats.get(d.id)
            d_total = int(st.total or 0) if st else 0
            d_res = int(st.resolved or 0) if st else 0
            d_breach = int(st.breached or 0) if st else 0
            dept_perf.append(
                {
                    "department_id": d.id,
                    "name": d.name,
                    "category": d.category,
                    "total": d_total,
                    "resolved": d_res,
                    "resolution_rate_pct": round((d_res / max(1, d_total)) * 100, 1),
                    "sla_breached": d_breach,
                    "sla_compliance_pct": round(((d_total - d_breach) / max(1, d_total)) * 100, 1),
                }
            )

        # Daily trend over last 60 days
        cutoff_60 = datetime.now(timezone.utc) - timedelta(days=60)
        recent_dates = db.query(Complaint.created_at).filter(Complaint.created_at >= cutoff_60).all()
        daily_map: dict[str, int] = {}
        for (dt,) in recent_dates:
            day_str = dt.strftime("%Y-%m-%d")
            daily_map[day_str] = daily_map.get(day_str, 0) + 1
        daily_trend = [{"date": k, "count": daily_map[k]} for k in sorted(daily_map.keys())]

        # Sentiment summary
        sent_rows = (
            db.query(ComplaintFeedback.sentiment_label, func.count(ComplaintFeedback.id))
            .group_by(ComplaintFeedback.sentiment_label)
            .all()
        )
        sentiment_summary = {lbl: cnt for lbl, cnt in sent_rows}

        return jsonify(
            {
                "summary": {
                    "total_complaints": total,
                    "open_complaints": open_cnt,
                    "resolved_complaints": resolved,
                    "sla_breached": breached,
                    "repeat_cluster_rate_pct": round((repeat_members / max(1, total)) * 100, 1),
                    "synthetic_records": synthetic_cnt,
                    "live_submitted_records": live_cnt,
                },
                "by_category": [{"category": c, "count": cnt} for c, cnt in cat_rows],
                "department_performance": dept_perf,
                "daily_trend": daily_trend,
                "sentiment_summary": sentiment_summary,
                "data_disclosure": "Analytics computed directly from live PostgreSQL records (synthetic CPGRAMS-style baseline + live submissions).",
            }
        )


@app.route("/api/analytics/prevention-kpi", methods=["GET"])
def prevention_kpi():
    with _db_session() as db:
        ward_id = request.args.get("ward_id")
        category = request.args.get("category")
        action_id = request.args.get("action_id")

        if action_id:
            act = db.get(PreventiveAction, parse_int(action_id, "action_id", min_val=1))
        else:
            q = db.query(PreventiveAction).filter(PreventiveAction.status == "Completed")
            if ward_id and ward_id != "All":
                q = q.filter(PreventiveAction.ward_id == parse_int(ward_id, "ward_id", min_val=1))
            if category and category != "All":
                q = q.filter(PreventiveAction.category == category)
            act = q.order_by(PreventiveAction.id).first()

        if not act:
            return jsonify({"available": False, "message": "No completed preventive action matches current filter."})

        kpi = _compute_action_30d_kpi(db, act)
        ward = db.get(Ward, act.ward_id) if act.ward_id else None
        total_db = db.query(func.count(Complaint.id)).scalar() or 0

        return jsonify(
            {
                "available": True,
                "action_code": act.action_code,
                "title": act.title,
                "ward_name": ward.name if ward else "Citywide",
                "category": act.category,
                "formula": "((Baseline Repeat Complaints - Post-Action Repeat Complaints) / Baseline Repeat Complaints) * 100",
                **kpi,
                "data_coverage": f"{kpi['sample_size']} complaints across two equivalent 30-day windows out of {total_db} total DB records",
                "methodology_note": "Observed reduction comparing equivalent 30-day periods under consistent category/ward filters; observed reduction does not prove sole causation.",
            }
        )


@app.route("/api/analytics/hotspots", methods=["GET"])
def ward_hotspots():
    with _db_session() as db:
        category = request.args.get("category")
        wards = db.query(Ward).order_by(Ward.id).all()
        clusters = db.query(RootCauseCluster).all()
        cl_by_ward = {}
        for cl in clusters:
            cl_by_ward.setdefault(cl.ward_id, []).append(
                {
                    "cluster_code": cl.cluster_code,
                    "title": cl.title,
                    "category": cl.category,
                    "complaint_count": cl.complaint_count,
                    "recurrence_risk_label": cl.recurrence_risk_label,
                }
            )

        stats_q = db.query(
            Complaint.ward_id,
            func.count(Complaint.id).label("total"),
            func.sum(case((Complaint.status.notin_(_CLOSED_STATUSES), 1), else_=0)).label("active"),
            func.sum(case((Complaint.sla_breached.is_(True), 1), else_=0)).label("breached"),
        )
        if category and category != "All":
            stats_q = stats_q.filter(Complaint.category == category)
        ward_stats = {row.ward_id: row for row in stats_q.group_by(Complaint.ward_id).all()}

        items = []
        for w in wards:
            st = ward_stats.get(w.id)
            total = int(st.total or 0) if st else 0
            active = int(st.active or 0) if st else 0
            breached = int(st.breached or 0) if st else 0
            items.append(
                {
                    "ward_id": w.id,
                    "ward_code": w.ward_code,
                    "name": w.name,
                    "name_hi": w.name_hi,
                    "zone": w.zone,
                    "latitude": w.latitude,
                    "longitude": w.longitude,
                    "total_complaints": total,
                    "active_complaints": active,
                    "sla_breached": breached,
                    "intensity": round(min(1.0, total / 140.0), 3),
                    "clusters": cl_by_ward.get(w.id, []),
                }
            )
        return jsonify({"items": items})


# ---------------- SLA & NOTIFICATIONS ----------------
@app.route("/api/sla/run-check", methods=["POST"])
@require_auth(["admin", "department"])
def trigger_sla_check():
    res = run_sla_escalation_check(g.db)
    return jsonify(res)


@app.route("/api/notifications", methods=["GET"])
@require_auth()
def list_notifications():
    db = g.db
    user = g.current_user
    notifs = (
        db.query(Notification)
        .filter(
            (Notification.user_id == user.id)
            | ((Notification.user_id.is_(None)) & (Notification.role_target == user.role))
        )
        .order_by(Notification.created_at.desc())
        .limit(30)
        .all()
    )
    return jsonify(
        {
            "items": [
                {
                    "id": n.id,
                    "title": n.title,
                    "message": n.message,
                    "level": n.level,
                    "is_read": n.is_read,
                    "complaint_id": n.complaint_id,
                    "created_at": n.created_at.isoformat(),
                }
                for n in notifs
            ]
        }
    )


@app.route("/api/notifications/<int:nid>/read", methods=["PATCH"])
@require_auth()
def mark_notification_read(nid):
    db = g.db
    user = g.current_user
    n = db.get(Notification, nid)
    if not n:
        return jsonify({"error": "Not found"}), 404
    owns_notification = (
        n.user_id == user.id if n.user_id is not None else n.role_target == user.role
    )
    if user.role != "admin" and not owns_notification:
        return jsonify({"error": "Forbidden: cannot modify another user's notification"}), 403
    n.is_read = True
    db.commit()
    return jsonify({"ok": True})


# ---------------- ADMIN GOVERNANCE, ANOMALIES & AUDIT LOGS ----------------
@app.route("/api/admin/users", methods=["GET"])
@require_auth(["admin"])
def admin_list_users():
    db = g.db
    users = db.query(User).order_by(User.id).all()
    depts = {d.id: d.name for d in db.query(Department).all()}
    return jsonify(
        {
            "items": [
                {
                    "id": u.id,
                    "email": u.email,
                    "full_name": u.full_name,
                    "phone": u.phone,
                    "role": u.role,
                    "department_id": u.department_id,
                    "department_name": depts.get(u.department_id, "") if u.department_id else "",
                    "is_active": u.is_active,
                    "preferred_language": u.preferred_language,
                }
                for u in users
            ]
        }
    )


@app.route("/api/admin/users/<int:uid>", methods=["PATCH"])
@require_auth(["admin"])
def admin_update_user(uid):
    db = g.db
    target = db.get(User, uid)
    if not target:
        return jsonify({"error": "User not found"}), 404

    body = _json_body()
    changes = {}

    if "role" in body:
        role = body["role"]
        if role not in {"citizen", "department", "admin"}:
            raise ValidationError("role must be one of citizen, department, admin")
        if target.id == g.current_user.id and role != "admin":
            raise ValidationError("Administrators cannot demote their own active admin role")
        target.role = role
        changes["role"] = role

    if "department_id" in body:
        dept_id = parse_int(body["department_id"], "department_id", min_val=1)
        if dept_id is not None and not db.get(Department, dept_id):
            return jsonify({"error": "Invalid department_id"}), 400
        target.department_id = dept_id
        changes["department_id"] = dept_id

    if "is_active" in body:
        if not isinstance(body["is_active"], bool):
            raise ValidationError("is_active must be a boolean")
        if target.id == g.current_user.id and not body["is_active"]:
            raise ValidationError("Administrators cannot deactivate their own account")
        target.is_active = body["is_active"]
        changes["is_active"] = body["is_active"]

    log_audit(db, "ADMIN_USER_UPDATED", "user", str(target.id), changes, user=g.current_user)
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/audit-logs", methods=["GET"])
@require_auth(["admin"])
def admin_audit_logs():
    db = g.db
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(80).all()
    return jsonify(
        {
            "items": [
                {
                    "id": l.id,
                    "actor_user_id": l.actor_user_id,
                    "actor_role": l.actor_role,
                    "action": l.action,
                    "entity_type": l.entity_type,
                    "entity_id": l.entity_id,
                    "details": l.details_json,
                    "ip_address": l.ip_address,
                    "created_at": l.created_at.isoformat(),
                }
                for l in logs
            ]
        }
    )


@app.route("/api/admin/anomalies", methods=["GET"])
@require_auth(["admin"])
def admin_anomalies():
    db = g.db
    flagged = db.query(Complaint).filter(Complaint.anomaly_flag.is_(True)).order_by(Complaint.created_at.desc()).all()
    ward_map, dept_map = _get_ward_dept_maps(db)
    return jsonify(
        {
            "policy_note": "Anomaly flags highlight unusual submission velocity or near-duplicate phrasing for neutral human verification; citizens are never automatically accused or blocked.",
            "items": [_serialize_complaint(c, ward_map, dept_map) for c in flagged],
        }
    )


# ---------------- INNOVATION LAYER (CLEARLY LABELLED SIMULATIONS + DB COPILOT) ----------------
@app.route("/api/innovation/digital-twin", methods=["GET"])
def innovation_digital_twin():
    with _db_session() as db:
        return jsonify(build_digital_twin_state(db))


@app.route("/api/innovation/knowledge-graph", methods=["GET"])
def innovation_knowledge_graph():
    with _db_session() as db:
        return jsonify(build_knowledge_graph(db))


@app.route("/api/innovation/what-if", methods=["POST"])
def innovation_what_if():
    body = _json_body()
    ward_id = parse_int(body.get("ward_id"), "ward_id", min_val=1)
    cat_raw = optional_str(body.get("category"), "category", max_len=80)
    category = cat_raw if (cat_raw and cat_raw != "All") else None
    if category and category not in CATEGORIES:
        raise ValidationError("Invalid category for simulation")
    crew_boost_pct = parse_int(body.get("crew_boost_pct"), "crew_boost_pct", min_val=0, max_val=200, default=20)
    budget_lakhs = parse_int(body.get("budget_lakhs"), "budget_lakhs", min_val=0, max_val=1000, default=5)
    preventive_upgrade = body.get("preventive_upgrade", True)
    if not isinstance(preventive_upgrade, bool):
        raise ValidationError("preventive_upgrade must be a boolean")

    with _db_session() as db:
        return jsonify(
            run_what_if_simulation(
                db,
                ward_id=ward_id,
                category=category,
                crew_boost_pct=crew_boost_pct,
                budget_lakhs=budget_lakhs,
                preventive_upgrade=preventive_upgrade,
            )
        )


@app.route("/api/innovation/predictive-maintenance", methods=["GET"])
def innovation_predictive_maintenance():
    with _db_session() as db:
        return jsonify(build_predictive_maintenance_and_resources(db))


@app.route("/api/innovation/copilot", methods=["POST"])
def innovation_copilot():
    body = _json_body()
    question = require_str(body.get("question"), "question", min_len=2, max_len=500)
    with _db_session() as db:
        return jsonify(answer_copilot_query(db, question))


if __name__ == "__main__":
    init_db()
    is_dev = os.getenv("FLASK_ENV", "development").lower() == "development"
    app.run(host="0.0.0.0", port=Config.PORT, debug=is_dev)
