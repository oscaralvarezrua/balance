"""Modelos de datos. Los importes se guardan en céntimos (enteros) para evitar errores de redondeo.

Convención de signo en Movimiento.importe_cents:
  ingreso  -> positivo
  gasto    -> negativo
  transferencia -> dos movimientos enlazados (uno negativo en la cuenta origen, otro positivo en la destino)
El saldo de una cuenta es saldo_inicial + suma de sus movimientos.
"""
from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

TIPOS_CUENTA = {
    "corriente": "Corriente",
    "ahorro": "Ahorro",
    "inversion": "Inversión",
    "efectivo": "Efectivo",
    "tarjeta": "Tarjeta",
}
TIPOS_MOVIMIENTO = ("ingreso", "gasto", "transferencia")


def ahora():
    return datetime.now().replace(microsecond=0)


class Cuenta(db.Model):
    __tablename__ = "cuentas"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), unique=True, nullable=False)
    tipo = db.Column(db.String(20), nullable=False, default="corriente")
    color = db.Column(db.String(9), nullable=False, default="#1d5fd6")
    icono = db.Column(db.String(8), nullable=False, default="")
    saldo_inicial_cents = db.Column(db.Integer, nullable=False, default=0)
    archivada = db.Column(db.Boolean, nullable=False, default=False)
    orden = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self, saldo_cents=None):
        d = {
            "id": self.id,
            "nombre": self.nombre,
            "tipo": self.tipo,
            "tipo_label": TIPOS_CUENTA.get(self.tipo, self.tipo),
            "color": self.color,
            "icono": self.icono,
            "saldo_inicial": self.saldo_inicial_cents / 100,
            "archivada": self.archivada,
        }
        if saldo_cents is not None:
            d["saldo"] = saldo_cents / 100
        return d


class Categoria(db.Model):
    __tablename__ = "categorias"
    __table_args__ = (db.UniqueConstraint("nombre", "tipo"),)
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    tipo = db.Column(db.String(10), nullable=False)  # ingreso | gasto
    color = db.Column(db.String(9), nullable=False, default="#64748b")
    icono = db.Column(db.String(8), nullable=False, default="")
    presupuesto_cents = db.Column(db.Integer, nullable=True)  # presupuesto mensual (solo gastos)

    def to_dict(self):
        return {
            "id": self.id,
            "nombre": self.nombre,
            "tipo": self.tipo,
            "color": self.color,
            "icono": self.icono,
            "presupuesto": (self.presupuesto_cents / 100) if self.presupuesto_cents else None,
        }


class Documento(db.Model):
    __tablename__ = "documentos"
    id = db.Column(db.Integer, primary_key=True)
    nombre_original = db.Column(db.String(255), nullable=False)
    ruta = db.Column(db.String(255), nullable=False)  # relativa a DOCS_DIR
    mime = db.Column(db.String(80), nullable=False)
    tamano = db.Column(db.Integer, nullable=False, default=0)
    subido = db.Column(db.DateTime, nullable=False, default=ahora)
    estado = db.Column(db.String(12), nullable=False, default="pendiente")  # procesado | revisar | error
    motor = db.Column(db.String(12), nullable=True)  # claude | local
    datos_json = db.Column(db.Text, nullable=True)
    error = db.Column(db.Text, nullable=True)
    origen = db.Column(db.String(12), nullable=False, default="web")

    def to_dict(self):
        import json

        mov = Movimiento.query.filter_by(documento_id=self.id).first()
        return {
            "id": self.id,
            "nombre": self.nombre_original,
            "mime": self.mime,
            "tamano": self.tamano,
            "subido": self.subido.isoformat(timespec="minutes"),
            "estado": self.estado,
            "motor": self.motor,
            "datos": json.loads(self.datos_json) if self.datos_json else None,
            "error": self.error,
            "origen": self.origen,
            "movimiento": mov.to_dict() if mov else None,
        }


class Movimiento(db.Model):
    __tablename__ = "movimientos"
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.Date, nullable=False, default=date.today, index=True)
    importe_cents = db.Column(db.Integer, nullable=False)
    tipo = db.Column(db.String(14), nullable=False, index=True)
    descripcion = db.Column(db.String(255), nullable=False, default="")
    notas = db.Column(db.Text, nullable=True)
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuentas.id", ondelete="RESTRICT"), nullable=False, index=True)
    categoria_id = db.Column(db.Integer, db.ForeignKey("categorias.id", ondelete="SET NULL"), nullable=True, index=True)
    transferencia_id = db.Column(db.String(32), nullable=True, index=True)
    documento_id = db.Column(db.Integer, db.ForeignKey("documentos.id", ondelete="SET NULL"), nullable=True)
    origen = db.Column(db.String(12), nullable=False, default="web")  # web | atajo | documento
    revisar = db.Column(db.Boolean, nullable=False, default=False)
    creado = db.Column(db.DateTime, nullable=False, default=ahora)

    cuenta = db.relationship("Cuenta", lazy="joined")
    categoria = db.relationship("Categoria", lazy="joined")

    def to_dict(self):
        return {
            "id": self.id,
            "fecha": self.fecha.isoformat(),
            "importe": self.importe_cents / 100,
            "tipo": self.tipo,
            "descripcion": self.descripcion,
            "notas": self.notas,
            "cuenta": {"id": self.cuenta.id, "nombre": self.cuenta.nombre, "color": self.cuenta.color, "icono": self.cuenta.icono},
            "categoria": (
                {"id": self.categoria.id, "nombre": self.categoria.nombre, "color": self.categoria.color, "icono": self.categoria.icono}
                if self.categoria
                else None
            ),
            "transferencia_id": self.transferencia_id,
            "documento_id": self.documento_id,
            "origen": self.origen,
            "revisar": self.revisar,
        }


class Ajuste(db.Model):
    __tablename__ = "ajustes"
    clave = db.Column(db.String(60), primary_key=True)
    valor = db.Column(db.Text, nullable=True)

    @staticmethod
    def get(clave, defecto=None):
        a = db.session.get(Ajuste, clave)
        return a.valor if a and a.valor is not None else defecto

    @staticmethod
    def set(clave, valor):
        a = db.session.get(Ajuste, clave)
        if a is None:
            a = Ajuste(clave=clave)
            db.session.add(a)
        a.valor = valor
