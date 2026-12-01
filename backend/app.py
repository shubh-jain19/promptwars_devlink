import os
import uuid
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, g
from flask_cors import CORS
from sqlalchemy import func, desc
from werkzeug.utils import secure_filename

from config import Config
from database import SessionLocal, init_db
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
from ai.classifier import classifier_service, CATEGORIES
from ai.semantic import encode_text, find_similar_complaints
from ai.clustering import discover_clusters_from_complaints
from ai.predictor import recurrence_predictor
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
CORS(app, resources={r"/api/*": {"origins": Config.CORS_ORIGINS}})


@app.errorhandler(413)
def payload_too_large(_err):
    return jsonify({"error": "Uploaded file exceeds 10 MB limit"}), 413

Path(Config.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
Path(Config.AI_CACHE_DIR).mkdir(parents=True, exist_ok=True)


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def _save_upload(file_storage) -> tuple[str | None, str | None, dict | None]:
    if not file_storage or not file_storage.filename:
        return None, None, None
    orig = secure_filename(file_storage.filename)
    if not _allowed_file(orig):
        raise ValueError(f"Unsupported file extension. Allowed: {', '.join(sorted(Config.ALLOWED_EXTENSIONS))}")
    ext = orig.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}_{orig}"
    dest = Path(Config.UPLOAD_DIR) / unique_name
    file_storage.save(str(dest))
    analysis = None
    if ext in {"png", "jpg", "jpeg", "webp"}:
        analysis = analyze_uploaded_image(str(dest))
    return unique_name, ext, analysis


def _serialize_complaint(c: Complaint, ward_map: dict, dept_map: dict, include_embedding: bool = False) -> dict:
    w = ward_map.get(c.ward_id)
    d = dept_map.get(c.department_id)
    now = datetime.now(timezone.utc)
    deadline = c.sla_deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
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
    db = SessionLocal()
    try:
        cnt = db.query(func.count(Complaint.id)).scalar() or 0
        return jsonify({"status": "ok", "database": "postgresql", "complaints_count": cnt})
    except Exception as exc:
        return jsonify({"status": "error", "detail": str(exc)}), 500
    finally:
        db.close()


@app.route("/api/uploads/<path:filename>", methods=["GET"])
def serve_upload(filename):
    return send_from_directory(Config.UPLOAD_DIR, filename)


# ---------------- AUTH ----------------
@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    lang = data.get("preferred_language") or "en"

    if not email or not password or not full_name:
        return jsonify({"error": "email, password, and full_name are required"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    db = SessionLocal()
    try:
        if db.query(User).filter(User.email == email).first():
            return jsonify({"error": "Email already registered"}), 409
        user = User(
            email=email,
            phone=phone or None,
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
        return jsonify(
            {
                "access_token": token,
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "role": user.role,
                    "department_id": user.department_id,
                    "preferred_language": user.preferred_language,
                },
            }
        ), 201
    finally:
        db.close()


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not email or not password:
        return jsonify({"error": "email and password are required"}), 400

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user or not verify_password(password, user.password_hash):
            return jsonify({"error": "Invalid credentials"}), 401
        if not user.is_active:
            return jsonify({"error": "Account deactivated"}), 403
        token = create_access_token(user)
        log_audit(db, "USER_LOGIN", "user", str(user.id), {"role": user.role}, user=user)
        db.commit()
        return jsonify(
            {
                "access_token": token,
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "role": user.role,
                    "department_id": user.department_id,
                    "preferred_language": user.preferred_language,
                },
            }
        )
    finally:
        db.close()


@app.route("/api/auth/me", methods=["GET"])
@require_auth()
def auth_me():
    u = g.current_user
    return jsonify(
        {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "department_id": u.department_id,
            "preferred_language": u.preferred_language,
        }
    )


# ---------------- META ----------------
@app.route("/api/meta", methods=["GET"])
def get_meta():
    db = SessionLocal()
    try:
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
    finally:
        db.close()


# ---------------- LIVE AI PREVIEW (CLASSIFY + SEMANTIC DUPLICATE) ----------------
@app.route("/api/ai/preview", methods=["POST"])
def ai_preview():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    ward_id = data.get("ward_id")
    if not title and not description:
        return jsonify({"error": "Provide title or description for AI preview"}), 400

    cls_res = classifier_service.predict(title, description)

    db = SessionLocal()
    try:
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
            .limit(350)
            .all()
        )
        candidates = [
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
        dup_res = find_similar_complaints(
            f"{title}. {description}",
            candidates,
            threshold=0.68,
            top_k=5,
            ward_id=int(ward_id) if ward_id else None,
        )
        return jsonify({"classification": cls_res, "duplicate_detection": dup_res})
    finally:
        db.close()


# ---------------- COMPLAINTS ----------------
@app.route("/api/complaints", methods=["GET"])
def list_complaints():
    db = SessionLocal()
    try:
        user = get_current_user_optional(db)
        q = db.query(Complaint)

        status = request.args.get("status")
        category = request.args.get("category")
        ward_id = request.args.get("ward_id")
        department_id = request.args.get("department_id")
        cluster_id = request.args.get("cluster_id")
        priority = request.args.get("priority")
        search = (request.args.get("search") or "").strip()
        mine = request.args.get("mine") == "true"
        limit = min(200, int(request.args.get("limit", "60")))
        offset = int(request.args.get("offset", "0"))

        if mine and user:
            q = q.filter(Complaint.citizen_id == user.id)
        if status and status != "All":
            q = q.filter(Complaint.status == status)
        if category and category != "All":
            q = q.filter(Complaint.category == category)
        if ward_id and ward_id != "All":
            q = q.filter(Complaint.ward_id == int(ward_id))
        if department_id and department_id != "All":
            q = q.filter(Complaint.department_id == int(department_id))
        if cluster_id:
            q = q.filter(Complaint.cluster_id == int(cluster_id))
        if priority and priority != "All":
            q = q.filter(Complaint.ai_priority == priority)
        if search:
            like = f"%{search}%"
            q = q.filter(
                (Complaint.tracking_code.ilike(like))
                | (Complaint.title.ilike(like))
                | (Complaint.description.ilike(like))
                | (Complaint.location_text.ilike(like))
            )

        total = q.count()
        items = q.order_by(Complaint.created_at.desc()).offset(offset).limit(limit).all()

        ward_map = {w.id: w for w in db.query(Ward).all()}
        dept_map = {d.id: d for d in db.query(Department).all()}

        return jsonify(
            {
                "total": total,
                "items": [_serialize_complaint(c, ward_map, dept_map) for c in items],
            }
        )
    finally:
        db.close()


@app.route("/api/complaints/<ident>", methods=["GET"])
def get_complaint(ident):
    db = SessionLocal()
    try:
        if ident.isdigit():
            c = db.get(Complaint, int(ident))
        else:
            c = db.query(Complaint).filter(Complaint.tracking_code == ident.upper()).first()
        if not c:
            return jsonify({"error": "Complaint not found"}), 404

        ward_map = {w.id: w for w in db.query(Ward).all()}
        dept_map = {d.id: d for d in db.query(Department).all()}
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
    finally:
        db.close()


@app.route("/api/complaints", methods=["POST"])
def create_complaint():
    db = SessionLocal()
    try:
        user = get_current_user_optional(db)
        if request.content_type and "multipart/form-data" in request.content_type:
            form = request.form
            title = (form.get("title") or "").strip()
            description = (form.get("description") or "").strip()
            ward_id = int(form.get("ward_id") or 1)
            location_text = (form.get("location_text") or "").strip()
            language = (form.get("language") or "en").strip()
            is_anonymous = str(form.get("is_anonymous", "false")).lower() == "true"
            user_category = (form.get("category") or "").strip()
            lat = form.get("latitude")
            lng = form.get("longitude")
            upload_file = request.files.get("attachment")
        else:
            body = request.get_json(silent=True) or {}
            title = (body.get("title") or "").strip()
            description = (body.get("description") or "").strip()
            ward_id = int(body.get("ward_id") or 1)
            location_text = (body.get("location_text") or "").strip()
            language = (body.get("language") or "en").strip()
            is_anonymous = bool(body.get("is_anonymous", False))
            user_category = (body.get("category") or "").strip()
            lat = body.get("latitude")
            lng = body.get("longitude")
            upload_file = None

        if len(title) < 4 or len(description) < 8:
            return jsonify({"error": "Title (min 4 chars) and detailed description (min 8 chars) are required"}), 400

        ward = db.get(Ward, ward_id)
        if not ward:
            return jsonify({"error": "Invalid ward selected"}), 400

        attachment_path = None
        attachment_type = None
        image_analysis = None
        if upload_file and upload_file.filename:
            try:
                attachment_path, attachment_type, image_analysis = _save_upload(upload_file)
            except ValueError as ve:
                return jsonify({"error": str(ve)}), 400

        # 1. Real AI Classification & Priority
        cls_res = classifier_service.predict(title, description)
        final_category = user_category if user_category in CATEGORIES else cls_res["category"]
        dept = db.query(Department).filter(Department.category == final_category).first()
        if not dept:
            dept = db.query(Department).first()

        # 2. Real SentenceTransformer Embedding & Semantic Duplicate Detection
        full_text = f"{title}. {description}"
        emb = encode_text(full_text)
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
            .limit(350)
            .all()
        )
        candidates = [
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
        dup_res = find_similar_complaints(full_text, candidates, threshold=0.72, top_k=3, ward_id=ward.id)
        top_match = dup_res["matches"][0] if dup_res["matches"] else None

        # 3. Non-accusatory anomaly check (velocity / near-duplicate phrasing without rejecting citizen)
        reporter_seed = f"user:{user.id}" if (user and not is_anonymous) else f"ip:{request.remote_addr}"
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

        # Assign a unique placeholder before flush, then bind tracking_code to the committed primary key.
        sev_map = {"Critical": 5, "High": 4, "Medium": 3, "Low": 2}
        comp = Complaint(
            tracking_code=f"TMP-{uuid.uuid4().hex[:12]}",
            title=title,
            description=description,
            language=language,
            citizen_id=None if is_anonymous else (user.id if user else None),
            is_anonymous=is_anonymous,
            reporter_hash=reporter_hash,
            ward_id=ward.id,
            location_text=location_text or ward.name,
            latitude=float(lat) if lat else ward.latitude,
            longitude=float(lng) if lng else ward.longitude,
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
                message=f"{final_category} in {ward.name}: {title}",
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
                "is_anonymous": is_anonymous,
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
    finally:
        db.close()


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
        resolution_notes = request.form.get("resolution_notes")
        ev_file = request.files.get("evidence")
    else:
        body = request.get_json(silent=True) or {}
        new_status = body.get("status")
        resolution_notes = body.get("resolution_notes")
        ev_file = None

    allowed = {"Submitted", "Assigned", "In Progress", "Resolved", "Escalated"}
    if new_status not in allowed:
        return jsonify({"error": f"Invalid status. Allowed: {', '.join(sorted(allowed))}"}), 400

    if ev_file and ev_file.filename:
        try:
            ev_path, _, _ = _save_upload(ev_file)
            c.resolution_evidence_path = ev_path
        except ValueError as ve:
            return jsonify({"error": str(ve)}), 400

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

    ward_map = {w.id: w for w in db.query(Ward).all()}
    dept_map = {d.id: d for d in db.query(Department).all()}
    return jsonify(_serialize_complaint(c, ward_map, dept_map))


@app.route("/api/complaints/<int:cid>/confirm", methods=["POST"])
def confirm_community_issue(cid):
    db = SessionLocal()
    try:
        user = get_current_user_optional(db)
        c = db.get(Complaint, cid)
        if not c:
            return jsonify({"error": "Complaint not found"}), 404
        body = request.get_json(silent=True) or {}
        token = body.get("session_token") or (f"user-{user.id}" if user else f"anon-{request.remote_addr}")
        note = (body.get("note") or "Confirmed issue affects nearby residents").strip()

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

        db.add(CommunityConfirmation(complaint_id=cid, user_id=user.id if user else None, session_token=token, note=note))
        c.community_confirmations_count += 1
        log_audit(db, "COMMUNITY_CONFIRMATION", "complaint", c.tracking_code, {"count": c.community_confirmations_count}, user=user)
        db.commit()
        return jsonify({"community_confirmations_count": c.community_confirmations_count})
    finally:
        db.close()


@app.route("/api/complaints/<int:cid>/verify", methods=["POST"])
@require_auth(["citizen", "admin"])
def verify_or_reopen_complaint(cid):
    db = g.db
    user = g.current_user
    c = db.get(Complaint, cid)
    if not c:
        return jsonify({"error": "Complaint not found"}), 404

    body = request.get_json(silent=True) or {}
    verified = body.get("verified")
    reason = (body.get("reopen_reason") or "").strip()

    now = datetime.now(timezone.utc)
    if verified is True:
        c.citizen_verified = True
        c.status = "Verified Closed"
        action_name = "CITIZEN_VERIFIED_CLOSED"
    else:
        if not reason:
            return jsonify({"error": "Please provide a reason for reopening the complaint"}), 400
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

    ward_map = {w.id: w for w in db.query(Ward).all()}
    dept_map = {d.id: d for d in db.query(Department).all()}
    return jsonify(_serialize_complaint(c, ward_map, dept_map))


@app.route("/api/complaints/<int:cid>/feedback", methods=["POST"])
def submit_feedback(cid):
    db = SessionLocal()
    try:
        user = get_current_user_optional(db)
        c = db.get(Complaint, cid)
        if not c:
            return jsonify({"error": "Complaint not found"}), 404
        body = request.get_json(silent=True) or {}
        rating = int(body.get("rating") or 5)
        rating = max(1, min(5, rating))
        comment = (body.get("comment") or "").strip()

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
    finally:
        db.close()


# ---------------- ROOT-CAUSE CLUSTERS & PREDICTION ----------------
@app.route("/api/clusters", methods=["GET"])
def list_clusters():
    db = SessionLocal()
    try:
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
    finally:
        db.close()


@app.route("/api/clusters/recompute", methods=["POST"])
@require_auth(["admin", "department"])
def recompute_clusters():
    db = g.db
    user = g.current_user
    now = datetime.now(timezone.utc)
    cutoff_30 = now - timedelta(days=30)
    cutoff_7 = now - timedelta(days=7)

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

    # Update or create clusters by (ward_id, category)
    updated_count = 0
    for idx, cl_data in enumerate(discovered, start=1):
        member_objs = [comp_map[cid] for cid in cl_data["complaint_ids"]]
        c30 = sum(1 for m in member_objs if m.created_at.replace(tzinfo=timezone.utc) >= cutoff_30)
        c7 = sum(1 for m in member_objs if m.created_at.replace(tzinfo=timezone.utc) >= cutoff_7)
        breach_ratio = sum(1 for m in member_objs if m.sla_breached) / max(1, len(member_objs))
        reopen_ratio = sum(1 for m in member_objs if m.reopened_count > 0) / max(1, len(member_objs))
        comm_avg = sum(m.community_confirmations_count for m in member_objs) / max(1, len(member_objs))

        done_prev = (
            db.query(PreventiveAction)
            .filter(
                PreventiveAction.ward_id == cl_data["ward_id"],
                PreventiveAction.category == cl_data["category"],
                PreventiveAction.status == "Completed",
            )
            .count()
            > 0
        )

        pred = recurrence_predictor.predict_cluster_risk(
            {
                "complaints_30d": c30 or len(member_objs),
                "complaints_7d": c7,
                "avg_severity": cl_data["supporting_evidence"]["avg_severity"],
                "sla_breach_ratio": breach_ratio,
                "reopened_ratio": reopen_ratio,
                "has_completed_prevention": 1 if done_prev else 0,
                "community_confirmations_avg": comm_avg,
            }
        )

        existing = (
            db.query(RootCauseCluster)
            .filter(
                RootCauseCluster.ward_id == cl_data["ward_id"],
                RootCauseCluster.category == cl_data["category"],
            )
            .first()
        )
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
            max_cl = (db.query(func.max(RootCauseCluster.id)).scalar() or 0) + 1
            target_cl = RootCauseCluster(
                cluster_code=f"RC-{max_cl:03d}",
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

        for m in member_objs:
            m.cluster_id = target_cl.id
            m.is_repeat_cluster_member = True
        updated_count += 1

    log_audit(db, "CLUSTERS_RECOMPUTED", "cluster", "batch", {"clusters_updated": updated_count}, user=user)
    db.commit()
    return jsonify({"clusters_processed": updated_count, "computed_at": now.isoformat()})


# ---------------- PREVENTIVE ACTIONS & PREVENTION KPI ----------------
def _compute_action_30d_kpi(db, action: PreventiveAction) -> dict:
    ref_end = action.completed_at or datetime.now(timezone.utc)
    if ref_end.tzinfo is None:
        ref_end = ref_end.replace(tzinfo=timezone.utc)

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
    db = SessionLocal()
    try:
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
    finally:
        db.close()


@app.route("/api/actions", methods=["POST"])
@require_auth(["department", "admin"])
def create_action():
    db = g.db
    user = g.current_user
    body = request.get_json(silent=True) or {}
    title = (body.get("title") or "").strip()
    description = (body.get("description") or "").strip()
    category = body.get("category") or "Water Supply"
    ward_id = body.get("ward_id")
    cluster_id = body.get("cluster_id")
    department_id = body.get("department_id") or user.department_id
    if not department_id:
        dept = db.query(Department).filter(Department.category == category).first()
        department_id = dept.id if dept else 1

    if not title or not description:
        return jsonify({"error": "title and description are required"}), 400

    next_id = (db.query(func.max(PreventiveAction.id)).scalar() or 0) + 1
    code = f"PREV-2026-{next_id:03d}"
    act = PreventiveAction(
        action_code=code,
        cluster_id=int(cluster_id) if cluster_id else None,
        department_id=int(department_id),
        ward_id=int(ward_id) if ward_id else None,
        category=category,
        title=title,
        description=description,
        action_type=body.get("action_type") or "Preventive Engineering",
        estimated_cost_inr=int(body.get("estimated_cost_inr") or 300000),
        status="Approved" if user.role == "admin" else "Proposed",
        proposed_by_id=user.id,
        approved_by_id=user.id if user.role == "admin" else None,
        approved_at=datetime.now(timezone.utc) if user.role == "admin" else None,
        is_synthetic=False,
    )
    db.add(act)
    log_audit(db, "PREVENTIVE_ACTION_PROPOSED", "preventive_action", code, {"title": title}, user=user)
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

    body = request.get_json(silent=True) or {}
    decision = body.get("status")  # Approved, In Progress, Completed, Rejected
    if decision in {"Approved", "Rejected"} and user.role != "admin":
        return jsonify({"error": "Only Admin can approve or reject preventive actions"}), 403
    if decision not in {"Approved", "In Progress", "Completed", "Rejected"}:
        return jsonify({"error": "Invalid status"}), 400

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
    db = SessionLocal()
    try:
        total = db.query(func.count(Complaint.id)).scalar() or 0
        resolved = (
            db.query(func.count(Complaint.id))
            .filter(Complaint.status.in_(["Resolved", "Verified Closed"]))
            .scalar()
            or 0
        )
        open_cnt = total - resolved
        breached = db.query(func.count(Complaint.id)).filter(Complaint.sla_breached.is_(True)).scalar() or 0
        repeat_members = (
            db.query(func.count(Complaint.id)).filter(Complaint.is_repeat_cluster_member.is_(True)).scalar() or 0
        )
        synthetic_cnt = db.query(func.count(Complaint.id)).filter(Complaint.is_synthetic.is_(True)).scalar() or 0
        live_cnt = total - synthetic_cnt

        # Category breakdown
        cat_rows = (
            db.query(Complaint.category, func.count(Complaint.id))
            .group_by(Complaint.category)
            .order_by(desc(func.count(Complaint.id)))
            .all()
        )
        # Department performance
        depts = db.query(Department).all()
        dept_perf = []
        for d in depts:
            d_total = db.query(func.count(Complaint.id)).filter(Complaint.department_id == d.id).scalar() or 0
            d_res = (
                db.query(func.count(Complaint.id))
                .filter(Complaint.department_id == d.id, Complaint.status.in_(["Resolved", "Verified Closed"]))
                .scalar()
                or 0
            )
            d_breach = (
                db.query(func.count(Complaint.id))
                .filter(Complaint.department_id == d.id, Complaint.sla_breached.is_(True))
                .scalar()
                or 0
            )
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
        recent_dates = db.query(Complaint.created_at, Complaint.category).filter(Complaint.created_at >= cutoff_60).all()
        daily_map = {}
        for dt, _ in recent_dates:
            day_str = dt.strftime("%Y-%m-%d")
            daily_map[day_str] = daily_map.get(day_str, 0) + 1
        daily_trend = [{"date": k, "count": daily_map[k]} for k in sorted(daily_map.keys())]

        # Sentiment summary
        sent_rows = db.query(ComplaintFeedback.sentiment_label, func.count(ComplaintFeedback.id)).group_by(ComplaintFeedback.sentiment_label).all()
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
    finally:
        db.close()


@app.route("/api/analytics/prevention-kpi", methods=["GET"])
def prevention_kpi():
    db = SessionLocal()
    try:
        ward_id = request.args.get("ward_id")
        category = request.args.get("category")
        action_id = request.args.get("action_id")

        if action_id:
            act = db.get(PreventiveAction, int(action_id))
        else:
            q = db.query(PreventiveAction).filter(PreventiveAction.status == "Completed")
            if ward_id and ward_id != "All":
                q = q.filter(PreventiveAction.ward_id == int(ward_id))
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
    finally:
        db.close()


@app.route("/api/analytics/hotspots", methods=["GET"])
def ward_hotspots():
    db = SessionLocal()
    try:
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

        items = []
        for w in wards:
            q = db.query(Complaint).filter(Complaint.ward_id == w.id)
            if category and category != "All":
                q = q.filter(Complaint.category == category)
            total = q.count()
            active = q.filter(Complaint.status.notin_(["Resolved", "Verified Closed"])).count()
            breached = q.filter(Complaint.sla_breached.is_(True)).count()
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
    finally:
        db.close()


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
        .filter((Notification.user_id == user.id) | (Notification.role_target == user.role))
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
    n = db.get(Notification, nid)
    if not n:
        return jsonify({"error": "Not found"}), 404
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
    body = request.get_json(silent=True) or {}
    if "role" in body and body["role"] in {"citizen", "department", "admin"}:
        target.role = body["role"]
    if "department_id" in body:
        target.department_id = body["department_id"]
    if "is_active" in body:
        target.is_active = bool(body["is_active"])
    log_audit(db, "ADMIN_USER_UPDATED", "user", str(target.id), body, user=g.current_user)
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
    ward_map = {w.id: w for w in db.query(Ward).all()}
    dept_map = {d.id: d for d in db.query(Department).all()}
    return jsonify(
        {
            "policy_note": "Anomaly flags highlight unusual submission velocity or near-duplicate phrasing for neutral human verification; citizens are never automatically accused or blocked.",
            "items": [_serialize_complaint(c, ward_map, dept_map) for c in flagged],
        }
    )


# ---------------- INNOVATION LAYER (CLEARLY LABELLED SIMULATIONS + DB COPILOT) ----------------
@app.route("/api/innovation/digital-twin", methods=["GET"])
def innovation_digital_twin():
    db = SessionLocal()
    try:
        return jsonify(build_digital_twin_state(db))
    finally:
        db.close()


@app.route("/api/innovation/knowledge-graph", methods=["GET"])
def innovation_knowledge_graph():
    db = SessionLocal()
    try:
        return jsonify(build_knowledge_graph(db))
    finally:
        db.close()


@app.route("/api/innovation/what-if", methods=["POST"])
def innovation_what_if():
    body = request.get_json(silent=True) or {}
    db = SessionLocal()
    try:
        return jsonify(
            run_what_if_simulation(
                db,
                ward_id=int(body["ward_id"]) if body.get("ward_id") else None,
                category=body.get("category") if body.get("category") != "All" else None,
                crew_boost_pct=int(body.get("crew_boost_pct", 20)),
                budget_lakhs=int(body.get("budget_lakhs", 5)),
                preventive_upgrade=bool(body.get("preventive_upgrade", True)),
            )
        )
    finally:
        db.close()


@app.route("/api/innovation/predictive-maintenance", methods=["GET"])
def innovation_predictive_maintenance():
    db = SessionLocal()
    try:
        return jsonify(build_predictive_maintenance_and_resources(db))
    finally:
        db.close()


@app.route("/api/innovation/copilot", methods=["POST"])
def innovation_copilot():
    body = request.get_json(silent=True) or {}
    question = (body.get("question") or "").strip()
    if not question:
        return jsonify({"error": "question is required"}), 400
    db = SessionLocal()
    try:
        return jsonify(answer_copilot_query(db, question))
    finally:
        db.close()


if __name__ == "__main__":
    init_db()
    is_dev = os.getenv("FLASK_ENV", "development").lower() == "development"
    app.run(host="0.0.0.0", port=Config.PORT, debug=is_dev)
