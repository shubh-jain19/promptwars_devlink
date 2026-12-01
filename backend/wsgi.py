"""Production WSGI entrypoint for NivaranAI (Waitress / Gunicorn).

Initializes PostgreSQL tables on startup and serves the built React SPA
from `frontend/dist` when present alongside all `/api/*` endpoints.
"""

from pathlib import Path
from flask import send_from_directory, abort
from app import app
from config import Config
from database import init_db
from validators import safe_resolve_child

init_db()

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path: str):
    if path.startswith("api/"):
        abort(404)
    if not FRONTEND_DIST.exists():
        return {
            "service": "NivaranAI API",
            "status": "ok",
            "note": "Build frontend (`npm --prefix frontend run build`) to serve UI from this server.",
        }
    if path:
        target = safe_resolve_child(FRONTEND_DIST, path)
        if target and target.is_file():
            rel = str(target.relative_to(FRONTEND_DIST.resolve())).replace("\\", "/")
            return send_from_directory(FRONTEND_DIST, rel)
    return send_from_directory(FRONTEND_DIST, "index.html")


if __name__ == "__main__":
    from waitress import serve

    print(f"Serving NivaranAI production WSGI on http://0.0.0.0:{Config.PORT}")
    serve(app, host="0.0.0.0", port=Config.PORT, threads=8)
