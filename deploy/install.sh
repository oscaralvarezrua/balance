#!/usr/bin/env bash
# Instalación en Raspberry Pi OS (Bookworm o posterior).
#   Uso:  bash deploy/install.sh [carpeta_de_datos] [puerto]
#   Ej.:  bash deploy/install.sh /mnt/ssd/finanzas 8000
# Se ejecuta como tu usuario normal (no root); pide sudo cuando lo necesita.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="${1:-$HOME/finanzas-data}"
PORT="${2:-8000}"
USER_NAME="$(id -un)"

echo "==> App:    $APP_DIR"
echo "==> Datos:  $DATA_DIR"
echo "==> Puerto: $PORT"

sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-pip sqlite3

mkdir -p "$DATA_DIR"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

if [ ! -f "$APP_DIR/.env" ]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  sed -i "s|^FINANZAS_DATA_DIR=.*|FINANZAS_DATA_DIR=$DATA_DIR|" "$APP_DIR/.env"
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')|" "$APP_DIR/.env"
  chmod 600 "$APP_DIR/.env"
  echo "==> Creado $APP_DIR/.env (edítalo para añadir ANTHROPIC_API_KEY si quieres análisis con Claude)"
fi

# --- servicio web ---
sudo tee /etc/systemd/system/finanzas.service >/dev/null <<EOF
[Unit]
Description=Finanzas (app web de gestión de dinero)
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/.venv/bin/gunicorn --workers 2 --threads 4 --timeout 180 --bind 0.0.0.0:$PORT wsgi:app
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# --- copia de seguridad diaria ---
sudo tee /etc/systemd/system/finanzas-backup.service >/dev/null <<EOF
[Unit]
Description=Copia de seguridad de Finanzas

[Service]
Type=oneshot
User=$USER_NAME
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/.venv/bin/flask --app wsgi backup --conservar 30
EOF

sudo tee /etc/systemd/system/finanzas-backup.timer >/dev/null <<EOF
[Unit]
Description=Copia de seguridad diaria de Finanzas

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now finanzas.service finanzas-backup.timer
sudo systemctl restart finanzas.service

IP="$(hostname -I | awk '{print $1}')"
echo
echo "Listo. Abre http://$IP:$PORT desde un equipo de tu red para crear la contraseña."
echo "Estado:  sudo systemctl status finanzas"
echo "Logs:    journalctl -u finanzas -f"
