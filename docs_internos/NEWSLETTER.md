# Newsletter de Radar AR con Google Forms (ronda post-Twitter, Bloque 4)

Decisión de Pedro del 09/12/2026: sin servicios pagos. Gratis, con su cuenta de Google.

## Cómo funciona

- El sitio muestra "Suscribite" (home y pie de todas las páginas) con el link a un **formulario de Google**. Las
  respuestas caen en una **hoja de cálculo** de Pedro (pestaña `Altas`).
- La baja: link "Darte de baja" al pie del mail → otro formulario que escribe en la pestaña `Bajas` de la misma hoja.
  También vale responder el mail con BAJA (Pedro la carga a mano en el formulario de baja).
- Un script de la hoja (`docs_internos/suscriptores.gs`), publicado como aplicación web, devuelve la lista vigente
  (la última respuesta de cada dirección manda) sólo a quien tenga el token.
- El mail diario (`enviar_mail.suscriptores`) la pide con los secrets `SUSCRIPTORES_URL` y `SUSCRIPTORES_TOKEN`, la
  suma a `MAIL_TO` y manda todo en copia oculta. Si la hoja no responde, sale igual a `MAIL_TO` con un warning. Las
  direcciones nunca se imprimen ni se guardan en el repo.

Datos personales: sólo la dirección de mail y la fecha, en la hoja de Pedro (Google Drive). Límite de Gmail: unos 500
destinatarios por día; pasados los ~400 suscriptores hay que pensar otra cosa.

## Paso a paso (lo hace Pedro, una vez)

1. **Formulario de alta.** forms.google.com → en blanco → título "Suscribite a Radar AR", descripción "Un mail por
   día hábil a las 7: indicadores, agenda y noticias. Te podés dar de baja cuando quieras."
   - Configuración → Respuestas → **Recopilar direcciones de correo electrónico: Verificadas** (la persona entra con su
     cuenta de Google: así nadie puede anotar la dirección de otro). La alternativa "Ingresadas por la persona"
     acepta cualquier mail, pero cualquiera puede anotar a otro.
   - No hace falta ninguna pregunta más.
2. **Hoja.** En el formulario: Respuestas → Vincular con Hojas de cálculo → Crear una hoja nueva ("Radar AR
   suscriptores"). En la hoja, renombrar la pestaña de respuestas a **`Altas`**.
3. **Formulario de baja.** Otro formulario, "Darte de baja de Radar AR", también con direcciones **Verificadas**.
   Respuestas → Vincular con Hojas de cálculo → **Seleccionar una hoja existente** → la misma. Renombrar la pestaña
   nueva a **`Bajas`**.
4. **Script.** En la hoja: Extensiones → Apps Script → borrar lo que haya y pegar el contenido de
   `docs_internos/suscriptores.gs` → Guardar.
   - Configuración del proyecto (engranaje) → Propiedades del script → Agregar: `TOKEN` = una clave larga al azar.
     Generala en TU terminal (no en el chat): `python -c "import secrets; print(secrets.token_urlsafe(24))"`.
   - Implementar → Nueva implementación → tipo **Aplicación web** → Ejecutar como: **Yo** → Quién tiene acceso:
     **Cualquier persona** → Implementar → autorizar con tu cuenta → copiar la **URL de la aplicación web**.
5. **Secrets en GitHub** (repo → Settings → Secrets and variables → Actions → New repository secret):
   `SUSCRIPTORES_URL` = la URL de la aplicación web; `SUSCRIPTORES_TOKEN` = el mismo `TOKEN` del paso 4.
6. **Pasarle a Claude los dos links públicos de los formularios** (en cada formulario: Enviar → ícono de link →
   Acortar URL). No son secretos: van en el sitio (`sitio.URL_SUSCRIBIRSE` y `sitio.URL_BAJA`).

Prueba: suscribite vos con otra cuenta; al día siguiente te tiene que llegar el mail (el log dice "Suscriptores de la
hoja: 1"). Después date de baja con el otro formulario y verificá que deja de llegar.
