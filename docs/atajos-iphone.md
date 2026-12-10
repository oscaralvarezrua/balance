# Atajos del iPhone para Finanzas

Con estos Atajos puedes apuntar un gasto en dos toques (o con «Oye Siri, añadir gasto»), y mandar una nómina, una factura o la foto de un ticket para que la app lo analice y cree el movimiento sola.

## Antes de empezar

1. **Acceso desde el iPhone.** El iPhone tiene que llegar a la Raspberry Pi:
   - En casa, por wifi: `http://IP-DE-LA-PI:8000` (por ejemplo `http://192.168.1.50:8000`).
   - Fuera de casa: instala Tailscale (ver README). Tendrás una dirección como `https://raspberrypi.tu-red.ts.net`.
   En los ejemplos se usa `https://TU-SERVIDOR`; cámbialo por tu dirección.
2. **Token.** En la web, ve a **Ajustes → Token para los Atajos del iPhone**. Copia el token (empieza por `fin_`). Si lo pierdes, genera uno nuevo y actualiza los Atajos.

En todos los Atajos la cabecera es la misma:

| Clave | Valor |
| --- | --- |
| `Authorization` | `Bearer fin_xxxxxxxx…` (la palabra Bearer, un espacio y tu token) |

Todas las respuestas traen un campo `mensaje` listo para mostrarlo en una notificación.

---

## 1. «Añadir gasto»

Crea un atajo nuevo en la app **Atajos** y añade estas acciones en orden:

1. **Pedir entrada** → Tipo: *Número* · Pregunta: «¿Cuánto?».
2. **Obtener contenido de URL**
   - URL: `https://TU-SERVIDOR/api/v1/categorias?tipo=gasto`
   - Muestra más → Cabeceras: `Authorization` = `Bearer fin_…`
3. **Elegir de la lista** → Lista: *Contenido de URL* · Pregunta: «Categoría».
4. **Pedir entrada** → Tipo: *Texto* · Pregunta: «Concepto» (déjala opcional: puedes dejarla vacía).
5. **Obtener contenido de URL**
   - URL: `https://TU-SERVIDOR/api/v1/movimientos`
   - Método: **POST**
   - Cabeceras: `Authorization` = `Bearer fin_…`
   - Cuerpo de la solicitud: **JSON**, con estos campos:
     | Clave | Tipo | Valor |
     | --- | --- | --- |
     | `importe` | Texto | *Entrada proporcionada* (la del paso 1) |
     | `tipo` | Texto | `gasto` |
     | `categoria` | Texto | *Elemento elegido* |
     | `descripcion` | Texto | *Entrada proporcionada* (la del paso 4) |
     | `cuenta` | Texto | (opcional) nombre de la cuenta, p. ej. `Efectivo` |
6. **Obtener valor del diccionario** → Clave `mensaje` en *Contenido de URL*.
7. **Mostrar notificación** → *Valor del diccionario*.

Ponle de nombre «Añadir gasto» para poder decir «Oye Siri, añadir gasto». Puedes añadirlo a la pantalla de inicio, al botón de Acción o a un widget.

## 2. «Añadir ingreso»

Duplica el anterior y cambia:
- la URL de categorías por `…/api/v1/categorias?tipo=ingreso`
- el campo `tipo` por `ingreso`.

## 3. «Subir a Finanzas» (nómina, factura o ticket)

Este atajo aparece en el menú **Compartir** de Archivos, Mail, Fotos o Safari.

1. En los ajustes del atajo (icono ⓘ) activa **Mostrar en hoja de compartir** y deja como tipos de entrada *Archivos*, *PDF* e *Imágenes*.
2. **Obtener contenido de URL**
   - URL: `https://TU-SERVIDOR/api/v1/documentos`
   - Método: **POST**
   - Cabeceras: `Authorization` = `Bearer fin_…`
   - Cuerpo de la solicitud: **Formulario**, con estos campos:
     | Clave | Tipo | Valor |
     | --- | --- | --- |
     | `archivo` | **Archivo** | *Entrada del atajo* |
     | `cuenta` | Texto | (opcional) cuenta donde apuntarlo |
     | `tipo` | Texto | (opcional) `ingreso` o `gasto` para forzarlo |
3. **Obtener valor del diccionario** → Clave `mensaje`.
4. **Mostrar notificación** → *Valor del diccionario*.

Las fotos HEIC del iPhone se convierten a JPEG en la Raspberry Pi, no hace falta convertirlas en el atajo.

Variante con la cámara: en lugar de recibir la entrada, empieza con **Escanear documento** (crea un PDF) o **Hacer foto**, y envía ese resultado en el campo `archivo`.

La respuesta será algo como «Nómina noviembre 2026 · Acme SL: +1.912,45 € el 30/11/2026». Si el análisis no ha estado seguro, el movimiento se marca como **Revisar** en la web (filtro «Por revisar» en Movimientos). Si no encuentra un importe, el documento queda guardado en **Documentos** para crear el movimiento a mano.

> Las fotos solo se analizan si has configurado `ANTHROPIC_API_KEY`. Sin clave, los PDF con texto (la mayoría de nóminas y facturas descargadas) se analizan en local con reglas sencillas.

## 4. «Resumen del mes»

1. **Obtener contenido de URL** → `https://TU-SERVIDOR/api/v1/resumen` con la cabecera `Authorization`.
2. **Obtener valor del diccionario** → `mensaje`.
3. **Mostrar resultado**.

## Extra: apuntar automáticamente los pagos con Apple Pay

En **Atajos → Automatización → Nueva automatización → Transacción** (Wallet) puedes lanzar un atajo cada vez que pagas con una tarjeta. La automatización entrega *Importe* y *Comercio*: úsalos en el cuerpo JSON del paso 5 de «Añadir gasto» (`importe` = Importe, `descripcion` = Comercio, sin categoría o con una fija) y marca **Ejecutar inmediatamente**.

## Problemas frecuentes

| Mensaje | Qué hacer |
| --- | --- |
| `Token no válido` | Revisa que la cabecera sea `Bearer ` + token, sin espacios de más. Si generaste uno nuevo, actualiza el atajo. |
| No conecta fuera de casa | Activa Tailscale en el iPhone (o «VPN a petición» en sus ajustes). |
| `Importe no válido` | Envía el número tal cual (`12,50` o `12.5`). |
| `No existe la cuenta «…»` | El nombre debe coincidir con una cuenta de la web (no importan mayúsculas ni tildes). |
| HEIC no se puede analizar | Comprueba que `pillow-heif` se instaló (`bash deploy/update.sh`), o añade **Convertir imagen → JPEG** en el atajo. |
