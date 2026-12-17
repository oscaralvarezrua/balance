"""Datos iniciales: cuentas y categorías por defecto la primera vez que arranca la app."""
from .models import Categoria, Cuenta, db

CUENTAS = [
    ("Cuenta corriente", "corriente", "#2a7f7a"),
    ("Ahorro", "ahorro", "#6fa50f"),
    ("Efectivo", "efectivo", "#c08425"),
]

GASTOS = [
    ("Vivienda", "#2a7f7a"),
    ("Supermercado", "#6fa50f"),
    ("Restaurantes", "#d1711f"),
    ("Transporte", "#3b7fa8"),
    ("Suministros", "#c09320"),
    ("Salud", "#c0453a"),
    ("Ocio", "#b2558f"),
    ("Ropa", "#8f4a7d"),
    ("Suscripciones", "#2f8f7b"),
    ("Viajes", "#4a72c4"),
    ("Educación", "#4d7c0f"),
    ("Regalos", "#cf5a5a"),
    ("Impuestos", "#7d7a68"),
    ("Seguros", "#2e7f95"),
    ("Mascotas", "#b57b2a"),
    ("Otros gastos", "#8a8778"),
]

INGRESOS = [
    ("Nómina", "#5c9b0e"),
    ("Freelance", "#2f8f7b"),
    ("Intereses y dividendos", "#8bbd20"),
    ("Reembolsos", "#9a9788"),
    ("Regalos recibidos", "#b2558f"),
    ("Otros ingresos", "#3b8fa0"),
]


def seed_inicial():
    if Cuenta.query.first() is None:
        for i, (nombre, tipo, color) in enumerate(CUENTAS):
            db.session.add(Cuenta(nombre=nombre, tipo=tipo, color=color, orden=i))
    if Categoria.query.first() is None:
        for nombre, color in GASTOS:
            db.session.add(Categoria(nombre=nombre, tipo="gasto", color=color))
        for nombre, color in INGRESOS:
            db.session.add(Categoria(nombre=nombre, tipo="ingreso", color=color))
    db.session.commit()
