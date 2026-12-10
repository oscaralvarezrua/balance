"""Pruebas de humo: python -m pytest -q  (o python tests/test_app.py)"""
import io
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pdf_con_texto(lineas):
    """PDF mínimo con texto real (sin dependencias)."""
    contenido = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(f"({l}) Tj T*" for l in lineas) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(contenido)} >>\nstream\n{contenido}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode() + "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    out += f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def crear_app():
    tmp = tempfile.mkdtemp()
    os.environ["FINANZAS_DATA_DIR"] = tmp
    for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        os.environ.pop(v, None)
    from finanzas import create_app
    import finanzas
    finanzas.load_dotenv = lambda *a, **k: None  # que no lea el .env real
    return create_app()


def test_flujo_completo():
    app = crear_app()
    c = app.test_client()
    H = {"X-Requested-With": "finanzas"}

    # sin usuario -> setup
    assert c.get("/").status_code == 302
    r = c.post("/setup", data={"password": "contraseña1", "password2": "contraseña1"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/ajustes")
    r = c.get("/ajustes")
    html = r.get_data(as_text=True)
    token = html.split('id="token">')[1].split("<")[0]
    assert token.startswith("fin_")
    A = {"Authorization": f"Bearer {token}"}

    # páginas
    for p in ["/", "/movimientos", "/cuentas", "/categorias", "/documentos", "/ajustes"]:
        assert c.get(p).status_code == 200, p

    # API de Atajos
    assert c.post("/api/v1/movimientos", json={"importe": "12,50"}).status_code == 401
    r = c.post("/api/v1/movimientos", headers=A, json={"importe": "12,50", "tipo": "gasto", "categoria": "super", "descripcion": "Mercadona"})
    assert r.status_code == 201, r.json
    assert r.json["movimiento"]["categoria"]["nombre"] == "Supermercado"
    assert r.json["movimiento"]["importe"] == -12.5
    r = c.post("/api/v1/movimientos", headers=A, data={"importe": "1.850,30", "tipo": "ingreso", "categoria": "nomina", "fecha": "2026-11-30T09:00:00+01:00"})
    assert r.status_code == 201 and r.json["movimiento"]["importe"] == 1850.3 and r.json["movimiento"]["fecha"] == "2026-11-30"
    assert c.post("/api/v1/movimientos", headers=A, json={"importe": "abc"}).status_code == 400
    assert c.post("/api/v1/movimientos", headers=A, json={"importe": "5", "cuenta": "No existe"}).status_code == 400
    r = c.get("/api/v1/resumen", headers=A)
    assert r.status_code == 200 and "Ingresos" in r.json["mensaje"]
    assert "Supermercado" in c.get("/api/v1/categorias?tipo=gasto", headers=A).json

    # documento: nómina en PDF analizada en local
    pdf = pdf_con_texto(["ACME SOLUCIONES SL", "RECIBO DE SALARIOS - NOMINA", "Periodo 01/11/2026 a 30/11/2026",
                         "Total devengado 2.400,00", "LIQUIDO A PERCIBIR 1.912,45"])
    r = c.post("/api/v1/documentos", headers=A, data={"archivo": (io.BytesIO(pdf), "nomina.pdf", "application/pdf")})
    assert r.status_code == 201, r.json
    mov = r.json["movimiento"]
    assert mov["tipo"] == "ingreso" and mov["importe"] == 1912.45 and mov["categoria"]["nombre"] == "Nómina", mov

    # factura en PDF
    pdf = pdf_con_texto(["Iberdrola Clientes SAU", "Factura electricidad", "Fecha emision 05/12/2026",
                         "Base imponible 50,00", "IVA 21% 10,50", "TOTAL FACTURA 60,50 EUR"])
    r = c.post("/api/web/documentos", headers=H, data={"archivos": (io.BytesIO(pdf), "luz.pdf", "application/pdf")})
    assert r.status_code == 201, r.json
    d = r.json[0]
    assert d["estado"] == "procesado" and d["movimiento"]["importe"] == -60.5 and d["movimiento"]["categoria"]["nombre"] == "Suministros", d

    # foto sin Claude -> se guarda para revisar
    r = c.post("/api/v1/documentos", headers=A, data={"archivo": (io.BytesIO(b"\xff\xd8\xff\xe0fake"), "ticket.jpg", "image/jpeg")})
    assert r.status_code == 202 and r.json["ok"] is False

    # web: stats, listado, transferencia, CRUD
    st = c.get("/api/web/stats?anio=2026").json
    assert st["kpis"]["ingresos"] == 1850.3 + 1912.45
    assert round(st["kpis"]["gastos"], 2) == 73.0
    cuentas = c.get("/api/web/meta").json["cuentas"]
    r = c.post("/api/web/transferencias", headers=H, json={"importe": "500", "origen_id": cuentas[0]["id"], "destino_id": cuentas[1]["id"], "fecha": "2026-12-01"})
    assert r.status_code == 201
    st2 = c.get("/api/web/stats?anio=2026").json
    assert st2["kpis"]["ingresos"] == st["kpis"]["ingresos"]  # la transferencia no es ingreso
    lst = c.get("/api/web/movimientos?anio=todos").json
    assert lst["total"] == 6
    assert c.post("/api/web/movimientos", json={"tipo": "gasto", "importe": "3"}).status_code == 400  # sin cabecera CSRF
    r = c.post("/api/web/movimientos", headers=H, json={"tipo": "gasto", "importe": "3,20", "fecha": "2026-12-02", "descripcion": "Café"})
    assert r.status_code == 201
    mid = r.json["id"]
    r = c.put(f"/api/web/movimientos/{mid}", headers=H, json={"tipo": "gasto", "importe": "3,40", "fecha": "2026-12-02", "descripcion": "Café"})
    assert r.json["importe"] == -3.4
    assert c.delete(f"/api/web/movimientos/{mid}", headers=H).status_code == 200
    r = c.post("/api/web/categorias", headers=H, json={"tipo": "gasto", "nombre": "Gimnasio", "color": "#123456", "presupuesto": "40"})
    assert r.status_code == 201 and r.json["presupuesto"] == 40
    assert "text/csv" in c.get("/api/web/export.csv?anio=todos").content_type
    r = app.test_cli_runner().invoke(args=["backup"])
    assert "Copia creada" in r.output, r.output
    print("OK")


if __name__ == "__main__":
    test_flujo_completo()


def test_analisis_claude_simulado(monkeypatch=None):
    """Comprueba el camino de Claude con un cliente simulado (sin llamar a la API)."""
    import json
    from types import SimpleNamespace

    import anthropic

    app = crear_app()
    llamadas = []

    class Falso:
        def __init__(self, **kw):
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
            self.messages = SimpleNamespace(create=self._create)

        def _create(self, **kw):
            llamadas.append(kw)
            datos = {"tipo": "gasto", "importe": 42.9, "fecha": "2026-12-03", "emisor": "Mercadona",
                     "descripcion": "Compra semanal · Mercadona", "categoria": "Supermercado", "confianza": "alta", "notas": ""}
            return SimpleNamespace(stop_reason="end_turn", model=kw["model"],
                                   content=[SimpleNamespace(type="text", text=json.dumps(datos))])

    original = anthropic.Anthropic
    anthropic.Anthropic = Falso
    os.environ["ANTHROPIC_API_KEY"] = "sk-prueba"
    try:
        with app.app_context():
            from finanzas.models import db
            from finanzas.services import guardar_documento, procesar_documento
            doc = guardar_documento(b"\xff\xd8\xff\xe0fake", "ticket.jpg", "image/jpeg")
            mov = procesar_documento(doc)
            db.session.commit()
            assert mov is not None and mov.importe_cents == -4290 and mov.categoria.nombre == "Supermercado" and not mov.revisar
            kw = llamadas[0]
            assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
            assert kw["messages"][0]["content"][0]["type"] == "image"
            assert kw["output_config"]["format"]["type"] == "json_schema"
    finally:
        anthropic.Anthropic = original
        os.environ.pop("ANTHROPIC_API_KEY", None)
    print("OK claude simulado")


if __name__ == "__main__":
    test_analisis_claude_simulado()
