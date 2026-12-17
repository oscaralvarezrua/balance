"""Páginas de la interfaz web."""
from flask import Blueprint, current_app, render_template, request, send_file, session

from .analizador import claude_disponible
from .auth import login_requerido
from .models import Ajuste, Documento, db

bp = Blueprint("web", __name__)


@bp.get("/")
@login_requerido
def dashboard():
    return render_template("dashboard.html", pagina="dashboard")


@bp.get("/movimientos")
@login_requerido
def movimientos():
    return render_template("movimientos.html", pagina="movimientos")


@bp.get("/cuentas")
@login_requerido
def cuentas():
    return render_template("cuentas.html", pagina="cuentas")


@bp.get("/categorias")
@login_requerido
def categorias():
    return render_template("categorias.html", pagina="categorias")


@bp.get("/documentos")
@login_requerido
def documentos():
    return render_template("documentos.html", pagina="documentos", claude=claude_disponible())


@bp.get("/documentos/<int:did>/archivo")
@login_requerido
def archivo(did):
    doc = db.get_or_404(Documento, did)
    return send_file(current_app.config["DOCS_DIR"] / doc.ruta, mimetype=doc.mime,
                     download_name=doc.nombre_original)


@bp.get("/ajustes")
@login_requerido
def ajustes():
    token = session.pop("token_recien_creado", None)
    return render_template(
        "ajustes.html", pagina="ajustes", token=token, token_hint=Ajuste.get("api_token_hint"),
        base_url=request.host_url.rstrip("/"), claude=claude_disponible(),
        modelo=current_app.config["CLAUDE_MODEL"],
    )


@bp.get("/manifest.webmanifest")
def manifest():
    return current_app.response_class(
        '{"name":"Finanzas","short_name":"Finanzas","start_url":"/","display":"standalone",'
        '"background_color":"#e2dadb","theme_color":"#e2dadb",'
        '"icons":[{"src":"/static/icon.svg","sizes":"any","type":"image/svg+xml"}]}',
        mimetype="application/manifest+json",
    )
