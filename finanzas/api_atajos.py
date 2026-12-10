"""API para los Atajos del iPhone (autenticación con token Bearer).

Todas las respuestas incluyen "mensaje", pensado para mostrarlo tal cual en una notificación del Atajo.
"""
from datetime import date

from flask import Blueprint, jsonify, request
from sqlalchemy import func

from .auth import token_requerido
from .models import Categoria, Cuenta, Movimiento, db
from .services import (
    ErrorDatos, buscar_categoria, buscar_cuenta, crear_movimiento, eur, guardar_documento,
    parse_fecha, parse_importe, procesar_documento, saldos_cuentas,
)

bp = Blueprint("api_atajos", __name__, url_prefix="/api/v1")


def _datos_peticion() -> dict:
    datos = request.get_json(silent=True)
    if isinstance(datos, dict):
        return datos
    return request.values.to_dict()


@bp.errorhandler(ErrorDatos)
def _error_datos(e):
    db.session.rollback()
    return jsonify(ok=False, error=str(e), mensaje=f"❌ {e}"), 400


@bp.errorhandler(413)
def _demasiado_grande(_e):
    return jsonify(ok=False, error="Archivo demasiado grande", mensaje="❌ El archivo es demasiado grande."), 413


@bp.get("/ping")
@token_requerido
def ping():
    return jsonify(ok=True, mensaje="✅ Conexión correcta con Finanzas")


@bp.post("/movimientos")
@token_requerido
def nuevo_movimiento():
    d = _datos_peticion()
    cents = parse_importe(d.get("importe") or d.get("cantidad"))
    tipo = (d.get("tipo") or "").strip().lower()
    if tipo not in ("ingreso", "gasto"):
        tipo = "gasto"
    cuenta = buscar_cuenta(d.get("cuenta"))
    categoria = buscar_categoria(d.get("categoria"), tipo)
    mov = crear_movimiento(
        tipo=tipo,
        importe_cents=cents,
        fecha=parse_fecha(d.get("fecha")),
        descripcion=d.get("descripcion") or d.get("concepto") or (categoria.nombre if categoria else ""),
        cuenta=cuenta,
        categoria=categoria,
        notas=d.get("notas"),
        origen="atajo",
    )
    db.session.commit()
    signo = "+" if tipo == "ingreso" else "-"
    cat = f" en {categoria.nombre}" if categoria else ""
    return jsonify(
        ok=True,
        movimiento=mov.to_dict(),
        mensaje=f"✅ {tipo.capitalize()} de {signo}{eur(abs(mov.importe_cents))}{cat} · {cuenta.nombre}",
    ), 201


@bp.post("/documentos")
@token_requerido
def subir_documento():
    archivo = next(iter(request.files.values()), None)
    if archivo is not None:
        datos, nombre, mime = archivo.read(), archivo.filename or "documento", archivo.mimetype
    else:
        datos = request.get_data()
        nombre = request.headers.get("X-Filename") or request.args.get("nombre") or "documento"
        mime = request.content_type
    d = request.values.to_dict()
    tipo = (d.get("tipo") or "").lower()
    cuenta = buscar_cuenta(d.get("cuenta")) if d.get("cuenta") else None

    doc = guardar_documento(datos, nombre, mime, origen="atajo")
    mov = procesar_documento(doc, cuenta=cuenta, tipo_forzado=tipo if tipo in ("ingreso", "gasto") else None)
    db.session.commit()

    if mov is None:
        return jsonify(ok=False, documento=doc.to_dict(),
                       mensaje=f"⚠️ Documento guardado pero sin movimiento: {doc.error}"), 202
    signo = "+" if mov.tipo == "ingreso" else "-"
    aviso = " (revísalo)" if mov.revisar else ""
    return jsonify(
        ok=True,
        documento=doc.to_dict(),
        movimiento=mov.to_dict(),
        mensaje=f"✅ {mov.descripcion}: {signo}{eur(abs(mov.importe_cents))} el {mov.fecha:%d/%m/%Y}{aviso}",
    ), 201


@bp.get("/resumen")
@token_requerido
def resumen():
    hoy = date.today()
    inicio = hoy.replace(day=1)
    filas = dict(
        db.session.query(Movimiento.tipo, func.sum(Movimiento.importe_cents))
        .filter(Movimiento.fecha >= inicio, Movimiento.fecha <= hoy, Movimiento.tipo.in_(("ingreso", "gasto")))
        .group_by(Movimiento.tipo).all()
    )
    ingresos, gastos = int(filas.get("ingreso") or 0), -int(filas.get("gasto") or 0)
    activas = {c.id for c in Cuenta.query.filter_by(archivada=False)}
    total = sum(v for k, v in saldos_cuentas().items() if k in activas)
    return jsonify(
        ok=True, mes=f"{hoy:%Y-%m}", ingresos=ingresos / 100, gastos=gastos / 100,
        ahorro=(ingresos - gastos) / 100, saldo_total=total / 100,
        mensaje=(f"📅 {hoy:%m/%Y}\n⬆️ Ingresos {eur(ingresos)}\n⬇️ Gastos {eur(gastos)}\n"
                 f"💰 Ahorro {eur(ingresos - gastos)}\n🏦 Saldo total {eur(total)}"),
    )


@bp.get("/categorias")
@token_requerido
def categorias():
    tipo = request.args.get("tipo")
    q = Categoria.query
    if tipo in ("ingreso", "gasto"):
        q = q.filter_by(tipo=tipo)
    return jsonify([c.nombre for c in q.order_by(Categoria.nombre)])


@bp.get("/cuentas")
@token_requerido
def cuentas():
    return jsonify([c.nombre for c in Cuenta.query.filter_by(archivada=False).order_by(Cuenta.orden, Cuenta.id)])
