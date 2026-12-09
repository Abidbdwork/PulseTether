import os
import time
import logging
import uuid
from logging.handlers import RotatingFileHandler
from flask import Flask, render_template, jsonify, request, g
from werkzeug.exceptions import HTTPException
from config import CONFIG
from database import MongoRepository


def create_app() -> Flask:
    app = Flask(__name__)

    # ─────────────────────────────────────────────────────────────
    # 1. CONFIGURATION (12-Factor: Env vars > hardcoding)
    # ─────────────────────────────────────────────────────────────
    # Resolution order: environment variable > server/config.json > hard default.
    # KI-3/KI-5: DB_NAME and MONGO_URI now honour env vars AND config.json.
    app.config.update({
        "SECRET_KEY": os.environ.get("FLASK_SECRET_KEY", os.urandom(32)),
        "AUTO_REFRESH_INTERVAL": int(os.environ.get("AUTO_REFRESH_INTERVAL", str(CONFIG.AUTO_REFRESH))),
        "MONGO_URI": os.environ.get("MONGO_URI", CONFIG.MONGO_URI),
        "DB_NAME": os.environ.get("DB_NAME", CONFIG.DB_NAME),
        "MAX_PAGE_SIZE": int(os.environ.get("MAX_PAGE_SIZE", "50")),
        "LOG_LEVEL": os.environ.get("LOG_LEVEL", "INFO"),
        "MAX_CONTENT_LENGTH": 1 * 1024 * 1024  # 1MB request limit
    })

    # ─────────────────────────────────────────────────────────────
    # 2. STRUCTURED LOGGING & OBSERVABILITY
    # ─────────────────────────────────────────────────────────────
    # B17: always log next to this module, never into whatever CWD the server
    #      happened to be started from.  KI-7: never attach the handler twice.
    log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.log")
    already_logging = any(
        isinstance(h, RotatingFileHandler)
        and getattr(h, "baseFilename", None) == log_file
        for h in app.logger.handlers
    )
    if not already_logging:
        log_handler = RotatingFileHandler(log_file, maxBytes=10_000_000, backupCount=3)
        log_handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s:%(lineno)d | %(message)s"
        ))
        app.logger.addHandler(log_handler)
    app.logger.setLevel(getattr(logging, app.config["LOG_LEVEL"], logging.INFO))

    # ─────────────────────────────────────────────────────────────
    # 3. DATABASE INITIALIZATION
    # ─────────────────────────────────────────────────────────────
    # KI-5: honour the env-var-aware values computed above (env > config.json).
    app.mongo_repo = MongoRepository(
        uri=app.config["MONGO_URI"],
        db_name=app.config["DB_NAME"],
    )

    # ─────────────────────────────────────────────────────────────
    # 4. MIDDLEWARE (Security, Timing, Request ID)
    # ─────────────────────────────────────────────────────────────
    @app.before_request
    def attach_request_metadata():
        g.request_id = str(uuid.uuid4())
        g.start_time = time.time()
        app.logger.info(f"REQ_START {request.method} {request.path} ID={g.request_id}")

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = g.request_id
        return response

    @app.after_request
    def log_request_completion(response):
        duration = time.time() - getattr(g, "start_time", time.time())
        app.logger.info(
            f"REQ_END {request.method} {request.path} {response.status_code} "
            f"ID={g.request_id} TIME={duration:.3f}s"
        )
        return response

    # ─────────────────────────────────────────────────────────────
    # 5. ROUTES
    # ─────────────────────────────────────────────────────────────
    @app.route("/")
    def dashboard():
        try:
            latest_runs = app.mongo_repo.get_latest_runs()
            return render_template(
                "index.html",
                runs=latest_runs,
                refresh=app.config["AUTO_REFRESH_INTERVAL"]
            )
        except Exception as e:
            app.logger.error(f"Dashboard fetch failed: {e}", exc_info=True)
            return render_template("error.html", error="Unable to load dashboard data"), 500

    @app.route("/script/<path:script_name>")
    def script_detail(script_name: str):
        if not script_name or len(script_name) > 255:
            return jsonify({"error": "Invalid script name"}), 400

        # KI-6: clamp per_page into [1, MAX_PAGE_SIZE] so ?per_page=0 or a
        #       negative value can no longer trigger ZeroDivisionError below.
        page = max(1, request.args.get("page", 1, type=int))
        per_page = max(1, min(request.args.get("per_page", 20, type=int), app.config["MAX_PAGE_SIZE"]))
        skip = (page - 1) * per_page

        try:
            query = {"script_name": script_name}
            total = app.mongo_repo.db.runs.count_documents(query)
            if total == 0:
                return jsonify({"error": "Script not found"}), 404

            runs = list(
                app.mongo_repo.db.runs.find(query)
                .sort("start_time", -1)
                .skip(skip)
                .limit(per_page)
            )

            pages = (total + per_page - 1) // per_page
            return render_template(
                "detail.html",
                script_name=script_name,
                runs=runs,
                page=page,
                per_page=per_page,
                total=total,
                pages=pages,
                refresh=app.config["AUTO_REFRESH_INTERVAL"],  # B18: auto-refresh detail view too
            )
        except Exception as e:
            app.logger.error(f"Script detail failed for '{script_name}': {e}", exc_info=True)
            return jsonify({"error": "Internal server error"}), 500

    # Kubernetes-style health probes
    @app.route("/health/liveness")
    def health_liveness():
        return jsonify({"status": "ok"}), 200

    @app.route("/health/readiness")
    def health_readiness():
        try:
            app.mongo_repo.client.admin.command("ping")
            return jsonify({"status": "ready", "database": "connected"}), 200
        except Exception as e:
            app.logger.warning(f"Readiness check failed: {e}")
            return jsonify({"status": "not_ready", "reason": "database_unreachable"}), 503

    # ─────────────────────────────────────────────────────────────
    # 6. GLOBAL ERROR HANDLERS
    # ─────────────────────────────────────────────────────────────
    @app.errorhandler(HTTPException)
    def handle_http_error(e: HTTPException):
        app.logger.warning(f"HTTP {e.code}: {e.description}")
        return jsonify({"error": e.description}), e.code

    @app.errorhandler(Exception)
    def handle_unexpected_error(e: Exception):
        app.logger.error(f"Unhandled exception: {e}", exc_info=True)
        return jsonify({"error": "Internal server error"}), 500

    return app


# ─────────────────────────────────────────────────────────────
# WSGI ENTRY POINT (Do NOT use app.run() in production)
# ─────────────────────────────────────────────────────────────
app = create_app()

if __name__ == "__main__":
    # Development fallback only — KI-11: host/port come from config.json now.
    app.run(host=CONFIG.DASHBOARD_HOST, port=CONFIG.DASHBOARD_PORT, debug=False)