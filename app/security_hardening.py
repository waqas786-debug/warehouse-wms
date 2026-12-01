import os, time, secrets, logging
from functools import wraps
from flask import request, session, abort, jsonify, redirect, url_for, flash

# In-memory rate limiter store {ip_endpoint: [timestamps]}
_RATE_BUCKETS = {}

def get_or_create_secret_key(instance_path="instance"):
    os.makedirs(instance_path, exist_ok=True)
    key_file = os.path.join(instance_path, ".secret_key")
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    if os.path.exists(key_file):
        val = open(key_file, "r", encoding="utf-8").read().strip()
        if len(val) >= 32:
            return val
    new_key = secrets.token_hex(32)
    open(key_file, "w", encoding="utf-8").write(new_key)
    try:
        os.chmod(key_file, 0o600)
    except Exception:
        pass
    return new_key

def check_rate_limit(bucket_key: str, max_hits: int = 10, window_sec: int = 60) -> bool:
    now = time.time()
    hits = [t for t in _RATE_BUCKETS.get(bucket_key, []) if now - t < window_sec]
    if len(hits) >= max_hits:
        _RATE_BUCKETS[bucket_key] = hits
        return False
    hits.append(now)
    _RATE_BUCKETS[bucket_key] = hits
    return True

def validate_uploaded_image(file_storage, max_bytes: int = 2 * 1024 * 1024):
    if not file_storage or not file_storage.filename:
        return False, "No file selected"
    allowed_ext = {"png", "jpg", "jpeg", "webp"}
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in allowed_ext:
        return False, "Invalid file type. Only PNG, JPG, JPEG, WEBP allowed."
    header = file_storage.stream.read(512)
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    if size > max_bytes:
        return False, "File size exceeds 2MB limit."
    is_png = header.startswith(b"\x89PNG\r\n\x1a\n")
    is_jpg = header.startswith(b"\xff\xd8\xff")
    is_webp = header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if not (is_png or is_jpg or is_webp):
        return False, "Corrupted or spoofed image binary rejected."
    return True, "OK"

def init_security(flask_app):
    # 1. Strong Secret Key & Secure HttpOnly Cookies
    flask_app.config["SECRET_KEY"] = get_or_create_secret_key(flask_app.instance_path)
    flask_app.config["DEBUG"] = False
    flask_app.config["TESTING"] = False
    flask_app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024  # 4MB max payload
    flask_app.config["SESSION_COOKIE_HTTPONLY"] = True
    flask_app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    if os.environ.get("HTTPS", "1") == "1":
        flask_app.config["SESSION_COOKIE_SECURE"] = True

    @flask_app.before_request
    def _security_guard():
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()
        path = request.path or ""

        # Brute-force protection on login & auth routes
        if request.method == "POST" and any(k in path.lower() for k in ("login", "signin", "auth")):
            if not check_rate_limit(f"login:{ip}", max_hits=6, window_sec=300):
                return jsonify({"error": "Too many login attempts. Please wait 5 minutes."}), 429

        # API rate limiting
        if path.startswith("/api/") or "/ai/" in path:
            if not check_rate_limit(f"api:{ip}", max_hits=60, window_sec=60):
                return jsonify({"error": "Rate limit exceeded. Slow down requests."}), 429

        # Server-side RBAC enforcement for sensitive admin modules
        admin_only_prefixes = ("/users", "/white-label")
        if any(path.startswith(p) for p in admin_only_prefixes):
            role = (session.get("role") or "").lower()
            if session.get("user_id") and role not in ("administrator", "admin", "superadmin"):
                flash("Access Denied: Administrator privileges required.", "danger")
                return redirect("/")

    @flask_app.after_request
    def _apply_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response
