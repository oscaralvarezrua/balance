"""App de finanzas personales: ingresos, gastos, ahorros, cuentas y categorías."""
import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask

from .models import db

BASE_DIR = Path(__file__).resolve().parent.parent


def _secret_key(data_dir: Path) -> str:
    key = os.environ.get("SECRET_KEY", "").strip()
    if key:
        return key
    path = data_dir / "secret_key"
    if path.exists():
        return path.read_text().strip()
    key = secrets.token_hex(32)
    path.write_text(key)
    return key


def create_app(test_config: dict | None = None) -> Flask:
    load_dotenv(BASE_DIR / ".env")

    data_dir = Path(os.environ.get("FINANZAS_DATA_DIR", BASE_DIR / "data"))
    if not data_dir.is_absolute():
        data_dir = (BASE_DIR / data_dir).resolve()
    (data_dir / "documentos").mkdir(parents=True, exist_ok=True)
    (data_dir / "backups").mkdir(parents=True, exist_ok=True)

    app = Flask(__name__)
    # Detrás de Tailscale Serve / Cloudflare Tunnel: respeta el esquema y el host originales
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.update(
        SECRET_KEY=_secret_key(data_dir),
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{data_dir / 'finanzas.db'}",
        SQLALCHEMY_ENGINE_OPTIONS={"connect_args": {"timeout": 15}},
        DATA_DIR=data_dir,
        DOCS_DIR=data_dir / "documentos",
        MONEDA=os.environ.get("FINANZAS_MONEDA", "EUR"),
        MAX_CONTENT_LENGTH=int(os.environ.get("FINANZAS_MAX_MB", "20")) * 1024 * 1024,
        CLAUDE_MODEL=os.environ.get("FINANZAS_CLAUDE_MODEL", "claude-opus-5-5"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("FINANZAS_HTTPS", "0") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    from sqlalchemy import event

    with app.app_context():
        @event.listens_for(db.engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        db.create_all()
        from .seed import seed_inicial

        seed_inicial()

    from .auth import bp as auth_bp
    from .web import bp as web_bp
    from .api_web import bp as api_web_bp
    from .api_atajos import bp as api_atajos_bp
    from .cli import register_cli

    app.register_blueprint(auth_bp)
    app.register_blueprint(web_bp)
    app.register_blueprint(api_web_bp)
    app.register_blueprint(api_atajos_bp)
    register_cli(app)

    @app.context_processor
    def _globals():
        return {"moneda": app.config["MONEDA"]}

    return app
