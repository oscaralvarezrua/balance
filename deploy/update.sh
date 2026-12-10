#!/usr/bin/env bash
# Actualiza dependencias y reinicia el servicio tras copiar una versión nueva del código.
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
cd "$APP_DIR" && "$APP_DIR/.venv/bin/flask" --app wsgi backup
sudo systemctl restart finanzas.service
echo "Actualizado y reiniciado."
