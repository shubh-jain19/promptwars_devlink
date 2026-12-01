from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Optional
import jwt
from flask import request, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config
from database import SessionLocal
from models import User, AuditLog


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return check_password_hash(password_hash, password)


def create_access_token(user: User, expires_hours: int = 24) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "department_id": user.department_id,
        "full_name": user.full_name,
        "iat": now,
        "exp": now + timedelta(hours=expires_hours),
    }
    return jwt.encode(payload, Config.JWT_SECRET_KEY, algorithm="HS256")


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, Config.JWT_SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def get_current_user_optional(db) -> Optional[User]:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split(" ", 1)[1].strip()
    payload = decode_token(token)
    if not payload:
        return None
    try:
        user_id = int(payload["sub"])
    except (KeyError, ValueError):
        return None
    user = db.get(User, user_id)
    if user and user.is_active:
        return user
    return None


def require_auth(roles: Optional[list[str]] = None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            db = SessionLocal()
            try:
                user = get_current_user_optional(db)
                if not user:
                    return jsonify({"error": "Authentication required"}), 401
                if roles and user.role not in roles:
                    return jsonify(
                        {
                            "error": f"Forbidden: requires role {', '.join(roles)}",
                            "current_role": user.role,
                        }
                    ), 403
                g.current_user = user
                g.db = db
                return fn(*args, **kwargs)
            finally:
                db.close()

        return wrapper

    return decorator


def log_audit(
    db,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    details: Optional[dict] = None,
    user: Optional[User] = None,
):
    ip_addr = request.remote_addr if request else "127.0.0.1"
    entry = AuditLog(
        actor_user_id=user.id if user else None,
        actor_role=user.role if user else "anonymous_or_system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details_json=details or {},
        ip_address=ip_addr or "127.0.0.1",
    )
    db.add(entry)
