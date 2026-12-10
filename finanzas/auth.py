"""Login con contraseña para la web y token para los Atajos del iPhone."""
import hashlib
import hmac
import secrets
import time
from functools import wraps

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .models import Ajuste, db

bp = Blueprint("auth", __name__)

_fallos: dict[str, list[float]] = {}


def hay_usuario() -> bool:
    return Ajuste.get("password_hash") is not None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def nuevo_token() -> str:
    token = "fin_" + secrets.token_urlsafe(32)
    Ajuste.set("api_token_hash", _hash_token(token))
    Ajuste.set("api_token_hint", token[:8] + "…" + token[-4:])
    db.session.commit()
    return token


def token_valido(token: str | None) -> bool:
    guardado = Ajuste.get("api_token_hash")
    if not token or not guardado:
        return False
    return hmac.compare_digest(_hash_token(token), guardado)


def login_requerido(f):
    """Para páginas y para la API interna de la web."""

    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("ok"):
            if request.path.startswith("/api/"):
                return jsonify(error="No has iniciado sesión"), 401
            return redirect(url_for("auth.login", next=request.path))
        # Protección CSRF simple para la API interna: el JS siempre manda esta cabecera
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD"):
            if request.headers.get("X-Requested-With") != "finanzas":
                return jsonify(error="Petición no válida"), 400
        return f(*args, **kwargs)

    return wrapper


def token_requerido(f):
    """Para la API de los Atajos: Authorization: Bearer <token> (o ?token=)."""

    @wraps(f)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("X-Api-Token")
        if not token_valido(token):
            return jsonify(ok=False, error="Token no válido", mensaje="❌ Token no válido. Revisa Ajustes en la web."), 401
        return f(*args, **kwargs)

    return wrapper


def _demasiados_intentos(ip: str) -> bool:
    ahora = time.time()
    intentos = [t for t in _fallos.get(ip, []) if ahora - t < 600]
    _fallos[ip] = intentos
    return len(intentos) >= 8


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if hay_usuario():
        return redirect(url_for("auth.login"))
    error = None
    if request.method == "POST":
        p1 = request.form.get("password", "")
        p2 = request.form.get("password2", "")
        if len(p1) < 8:
            error = "La contraseña debe tener al menos 8 caracteres."
        elif p1 != p2:
            error = "Las contraseñas no coinciden."
        else:
            Ajuste.set("password_hash", generate_password_hash(p1))
            db.session.commit()
            token = nuevo_token()
            session.clear()
            session["ok"] = True
            session.permanent = True
            session["token_recien_creado"] = token
            return redirect(url_for("web.ajustes"))
    return render_template("setup.html", error=error)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if not hay_usuario():
        return redirect(url_for("auth.setup"))
    error = None
    if request.method == "POST":
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
        if _demasiados_intentos(ip):
            error = "Demasiados intentos. Espera unos minutos."
        elif check_password_hash(Ajuste.get("password_hash"), request.form.get("password", "")):
            _fallos.pop(ip, None)
            session.clear()
            session["ok"] = True
            session.permanent = True
            destino = request.args.get("next", "/")
            return redirect(destino if destino.startswith("/") and not destino.startswith("//") else "/")
        else:
            _fallos.setdefault(ip, []).append(time.time())
            time.sleep(0.5)
            error = "Contraseña incorrecta."
    return render_template("login.html", error=error)


@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
