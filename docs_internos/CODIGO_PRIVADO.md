# Código privado y sitio público (ronda post-Twitter, Bloque 9)

> **NO SE HIZO** (decisión de Pedro del 09/12/2026: el repo sigue público). Esta guía queda por si algún día se hace.

Desde el Bloque 9 hay dos repos:

| Repo | Visibilidad | Qué tiene |
|---|---|---|
| `PedroTh31/radar-ar-codigo` (antes `Coyuntura-Pedro-Thill`) | **privado** | todo: código, `data/`, `docs/`, prompts, CLAUDE.md, workflows y secrets |
| `PedroTh31/Coyuntura-Pedro-Thill` (nuevo) | público | sólo el sitio (`docs/`), un único commit que se reemplaza en cada corrida |

La URL del sitio es el dominio propio https://radareconomico.com.ar/ (docs/CNAME; antes https://pedroth31.github.io/Coyuntura-Pedro-Thill/, que GitHub Pages arma con el nombre del
repo público). El paso "Publicar el sitio en el repo público" de `coyuntura.yml` copia `docs/` y lo sube con una
clave de despliegue SSH (secret `SITIO_DEPLOY_KEY`, variable `SITIO_REPO`); antes, `publicar_sitio.py` frena la subida
si hay algo que no es del sitio, un token o una dirección de mail. Sin el secret o la variable, el paso no hace nada.

Minutos de Actions: un repo privado gratis tiene 2.000 por mes. Medido del 09/11 al 08/12/2026: ~960 min de reloj
(75 corridas del pipeline, 45 del mail, 133 publicaciones de Pages, que en el repo público no cuentan), con las
corridas largas del 05-07/12 por datos.gob.ar caído. Con los horarios del Bloque 7: ~650-800 por mes.

## Paso a paso (lo hace Pedro, en este orden)

El sitio queda caído unos minutos entre el paso 3 y el 8 (Pages no redirige un repo renombrado): conviene hacerlo de
corrido, fuera del horario de rueda.

1. **Clave de despliegue.** En una terminal, FUERA de la carpeta del repo:
   `ssh-keygen -t ed25519 -C "sitio-deploy" -N "" -f "$HOME/sitio_deploy"`
   Crea `sitio_deploy` (privada) y `sitio_deploy.pub` (pública). No las pegues en ningún chat.
2. **Apagar Pages en el repo actual:** `Coyuntura-Pedro-Thill` → Settings → Pages → Source: *None* (o "Unpublish site").
3. **Renombrar el repo actual:** Settings → General → Repository name → `radar-ar-codigo` → Rename.
4. **Crear el repo público nuevo:** New repository → nombre `Coyuntura-Pedro-Thill`, **Public**, vacío (sin README,
   sin .gitignore, sin licencia).
5. **Deploy key en el repo público:** `Coyuntura-Pedro-Thill` → Settings → Deploy keys → Add deploy key → título
   `sitio`, pegar el contenido de `sitio_deploy.pub`, tildar **Allow write access** → Add key.
6. **Secret y variable en el repo privado:** `radar-ar-codigo` → Settings → Secrets and variables → Actions:
   - pestaña *Secrets* → New repository secret → `SITIO_DEPLOY_KEY` = el contenido COMPLETO de `sitio_deploy` (la
     privada, con las líneas `-----BEGIN` y `-----END`);
   - pestaña *Variables* → New repository variable → `SITIO_REPO` = `PedroTh31/Coyuntura-Pedro-Thill`.
   Después borrá los dos archivos de la clave de tu computadora.
7. **Primera publicación:** `radar-ar-codigo` → Actions → "Actualizar coyuntura" → Run workflow (modo `completa`). Al
   terminar, el repo público tiene el sitio.
8. **Pages en el repo público:** `Coyuntura-Pedro-Thill` → Settings → Pages → Source: *Deploy from a branch* → `main`
   / `(root)` → Save. A los minutos, la URL de siempre vuelve a andar.
9. **Pasar a privado el repo del código:** `radar-ar-codigo` → Settings → General → Danger Zone → Change visibility →
   Private.
10. **cron-job.org:** en los 3 jobs (Datos 06:30, Datos 17:30, Mail 07:00) cambiar en la URL
    `repos/PedroTh31/Coyuntura-Pedro-Thill/` por `repos/PedroTh31/radar-ar-codigo/` y probar con "Test run" (tiene que
    dar 204). El token sigue sirviendo: es el mismo repo, renombrado.
11. **Copia local:** `git remote set-url origin https://github.com/PedroTh31/radar-ar-codigo.git`.

Aviso: el repo fue público desde julio de 2026; lo que alguien haya clonado o forkeado hasta el paso 9 no se puede
borrar. El código nuevo queda privado.
