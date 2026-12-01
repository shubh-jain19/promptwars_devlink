import math
import re
from pathlib import Path
from typing import Optional, Set, Tuple
from werkzeug.utils import secure_filename

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
PHONE_REGEX = re.compile(r"^[+\d][\d\s\-()]{5,30}$")
SUPPORTED_LANGUAGES = {"en", "hi", "mr", "ta", "bn"}


class ValidationError(ValueError):
    """Raised when incoming request data fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def require_str(
    value,
    field: str,
    min_len: int = 1,
    max_len: Optional[int] = None,
    strip: bool = True,
) -> str:
    """Validate that value is a string meeting length bounds."""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a valid string")
    text = value.strip() if strip else value
    if len(text) < min_len:
        raise ValidationError(f"{field} must be at least {min_len} character(s)")
    if max_len is not None and len(text) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return text


def optional_str(
    value,
    field: str,
    max_len: Optional[int] = None,
    default: str = "",
    strip: bool = True,
) -> str:
    """Validate an optional string field, returning default if None."""
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    text = value.strip() if strip else value
    if max_len is not None and len(text) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return text


def parse_int(
    value,
    field: str,
    min_val: Optional[int] = None,
    max_val: Optional[int] = None,
    default: Optional[int] = None,
    required: bool = False,
) -> Optional[int]:
    """Parse an integer (rejecting booleans and non-numeric values) with optional bounds."""
    if value is None or value == "":
        if required:
            raise ValidationError(f"{field} is required")
        return default
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be an integer")
    try:
        num = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} must be a valid integer") from exc
    if min_val is not None and num < min_val:
        raise ValidationError(f"{field} must be >= {min_val}")
    if max_val is not None and num > max_val:
        raise ValidationError(f"{field} must be <= {max_val}")
    return num


def parse_float(
    value,
    field: str,
    min_val: Optional[float] = None,
    max_val: Optional[float] = None,
    default: Optional[float] = None,
) -> Optional[float]:
    """Parse a finite float with optional range constraints."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a number")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field} must be a valid number") from exc
    if not math.isfinite(num):
        raise ValidationError(f"{field} must be a finite number")
    if min_val is not None and num < min_val:
        raise ValidationError(f"{field} must be >= {min_val}")
    if max_val is not None and num > max_val:
        raise ValidationError(f"{field} must be <= {max_val}")
    return num


def validate_email(raw_email) -> str:
    """Normalize and validate an email address."""
    email = require_str(raw_email, "email", min_len=3, max_len=160).lower()
    if not EMAIL_REGEX.match(email):
        raise ValidationError("Invalid email address format")
    return email


def validate_phone(raw_phone) -> Optional[str]:
    """Validate optional phone number format."""
    phone = optional_str(raw_phone, "phone", max_len=32, default="")
    if not phone:
        return None
    if not PHONE_REGEX.match(phone):
        raise ValidationError("Invalid phone number format")
    return phone


def validate_coordinates(
    lat_raw,
    lng_raw,
    default_lat: float,
    default_lng: float,
) -> Tuple[float, float]:
    """Parse and validate latitude [-90, 90] and longitude [-180, 180]."""
    lat = parse_float(lat_raw, "latitude", min_val=-90.0, max_val=90.0, default=default_lat)
    lng = parse_float(lng_raw, "longitude", min_val=-180.0, max_val=180.0, default=default_lng)
    return float(lat), float(lng)


def validate_upload_content(file_storage, allowed_extensions: Set[str]) -> Tuple[str, str]:
    """
    Validate uploaded filename extension and verify file header magic bytes / UTF-8 integrity
    to prevent spoofed file extensions. Returns (sanitized_filename, lowercase_ext).
    """
    orig = secure_filename(file_storage.filename or "")
    if not orig or "." not in orig:
        raise ValidationError(
            f"Unsupported or invalid filename. Allowed: {', '.join(sorted(allowed_extensions))}"
        )
    ext = orig.rsplit(".", 1)[1].lower()
    if ext not in allowed_extensions:
        raise ValidationError(
            f"Unsupported file extension. Allowed: {', '.join(sorted(allowed_extensions))}"
        )

    stream = file_storage.stream
    pos = stream.tell()
    try:
        header = stream.read(32)
        if not header:
            raise ValidationError("Uploaded file is empty")

        if ext == "png" and not header.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValidationError("File content does not match PNG signature")
        if ext in {"jpg", "jpeg"} and not header.startswith(b"\xff\xd8\xff"):
            raise ValidationError("File content does not match JPEG signature")
        if ext == "webp" and not (header.startswith(b"RIFF") and header[8:12] == b"WEBP"):
            raise ValidationError("File content does not match WebP signature")
        if ext == "pdf" and not header.startswith(b"%PDF-"):
            raise ValidationError("File content does not match PDF signature")
        if ext == "txt":
            sample = header + stream.read(65536)
            if b"\x00" in sample:
                raise ValidationError("Text upload contains invalid binary bytes")
            try:
                sample.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValidationError("Text upload must be valid UTF-8") from exc
    finally:
        stream.seek(pos)

    return orig, ext


def safe_resolve_child(base_dir: Path, rel_path: str) -> Optional[Path]:
    """Resolve rel_path strictly inside base_dir, returning None on traversal attempts."""
    if not rel_path or "\x00" in rel_path or "\\" in rel_path:
        return None
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / rel_path).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError:
        return None
    return candidate
