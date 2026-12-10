"""Lógica compartida entre la web y la API de los Atajos."""
import json
import re
import unicodedata
import uuid
from datetime import date, datetime
from pathlib import Path

from flask import current_app
from sqlalchemy import func

from .models import Ajuste, Categoria, Cuenta, Documento, Movimiento, db

MIME_PERMITIDOS = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/heic": ".heic",
    "image/heif": ".heif",
}
EXT_A_MIME = {v: k for k, v in MIME_PERMITIDOS.items()} | {".jpeg": "image/jpeg"}


class ErrorDatos(ValueError):
    """Error de validación con mensaje apto para el usuario."""


# ---------------------------------------------------------------- parsing


def normaliza(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c)).lower().strip()


def parse_importe(valor) -> int:
    """Convierte '12,50', '1.234,56 €', '-8.5' o 12.5 en céntimos (con signo)."""
    if valor is None or valor == "":
        raise ErrorDatos("Falta el importe.")
    if isinstance(valor, (int, float)):
        return int(round(float(valor) * 100))
    s = str(valor).strip().replace("€", "").replace("EUR", "").replace(" ", "").replace(" ", "")
    negativo = s.startswith("-")
    s = s.lstrip("+-")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        cents = int(round(float(s) * 100))
    except ValueError:
        raise ErrorDatos(f"Importe no válido: {valor}") from None
    return -cents if negativo else cents


def parse_fecha(valor) -> date:
    if valor in (None, "", "hoy"):
        return date.today()
    if isinstance(valor, date):
        return valor
    s = str(valor).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)  # ISO, también '2026-12-09T10:00:00+01:00'
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s)
    if m:
        anio = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        return date(anio, int(m[2]), int(m[1]))
    raise ErrorDatos(f"Fecha no válida: {valor}")


# ---------------------------------------------------------------- búsquedas


def buscar_categoria(nombre: str | None, tipo: str) -> Categoria | None:
    if tipo not in ("ingreso", "gasto"):
        return None
    cats = Categoria.query.filter_by(tipo=tipo).all()
    if nombre:
        n = normaliza(nombre)
        for c in cats:
            if normaliza(c.nombre) == n:
                return c
        for c in cats:
            cn = normaliza(c.nombre)
            if n and (cn.startswith(n) or n in cn or cn in n):
                return c
    defecto = "otros gastos" if tipo == "gasto" else "otros ingresos"
    return next((c for c in cats if normaliza(c.nombre) == defecto), cats[0] if cats else None)


def cuenta_por_defecto() -> Cuenta:
    cid = Ajuste.get("cuenta_defecto")
    c = db.session.get(Cuenta, int(cid)) if cid else None
    if c is None or c.archivada:
        c = Cuenta.query.filter_by(archivada=False).order_by(Cuenta.orden, Cuenta.id).first()
    if c is None:
        raise ErrorDatos("No hay ninguna cuenta creada.")
    return c


def buscar_cuenta(nombre_o_id) -> Cuenta:
    if nombre_o_id in (None, ""):
        return cuenta_por_defecto()
    if str(nombre_o_id).isdigit():
        c = db.session.get(Cuenta, int(nombre_o_id))
        if c:
            return c
    n = normaliza(str(nombre_o_id))
    for c in Cuenta.query.all():
        if normaliza(c.nombre) == n:
            return c
    for c in Cuenta.query.all():
        if n in normaliza(c.nombre):
            return c
    raise ErrorDatos(f"No existe la cuenta «{nombre_o_id}».")


# ---------------------------------------------------------------- movimientos


def crear_movimiento(
    *, tipo, importe_cents, fecha=None, descripcion="", cuenta=None, categoria=None,
    notas=None, origen="web", documento_id=None, revisar=False,
) -> Movimiento:
    if tipo not in ("ingreso", "gasto"):
        raise ErrorDatos("El tipo debe ser «ingreso» o «gasto».")
    importe_cents = abs(int(importe_cents))
    if importe_cents == 0:
        raise ErrorDatos("El importe no puede ser 0.")
    mov = Movimiento(
        tipo=tipo,
        importe_cents=importe_cents if tipo == "ingreso" else -importe_cents,
        fecha=fecha or date.today(),
        descripcion=(descripcion or "").strip()[:255],
        notas=notas,
        cuenta=cuenta or cuenta_por_defecto(),
        categoria=categoria,
        origen=origen,
        documento_id=documento_id,
        revisar=revisar,
    )
    db.session.add(mov)
    return mov


def crear_transferencia(*, origen: Cuenta, destino: Cuenta, importe_cents: int, fecha=None, descripcion="") -> str:
    if origen.id == destino.id:
        raise ErrorDatos("La cuenta de origen y destino no pueden ser la misma.")
    importe_cents = abs(int(importe_cents))
    if importe_cents == 0:
        raise ErrorDatos("El importe no puede ser 0.")
    tid = uuid.uuid4().hex
    desc = descripcion or f"Transferencia {origen.nombre} → {destino.nombre}"
    fecha = fecha or date.today()
    db.session.add(Movimiento(tipo="transferencia", importe_cents=-importe_cents, fecha=fecha,
                              descripcion=desc, cuenta=origen, transferencia_id=tid))
    db.session.add(Movimiento(tipo="transferencia", importe_cents=importe_cents, fecha=fecha,
                              descripcion=desc, cuenta=destino, transferencia_id=tid))
    return tid


def saldos_cuentas(hasta: date | None = None) -> dict[int, int]:
    q = db.session.query(Movimiento.cuenta_id, func.coalesce(func.sum(Movimiento.importe_cents), 0))
    if hasta:
        q = q.filter(Movimiento.fecha <= hasta)
    sumas = dict(q.group_by(Movimiento.cuenta_id).all())
    return {c.id: c.saldo_inicial_cents + int(sumas.get(c.id, 0)) for c in Cuenta.query.all()}


# ---------------------------------------------------------------- documentos


def guardar_documento(datos: bytes, nombre: str, mime: str | None, origen: str = "web") -> Documento:
    ext = Path(nombre or "").suffix.lower()
    mime = (mime or "").split(";")[0].strip().lower()
    if mime not in MIME_PERMITIDOS:
        mime = EXT_A_MIME.get(ext, mime)
    if mime not in MIME_PERMITIDOS:
        if datos[:4] == b"%PDF":
            mime = "application/pdf"
        elif datos[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        elif datos[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        else:
            raise ErrorDatos("Formato no admitido. Sube un PDF o una imagen (JPG, PNG, WEBP).")
    if not datos:
        raise ErrorDatos("El archivo está vacío.")
    hoy = date.today()
    rel = Path(f"{hoy:%Y}/{hoy:%m}/{uuid.uuid4().hex}{MIME_PERMITIDOS[mime]}")
    destino = current_app.config["DOCS_DIR"] / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(datos)
    doc = Documento(nombre_original=(nombre or rel.name)[:255], ruta=rel.as_posix(), mime=mime,
                    tamano=len(datos), origen=origen)
    db.session.add(doc)
    db.session.flush()
    return doc


def procesar_documento(doc: Documento, cuenta: Cuenta | None = None, tipo_forzado: str | None = None) -> Movimiento | None:
    """Analiza el documento y, si encuentra un importe, crea el movimiento."""
    from .analizador import ErrorAnalisis, analizar

    categorias = Categoria.query.order_by(Categoria.tipo, Categoria.nombre).all()
    ruta = current_app.config["DOCS_DIR"] / doc.ruta
    try:
        datos = analizar(ruta, doc.mime, categorias)
    except ErrorAnalisis as e:
        doc.estado = "revisar"
        doc.error = str(e)
        return None
    except Exception as e:  # noqa: BLE001 - cualquier fallo inesperado se guarda para revisarlo
        current_app.logger.exception("Error analizando documento %s", doc.id)
        doc.estado = "error"
        doc.error = f"Error inesperado: {e}"
        return None

    doc.motor = datos.get("motor")
    doc.datos_json = json.dumps(datos, ensure_ascii=False)
    tipo = tipo_forzado or datos.get("tipo")
    importe = datos.get("importe")
    if tipo not in ("ingreso", "gasto") or not importe:
        doc.estado = "revisar"
        doc.error = "No se ha encontrado un importe claro."
        return None

    try:
        fecha = parse_fecha(datos.get("fecha"))
    except ErrorDatos:
        fecha = date.today()
    descripcion = datos.get("descripcion") or datos.get("emisor") or doc.nombre_original
    notas = datos.get("notas") or None
    mov = crear_movimiento(
        tipo=tipo,
        importe_cents=parse_importe(importe),
        fecha=fecha,
        descripcion=descripcion,
        cuenta=cuenta,
        categoria=buscar_categoria(datos.get("categoria"), tipo),
        notas=notas,
        origen="documento",
        documento_id=doc.id,
        revisar=datos.get("confianza") != "alta",
    )
    doc.estado = "procesado"
    doc.error = None
    return mov


def eur(cents: int) -> str:
    """Formato español: 1.234,56 €"""
    s = f"{abs(cents) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'-' if cents < 0 else ''}{s} €"


def ahora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
