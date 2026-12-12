# Newsletter de radAR con Google Forms (ronda post-Twitter, Bloque 4)

Decisión de Pedro del 09/12/2026: sin servicios pagos. Gratis, con su cuenta de Google.

## Cómo funciona (infra de lanzamiento, Bloque 1, decisiones de Pedro del 12/12/2026)

- El sitio muestra "Suscribite al mail" (caja con botón en la home y link en el pie de todas las páginas) con el link
  al **formulario de Google** (`sitio.URL_SUSCRIBIRSE`), que abre en otra pestaña. Las respuestas caen en la hoja
  **"radAR suscriptores"** de Pedro ("Marca temporal", "Dirección de correo electrónico"). **La hoja nunca se publica.**
- Un script de la hoja (`docs_internos/suscriptores.gs`), publicado como aplicación web, devuelve la lista vigente con
  la fecha de cada alta, sólo a quien tenga el token. (Se eligió esto y no una cuenta de servicio de Google Cloud: sin
  clave JSON que custodiar.)
- **Baja:** el link "Darme de baja" del pie del mail abre un mail con asunto **BAJA** a la cuenta que envía. Antes de
  cada envío, `enviar_mail.bajas()` lee esos pedidos por IMAP (misma contraseña de aplicación, sólo encabezados, sin
  marcar nada como leído, en "Todos") y los descuenta: siempre a una dirección de MAIL_TO, y a un suscriptor si la baja
  es posterior a su alta (quien vuelve a anotarse en el formulario, vuelve a recibir). Una pestaña `Bajas` en la hoja
  (opcional) sirve para dar de baja a alguien a mano.
- El mail diario (`enviar_mail.destinatarios`) arma MAIL_TO + suscriptores − bajas, sin repetir y con formato válido,
  todo en copia oculta. Si la hoja o la bandeja no responden, sale igual (a MAIL_TO, o sin descontar bajas) con un
  warning. Las direcciones nunca se imprimen ni se guardan en el repo.
- **Tope de Gmail** (~500 destinatarios por día): desde 400, alerta por mail a Pedro en cada envío.

## Paso a paso (lo hace Pedro, una vez)

1. **Formulario y hoja:** ya están creados ("radAR suscriptores"). No hace falta renombrar la pestaña de respuestas:
   si no hay una pestaña `Altas`, el script usa la primera.
2. **Script.** En la hoja: **Extensiones** → **Apps Script** → borrar lo que haya y pegar el contenido de
   `docs_internos/suscriptores.gs` → ícono de disquete (**Guardar proyecto**).
   - Engranaje (**Configuración del proyecto**) → abajo, **Propiedades del script** → **Agregar propiedad del script**:
     Propiedad `TOKEN`, Valor = una clave larga al azar. Generala en TU terminal (no en el chat):
     `python -c "import secrets; print(secrets.token_urlsafe(24))"` → **Guardar propiedades del script**.
   - **Implementar** (arriba a la derecha) → **Nueva implementación** → engranaje junto a "Seleccionar tipo" →
     **Aplicación web** → Ejecutar como: **Yo** → Quién tiene acceso: **Cualquier usuario** → **Implementar** →
     **Autorizar acceso** → tu cuenta → si dice "Google no verificó esta app": **Configuración avanzada** → **Ir a
     ... (no seguro)** → **Permitir** → copiar la **URL** de la aplicación web.
3. **Secrets en GitHub** (repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**):
   `SUSCRIPTORES_URL` = la URL de la aplicación web; `SUSCRIPTORES_TOKEN` = el mismo `TOKEN` del paso 2.

Prueba: suscribite con otra cuenta; al día siguiente te tiene que llegar el mail (el log dice "Suscriptores de la
hoja: 1"). Después tocá "Darme de baja" en ese mail, mandalo, y verificá que al día siguiente ya no llega (el log dice
"Pedidos de baja por mail: 1").

Datos personales: sólo la dirección de mail y la fecha, en la hoja de Pedro (Google Drive) y los pedidos de baja en su
bandeja.
