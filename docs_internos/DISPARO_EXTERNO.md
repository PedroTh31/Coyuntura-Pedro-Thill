# Disparo externo de los workflows (cron-job.org → GitHub Actions)

**Por qué:** el `schedule` de GitHub Actions es *best effort*. Entre el 08/10 y el 04/11/2026
el mail programado para las 08:00 arrancó todos los días con **4 a 9,5 horas de demora**. Por
eso ahora los dos workflows se disparan desde afuera, a la hora exacta, con la API
`workflow_dispatch`. El `schedule` de GitHub queda sólo como respaldo.

**Estado:** configurado por Pedro en cron-job.org el 05/11/2026 (las corridas de las 10:01 y
10:07 de ese día fueron sus ejecuciones de prueba).

| Workflow | Hora (AR) | Días | Respaldo de GitHub |
|---|---|---|---|
| `coyuntura.yml` (datos, "radAR datos rueda") | **11:30, 14:30 y 17:30** | lun a vie | 20:53 UTC (17:53 AR) |
| `coyuntura.yml` (datos, respaldo) | **06:30** | todos | 09:53 UTC (06:53 AR) |
| `email_diario.yml` (mail) | **07:00** | lun a vie | 10:32 y 11:32 UTC (07:32 y 08:32 AR) |

> ⚠️ **El token (PAT) NO va al repo.** Ni en un archivo, ni en un commit, ni en un secret de
> GitHub. Vive sólo en el job de cron-job.org (y en tu gestor de contraseñas).

---

## 1. Crear el token (PAT fine-grained)

1. GitHub → foto de perfil → **Settings** → **Developer settings** → **Personal access
   tokens** → **Fine-grained tokens** → **Generate new token**.
2. **Token name:** `cron-job-coyuntura`.
3. **Expiration:** elegí una fecha concreta (por ejemplo, 1 año). Anotala abajo, en
   [Vencimiento](#vencimiento-del-token).
4. **Resource owner:** `PedroTh31`.
5. **Repository access:** *Only select repositories* → `Coyuntura-Pedro-Thill`. Ningún otro.
6. **Permissions** → *Repository permissions* → **Actions: Read and write**. Nada más
   (*Metadata: Read-only* se agrega sola y es obligatoria).
7. **Generate token** y copialo en ese momento: GitHub no lo vuelve a mostrar.

## 2. Probar el token antes de configurar nada

Desde una terminal (Git Bash o PowerShell con `curl.exe`), reemplazando `<PAT>`:

```bash
curl -i -X POST \
  -H "Authorization: Bearer <PAT>" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/PedroTh31/Coyuntura-Pedro-Thill/actions/workflows/email_diario.yml/dispatches \
  -d '{"ref":"main"}'
```

- **Esperado: `HTTP/2 204`**, sin cuerpo. En la pestaña *Actions* del repo aparece una
  corrida nueva del mail con evento `workflow_dispatch`.
  - Si el mail de hoy ya salió, esa corrida termina en verde **sin mandar** (guardia
    anti-duplicado). Es lo esperado.
- `401`: el token está mal copiado o venció.
- `403` o `404`: le falta el permiso *Actions: Read and write*, o no tiene acceso a este repo.
- `422`: el body o el `ref` están mal.

## 3. Crear los jobs en cron-job.org

1. Creá una cuenta gratis en https://cron-job.org.
2. En la configuración de la cuenta, poné la zona horaria **`America/Argentina/Buenos_Aires`**.
   Si el job tiene su propio campo de zona horaria, ponela también ahí.
3. Creá un cronjob nuevo con estos datos:

**Job 1: Datos 06:30**
- **URL:**
  `https://api.github.com/repos/PedroTh31/Coyuntura-Pedro-Thill/actions/workflows/coyuntura.yml/dispatches`
- **Horario:** todos los días, 06:30.
- **Método:** `POST`.
- **Headers:**
  - `Authorization: Bearer <PAT>`
  - `Accept: application/vnd.github+json`
  - `X-GitHub-Api-Version: 2022-11-28`
- **Body:** `{"ref":"main"}`

**Job 3: "radAR datos rueda"** (infra de lanzamiento, Bloque 3, desde el 12/12/2026; antes sólo 17:30)
- **URL, método, headers y body:** iguales al Job 1.
- **Horario:** lunes a viernes, 11:30, 14:30 y 17:30 (`30 11,14,17 * * 1-5`).

**Job 2: Mail 07:00**
- **URL:**
  `https://api.github.com/repos/PedroTh31/Coyuntura-Pedro-Thill/actions/workflows/email_diario.yml/dispatches`
- **Horario:** lunes a viernes, 07:00.
- **Método, headers y body:** iguales al Job 1.

4. Activá las notificaciones por mail de cron-job.org **cuando el job falle**. Así te enterás
   si el token vence o GitHub responde algo distinto de `204`.
5. Con el botón de ejecución de prueba de cron-job.org (si está disponible), verificá que
   responda `204` y que aparezca la corrida en *Actions*.

## 4. Qué pasa cada día

Qué hace cada disparo de `coyuntura.yml` lo decide `corridas.py` (paso "Decidir el modo de la corrida"; a mano,
el input `modo` de *Run workflow*: auto, completa o liviana):

1. **11:30, 14:30 y 17:30, día hábil:** corrida **completa** en cada franja (desde las 11, las 14 y las 17 h:
   `corridas.FRANJAS_COMPLETAS`; a la mañana entra lo que publican el BCRA, Hacienda o datos.gob.ar, a las 17:30 las
   publicaciones del INDEC de las 16 h y el cierre de mercado). Un segundo disparo en la misma franja no hace nada.
   Commitea `data/` y `docs/` y escribe `data/ultima_corrida.json` (fecha, hora, modo, estado por fuente).
2. **06:30, día hábil:** corrida **liviana** si la de las 17:30 anterior salió bien: sólo reintenta las series que
   fallaron y las diarias que quedaron sin el cierre, y regenera las páginas ("Hoy", "Esta semana"). Si la de la
   tarde falló, corrida completa.
3. **06:30, fin de semana o feriado:** la única corrida completa del día; el disparo de las 17:30 de un feriado
   termina sin hacer nada. Lo mismo cualquier disparo repetido (el respaldo de GitHub, demorado).
4. **07:00** cron-job.org dispara `email_diario.yml`. Si ya se mandó el mail de hoy, sale sin
   mandar. Si no:
   - si la última corrida exitosa es posterior a las 17:00 del día hábil anterior, manda con los datos commiteados
     (el job tarda menos de 1 minuto);
   - si no (fallaron la de la tarde y la de la mañana), corre `run.py` como **fallback**, deja un warning
     en el log y manda el mail con la línea "Datos actualizados al momento del envío".
3. Después de mandar, commitea `data/mail_enviado.json`. Cualquier disparo posterior del
   mismo día (los respaldos de las 07:32 y 08:32, uno manual) **no reenvía**. Y nunca sale antes de las 07:00 ni desde
   las 12:00 AR, ni sábados y domingos (`enviar_mail.decidir_envio`), aunque el cron de GitHub llegue horas tarde; sólo un
   disparo manual con `force=true` saltea esa ventana (nunca la guardia anti-duplicado).

Cada corrida deja en el log qué la disparó (`schedule` o `workflow_dispatch`) y la hora real
de envío.

## 5. Renovar el token

Cuando se acerque el vencimiento:

1. Andá a GitHub → *Fine-grained tokens* → `cron-job-coyuntura` → **Regenerate token**, o
   creá uno nuevo con los mismos permisos.
2. En cron-job.org, reemplazá el valor del header `Authorization` **en los dos jobs**.
3. Repetí la prueba del paso 2.
4. Actualizá la fecha de abajo.

### Vencimiento del token

- **Token de GitHub (`cron-job-coyuntura`): vence el 05/11/2027.** Recordatorio una semana
  antes: 29/10/2027.

Si el token vence sin que lo renueves, el mail no se corta del todo: sigue saliendo por el
respaldo de GitHub, pero con las demoras de horas de antes.

### Otras credenciales con vencimiento

- **Token de la API del INDEC: vence el 04/05/2027** (campo `exp` del propio token; 180
  días). Todavía no lo usa el pipeline: es para la ronda pendiente
  `PROMPT_ronda_macro_indec.md`. Igual que el PAT, el
  token nunca va al repo (en Actions va como secret `INDEC_API_TOKEN`, según ese prompt).
