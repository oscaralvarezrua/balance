"""API JSON que usa la interfaz web (requiere sesión iniciada)."""
import csv
import io
from datetime import date

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import extract, func, or_

from .auth import login_requerido, nuevo_token
from .models import TIPOS_CUENTA, Ajuste, Categoria, Cuenta, Documento, Movimiento, db
from .services import (
    ErrorDatos, buscar_categoria, crear_movimiento, crear_transferencia, guardar_documento, parse_fecha,
    parse_importe, procesar_documento, saldos_cuentas,
)

bp = Blueprint("api_web", __name__, url_prefix="/api/web")


@bp.before_request
@login_requerido
def _proteger():
    return None


@bp.errorhandler(ErrorDatos)
def _error_datos(e):
    db.session.rollback()
    return jsonify(error=str(e)), 400


def _int(v):
    try:
        return int(v) if v not in (None, "", "todas", "todos") else None
    except ValueError:
        return None


def _filtros():
    hoy = date.today()
    return {
        "anio": _int(request.args.get("anio")) or hoy.year,
        "mes": _int(request.args.get("mes")),
        "cuenta": _int(request.args.get("cuenta")),
        "categoria": _int(request.args.get("categoria")),
    }


def _aplicar(q, f, *, mes=True, anio=True):
    if anio and f.get("anio"):
        q = q.filter(extract("year", Movimiento.fecha) == f["anio"])
    if mes and f.get("mes"):
        q = q.filter(extract("month", Movimiento.fecha) == f["mes"])
    if f.get("cuenta"):
        q = q.filter(Movimiento.cuenta_id == f["cuenta"])
    if f.get("categoria"):
        q = q.filter(Movimiento.categoria_id == f["categoria"])
    return q


def _totales(f):
    q = db.session.query(Movimiento.tipo, func.coalesce(func.sum(Movimiento.importe_cents), 0)).filter(
        Movimiento.tipo.in_(("ingreso", "gasto")))
    filas = dict(_aplicar(q, f).group_by(Movimiento.tipo).all())
    ing, gas = int(filas.get("ingreso", 0)), -int(filas.get("gasto", 0))
    return ing, gas


# ------------------------------------------------------------------ meta / stats


@bp.get("/meta")
def meta():
    saldos = saldos_cuentas()
    anios = [int(a) for (a,) in db.session.query(extract("year", Movimiento.fecha)).distinct().all() if a]
    anios = sorted(set(anios) | {date.today().year}, reverse=True)
    return jsonify(
        cuentas=[c.to_dict(saldos.get(c.id, 0)) for c in Cuenta.query.order_by(Cuenta.orden, Cuenta.id)],
        categorias=[c.to_dict() for c in Categoria.query.order_by(Categoria.tipo, Categoria.nombre)],
        anios=anios,
        tipos_cuenta=TIPOS_CUENTA,
        cuenta_defecto=_int(Ajuste.get("cuenta_defecto")),
        moneda=current_app.config["MONEDA"],
    )


@bp.get("/stats")
def stats():
    f = _filtros()
    anio = f["anio"]

    ing, gas = _totales(f)
    ing_prev, gas_prev = _totales({**f, "anio": anio - 1})

    # Evolución mensual del año (ignora el filtro de mes para ver el año completo)
    mes_col = extract("month", Movimiento.fecha)
    q = db.session.query(mes_col, Movimiento.tipo, func.sum(Movimiento.importe_cents)).filter(
        Movimiento.tipo.in_(("ingreso", "gasto")))
    mensual = {m: {"ingresos": 0, "gastos": 0} for m in range(1, 13)}
    for m, tipo, total in _aplicar(q, f, mes=False).group_by(mes_col, Movimiento.tipo).all():
        clave = "ingresos" if tipo == "ingreso" else "gastos"
        mensual[int(m)][clave] = abs(int(total)) / 100

    # Por categoría
    def por_categoria(tipo):
        q = (db.session.query(Categoria, func.sum(Movimiento.importe_cents), func.count(Movimiento.id))
             .join(Movimiento, Movimiento.categoria_id == Categoria.id).filter(Movimiento.tipo == tipo))
        filas = _aplicar(q, f).group_by(Categoria.id).all()
        res = [{**c.to_dict(), "total": abs(int(t)) / 100, "n": n} for c, t, n in filas]
        return sorted(res, key=lambda r: r["total"], reverse=True)

    # Evolución del saldo a final de cada mes
    cuentas = Cuenta.query.all()
    if f["cuenta"]:
        cuentas = [c for c in cuentas if c.id == f["cuenta"]]
    else:
        cuentas = [c for c in cuentas if not c.archivada]
    ids = [c.id for c in cuentas]
    base = sum(c.saldo_inicial_cents for c in cuentas)
    previo = db.session.query(func.coalesce(func.sum(Movimiento.importe_cents), 0)).filter(
        Movimiento.cuenta_id.in_(ids), Movimiento.fecha < date(anio, 1, 1)).scalar() if ids else 0
    por_mes = dict(
        db.session.query(mes_col, func.sum(Movimiento.importe_cents))
        .filter(Movimiento.cuenta_id.in_(ids), extract("year", Movimiento.fecha) == anio)
        .group_by(mes_col).all()
    ) if ids else {}
    hoy = date.today()
    ultimo_mes = 12 if anio < hoy.year else (hoy.month if anio == hoy.year else 0)
    acumulado, saldo = base + int(previo or 0), []
    for m in range(1, 13):
        acumulado += int(por_mes.get(m, 0) or 0)
        saldo.append(acumulado / 100 if m <= ultimo_mes else None)

    # Mayores gastos del periodo
    q = Movimiento.query.filter(Movimiento.tipo == "gasto")
    top = [m.to_dict() for m in _aplicar(q, f).order_by(Movimiento.importe_cents.asc()).limit(6)]

    # Presupuestos del mes (el filtrado o el actual)
    mes_p = f["mes"] or (hoy.month if anio == hoy.year else 12)
    gastado = dict(
        db.session.query(Movimiento.categoria_id, func.sum(Movimiento.importe_cents))
        .filter(Movimiento.tipo == "gasto", extract("year", Movimiento.fecha) == anio,
                extract("month", Movimiento.fecha) == mes_p)
        .group_by(Movimiento.categoria_id).all()
    )
    presupuestos = [
        {**c.to_dict(), "gastado": abs(int(gastado.get(c.id, 0) or 0)) / 100}
        for c in Categoria.query.filter(Categoria.presupuesto_cents.isnot(None), Categoria.presupuesto_cents > 0)
        .order_by(Categoria.nombre)
    ]

    meses_con_datos = sum(1 for v in mensual.values() if v["ingresos"] or v["gastos"]) or 1
    saldos = saldos_cuentas()
    return jsonify(
        filtros=f,
        kpis={
            "ingresos": ing / 100, "gastos": gas / 100, "ahorro": (ing - gas) / 100,
            "tasa_ahorro": round((ing - gas) / ing * 100, 1) if ing else None,
            "ingresos_prev": ing_prev / 100, "gastos_prev": gas_prev / 100, "ahorro_prev": (ing_prev - gas_prev) / 100,
            "gasto_medio_mes": round(sum(v["gastos"] for v in mensual.values()) / meses_con_datos, 2),
            "saldo_total": sum(saldos.get(i, 0) for i in ids) / 100,
        },
        mensual=[{"mes": m, **v} for m, v in mensual.items()],
        gastos_categoria=por_categoria("gasto"),
        ingresos_categoria=por_categoria("ingreso"),
        saldo=saldo,
        top_gastos=top,
        presupuestos=presupuestos,
        presupuestos_mes=mes_p,
        cuentas=[c.to_dict(saldos.get(c.id, 0)) for c in Cuenta.query.filter_by(archivada=False).order_by(Cuenta.orden, Cuenta.id)],
    )


# ------------------------------------------------------------------ movimientos


def _query_movimientos():
    f = _filtros()
    if request.args.get("anio") in ("todos",):
        f["anio"] = None
    q = _aplicar(Movimiento.query, f)
    tipo = request.args.get("tipo")
    if tipo in ("ingreso", "gasto", "transferencia"):
        q = q.filter(Movimiento.tipo == tipo)
    if request.args.get("revisar") == "1":
        q = q.filter(Movimiento.revisar.is_(True))
    texto = (request.args.get("q") or "").strip()
    if texto:
        like = f"%{texto}%"
        q = q.filter(or_(Movimiento.descripcion.ilike(like), Movimiento.notas.ilike(like)))
    return q


@bp.get("/movimientos")
def listar_movimientos():
    q = _query_movimientos()
    pagina = max(_int(request.args.get("pagina")) or 1, 1)
    por_pagina = min(_int(request.args.get("por_pagina")) or 50, 500)
    total = q.count()
    sumas = dict(
        q.with_entities(Movimiento.tipo, func.sum(Movimiento.importe_cents)).group_by(Movimiento.tipo).all()
    )
    items = (q.order_by(Movimiento.fecha.desc(), Movimiento.id.desc())
             .offset((pagina - 1) * por_pagina).limit(por_pagina).all())
    return jsonify(
        items=[m.to_dict() for m in items], total=total, pagina=pagina, por_pagina=por_pagina,
        ingresos=int(sumas.get("ingreso") or 0) / 100, gastos=-int(sumas.get("gasto") or 0) / 100,
    )


def _rellenar_movimiento(d, mov=None):
    tipo = d.get("tipo")
    if tipo not in ("ingreso", "gasto"):
        raise ErrorDatos("Tipo no válido.")
    cents = abs(parse_importe(d.get("importe")))
    cuenta = db.session.get(Cuenta, _int(d.get("cuenta_id"))) if d.get("cuenta_id") else None
    categoria = db.session.get(Categoria, _int(d.get("categoria_id"))) if d.get("categoria_id") else None
    if categoria is None:
        categoria = buscar_categoria(None, tipo)
    if mov is None:
        mov = crear_movimiento(tipo=tipo, importe_cents=cents, fecha=parse_fecha(d.get("fecha")),
                               descripcion=d.get("descripcion", ""), cuenta=cuenta, categoria=categoria,
                               notas=d.get("notas") or None, origen="web")
    else:
        if mov.tipo == "transferencia":
            raise ErrorDatos("Las transferencias no se editan: bórrala y créala de nuevo.")
        if cents == 0:
            raise ErrorDatos("El importe no puede ser 0.")
        mov.tipo = tipo
        mov.importe_cents = cents if tipo == "ingreso" else -cents
        mov.fecha = parse_fecha(d.get("fecha"))
        mov.descripcion = (d.get("descripcion") or "")[:255]
        mov.notas = d.get("notas") or None
        if cuenta:
            mov.cuenta = cuenta
        mov.categoria = categoria
        mov.revisar = False
    return mov


@bp.post("/movimientos")
def crear_mov():
    d = request.get_json(force=True)
    mov = _rellenar_movimiento(d)
    doc = db.session.get(Documento, _int(d.get("documento_id"))) if d.get("documento_id") else None
    if doc:  # movimiento creado a mano a partir de un documento que no se pudo analizar
        mov.documento_id = doc.id
        mov.origen = "documento"
        doc.estado = "procesado"
        doc.error = None
    db.session.commit()
    return jsonify(mov.to_dict()), 201


@bp.put("/movimientos/<int:mid>")
def editar_mov(mid):
    mov = db.get_or_404(Movimiento, mid)
    _rellenar_movimiento(request.get_json(force=True), mov)
    db.session.commit()
    return jsonify(mov.to_dict())


@bp.post("/movimientos/<int:mid>/revisado")
def marcar_revisado(mid):
    mov = db.get_or_404(Movimiento, mid)
    mov.revisar = False
    db.session.commit()
    return jsonify(mov.to_dict())


@bp.delete("/movimientos/<int:mid>")
def borrar_mov(mid):
    mov = db.get_or_404(Movimiento, mid)
    if mov.transferencia_id:
        Movimiento.query.filter_by(transferencia_id=mov.transferencia_id).delete()
    else:
        db.session.delete(mov)
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/transferencias")
def transferencia():
    d = request.get_json(force=True)
    origen = db.session.get(Cuenta, _int(d.get("origen_id")))
    destino = db.session.get(Cuenta, _int(d.get("destino_id")))
    if not origen or not destino:
        raise ErrorDatos("Elige la cuenta de origen y la de destino.")
    crear_transferencia(origen=origen, destino=destino, importe_cents=parse_importe(d.get("importe")),
                        fecha=parse_fecha(d.get("fecha")), descripcion=d.get("descripcion", ""))
    db.session.commit()
    return jsonify(ok=True), 201


@bp.get("/export.csv")
def exportar():
    q = _query_movimientos().order_by(Movimiento.fecha, Movimiento.id)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["fecha", "tipo", "importe", "cuenta", "categoria", "descripcion", "notas"])
    for m in q:
        w.writerow([m.fecha.isoformat(), m.tipo, f"{m.importe_cents / 100:.2f}".replace(".", ","), m.cuenta.nombre,
                    m.categoria.nombre if m.categoria else "", m.descripcion, m.notas or ""])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=movimientos-{date.today()}.csv"})


# ------------------------------------------------------------------ cuentas


def _rellenar_cuenta(c, d):
    nombre = (d.get("nombre") or "").strip()
    if not nombre:
        raise ErrorDatos("La cuenta necesita un nombre.")
    otra = Cuenta.query.filter(Cuenta.nombre == nombre, Cuenta.id != (c.id or 0)).first()
    if otra:
        raise ErrorDatos("Ya existe una cuenta con ese nombre.")
    c.nombre = nombre
    c.tipo = d.get("tipo") if d.get("tipo") in TIPOS_CUENTA else "corriente"
    c.color = d.get("color") or c.color or "#6366f1"
    c.icono = (d.get("icono") or "")[:8]
    c.saldo_inicial_cents = parse_importe(d.get("saldo_inicial") or 0)
    c.archivada = bool(d.get("archivada"))


@bp.post("/cuentas")
def crear_cuenta():
    c = Cuenta(orden=(db.session.query(func.max(Cuenta.orden)).scalar() or 0) + 1)
    _rellenar_cuenta(c, request.get_json(force=True))
    db.session.add(c)
    db.session.commit()
    return jsonify(c.to_dict()), 201


@bp.put("/cuentas/<int:cid>")
def editar_cuenta(cid):
    c = db.get_or_404(Cuenta, cid)
    _rellenar_cuenta(c, request.get_json(force=True))
    db.session.commit()
    return jsonify(c.to_dict())


@bp.delete("/cuentas/<int:cid>")
def borrar_cuenta(cid):
    c = db.get_or_404(Cuenta, cid)
    if Movimiento.query.filter_by(cuenta_id=cid).first():
        raise ErrorDatos("La cuenta tiene movimientos. Archívala en lugar de borrarla.")
    db.session.delete(c)
    db.session.commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ categorías


def _rellenar_categoria(c, d):
    nombre = (d.get("nombre") or "").strip()
    tipo = d.get("tipo")
    if not nombre or tipo not in ("ingreso", "gasto"):
        raise ErrorDatos("Indica nombre y tipo.")
    otra = Categoria.query.filter(Categoria.nombre == nombre, Categoria.tipo == tipo, Categoria.id != (c.id or 0)).first()
    if otra:
        raise ErrorDatos("Ya existe una categoría con ese nombre.")
    c.nombre, c.tipo = nombre, tipo
    c.color = d.get("color") or "#64748b"
    c.icono = (d.get("icono") or "")[:8]
    pres = d.get("presupuesto")
    c.presupuesto_cents = abs(parse_importe(pres)) if pres not in (None, "", 0, "0") and tipo == "gasto" else None


@bp.post("/categorias")
def crear_categoria():
    c = Categoria()
    _rellenar_categoria(c, request.get_json(force=True))
    db.session.add(c)
    db.session.commit()
    return jsonify(c.to_dict()), 201


@bp.put("/categorias/<int:cid>")
def editar_categoria(cid):
    c = db.get_or_404(Categoria, cid)
    _rellenar_categoria(c, request.get_json(force=True))
    db.session.commit()
    return jsonify(c.to_dict())


@bp.delete("/categorias/<int:cid>")
def borrar_categoria(cid):
    c = db.get_or_404(Categoria, cid)
    destino = buscar_categoria(None, c.tipo)
    if destino and destino.id == c.id:
        raise ErrorDatos("Esta es la categoría por defecto; no se puede borrar.")
    Movimiento.query.filter_by(categoria_id=cid).update({"categoria_id": destino.id if destino else None})
    db.session.delete(c)
    db.session.commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ documentos


@bp.get("/documentos")
def listar_documentos():
    docs = Documento.query.order_by(Documento.subido.desc()).limit(200).all()
    return jsonify([d.to_dict() for d in docs])


@bp.post("/documentos")
def subir_documentos():
    cuenta = db.session.get(Cuenta, _int(request.form.get("cuenta_id"))) if request.form.get("cuenta_id") else None
    resultados = []
    for archivo in request.files.getlist("archivos"):
        try:
            doc = guardar_documento(archivo.read(), archivo.filename, archivo.mimetype, origen="web")
            procesar_documento(doc, cuenta=cuenta)
            db.session.commit()
            resultados.append(doc.to_dict())
        except ErrorDatos as e:
            db.session.rollback()
            resultados.append({"nombre": archivo.filename, "estado": "error", "error": str(e)})
    if not resultados:
        raise ErrorDatos("No se ha recibido ningún archivo.")
    return jsonify(resultados), 201


@bp.post("/documentos/<int:did>/reprocesar")
def reprocesar(did):
    doc = db.get_or_404(Documento, did)
    Movimiento.query.filter_by(documento_id=did).delete()
    procesar_documento(doc)
    db.session.commit()
    return jsonify(doc.to_dict())


@bp.delete("/documentos/<int:did>")
def borrar_documento(did):
    doc = db.get_or_404(Documento, did)
    Movimiento.query.filter_by(documento_id=did).update({"documento_id": None})
    ruta = current_app.config["DOCS_DIR"] / doc.ruta
    db.session.delete(doc)
    db.session.commit()
    ruta.unlink(missing_ok=True)
    return jsonify(ok=True)


# ------------------------------------------------------------------ ajustes


@bp.post("/token")
def regenerar_token():
    return jsonify(token=nuevo_token())


@bp.post("/password")
def cambiar_password():
    from werkzeug.security import check_password_hash, generate_password_hash

    d = request.get_json(force=True)
    if not check_password_hash(Ajuste.get("password_hash"), d.get("actual", "")):
        raise ErrorDatos("La contraseña actual no es correcta.")
    if len(d.get("nueva", "")) < 8:
        raise ErrorDatos("La nueva contraseña debe tener al menos 8 caracteres.")
    Ajuste.set("password_hash", generate_password_hash(d["nueva"]))
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/ajustes")
def guardar_ajustes():
    d = request.get_json(force=True)
    if "cuenta_defecto" in d:
        Ajuste.set("cuenta_defecto", str(_int(d["cuenta_defecto"]) or ""))
    db.session.commit()
    return jsonify(ok=True)
