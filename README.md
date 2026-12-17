# Finanzas

App web para gestionar tu dinero en casa, en una Raspberry Pi: ingresos, gastos, ahorros, varias cuentas, categorías con presupuesto mensual, y subida de nóminas y facturas que se analizan solas. Pensada para usarla desde el ordenador y desde el iPhone (también con Atajos).

- **Backend:** Python 3.11+ · Flask · SQLite (un único archivo, fácil de copiar).
- **Interfaz:** HTML + JS sin compilación, gráficos SVG propios, adaptada al móvil (se puede añadir a la pantalla de inicio).
  Paleta gris claro y verde neón (sobre `#aff23c #587b7f #393e41 #1e2019 #e2dadb`): blanco crudo en el tema claro, casi negro en el oscuro
  (sigue al sistema). Todos los colores son variables CSS al principio de `finanzas/static/css/app.css`; los gráficos las leen de ahí,
  así que cambiar la paleta es cambiar ese bloque.
- **Análisis de documentos:** con Claude (PDFs y fotos) si configuras una clave; sin clave, análisis local de PDFs con texto.

## Qué tiene

| Pantalla | Para qué |
| --- | --- |
| Resumen | Ahorro, ingresos, gastos y saldo; gráfico mes a mes (ingresos arriba, gastos abajo), evolución del saldo, gastos por categoría, saldo por cuenta, presupuesto del mes y mayores gastos. Filtros por **año, mes, cuenta y categoría**. |
| Movimientos | Listado con búsqueda y filtros (año, mes, tipo, cuenta, categoría, por revisar), alta/edición/borrado, transferencias entre cuentas y exportación CSV. |
| Cuentas | Corriente, ahorro, inversión, efectivo, tarjeta… con saldo inicial, color, cuenta por defecto y archivado. |
| Categorías | Gastos e ingresos, con color y presupuesto mensual. |
| Documentos | Sube PDFs o fotos: se guarda el archivo y se crea el movimiento. Historial, volver a analizar y crear a mano lo que no se reconozca. |
| Ajustes | Token para los Atajos, contraseña, estado del análisis y exportación. |

Las transferencias entre tus cuentas (por ejemplo, a la de ahorro) no cuentan como ingreso ni gasto.

## Probarlo en Windows

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python wsgi.py
```

Abre http://127.0.0.1:8000, crea la contraseña y listo. Los datos se guardan en `data\`.

Pruebas: `.venv\Scripts\python tests\test_app.py`

## Instalarlo en la Raspberry Pi 5

1. Copia la carpeta del proyecto a la Pi (por ejemplo con `scp -r` o `git clone`) en `~/finanzas`.
2. Elige dónde guardar los datos. Si la Pi arranca desde el SSD, tu carpeta personal ya está en él; si el SSD está montado aparte, usa esa ruta (por ejemplo `/mnt/ssd/finanzas`).
3. Ejecuta:

   ```bash
   cd ~/finanzas
   bash deploy/install.sh /mnt/ssd/finanzas 8000
   ```

   El script instala dependencias, crea `.env`, registra el servicio `finanzas` (gunicorn, arranca solo al encender) y una copia de seguridad diaria a las 03:30 (se conservan 30).
4. Abre `http://IP-DE-LA-PI:8000` desde otro equipo de casa, crea la contraseña y copia el **token** que aparece en Ajustes.

Comandos útiles:

```bash
sudo systemctl status finanzas        # estado
journalctl -u finanzas -f             # registros
bash deploy/update.sh                 # tras copiar una versión nueva
.venv/bin/flask --app wsgi backup     # copia de seguridad manual
.venv/bin/flask --app wsgi password   # cambiar la contraseña desde la consola
.venv/bin/flask --app wsgi token      # generar un token nuevo para los Atajos
```

## Acceder desde fuera de casa (recomendado: Tailscale)

Así el iPhone llega a la Pi desde cualquier sitio sin abrir puertos del router:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
sudo tailscale serve --bg 8000
```

Instala Tailscale en el iPhone con la misma cuenta. `tailscale serve` te da una dirección HTTPS del tipo `https://raspberrypi.tu-red.ts.net` que funciona en Safari y en los Atajos. Después pon `FINANZAS_HTTPS=1` en `.env` y reinicia (`sudo systemctl restart finanzas`).

Alternativa: Cloudflare Tunnel con un dominio propio. La app queda en Internet protegida por contraseña y token; en ese caso añade también Cloudflare Access delante.

## Atajos del iPhone

Guía paso a paso en [docs/atajos-iphone.md](docs/atajos-iphone.md): añadir gasto o ingreso por importe, compartir una nómina/factura/foto para que se analice y se apunte sola, resumen del mes y automatización con Apple Pay.

API (cabecera `Authorization: Bearer <token>`):

| Método y ruta | Qué hace |
| --- | --- |
| `POST /api/v1/movimientos` | JSON o formulario: `importe` (obligatorio, admite `12,50`), `tipo` (`gasto`/`ingreso`), `categoria`, `cuenta`, `descripcion`, `fecha` (`AAAA-MM-DD`, por defecto hoy), `notas`. |
| `POST /api/v1/documentos` | Formulario con `archivo` (PDF/JPEG/PNG/WEBP); opcionales `cuenta` y `tipo`. Analiza y crea el movimiento. |
| `GET /api/v1/resumen` | Ingresos, gastos, ahorro del mes y saldo total. |
| `GET /api/v1/categorias?tipo=gasto` | Nombres de categorías (para «Elegir de la lista»). |
| `GET /api/v1/cuentas` | Nombres de cuentas. |
| `GET /api/v1/ping` | Comprobar conexión y token. |

Categorías y cuentas se buscan por nombre sin importar mayúsculas ni tildes (`super` → Supermercado); si no se encuentra la categoría se usa «Otros gastos»/«Otros ingresos».

## Análisis de nóminas y facturas

- **Con Claude** (recomendado): añade tu clave en `.env` (`ANTHROPIC_API_KEY=…`; se crea en console.anthropic.com) y reinicia. Lee PDFs (también escaneados) y fotos, distingue nómina (usa el **líquido a percibir**) de factura (usa el **total con IVA**), propone la categoría y anota el desglose (bruto, IRPF, IVA…) en las notas. Usa el modelo `claude-opus-5-5` (cámbialo con `FINANZAS_CLAUDE_MODEL`) con salida JSON estructurada; si el modelo rechaza un documento, la API reintenta automáticamente con un modelo alternativo (`fallbacks`). Cada documento es una llamada de pago a la API de Anthropic.
- **Sin clave:** los PDF con texto se analizan con reglas (busca «líquido a percibir», «total factura», fechas y comercios conocidos). Las fotos se guardan para crear el movimiento a mano.

Los movimientos que el análisis no tiene claros se marcan **Revisar**; al editarlos y guardarlos se quita la marca.

## Configuración (`.env`)

| Variable | Por defecto | |
| --- | --- | --- |
| `FINANZAS_DATA_DIR` | `./data` | Base de datos, documentos y copias. Ponla en el SSD. |
| `SECRET_KEY` | se genera | Clave de las sesiones. |
| `FINANZAS_MONEDA` | `EUR` | Moneda mostrada. |
| `ANTHROPIC_API_KEY` | vacío | Activa el análisis con Claude. |
| `FINANZAS_CLAUDE_MODEL` | `claude-opus-5-5` | Modelo para el análisis. |
| `FINANZAS_MAX_MB` | `20` | Tamaño máximo por archivo. |
| `FINANZAS_HTTPS` | `0` | Pon `1` detrás de HTTPS (cookies seguras). |

## Estructura

```
finanzas/
  __init__.py      crea la app
  models.py        cuentas, categorías, movimientos (en céntimos), documentos, ajustes
  services.py      lógica común: importes, fechas, saldos, documentos
  analizador.py    análisis con Claude o local
  api_atajos.py    API con token para el iPhone
  api_web.py       API JSON de la interfaz (estadísticas, CRUD)
  auth.py          contraseña, token, sesión
  web.py, cli.py   páginas y comandos (backup, password, token)
  templates/, static/
deploy/            install.sh, update.sh
docs/              guía de Atajos
tests/             prueba de extremo a extremo
```
