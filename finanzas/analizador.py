"""Análisis de nóminas, facturas y tickets.

Dos motores:
  * Claude (si hay ANTHROPIC_API_KEY): lee PDFs y fotos y devuelve los datos en JSON estructurado.
  * Local (sin clave): extrae el texto de los PDF con pypdf y aplica reglas sencillas.
    Las fotos sin Claude se guardan para revisarlas a mano.
"""
import base64
import json
import os
import re
from datetime import date
from pathlib import Path

from flask import current_app


class ErrorAnalisis(Exception):
    """No se ha podido analizar el documento (mensaje apto para el usuario)."""


def claude_disponible() -> bool:
    return any(os.environ.get(v) for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"))


def _imagen_para_claude(ruta: Path, mime: str) -> tuple[bytes, str]:
    """Convierte HEIC a JPEG y reduce fotos grandes (la API admite ~5 MB por imagen)."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        if mime in ("image/heic", "image/heif"):
            raise ErrorAnalisis("Instala Pillow y pillow-heif para analizar fotos HEIC del iPhone.") from None
        return ruta.read_bytes(), mime
    if mime in ("image/heic", "image/heif"):
        try:
            from pillow_heif import register_heif_opener

            register_heif_opener()
        except ImportError:
            raise ErrorAnalisis("Falta pillow-heif para leer fotos HEIC. En el Atajo, convierte la imagen a JPEG.") from None
    datos = ruta.read_bytes()
    if mime in ("image/jpeg", "image/png", "image/webp", "image/gif") and len(datos) < 3_500_000:
        return datos, mime
    import io

    with Image.open(ruta) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((2200, 2200))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
    return buf.getvalue(), "image/jpeg"


def analizar(ruta: Path, mime: str, categorias) -> dict:
    if claude_disponible():
        try:
            return _analizar_claude(ruta, mime, categorias)
        except ErrorAnalisis:
            raise
        except Exception as e:  # noqa: BLE001
            current_app.logger.warning("Claude no disponible (%s); uso el analizador local", e)
            if mime != "application/pdf":
                raise ErrorAnalisis(f"No se pudo analizar la imagen con Claude: {e}") from e
    if mime == "application/pdf":
        return _analizar_local_pdf(ruta, categorias)
    raise ErrorAnalisis(
        "Para analizar fotos automáticamente configura ANTHROPIC_API_KEY. "
        "El archivo se ha guardado: crea el movimiento a mano desde «Documentos»."
    )


# ===================================================================== Claude

SISTEMA = """Eres un asistente contable que extrae datos de documentos financieros personales \
(nóminas, facturas, tickets de compra, recibos bancarios) de un usuario en España.

Reglas:
- tipo: "ingreso" si el usuario RECIBE dinero (nómina, factura emitida por él, devolución, transferencia recibida); \
"gasto" si lo PAGA (factura de un proveedor, ticket, recibo).
- importe: número positivo en euros con punto decimal.
  · Nómina: el LÍQUIDO A PERCIBIR (neto que llega a la cuenta), nunca el bruto.
  · Factura o ticket: el TOTAL final a pagar, impuestos incluidos.
- fecha: formato YYYY-MM-DD. Nómina: último día del periodo liquidado o fecha de pago si aparece. \
Factura: fecha de emisión o de cargo. Si no aparece, cadena vacía.
- emisor: empresa o comercio que emite el documento.
- descripcion: corta y útil para un listado, p. ej. "Nómina noviembre 2026 · Acme SL" o "Factura luz octubre · Iberdrola".
- categoria: elige exactamente una de la lista permitida, coherente con el tipo.
- confianza: "alta" si el importe y el tipo son inequívocos; "media" o "baja" si has tenido que suponer algo.
- notas: desglose breve relevante (bruto, IRPF, Seguridad Social, base imponible, IVA, nº de factura...)."""


def _esquema(nombres_categorias: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "tipo": {"type": "string", "enum": ["ingreso", "gasto"]},
            "importe": {"type": "number"},
            "fecha": {"type": "string"},
            "emisor": {"type": "string"},
            "descripcion": {"type": "string"},
            "categoria": {"type": "string", "enum": nombres_categorias},
            "confianza": {"type": "string", "enum": ["alta", "media", "baja"]},
            "notas": {"type": "string"},
        },
        "required": ["tipo", "importe", "fecha", "emisor", "descripcion", "categoria", "confianza", "notas"],
        "additionalProperties": False,
    }


def _analizar_claude(ruta: Path, mime: str, categorias) -> dict:
    import anthropic

    if mime == "application/pdf":
        data = base64.standard_b64encode(ruta.read_bytes()).decode("utf-8")
        bloque = {"type": "document", "source": {"type": "base64", "media_type": mime, "data": data}}
    else:
        contenido, mime_img = _imagen_para_claude(ruta, mime)
        data = base64.standard_b64encode(contenido).decode("utf-8")
        bloque = {"type": "image", "source": {"type": "base64", "media_type": mime_img, "data": data}}

    lista = "\n".join(f"- {c.nombre} ({c.tipo})" for c in categorias)
    peticion = dict(
        model=current_app.config["CLAUDE_MODEL"],
        max_tokens=16000,
        system=SISTEMA,
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": _esquema([c.nombre for c in categorias])},
        },
        messages=[{
            "role": "user",
            "content": [
                bloque,
                {"type": "text", "text": f"Categorías permitidas:\n{lista}\n\nExtrae los datos de este documento. "
                                         f"Hoy es {date.today().isoformat()}."},
            ],
        }],
    )

    client = anthropic.Anthropic(timeout=120)
    try:
        # Si el modelo rechaza la petición, la API reintenta automáticamente con otro modelo.
        resp = client.beta.messages.create(**peticion, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.BadRequestError:
        resp = client.messages.create(**peticion)

    if resp.stop_reason == "refusal":
        raise ErrorAnalisis("Claude no ha podido procesar este documento.")
    if resp.stop_reason == "max_tokens":
        raise ErrorAnalisis("La respuesta del análisis quedó incompleta.")
    texto = next((b.text for b in resp.content if b.type == "text"), None)
    if not texto:
        raise ErrorAnalisis("El análisis no devolvió datos.")
    datos = json.loads(texto)
    datos["motor"] = "claude"
    datos["modelo"] = resp.model
    return datos


# ===================================================================== Local

_NUM = r"(\d{1,3}(?:[.\s]\d{3})*,\d{2}|\d+[.,]\d{2})"
_CLAVES_NOMINA = r"l[ií]quido\s+(?:total\s+)?a\s+percibir|total\s+a\s+percibir|neto\s+a\s+percibir|l[ií]quido\s+total"
_CLAVES_FACTURA = r"total\s+factura|importe\s+total|total\s+a\s+pagar|total\s+\(?eur|total\s+recibo|total\s+€|total"

_PALABRAS_CATEGORIA = {
    "Supermercado": ["mercadona", "carrefour", "lidl", "aldi", "dia ", "eroski", "alcampo", "consum", "supermerc", "bonpreu"],
    "Suministros": ["iberdrola", "endesa", "naturgy", "repsol luz", "holaluz", "electricidad", "energia", "gas natural", "agua", "canal de isabel"],
    "Suscripciones": ["netflix", "spotify", "hbo", "disney", "amazon prime", "movistar", "vodafone", "orange", "digi", "fibra", "telefonia"],
    "Transporte": ["renfe", "cabify", "uber", "gasolin", "cepsa", "bp ", "galp", "parking", "metro", "itv", "taller"],
    "Restaurantes": ["restaurante", "bar ", "cafeteria", "glovo", "just eat", "burger", "pizz"],
    "Salud": ["farmacia", "clinica", "dental", "medic", "optica"],
    "Seguros": ["seguro", "mapfre", "allianz", "axa", "mutua", "sanitas", "adeslas"],
    "Vivienda": ["alquiler", "comunidad de propietarios", "hipoteca", "ibi"],
    "Ropa": ["zara", "primark", "decathlon", "h&m", "mango", "pull&bear"],
}


def _a_numero(s: str) -> float:
    s = s.replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return float(s)


def _importe_tras(texto: str, claves: str) -> float | None:
    candidatos = []
    for m in re.finditer(claves, texto, re.IGNORECASE):
        trozo = texto[m.end(): m.end() + 120]
        n = re.search(_NUM, trozo)
        if n:
            candidatos.append(_a_numero(n.group(1)))
    if not candidatos:
        return None
    # En facturas el total suele ser la última aparición; en nóminas la primera
    return candidatos[-1]


def _analizar_local_pdf(ruta: Path, categorias) -> dict:
    from pypdf import PdfReader

    try:
        texto = "\n".join((p.extract_text() or "") for p in PdfReader(str(ruta)).pages[:10])
    except Exception as e:  # noqa: BLE001
        raise ErrorAnalisis(f"No se pudo leer el PDF: {e}") from e
    if len(texto.strip()) < 20:
        raise ErrorAnalisis("El PDF no contiene texto (parece escaneado). Configura ANTHROPIC_API_KEY para analizarlo.")

    t_norm = texto.lower()
    es_nomina = bool(re.search(r"n[oó]mina|" + _CLAVES_NOMINA + r"|devengos|seguridad social", t_norm))
    if es_nomina:
        tipo, importe, categoria = "ingreso", _importe_tras(texto, _CLAVES_NOMINA), "Nómina"
    else:
        tipo, importe = "gasto", _importe_tras(texto, _CLAVES_FACTURA)
        categoria = next((cat for cat, palabras in _PALABRAS_CATEGORIA.items()
                          if any(p in t_norm for p in palabras)), "Otros gastos")

    fecha = ""
    m = re.search(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})\b", texto) or re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", texto)
    if m:
        g = m.groups()
        fecha = f"{g[0]}-{g[1]}-{g[2]}" if len(g[0]) == 4 else f"{g[2]}-{int(g[1]):02d}-{int(g[0]):02d}"

    emisor = next((linea.strip() for linea in texto.splitlines() if len(linea.strip()) > 3), "")[:80]
    nombres = {c.nombre for c in categorias}
    return {
        "tipo": tipo,
        "importe": importe,
        "fecha": fecha,
        "emisor": emisor,
        "descripcion": ("Nómina" if es_nomina else "Factura") + (f" · {emisor}" if emisor else ""),
        "categoria": categoria if categoria in nombres else "",
        "confianza": "media" if importe else "baja",
        "notas": "Analizado en local con reglas automáticas: revisa importe y fecha.",
        "motor": "local",
    }
