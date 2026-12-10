"""Comandos de mantenimiento:  flask --app wsgi <comando>"""
import sqlite3
from datetime import datetime

import click
from flask import current_app
from werkzeug.security import generate_password_hash

from .auth import nuevo_token
from .models import Ajuste, db


def register_cli(app):
    @app.cli.command("backup")
    @click.option("--conservar", default=30, help="Número de copias a conservar")
    def backup(conservar):
        """Copia de seguridad consistente de la base de datos."""
        data_dir = current_app.config["DATA_DIR"]
        destino = data_dir / "backups" / f"finanzas-{datetime.now():%Y%m%d-%H%M%S}.db"
        origen = sqlite3.connect(data_dir / "finanzas.db")
        with sqlite3.connect(destino) as copia:
            origen.backup(copia)
        origen.close()
        copias = sorted((data_dir / "backups").glob("finanzas-*.db"))
        for vieja in copias[:-conservar]:
            vieja.unlink()
        click.echo(f"Copia creada: {destino}")

    @app.cli.command("password")
    @click.password_option()
    def password(password):
        """Cambia la contraseña de acceso a la web."""
        Ajuste.set("password_hash", generate_password_hash(password))
        db.session.commit()
        click.echo("Contraseña actualizada.")

    @app.cli.command("token")
    def token():
        """Genera un token nuevo para los Atajos del iPhone (invalida el anterior)."""
        click.echo(nuevo_token())
