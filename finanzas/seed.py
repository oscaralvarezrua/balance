"""Datos iniciales: cuentas y categorías por defecto la primera vez que arranca la app."""
from .models import Categoria, Cuenta, db

CUENTAS = [
    ("Cuenta corriente", "corriente", "#1d5fd6"),
    ("Ahorro", "ahorro", "#2f7a45"),
    ("Efectivo", "efectivo", "#b45309"),
]

GASTOS = [
    ("Vivienda", "#2a8798"),
    ("Supermercado", "#22c55e"),
    ("Restaurantes", "#f97316"),
    ("Transporte", "#0ea5e9"),
    ("Suministros", "#eab308"),
    ("Salud", "#ef4444"),
    ("Ocio", "#ec4899"),
    ("Ropa", "#be185d"),
    ("Suscripciones", "#14b8a6"),
    ("Viajes", "#3b82f6"),
    ("Educación", "#4d7c0f"),
    ("Regalos", "#f43f5e"),
    ("Impuestos", "#78716c"),
    ("Seguros", "#0891b2"),
    ("Mascotas", "#d97706"),
    ("Otros gastos", "#64748b"),
]

INGRESOS = [
    ("Nómina", "#10b981"),
    ("Freelance", "#06b6d4"),
    ("Intereses y dividendos", "#84cc16"),
    ("Reembolsos", "#a3a3a3"),
    ("Regalos recibidos", "#f472b6"),
    ("Otros ingresos", "#22d3ee"),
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
