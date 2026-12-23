# CLAUDE.md — radAR (antes "Radar AR" y "Monitor de coyuntura · Argentina")

Contexto para trabajar este proyecto. Leelo antes de tocar nada.

## Qué es
Un monitor de coyuntura macroeconómica argentina, **totalmente automatizado y gratuito**.
Baja datos de APIs públicas, guarda una serie histórica, publica un **dashboard web
interactivo** (GitHub Pages) y manda un **mail** con indicadores + noticias.

## Arquitectura (no cambiar sin motivo)
- `run.py` — orquestador. Lee `indicadores.yaml`, baja/calcula cada serie, mergea el
  histórico y regenera el dashboard.
- `fetchers.py` — funciones por fuente. Todas devuelven un DataFrame `fecha | valor`.
- `storage.py` — guarda `data/series_largo.csv` y `data/series_ancho.csv` con **merge
  idempotente** (nunca pierde ni duplica datos viejos).
- `dashboard.py` — genera `docs/index.html` (pestaña macro) Y `docs/financiera.html`
  (pestaña financiera): es el MISMO módulo, `generar(historico, config_indicadores,
  archivo_salida=, extra_html=, extra_charts=, nav_extra=, titulo_pagina=)` es genérico -- se
  lo llama dos veces desde `run.py`, una por página, cada vez con la lista de indicadores que
  corresponde (`indicadores` o `indicadores_financiera` de `indicadores.yaml`). Un `bloque`
  (ver `ORDEN_BLOQUES`) sin tarjetas para la lista que se le pasó en esa llamada simplemente no
  imprime sección -- por eso agregar el bloque `mercados` (financiera) a las mismas listas
  module-level (`ORDEN_BLOQUES`/`TITULO_BLOQUE`/`ACENTO`/`ORDEN_GRUPOS`) que usa `index.html`
  no contamina la página macro. **Reclasificar un indicador de una página a la otra significa
  MOVER su entrada de lista en indicadores.yaml (de `indicadores` a `indicadores_financiera` o
  viceversa), no sólo cambiarle el campo `bloque` en el lugar** -- bug real encontrado en Ronda
  2: retaguear sin mover dejaba la tarjeta apareciendo en las DOS páginas a la vez (la de
  origen seguía viéndolo porque el bloque nuevo también estaba en `ORDEN_BLOQUES`), mientras
  que la de destino nunca lo veía (su `generar()` sólo itera la lista que se le pasó). Los
  gráficos son **interactivos (Chart.js)**, NO imágenes. Cada indicador es una celda: tarjeta
  arriba + gráfico debajo. `extra_html={bloque: html}` inyecta HTML crudo que no sale del
  pipeline fecha/valor estándar (tablas snapshot, ej. acciones/CEDEARs más operados, ver
  `tabla_acciones()`). `extra_charts=[{card:{...}, serie_js:{...}, nota:"..."}, ...]` inyecta
  tarjetas+gráficos armados FUERA del loop yaml-driven (run.py los arma con datos fetched
  aparte, ej. "muro de vencimientos" con `kind: "muro"` -- barras AGRUPADAS, no apiladas, ver
  `muroOpts` en el JS embebido -- o el gráfico de dólar futuro con `kind: "bar"` reusado tal
  cual); `generar()` les asigna el índice `i` y registra la `nota` con el mismo sistema de
  asterisco numerado que cualquier indicador normal. `nav_extra` es el link cruzado entre
  páginas ("Financiera →" / "← Macro").
- `enviar_mail.py` — resumen diario (lun-vie) por Gmail SMTP. **Rediseño del Bloque 10c post-Twitter** (aprobado por Pedro el
  08/12/2026, se lee en 1 minuto): cabecera con fecha y rueda de referencia (feriado si aplica); "Indicadores clave"
  (`INDICADORES_MAIL`: 10 filas, dos columnas desde el 12/12/2026: vs. rueda anterior y vs. 1 semana (en las mensuales, vs. mes anterior e i.a.; la inflación mensual muestra la interanual del mes; el EMAE sólo i.a.), verde = mejora / bordó = empeora según el sentido de
  cada fila; una serie con `aviso`/`ocultar_variacion` va "en revisión"; la fecha al lado si no es la rueda); "Dato
  nuevo" en una línea sólo si hay; Agenda de hoy y esta semana, máx. 5 eventos por relevancia del organismo
  (`mail_agenda.PRIORIDAD`/`seleccion_agenda`) + "Ver agenda completa →"; noticias 6 argentinas + 6 internacionales (pre-lanzamiento, 11/12/2026),
  éstas SÓLO de feeds en español y económicas (`evaluar_intl` exige `KW_ECONOMICO_INTL`; también entran temas globales,
  `KW_GLOBAL_ECON`, y elecciones de países relevantes, `KW_ELECCION` + `KW_PAIS_RELEVANTE`); fuera en las dos: cotización
  del día, cultura/deportes/policiales (`_fuera_de_tema`) y, en internacionales, el mercado local de España; dedup también
  por palabras en común (`_jaccard`) y a lo sumo 2 notas por medio en cada bloque (`_elegir`, `MAX_POR_MEDIO`); botón al sitio y pie con la
  baja (mailto a GMAIL_USER, asunto "BAJA", leída por IMAP: ver "Newsletter con Google Forms"). Remitente "radAR", asunto "radAR · dd/mm", botón "Ver el radAR completo →". "El día en 5 datos" se eliminó (dia5.py borrado). "Para" = GMAIL_USER; la
  lista de MAIL_TO va en copia oculta, sólo en el sobre SMTP (`armar_mensaje`, Bloque 2 post-Twitter; sin header Cc/Bcc
  y sin direcciones en el log; `tests/test_mail_bcc.py`).
  El filtro de noticias decide en `evaluar_ar`/`evaluar_intl` (devuelven entra + regla que
  decidió); cada envío real deja `data/noticias_log.jsonl` (una línea por nota evaluada, últimos
  14 días). **Antes de tocar keywords:** convertir el ejemplo real que lo justifica en un test de
  `tests/test_noticias.py` (`python -m unittest discover tests`), y que pasen todos los demás.
- `indicadores.yaml` — **el único archivo que se edita normalmente**. Define cada serie, en
  dos listas top-level: `indicadores` (macro, `docs/index.html`) e `indicadores_financiera`
  (`docs/financiera.html`).
- `.github/workflows/` — `coyuntura.yml` corre el pipeline (Bloque 7 post-Twitter, plan aprobado por Pedro el 08/12/2026; infra de lanzamiento, Bloque 3, 12/12/2026: 11:30, 14:30 y 17:30 AR de lunes a viernes = corridas COMPLETAS, una por franja (`corridas.FRANJAS_COMPLETAS`; 17:30 = la principal; el header de la home lo dice con `corridas.DISPAROS_HABILES`); 06:30 AR todos los días = LIVIANA en días hábiles (`run.py --modo liviana`: reintenta sólo las series que fallaron y las diarias sin el cierre de la última rueda, rearma paneles y páginas, conservaba el día en 5 datos, ya eliminado) y COMPLETA en fines de semana y feriados; un disparo repetido = nada. Lo decide `corridas.py` (`decidir`, tests con fechas fijas en `tests/test_corridas.py`); `ultima_corrida.json` guarda `modo` y `ultima_completa`; `python run.py` a secas = completa; respaldos de GitHub 20:53 y 09:53 UTC) y
  `email_diario.yml` manda el mail de lunes a viernes (07:00 AR). **El disparo principal de
  los dos es externo** (cron-job.org → API `workflow_dispatch`, configurado por Pedro el
  05/11/2026; paso a paso en `docs_internos/DISPARO_EXTERNO.md`; el PAT nunca va al repo): el
  `schedule` de GitHub arrancaba con 4-9,5 h de demora (medido oct-nov 2026) y quedó sólo como
  respaldo (datos 09:53 UTC = 06:53 AR; mail 10:32 y 11:32 UTC = 07:32 y 08:32 AR). **Ventana del mail** (12/12/2026,
  decisión de Pedro; antes el respaldo demorado lo mandó a la 01:47, las 22:46 y las 19:38): nunca antes de las 07:00 ni
  desde las 12:00 AR, sólo lun-vie, venga de donde venga (`enviar_mail.decidir_envio`, salida `enviar` de `--estado`);
  `force=true` en workflow_dispatch la saltea, nunca la guardia anti-duplicado; tests en `tests/test_mail_ventana.py`. **Vencimientos:** PAT de GitHub
  05/11/2027; token de la API del INDEC 04/05/2027 (campo `exp` del token, 180 días; lo lee
  `fuentes_indec.py` para avisar 30 días antes). Secrets de Actions que necesita la API del
  INDEC: `INDEC_API_TOKEN` (secret) e `INDEC_TOKEN_FECHA` (variable, informativa).
  Datos y envío están separados: `run.py` escribe al final `data/ultima_corrida.json` (fecha/hora AR + estado por fuente); el mail NO corre `run.py`
  salvo como fallback si la última corrida exitosa es anterior a las 17:00 del día hábil anterior (`corridas.datos_frescos`; con warning en el log y una línea "Datos
  actualizados al momento del envío" en el mail). Guardia anti-duplicado:
  `data/mail_enviado.json` (si es de hoy, no se reenvía) + `concurrency: mail-diario`.
  `python enviar_mail.py --estado` muestra el estado sin mandar; `--dry-run` arma el HTML en
  `_mail_preview.html` sin enviar ni registrar.
- `docs/` — salida publicada por GitHub Pages (`index.html` + `financiera.html`). `data/` —
  CSVs históricos versionados, compartidos por las dos páginas (un solo `historico`, cada
  indicador tageado con su propio `bloque`).

- `fuentes_mercados.py` — bloque MAE (08/11/2026): cauciones del histórico de cierre del MAE (`mae_caucion`),
  UST del Tesoro con respaldo H.15 (`tesoro_ust`), último dato válido de los extras de run.py (muro, dólar
  futuro) en `data/extras_ultimo.json` y alertas a Pedro (máx. 1 mail por corrida; primer día y semanal; estado
  en `data/mercados_estado.json`; resumen en la clave `mercados` de `ultima_corrida.json`). **Extras vacíos**
  (`run._extras_con_respaldo`): la card se arma con el último dato válido, el sello marca su antigüedad
  (frecuencia diaria), aviso "La fuente no devolvió datos en esta corrida" y alerta; un extra nuevo de run.py
  -> pasarlo por ahí. Tests: `tests/test_fuentes_mercados.py`. Bloque TIR (08/11/2026, #28): TIR/MD de bonos
  (`byma_bono`, `serie_bono`, cierres de BYMA + flujo del MAE, sólo días posteriores al último pago) y spread
  contra el Treasury interpolado a la duración (`spread_duracion`); tests en `tests/test_tir_bonos.py`; verificación
  manual de la convención contra el MAE en `tests/manual_verificar_tir_mae.py` (con red, fuera de la suite).

- `fuentes_indec.py` — API del INDEC (api.indec.gob.ar/v1, beta, PostgREST, token JWT en
  `INDEC_API_TOKEN`, local en `.env` gitignoreado; **el token nunca se imprime ni va a
  logs/HTML/JSON/commits**). `ResolverIndec` intenta la API y, ante error o resultado vacío,
  cae al fallback (datos.gob.ar o ArgentinaDatos) con un `::warning` en el log; tras un
  401/403 el resto de la corrida va directo al fallback. Fetcher de bajo nivel:
  `fetch_indec_tabla`/`fetch_indec_api` en fetchers.py (paginación de a 1000 filas ordenando
  por la clave completa de la tabla, valida filas == `Content-Range`, reintenta 429/5xx).
  `cerrar_corrida()` actualiza `data/indec_estado.json` (rachas de fallback, última fuente por
  indicador, últimas 30 corridas) y manda alertas SOLO a Pedro, a la cuenta que envía (GMAIL_USER; o ALERTA_MAIL_TO si está definido; ninguna dirección en el código, el repo es público) (máx. 1 mail
  por corrida, desde coyuntura.yml): falla de autenticación (1/día), token a ≤30 días de
  vencer (semanal), fallback > 3 corridas seguidas (semanal por serie), una serie de fallback
  de datos.gob con 0 filas (semanal). El dashboard agrega a la nota "Fuente: INDEC (API…)" o
  "Fuente: INDEC vía …" según la fuente realmente usada, y un pie visible "Fuente: INDEC" bajo
  cada gráfico con datos del INDEC (atribución). Cada tabla de la nota enlaza a su ficha
  `api.indec.gob.ar/datasets/<tabla>` (verificada; un slug inexistente da "Dataset no
  encontrado" con HTTP 200), y el encabezado "fuentes: …" de cada página sale de
  `dashboard.fuentes_de_pagina()` (fuentes efectivamente usadas, no lista fija; un `fuente:` o
  `calculo:` nuevo con otra fuente → sumarlo a `ETIQUETA_FUENTE`/`FUENTES_CALCULO`). Catálogo de la API y equivalencias
  verificadas: `fuentes/indec_catalogo.md`, `fuentes/indec_equivalencias.md`. Tests sin red:
  `tests/test_indec_api.py`, `tests/test_fuentes_indec.py`.

- **Calendario de publicaciones** (Bloque B de `PROMPT_ronda_macro_indec.md`):
  - `calendario.yaml` guarda SÓLO lo estable: qué publicación del INDEC alimenta qué indicadores
    (`titulo_regex` con grupo `periodo`, `frecuencia`, `meses_siguientes_alerta`) y los feriados.
    Las FECHAS no van ahí: se bajan en cada corrida. Un indicador va asociado a una publicación
    sólo si esa publicación es la que agrega su período nuevo (el componente de mayor rezago,
    verificado con datos); si no, "sin calendario oficial", nunca una fecha estimada (decisión de
    Pedro). Así quedan préstamos real, adelantos/transferencias en pesos constantes (BCRA + IPC: la
    regla no se cumple) y capacidad de compra (RIPTE).
  - Fuente: calendario oficial https://www.indec.gob.ar/indec/web/Calendario-Fecha-0, que arma
    cada mes con `/Calendario/FiltrosCalendario/mes/{Mes}-{AAAA}/0` (`Mes` con mayúscula inicial,
    ej. "Noviembre-2026"): endpoint NO documentado que devuelve HTML. `calendario_indec.py` lo
    parsea y falla ruidosamente (`CalendarioFormatoError`) ante cualquier formato desconocido o 0
    publicaciones en el mes actual y los 2 siguientes; nunca devuelve silencio. El servidor
    rechaza navegadores headless (HTTP 500) pero acepta `requests` (también desde GitHub Actions,
    probado el 07/11/2026).
  - Caché: `data/calendario_indec.json`, por mes. Si un mes falla, se usa su último caché válido,
    marcado como tal (`fuente: cache`); una descarga fallida nunca pisa un caché válido.
  - `verificar_calendario.py` corre en `coyuntura.yml` después de `run.py` (`continue-on-error`,
    nunca corta el pipeline) y avisa SOLO a Pedro, máx. 1 mail por corrida, con el mismo
    mecanismo que las alertas del INDEC (estado en `data/calendario_estado.json`). Diario: falla de
    descarga/formato, título que matchea dos patrones, error al bajar feriados. Semanal:
    publicación sin fecha en su ventana (mes actual + `meses_siguientes_alerta`: 1 mensuales, 3
    trimestrales; posible cambio de título), feriados del yaml distintos de los oficiales, feriado
    "especial" oficial sin evaluar, año oficial ya publicado que el yaml tiene como provisorio,
    falta el año siguiente en diciembre.
  - Feriados (criterio de Pedro): un día es no hábil si en él NO operan el INDEC, el BCRA y BYMA.
    Cuentan los nacionales (inamovibles, trasladables, turísticos) y los "especiales" que la norma
    extiende a esos organismos (ej. 10/11/2026, Decreto 1103/2026 + Com. "A" 8487 del BCRA +
    calendario de BYMA); NO cuentan los días no laborables religiosos ni los feriados de otras
    jurisdicciones (los evaluados y descartados van en `especiales_descartados`, con el motivo).
    Fuente oficial verificable sin navegador: el JSON que carga argentina.gob.ar/feriados,
    `https://www.argentina.gob.ar/sites/default/files/holidays-{AAAA}-es.json` (404 mientras el año
    no está publicado; un año sin publicar va como `verificado: false`, desde ArgentinaDatos).
  - Tests sin red: `tests/test_calendario_indec.py`, `tests/test_verificar_calendario.py`.

- **Calendario ampliado** (Bloque F1, decisiones de Pedro del 09/11/2026): eventos de otros organismos que NO
  alimentan series (sin período ni frescura), en el bloque `externos:` de `calendario.yaml`. Anunciados (a futuro):
  decisiones de tasa de la FED (FOMC), el BCE, el BoJ y el BoE, más IPOM y REM del BCRA. Publicados (hacia atrás,
  SÓLO en /calendario/, no en el mail): statement y minutas del FOMC, del RSS oficial de la FED. Fuera: Beige Book,
  MPR, General Council, reuniones no monetarias del BCE, el resto del BCRA, el BLS y el FMI (bloqueo anti-bot,
  PENDIENTES). `calendario_externo.py` (modelo, caché `data/calendario_externo.json`, unión, hora AR) + un parser
  por organismo (`cal_fed.py`, `cal_bce.py`, `cal_boj.py`, `cal_boe.py`, `cal_bcra.py`) que falla ruidosamente
  (`ExternoFormatoError`). Los baja `verificar_calendario.py` (mismo mail de alertas: diario si falla una descarga,
  semanal si un organismo no tiene fechas en sus `meses_alerta`); `frescura.cargar_contexto` los deja en
  `ctx.externos`; `agenda.armar_calendario` los suma a "Hoy"/"Esta semana" (mail y página, con `externo: True`) y
  `agenda.armar_meses` a la vista de meses (`estado_ext`: `publicado` con link, `proximo`, o `anunciado` = pasó
  sin publicación encontrada, sin link y sin afirmar que pasó). **Horas (decisión de Pedro):** la FED en hora del
  Este de EE.UU. (America/New_York) y el BoJ en JST (Asia/Tokyo), aunque la página no escriba la zona; se muestra
  "16:00 AR (14:00 ET)" con zoneinfo (horario de verano incluido); sin hora en la fuente, sin hora, nunca
  estimada. Un publicado se une con el anunciado del mismo organismo, tipo y fecha LOCAL. La caché conserva los
  anunciados pasados que la fuente ya no lista y acumula los publicados (el RSS es una ventana de 15). Siempre
  visibles con rótulo del organismo, sin checkbox.
  **Licitaciones del Tesoro** (`cal_tesoro.py`, organismo "Finanzas", pedido de Pedro del 11/11/2026): llamado,
  licitación y liquidación. Anunciados: el "Cronograma de Licitaciones <año>" de la Secretaría de Finanzas
  (argentina.gob.ar/economia/licitaciones -> `cronograma-<año>` -> "Descargar cronograma"), un PDF PINTADO: el tipo
  sale del color de cada celda según la leyenda del propio PDF (falla ruidosamente si no cierra). Publicados: los
  llamados y resultados de argentina.gob.ar/economia/finanzas/noticias. Los eventos llevan `ciclo` (fecha de la
  licitación): el publicado se une con el anunciado del mismo ciclo y **manda lo publicado (decisión A de Pedro)**:
  el llamado del 11/11/2026 salió el 05/11 aunque el PDF decía 09/11, y lo que dice el llamado ("(T)" y "(T+2)")
  corrige la licitación y la liquidación de su ciclo. Título con `{ciclo}` y `link` por evento: su página; si no,
  la publicada más reciente de su ciclo; si no, `url_general` (la página de licitaciones). Ese link va en el mail
  (Hoy / Esta semana), la página del calendario y la franja de la home. Publicado de un ciclo que no está en el
  cronograma: alerta semanal. El MAE (`mercado/licitaciones`) no tiene datos del Tesoro. Tests:
  `tests/test_cal_tesoro.py` (fixtures reales `tests/fixtures/cal_tesoro_*`). El REM va sólo como evento (la decisión del B3 de no darle
  "Dato nuevo" no cambia). Tests: `tests/test_calendario_externo.py` (fixtures reales `tests/fixtures/cal_*`).
- **Agenda unificada** (ronda Twitter, Bloque 3, decisiones de Pedro del 04/12/2026; etapa 3a = infraestructura): todo
  evento lleva link. INDEC: `calendario_indec` lee el `<a href>` que envuelve cada fila del calendario (el informe ya
  publicado; `link_indec` normaliza; el "agregar a Google Calendar" de la fila anterior NO cuenta) y se guarda en la
  caché (`link`); sin informe todavía, `agenda.URL_CALENDARIO_INDEC`. Pagos de deuda: `pagos.eventos_agenda` (un
  evento por día, organismo "Deuda", estado `fijo`, link a /pagos/) desde `run._PANELES["pagos"]`, sumados a
  `ctx_mail.externos` antes de `agenda.armar` (entran en mail, home y página). Mail y home: Argentina + FED y BCE; un
  organismo con `en_mail: false` en `calendario.yaml` (BoJ, BoE) queda sólo en /calendario/ (filtro en
  `agenda.armar_calendario`). /calendario/: vista Semana/Mes, filtros por organismo (`pagina_calendario.GRUPOS`; "INDEC:
  otras publicaciones" oculto de entrada, reemplaza al checkbox D6) y por tipo (`TIPOS`/`TIPO_DE`), estado en la URL
  (`?vista=&ocultar=&mes=`, "Copiar enlace"), "Descargar .ics" de lo visible (JS) y `docs/calendario/agenda.ics` con
  todo (suscripción; horas AR pasadas a UTC). BLS y FMI siguen afuera por bloqueo anti-bot (decisión de Pedro: no se
  esquiva; PENDIENTES #31/#32); ISM pide login. **Etapa 3b** (Argentina, decisiones de Pedro del 06/12/2026): del mismo
  calendario de informes del BCRA, además del REM y el IPOM, el Informe Monetario Mensual, el del Mercado de Cambios y
  Balance Cambiario, el Informe sobre Bancos y el IEF (`url:` por evento en el yaml = página oficial de cada informe;
  `calendario_externo.eventos` lo usa de link antes que `url_general`). Hacienda (`cal_hacienda.py`): resultado fiscal y
  recaudación, de la lista `const holidaysAAAA` embebida en su "Calendario de publicaciones" (sin hora). Finanzas
  (`cal_deuda.py`, organismo id `deuda`, chip "Finanzas: deuda"): reporte mensual de la deuda pública, del PDF que
  linkea datos-mensuales-de-la-deuda (16 h). Los tres en mail, home y página; títulos con `{periodo}` ("Resultado
  fiscal de noviembre"). `sin_calendario_externo:` del yaml = organismos sin calendario verificable (BLS, FMI,
  comunicaciones del BCRA, Secretaría de Comercio), listados en /calendario/ con motivo y link, nunca con fecha.
  Tests: `tests/test_agenda_argentina.py`. Todo evento lleva link: si no tiene otro, el calendario oficial de su
  organismo (`url` del yaml). **Etapa 3c** (EE.UU., `cal_eeuu.py`, sólo en /calendario/, `en_mail: false`): PBI (todas
  las estimaciones nacionales, no estados/condados) y PCE ("Personal Income and Outlays") de la suscripción .ics
  oficial de la BEA (UTC -> hora del Este), y ventas minoristas ("Advance Monthly Sales for Retail and Food Services")
  del calendario de la Census (página del año en curso + los otros años que linkea). Título en inglés armado por el
  monitor: `titulo_en` del yaml con `{periodo_en}` (va en data-en). CPI y empleo (BLS) e ISM (pide login) quedan en
  `sin_calendario_externo:`. Tests: `tests/test_agenda_eeuu.py`. **Etapa 3d** (región, `cal_latam.py`, sólo en
  /calendario/, `en_mail: false`): Copom de los .ics oficiales del BCB (`api/exportarics/sitebcb/agendaics?lista=Reuniões
  do Copom`: un evento por día de reunión, la decisión es el ÚLTIMO día, sin hora; `lista=Atas e Comunicados do Copom`:
  actas 08:00 de Brasilia) y Banxico del PDF "calendario de decisiones de política monetaria" que linkea su página de
  anuncios (tabla mes x columnas: columna por la x del encabezado, superíndices de notas descartados por tamaño de letra;
  hora de los anuncios de la nota al pie, 13:00 CDMX; minutas sin hora; sólo el año del PDF: el del año siguiente se
  publica en diciembre y la alerta semanal de `meses_alerta` avisa si falta). El Banco Central de Chile responde con un
  desafío anti-bot (Incapsula): va en `sin_calendario_externo:`, no se esquiva. Tests: `tests/test_agenda_latam.py`.
- **Links de la agenda** (ronda dic-26, Bloque 3, `PROMPT_ronda_dic26.md`): ningún evento linkea a un calendario general. INDEC (`indec_temas.py`, `agenda.link_indec`): el informe que trae el calendario si ya salió (se detecta en la corrida posterior: la caché del mes se vuelve a bajar); si no, la página temática Nivel4 de `fuentes/indec_temas.yaml` (`empieza:` = comienzo del título sin mayúsculas, gana el más largo; `evidencia: pdf:<prefijo>` = los informes de esa publicación están en esa página, verificado el 22/12/2026; la página se lee con requests en `/Nivel4/Tema/a/b/c`, la completa se arma con JS; una ruta inexistente del INDEC responde 200 con la cáscara vacía: verificar por el contenido); sin mapear, "Informes técnicos" del INDEC + alerta semanal de `verificar_calendario.py` (`sin_tema:`). Externos: cada tipo de `eventos:` de calendario.yaml lleva su `url` (FED: página del FOMC; BCE: Monetary policy decisions; BoJ: Statements on Monetary Policy; BoE: Monetary policy summary and minutes) o el organismo `url_general`; los publicados, su propia página. Tests: `tests/test_indec_temas.py` (también que ninguna url sea un calendario).
- `frescura.py` — línea de frescura bajo el valor de cada card (Bloque B2, sólo `index.html`;
  `run.py` le pasa `frescura_ctx` a `dashboard.generar`): período del último dato, estado y próximo
  dato. Con calendario (indicador en `calendario.yaml`): "✓ al día · próximo DD/MM, 16 h", "X
  publicado el DD/MM, entra en la próxima actualización" (margen: publicación + 1 día hábil) o "⚠
  atrasado · X se publicó el DD/MM" (para eso `calendario.yaml` baja también `meses_atras` meses
  anteriores). Sin calendario: "próximo: sin calendario oficial"; diarias: "próximo DD/MM
  (estimado)" (próximo día hábil). Rezago grave (franja "⏸ … sin datos nuevos hace N meses"): días
  desde el CIERRE del período > 90 (trimestrales 90 + 92; piso `rezago_normal_dias`), N = meses
  completos desde ese cierre. **Diarias: a los 10 días hábiles sin datos** (`UMBRAL_DIARIAS_HABILES`,
  mismo piso; bloque MAE, 08/11/2026). **Frecuencia** (`frecuencia_de`): campo opcional `frecuencia:
  diaria|mensual|trimestral|semestral|anual` del yaml > fuente (`FUENTES_DIARIAS`/`CALCULOS_DIARIOS`: mae_*, tesoro_ust,
  byma, byma_bono, dolar, spread_bono_ust, brecha) > separación de las fechas, SÓLO con 2 puntos o más (con uno se
  muestra la fecha, nunca se adivina el período; #24). Una fuente diaria nueva -> sumarla a esos sets. Cards con varias series: si alguna está frenada y otra no, la franja
  nombra la frenada. Colores: grises + `principal_2` "al día", NUNCA el `negativo` (bordó, es el de los negativos del
  Bloque C). Ojo: el chequeo de frescura de `run.py` (alertas) mide desde la fecha cruda del dato,
  no desde el cierre. Tests: `tests/test_frescura.py`.

- **Calendario y avisos en el mail diario** (Bloque B3, diseño aprobado por Pedro el 07/11/2026):
  - `agenda.py` (funciones puras) arma en `run.py`, después del dashboard macro, la clave `agenda` de
    `data/ultima_corrida.json`: `calendario` (hoy / `esta_semana` = de mañana al viernes /
    `proxima_semana` = lunes a viernes siguientes, sin fines de semana, Bloque 1 post-Twitter / próxima, feriado, primer día hábil de la semana, estado de la
    caché: `ok`, `cache_vieja` si un mes de la ventana se bajó hace más de 7 días, `no_disponible`),
    `publicaciones` (por publicación de `calendario.yaml`: período del dashboard, estado del B2 y
    bloque "Dato nuevo" según `apertura`), `atrasados` (uno por publicación) y `graves` (deduplicados
    por serie). Las líneas salen de `ctx.registro`, que llena `dashboard._linea_frescura`, con la
    misma redacción del dashboard (`frescura.texto_linea`). El mail (`mail_agenda.py`) NO recalcula
    nada; si la agenda no es de hoy, muestra "Calendario del INDEC no disponible hoy".
  - Orden del mail: Dato nuevo → Hoy se publica → Esta semana → Indicadores → noticias. **"Datos
    demorados" NO va nunca en el mail** (decisión de Pedro del 11/11/2026, ni con datos muy viejos): sigue en
    `/calendario/#demorados` y en el aviso semanal de atrasados a Pedro (`agenda.avisar_atrasados`), que no cambia. Sólo publicaciones del INDEC; sólo la pestaña macro; sin fila del REM (pendiente #10).
  - "Dato nuevo": abre el PRIMER mail en que el período del dashboard supera a
    `periodos_anunciados` de `data/mail_enviado.json` (lo commitea `email_diario.yml`; se escribe sólo
    tras un envío exitoso, nunca en `--dry-run`). Sin esa clave se inicializa sin anunciar.
    `apertura` en `calendario.yaml`: sólo series que el dashboard ya calcula.
  - Frecuencias (D1): aviso a Pedro semanal por publicación atrasada (`agenda.avisar_atrasados`, estado en
    `data/frescura_estado.json`). Atrasados y rezago grave ya no van en el mail diario (11/11/2026); la agenda
    los sigue armando (`atrasados`, `graves`) para la página del calendario y ese aviso.
  - `verificar_calendario.py` corre ANTES de `run.py` en `coyuntura.yml` (`continue-on-error`).
  - Colores de las secciones nuevas: `tema.py` (paleta del Bloque C; el Bloque 2 de
    `PROMPT_mail_v3.md` debería leer de ahí). Tests: `tests/test_agenda.py`, `tests/test_mail_agenda.py`.

- **Organización del sitio** (Bloque E, diseño aprobado por Pedro el 07/11/2026; etapas E1 calendario →
  E2 home → E3 temas → E4 series → E5 identidad). **Bloque E CERRADO el 08/11/2026** (las 5 etapas en
  producción). Estructura final del sitio (GitHub Pages, `docs/`): `/` home, `/calendario/`, 10 temas desde el 30/11/2026 (eran 8)
  (`/<slug>/`, orden y contenido en el bloque `temas:` de indicadores.yaml), `/serie/<slug>/` (59 páginas),
  `/acerca/`; `financiera.html` y las anclas viejas (`#precios`, …) redirigen. Lo pendiente de diseño y
  contenido que salió del bloque está en `docs_internos/PENDIENTES.md` (sección "Contenido": C1
  descripciones, C2 negativos en combos de dos barras; "Bloques futuros": F1 agenda ampliada). Etapas:
  - E1: `pagina_calendario.py` genera `docs/calendario/index.html` (run.py, `_generar_calendario`, después de
    `agenda.armar`; nunca corta el pipeline). Hoy / Esta semana (misma ventana que el mail,
    `agenda.fin_ventana`), estado de cada publicación de `calendario.yaml` (línea del B2 + próxima fecha,
    `agenda.proximas`), el mes con pestañas (anterior, actual y 2 siguientes, `agenda.armar_meses`: estados
    `incorporado`/`publicado`/`atrasado`/`proximo`), datos demorados y series sin calendario
    (`agenda.sin_calendario`). Las publicaciones del INDEC que el monitor no usa van ocultas detrás de un
    checkbox (D6). Sin agenda: "Calendario del INDEC no disponible hoy". Nada estimado.
  - `sitio.py`: armazón común de las páginas nuevas (cabecera, nav, pie, CSS base desde tema.py), `slug()` de
    las cards (D7, `slug:` opcional en el yaml), `nav_sitio()` (Pulso · Agenda · temas · Descargas), `pie_sitio()`
    (inicio del proyecto, sin link desde el Bloque 9 post-Twitter: el código es privado, Acerca, LinkedIn y el mail de contacto como `mailto:` común
    (`sitio.MAIL_CONTACTO`; pedido de Pedro del 11/12/2026, antes iba ofuscado y el link se veía como "#"). Es la única
    dirección que va escrita en el sitio).
  - E2: `temas.py` + bloque `temas:` de indicadores.yaml (cada ítem = nombre de card, `tabla:`, "Semáforo
    del EMAE" o los extras de run.py; cada card en UN solo tema, sin las `solo_referencia`). run.py
    (`_generar_temas`) llama a `dashboard.generar(..., tema=, temas_nav=, raiz="../")` una vez por tema ->
    `docs/<slug>/index.html`. Card nueva
    sin tema: sale en "Sin tema asignado" del tema de su bloque + `::warning` (y falla tests/test_temas.py).
    `con_titulares` acepta el conjunto de nombres macro (titulares sólo en esas). Frescura en todas las cards
    (D4), pero la agenda del mail usa `run._ctx_solo(ctx, indicadores)`: el registro SÓLO de las macro, en el
    orden del yaml (el mail queda idéntico). `pagina_home.py`: `docs/index.html` (franja Hoy/Esta semana de
    la agenda, 9 datos clave del bloque `home:` del yaml con valor/variación de la MISMA card de su tema y
    frescura + mini Chart.js SÓLO de la serie que la resume (decisión de Pedro); EMAE con las funciones de card sin registrarse en la
    agenda; temas con 2 titulares; datos demorados; redirección de las anclas viejas `#precios`… a su tema,
    `sitio.REDIRECCION_ANCLAS`) y `docs/acerca/index.html`.
  - E3: la página de tema lleva cards COMPACTAS (`dashboard._card_compacta`: toda la card es un `<a>` a
    `../serie/<slug>/`, asterisco como texto, mini Chart.js sin ejes de `_mini_card`/`_mini_extra`: últimos 12
    meses de una diaria, 24 datos de una mensual, 8 de una trimestral; overlay con todas sus series, espejo,
    incidencia apilada 13 meses, sectores; combos con rezago/evento: "Gráfico completo en la página de la
    serie") y una bajada (`_bajada_tema`: series, al día, sin datos nuevos, próxima publicación de la caché,
    nunca estimada). Sólo los minis van embebidos (la página ya no carga las series completas). Cada card
    tiene `docs/serie/<slug>/index.html` (`_escribir_series`: la card completa de siempre + su nota como *1;
    E4 le suma próximo dato, contexto y últimos datos). Los datos clave de la home linkean a su serie.
    `financiera.html` es una redirección a `mercados/` (`pagina_home.generar_redireccion`).
  - E4: la página de serie lleva miga, kicker (tema), titular, `descripcion:` del yaml (si falta, `subtitulo`),
    valor/variación/frescura, caja "Próximo dato" (`_proximo_dato`: fecha de la caché del calendario,
    "todavía sin fecha" o "sin calendario oficial"; nunca estimada salvo la línea de las diarias del B2),
    el gráfico completo (`_card_cell(solo_grafico=True)`), "Último dato, en contexto" (las mismas filas del
    "Dato nuevo" del mail, `agenda.armar_apertura`, sin recalcular), "Últimos 13 datos" (`_tabla_ultimos`:
    la serie resumen + hasta 3 más de la card CON SU MISMA FRECUENCIA; también es la vista accesible del
    gráfico), la nota completa y "También en <tema>". El encabezado "fuentes:" de cada serie es el de esa
    serie, no el de todo el tema. `pagina_serie: <slug de tema>` en un `solo_componente` le da página de
    serie sin card en el tema (hoy: EMAE general, con `titular_regla: direccion`, sujeto "El EMAE").
    Agenda: cada publicación lleva `url` (`agenda.url_serie`: la card cuya serie resumen es esa; si no, la
    primera card que la dibuja; si no, su `pagina_serie`); el "Dato nuevo" del mail linkea ahí y cae al
    `#ancla` si no hay `url`. El link de "Datos demorados" del mail va a `calendario/#demorados`.
  - Decisiones tomadas en el bloque (ya implementadas): 9 datos clave en la home (los 8 propuestos + EMAE,
    que tiene página de serie pero no card de tema; `titular_regla: direccion`, sujeto "El EMAE", en E4);
    tasas bancarias en "Dinero y crédito", cauciones y CER en "Mercados" (D8 opción A); riesgo país en
    Mercados, PBI nominal en Actividad; URLs `/serie/<slug>/`; mapeo de temas en un bloque `temas:` de
    indicadores.yaml; financiera.html pasa a redirigir a `/mercados/`; anclas viejas (`#precios`, ...)
    redirigidas desde la home. Pie y Acerca: "Proyecto iniciado el 9 de julio de 2026"
    (sin link al repo desde el Bloque 9 post-Twitter); contacto por mail (`mailto:`, sitio.MAIL_CONTACTO) y LinkedIn.
  - E5 (identidad A+B+C, elegida por Pedro): A = cabecera, títulos de página y titulares en serif del sistema
    (`fuente_titulares` de tema.py, Georgia/Times; kickers, valores y datos siguen en sans); B = rampa
    protagonista ciruela (`principal_1..3`, `principal_contexto`; antes `azul_*`, renombrado en tema.py, las
    variables CSS `--principal-*`, el JS y mail_agenda.py), banda ciruela en cabecera y pie; C = la frescura
    como sello: estampilla en cada card del tema (`frescura.html_sello`, la misma línea del B2 partida en
    período/estado/resto: borde lleno al día o publicado, punteado atrasado, gris con fondo rezago grave,
    gris claro sin calendario o diaria; la línea completa sigue en la página de la serie y la franja ⏸ en la
    card) y estampillas de fecha (`sitio.tile`) en la franja Hoy/Esta semana de la home y en el calendario.
    Todo el CSS de identidad está en `sitio.CSS_IDENTIDAD`, al final del `<style>` de todas las páginas (sitio.pagina
    y la plantilla de dashboard.py). Mail: botón "Ver el dashboard completo" = `principal_1`, "Leer nota" =
    `principal_2`, texto = `texto`, gris de variación nula = `texto_3`, desde tema.py; el verde/rojo de la
    variación de los indicadores queda para el Bloque 2 de PROMPT_mail_v3.md. Tests: `tests/test_identidad_e5.py`.
- **Revisión mobile** (pre-lanzamiento, 12/12/2026, pedido de Pedro): pantalla completa = modal propio (`fsModal` en el JS de
  dashboard.py: el .cell se muda a un overlay fijo 100vw × 100dvh con ✕ de 48 px, bloquea el scroll del fondo, cierra con
  ✕/Esc/atrás, sugiere girar el teléfono y redimensiona al rotar; NO usar la Fullscreen API: en el iPhone no existe salvo
  para <video>). Gráficos en el celular (`CELULAR`/`TACTIL`): 4 marcas por eje, tooltip arriba del área del gráfico
  (posicionador `arriba`), leyenda en prosa debajo, rótulos de gobierno que no se pisan. Header compacto, menús y botones
  (vista, transformaciones, escala, gobiernos, PNG, ⛶, chips y pestañas de la Agenda, selectores de los paneles) de 44 px
  como mínimo (`sitio.CSS_IDENTIDAD`, bloque "Revisión mobile"; ES/EN y la firma con área táctil ampliada por ::after).
  Tablas: `sitio.JS_TABLAS` mete toda `table.tabla` en un `.tabla-scroll` y le pone `.desborda` si es más ancha que la
  pantalla (primera columna fija y sombra). Minis con carga diferida (`perezoso`, IntersectionObserver). Prueba con
  Playwright en iPhone SE/14 (WebKit sin requestFullscreen) y Pixel 7, ES y EN. Tests: `TestRevisionMobile`.
- **Gráficos: base dic-2023, Máx, gobiernos y "Elegí tu rango"** (mejoras de Norberto, Bloque 1, 18/12/2026;
  `PROMPT_mejoras_norberto.md`). (1) `base_indice.py`: toda serie cuya `unidad` empieza con "índice" se DIBUJA con
  dic-2023 = 100 (promedio del período que contiene dic-2023 según la frecuencia: diciembre, 4.º trimestre, 2.º semestre o
  2023), en una copia del histórico (`dashboard.generar` y `pagina_home.armar_datos_clave`); unidad "índice dic-2023 = 100"
  y la frase `base_indice.NOTA_ES/EN` al final de la nota. Histórico, CSV de /descargas/ y diccionario conservan la base de
  la fuente. `rebase_vista` también rebasa en dic-2023. `base_propia: true` = no se rebasa (CER, ICL, confianza del
  consumidor, PTF/ARKLEMS con base en su primer año). Una serie sin dato en dic-2023 queda con su base y sale un
  `::warning title=Base dic-2023`. (2) Vista inicial = Máx (5A en las cards sin Máx); máx./mín. del pie = toda la serie.
  (3) Botón "Gobiernos" PRENDIDO de entrada (localStorage `coy_gobiernos` = '0' sólo si alguien lo apagó); rótulos
  horizontales en hasta 3 renglones (2 en el celular), los de facto como "Gob. de facto" (`gobiernos.para_js`), y el
  gobierno en curso al principio del rango en el borde izquierdo. (4) "Rango…" -> "Elegí tu rango" con Desde/Hasta
  precargados con la primera y la última fecha. (5) Eje parejo: el eje X es categórico y las diarias largas llevan el
  tramo de más de 2 años submuestreado (`MAX_PUNTOS_VIEJOS`); si el rango toma los dos tramos, el JS (`parejo`, con
  `paso_viejo`/`corte_reciente` de la serie) le aplica el mismo paso al reciente, para que el tiempo no se comprima a la
  izquierda en Máx; las líneas de gobierno van en el primer punto visible desde la asunción. Tests: `tests/test_base_indice.py`.
- **Exportaciones por sector y salario por rama** (mejoras de Norberto, Bloque 2, 22/12/2026): sección "Por sector" de Comercio exterior (`temas.SECTORES`, `comex_sectores.py` desde `run._panel_sectores`, sin red: sale del histórico). Cada sector del bloque `comex_sectores:` del yaml = SUMA de subrubros del ICA (series "Expo · ...", dataset 75 de datos.gob.ar, `solo_componente`); NO son los "complejos exportadores" del INDEC (anuales). Selector de sector y de vista (i.a., m/m, acumulado del año, monto) y tabla. Salario: `fuente: oede_remuneracion` + `ciiu:` (`fuentes_oede.py`: Excel de la serie mensual de remuneraciones del OEDE, hojas C 7/8/9 = CIIU a 2/3/4 dígitos con sus ceros, link tomado de la página, caché `data/_cache_oede_rem.csv`; `OedeFormatoError`), real i.a. (IPC), en USD (A3500 promedio del mes) y contra el promedio privado (`ciiu: TOTAL`). El resumen del mes suma la variación m/m. Tests: `tests/test_comex_sectores.py`.
- **Montos de los pagos en dólares y deuda por acreedor** (mejoras de Norberto, Bloque 3, 22/12/2026): en /pagos/, `deuda_tenedores.py` baja de "Datos trimestrales de la deuda" de Finanzas el Excel (hoja A.1.9: VN original en circulación por título en U$S) y el informe (cuadro "por acreedor"; la frase aparece antes en el índice) del mismo trimestre; caché `data/deuda_tenedores.json`, sólo se pisa con datos que pasaron los controles (`FinanzasFormatoError`). `pagos.agregar_montos`: monto = VN / 100 × pago por 100, unido por ley y vencimiento final (nunca por nombre); los Bopreales (BCRA) y los títulos emitidos después del cierre van sin monto. `pagos.html_resumen`: tabla por mes y la tenencia AGREGADA (Finanzas no publica la tenencia por bono: no se reparte cada pago). El título de la agenda suma "USD X M en total". Tests: `tests/test_deuda_tenedores.py`.
- **Vencimientos de la deuda** (ronda dic-26, Bloque 2, decisiones de Pedro del 22/12/2026): sección "Vencimientos de la deuda" de /fiscal-y-deuda/ (`temas.VENCIMIENTOS`, `vencimientos_deuda.py` desde `run._panel_vencimientos`; link desde Bonos en dólares, `run._LINK_VENCIMIENTOS`). Fuente: el Excel de "Datos trimestrales de la deuda" de Finanzas (los links de `deuda_tenedores.links`), hojas de perfil reconocidas por su TÍTULO (anual A.3.7/A.3.8, mensual A.3.2-A.3.5 hasta diciembre del año siguiente al cierre), millones de USD al tipo de cambio y CER del cierre (perfil estático). Aperturas: capital e interés, acreedor (FMI/BID/BIRF/otros, bilaterales, BCRA = adelantos + letras intransferibles, bonos y letras), moneda (filas oficiales de pesos CER/no CER y moneda extranjera) e instrumento (cada título por su denominación, `tipo_bono`; una moneda desconocida falla). Cada apertura tiene que sumar el TOTAL (`FinanzasFormatoError`). Tenedor (opción A de Pedro): Finanzas no lo publica en tablas; sale de los gráficos "por acreedor" y "en poder del sector privado" del informe trimestral, leídos de sus rectángulos vectoriales calibrados con el eje (`_leer_grafico`; el cuadrito de la leyenda puede tener otro tono: va al color de barra más cercano, uno a uno). Control: el privado de los dos gráficos coincide (±USD 60 M o 1%) y nada supera el total del Excel; la diferencia (adelantos, letras intransferibles y letras con el sector público, nota (2) del informe) va como "sector público, fuera del gráfico". Sólo anual y hasta el último año del gráfico (2051). Por mes: desde el mes en curso (los pasados se omiten). Caché `data/vencimientos_deuda.json`, se pisa sólo con un trimestre nuevo que pasó todo. Tests: `tests/test_vencimientos_deuda.py`.
- **Tipo de cambio real y monedas** (ronda dic-26, Bloque 4, tandas 1 y 2, decisiones de Pedro del 23/12/2026): `fuentes_itcrm.py` = planilla oficial del BCRA (`ITCRMSerie.xlsx`, `fuente: bcra_itcrm` + `campo: ITCRM|<socio>`, diaria desde 1997; reemplaza a la de datos.gob.ar, frenada en ene-2026) + estimación propia hasta hoy (`calculo: itcrm` + `campo` + `ipc_id`; `agregacion_mensual: promedio_corridos` = mensual). **La planilla deja los precios relativos fijos desde el 01/08/2026** (variación por precios = 0 en los 13 socios): la estimación empalma en el ANCLA (`ancla`, último día con precios, se detecta en cada corrida), no en el último día publicado. Convención verificada: cotizaciones de la API cambiaria del BCRA (su "USD", no el A3500), inflación del mes en partes iguales por día, media geométrica encadenada con los ponderadores oficiales. IPC de los socios: OCDE (hacen falta los DOS flujos, COICOP 2018 y 1999) y FMI (Uruguay, Vietnam); mes sin publicar = última variación; Argentina = REM. Prueba hacia atrás a 68 días: 0,4% medio, 1,0% máximo (China sola, hasta 5%). Estado en `data/itcrm_estado.json`; `marcar()` pone `estimado_desde` y el subtítulo en las cards con `estimado: itcrm`, y el JS del overlay dibuja punteadas las series de `estimadas:` (con ese tramo, el punteado significa sólo estimación). `contexto_visible: true` = líneas de contexto más oscuras. `monedas.py`: panel "Monedas del mundo" y mapa de calor "El peso contra cada moneda" (nominal y real, 1/3/12 meses; azul = el peso se aprecia) en Mercado (`temas.MONEDAS`, `run._panel_monedas`) y serie larga `fuente: bcra_moneda` + `moneda:` (unidades por dólar, promedio mensual, caché `data/_cache_monedas.csv`; el peso mexicano es MXP en el BCRA). Régimen de Transparencia: NO se hace (decisión de Pedro). Tests: `tests/test_itcrm.py`.
- **Informe Monetario Diario y balance cambiario** (ronda dic-26, Bloque 4, tandas 3 y 4, 23/12/2026). IMD (`fuente: bcra`, ids verificados en el catálogo v4.0): M1 (1232), M2 privado (1239) y M3 (1234; coincide con el de datos.gob.ar hasta 0,04%) en "Agregados monetarios (M1, M2, M3)" (cierra el #23); liquidez de los bancos (1221, 1228); líneas del exterior (1201, 1202); tasas UVA (1227 diaria promediada + 1240 mensual con `agregacion_mensual: fin_de_mes`, para que caigan en la misma fecha); depósitos del Gobierno en el BCRA (1265 en pesos; **1266, "en moneda extranjera", viene expresada en PESOS**: se divide por el A3500); reservas a fin de mes desde 1940 (1605) en Estructural. Balance cambiario: `fuentes_cambiario.py`, `fuente: bcra_cambiario` + `cuadro: balance|mercado` + `codigos: [...]` (suma), API `indicadorescambiarios/v1`, millones de USD desde ene-2003. **Un mes sin publicar viene con todos los montos en 0** (no da error): se descarta; un 0 en el medio, un código con otro nombre (`NOMBRES`) o cuentas que no suman la variación de reservas = `CambiarioFormatoError`. En `balance` los egresos vienen en positivo; en `mercado`, en negativo. Caché `data/_cache_cambiario.csv` (completa una vez por semana; entre medio, los últimos 6 meses). La API va atrasada respecto del informe del BCRA (el 23/12/2026 llegaba a sep-2026): `rezago_normal_dias: 150`. Mecanismos nuevos: `mismo_eje: true` en `combo_barras_linea` (barras y línea en la misma unidad, un solo eje) y `color_por_serie: true` en `incidencia_stack` (un color fijo por componente en vez de bordó para todo lo negativo: componentes que cambian de signo). Tests: `tests/test_series_imd.py`, `tests/test_fuentes_cambiario.py`.
- **Informes** (ronda dic-26, Bloque 5, plan aprobado por Pedro el 23/12/2026): `informes.py` (Markdown con la librería
  `markdown`, extensiones `extra` + `sane_lists`). Pedro escribe en `informes/coyuntura/` o `informes/financiero/` con
  front-matter (`titulo`, `fecha`, `resumen` obligatorios; `autor`, `tags`, `idioma` es|en, `pdf`, `imagen`, `slug`,
  `traduccion`, `borrador`; claves con o sin acento). Plantilla `informes/_ejemplo.md` (los archivos con "_" no se
  publican). Fecha futura = se publica ese día. URL `/informes/<sección>/<AAAA-MM>-<slug del título>/`; una repetida va
  con warning y afuera. `{{grafico: <slug de /serie/>, desde:, hasta:}}` = el gráfico de la página de la serie
  (`dashboard.GRAFICOS`, que llena `_escribir_series` en la misma corrida; `dashboard.escribir_informe`), sin titular ni
  valor del día, con su nota numerada, "Ver la serie →" y el rango inicial aplicado con "Elegí tu rango"
  (`_JS_RANGO_INFORME`); un slug inexistente = "Gráfico no disponible" + warning. El texto va con `data-no-i18n` (no se
  traduce); los gráficos, sí. `traduccion:` une las dos versiones (hreflang y el botón ES/EN salta a la otra; el índice
  muestra sólo la del idioma elegido). Menú "Informes" (`sitio.INFORMES_MENU`, lo llena run.py antes de armar las
  páginas) sólo con las subsecciones que tienen algo publicado; "Coyuntura" lleva `data-en` "Macro" (el diccionario lo
  traduciría "Heatmap"). Tarjeta Open Graph tipo article con `imagen:` propia o la del sitio; compartir en X y LinkedIn
  con links comunes. `docs/sitemap.xml` (todo el sitio, sin redirecciones; lastmod sólo en informes) + `docs/robots.txt`.
  `informes.limpiar` borra de docs/informes/ lo que deja de publicarse. Tests: `tests/test_informes.py`.
- **Estado del mercado en el header de la home** (12/12/2026): "mercado: en rueda, cada 30 s" sólo en día hábil de 11 a
  17 h AR; si no, "mercado: cierre del vie 11/12" (`pagina_home.estado_mercado`; el navegador lo recalcula cada minuto,
  `JS_MERCADO`, con los feriados en `data-feriados`). Tests: `TestEstadoMercado`.
- **Escala tipográfica** (ronda post-Twitter, Bloque 10d.1, decisión de Pedro del 09/12/2026): reemplaza la serif del E5. Una sola familia (sans del sistema; `fuente_titulares` de tema.py = `fuente`), la serif SÓLO en la marca "radAR" de la cabecera (`fuente_marca`). Siete tamaños con rol fijo (variables `--t-xs`…`--t-xxl` al final de `sitio.CSS_IDENTIDAD`, con !important porque cada módulo traía los suyos): 36 marca · 28 título de página · 22 sección y valor · 18 titular de card · 15 texto · 13 secundario · 11 rótulos y pies. Un estilo nuevo usa esas variables, no un tamaño suelto (test en `tests/test_identidad_e5.py`).
- **Compartir y descargas** (ronda Twitter, Bloque 1, 30/11/2026): `descargas.py` escribe en cada corrida
  `docs/datos/<slug>.csv` (`fecha,valor`; mensuales y trimestrales con el PRIMER día del período aunque la serie se
  guarde a fin de mes), `docs/datos/catalogo.csv` y la página `/descargas/`. Sólo series del yaml con datos (sin
  huérfanas ni `vista:` sin fuente propia); borra los CSV de series que dejan de publicarse. La página de serie
  lleva "Descargar datos" y el botón "PNG ↓" (JS `descargarPNG`: título, leyenda, gráfico tal como se ve, fuentes
  y marca chica con la dirección de la página; en pantallas angostas redibuja a 1000 px para que salga apaisado).
  `sitio.meta_compartir` = Open Graph + tarjeta de Twitter ("summary", sin imagen todavía) en todas las páginas
  (`sitio.pagina(ruta=, descripcion=)`; en dashboard.py, `__META__` con `_desc_compartir`). Tests:
  `tests/test_descargas.py`. Imagen para compartir: `docs/img/compartir.png` (1200 × 630, sin datos, opción (a) de
  Pedro), la arma `og_imagen.py` a mano (Pillow, fuera de requirements; volver a correrlo si cambia el nombre o la
  paleta); tarjeta `summary_large_image`.
- **El día en 5 datos**: ELIMINADO (decisión de Pedro del 08/12/2026, Bloque 10c post-Twitter): ni home, ni mail, ni PNG, ni "Copiar para X". En el mail lo reemplaza "Indicadores clave".
- **Hoy en el mercado** (ronda Twitter, Bloque 2.1, 02/12/2026): arriba de `/mercados/` (`temas.MERCADO_HOY`, ítem especial;
  `mercado_hoy.py`, funciones puras, desde `run._panel_mercado`). Tiles del bloque `mercado_hoy:` del yaml (último dato de
  cada serie del histórico, nunca con fecha futura; `var: pct|pp|pb`; una serie con `aviso`/`ocultar_variacion` va "en
  revisión", sin variación) con selector 1 rueda / 5 ruedas / 1 mes / 3 meses / en el año (calculado en el navegador);
  distancia del A3500 al techo de la banda; familias de bonos (mediana de los bonos del canje 2020: precio sumando los
  pagos cobrados en el período y cambio de TIR, `bonos_usd.bonos_para_familias`); "El cierre": una línea por segmento
  armada por reglas en ES/EN ("(dato del dd/mm)" si la fecha difiere). Series nuevas del BCRA (verificadas en el
  catálogo v4.0 el 02/12/2026): A3500 (idVariable 5) y la banda (1187 inferior, 1188 superior), card "Dólar mayorista y
  banda cambiaria" en Dólar y reservas. Tests: `tests/test_mercado_hoy.py`.
- **Bonos en pesos** (ronda Twitter, Bloque 2.3, primera etapa, 03/12/2026): tema `/bonos-en-pesos/` (en el nav después
  de Bonos en dólares), "Panel de bonos en pesos" (`temas.BONOS_PESOS`) de `curva_pesos.py` desde `run._panel_pesos`.
  Universo NO hardcodeado: lo que data912 lista en `/live/arg_notes` y `/live/arg_bonds`, clasificado por la ficha
  técnica oficial de BYMA (`bnown/fichatecnica/especies/general`, emisor "Gobierno Nacional", clase por la
  denominación), una línea por ISIN (la de pesos). Caché permanente de fichas en `data/fichas_byma.json`. Tasa fija:
  pago = 100 × (1 + TEM)^(días 30/360 / 30) con la TEM de la ficha o de `fuentes/tem_lecaps.yaml` (transcripta con
  link; sin TEM verificada, afuera). CER cero cupón: capital × CER(liq − 10 hábiles) / CER(emisión − 10 hábiles),
  TIR real. Dollar linked: 100 USD al último A3500, TIR en USD. TIR ACT/365, liquidación T+1. Verificado contra
  resultados de licitación de Finanzas (T15E7 pago 161,10; TZX28 10,54% vs. 10,50%; D15E7 4,76% vs. 4,77%; Finanzas
  publica la TIREA en 30/360). Tabla de tasas de referencia en TNA y TEM (`bonos_pesos: tasas:` del yaml). El MAE NO
  sirve para estos flujos (T15E7: 153,91, mal). **Etapa 2** (04/12/2026, decisiones de Pedro): **TIR ACT/365 en todo
  el monitor** (una sola; la TIREA 30/360 de Finanzas no se muestra). TAMAR (LETAMAR/BONTAM): fórmula de las
  Resoluciones Conjuntas (TAMAR TEM = [(1 + (TAMAR + margen)/(365/32))^(365/32)]^(1/12) − 1, TAMAR de bancos privados
  promediada de emisión − 10 hábiles a vencimiento − 10 hábiles), margen de la licitación de emisión en
  `fuentes/tamar_pesos.yaml` (con link; sin margen, afuera); **supuesto: la TAMAR que falta publicar queda constante en
  su último valor**. Duales CER/TAMAR + 3%: pagan el mayor; la pata CER se proyecta con el IPC publicado y después con
  la última encuesta del REM (`fetchers.fetch_rem_ultima_encuesta`, `curva_pesos.inflacion_rem`) con la metodología
  del BCRA (verificada: del 15 al 15 el CER crece con el IPC del mes anterior, geométrico día a día); breakeven =
  inflación mensual constante que iguala las patas. Dual fija/TAMAR (TTD26) va con los TAMAR. CER con cupón (TX28,
  TX31, `fuentes/cupones_pesos.yaml`): TIR real con todos los flujos. Supuestos en la nota y en los tooltips. Afuera
  (PENDIENTES #35): TMVE8 (dual TAMAR/DL) y TY30P. Tests: `tests/test_curva_pesos.py`.
- **Futuros de dólar** (ronda Twitter, Bloque 2.4, 04/12/2026): tema `/futuros/` (en el nav después de Bonos en pesos),
  "Futuros de dólar (A3)" (`temas.FUTUROS`) de `futuros.py` desde `run._panel_futuros`. Fuente: la API pública de
  cierres que usa el sitio de A3 Mercados (`apicem.matbarofex.com.ar/api/v2/closing-prices` y `spot-prices`, sin
  clave ni documentación): ajuste, cierre, variación, volumen, interés abierto y la `impliedRate` de A3. Contratos
  DLRMMAAAA: vencen el último hábil del mes y liquidan al A3500 (verificado: DLR122025 = A3500 del 30/12/2025); **el
  31/12 no hay A3500 ni rueda** (`futuros.DIAS_SIN_CAMBIOS`; el calendario general lo trata como hábil, PENDIENTES
  #36). Tasa directa/TNA/TEM contra el A3500 de la fecha de los cierres; verificación en cada corrida: con el spot de
  A3 ("UST$T/CI", mayorista contado) la fórmula reproduce la `impliedRate` (dif. < 0,0001 pp el 03/12/2026; warning
  si pasa de 0,05). Devaluación mensual implícita por tramo (30 días equivalentes) vs. la variación del tipo de cambio
  PROMEDIO mensual del REM (verificado en el informe del REM: promedio simple de días hábiles del A3500; no es la
  misma medida que fin de mes, va en la nota). La card "Dólar futuro (DDF)" del MAE se sacó el 07/12/2026 (#37, decisión de Pedro: uno solo); `/serie/dolar-futuro/` redirige a `/futuros/`. El 31/12 sigue hábil en el calendario general (#36, decisión de Pedro). Tests:
  `tests/test_futuros.py` (fixture real `tests/fixtures/a3_dlr_2026-12-03.json`).
- **Cruces macro-finanzas** (ronda Twitter, Bloque 2.7, decisiones de Pedro del 04/12/2026): tema `/cruces/` (en el nav
  después de Pagos). "Cruces del día" (`temas.CRUCES`, `cruces.py` desde `run._panel_cruces`): SÓLO la foto del día
  (decisión de Pedro; data912 no tiene historia de LECAP/CER/DL), con las curvas que ya armó la corrida
  (`run._PANELES["pesos"]` y `["futuros"]`, por eso va después de esos paneles), interpoladas lineal en días a 1, 3, 6
  y 12 meses sin extrapolar: breakeven (fija vs. CER) vs. REM e IPC, devaluación implícita (fija vs. DL y futuros) vs.
  REM, y carry cubierto por contrato de A3 (LECAP interpolada vs. TEM del futuro). Riesgo país vs. fiscal: el combo
  "¿El mercado premia la mejora fiscal?" queda en Fiscal y el panel lo linkea. Series nuevas (macro, `grupo: Cruces`):
  `fuente: rem_12m` (`fetchers.fetch_rem_12m`: mediana "Próx. 12 meses" de cada encuesta del REM desde jun-2016, caché
  `data/_cache_rem_12m.csv` renovada sólo con una encuesta nueva) y `calculo: tasa_real_fisher` ((1 + TEA) / (1 +
  inflación) − 1, TEA de la TAMAR capitalizada a 30 días; `inflacion: rem_12m` = ex ante, `interanual` = ex post),
  en las cards "Tasa real ex ante y ex post (TAMAR)" e "Inflación esperada (REM, 12 meses) y observada". La card vieja
  "Tasa de interés real (TAMAR - inflación interanual)" de Tasas (resta en pp) no cambia. Tests: `tests/test_cruces.py`.
- **Calendario de pagos** (ronda Twitter, Bloque 2.6, 04/12/2026): tema `/pagos/` (en el nav después de Futuros),
  "Calendario de pagos" (`temas.PAGOS`) de `pagos.py` desde `run._panel_pagos`, próximos 12 meses. Dólares: el
  universo de `bonos_usd:` con renta y amortización del flujo del MAE (`emisiones/flujofondos/{ticker}`, campos
  `renta`/`amortizacion`) o, para los AO, de `fuentes/flujos_bonos_oficiales.yaml`. Pesos: los títulos del panel de
  bonos en pesos de la MISMA corrida (`run._PANELES["pesos"]`, por eso `_panel_pagos` va después de `_panel_pesos`):
  tasa fija con su pago por 100 VN, CER/TAMAR/duales/DL sólo el concepto (sin monto: dependen de índices futuros) y
  los CER con cupón con renta y amortización por 100 VN original "× CER". Días sin rueda ni liquidación = feriados de
  `calendario.yaml` de lunes a viernes (los de un año `verificado: false`, "provisorio"). Un pago en día no hábil se
  marca, sin mover la fecha. Filtros por moneda, familia y título en el navegador. Tests: `tests/test_pagos.py`.
- **FX y acciones** (ronda Twitter, Bloque 2.5, 04/12/2026). FX: el A3500 (BCRA idVariable 5) trae su historia completa
  desde el 04/03/2002 (`desde_historia:` en una `fuente: bcra` -> `fetch_bcra_historia` diaria, sin mensualizar) y
  tiene página de serie propia (`pagina_serie: dolar-y-reservas`, titular "El dólar mayorista"). `resumen_diario:
  pct|pp` en el yaml -> la página de la serie lleva "Resumen diario" (`dashboard.resumen_diario`: último, var. contra
  el dato anterior y en 30 días corridos, máx./mín. del mes del último dato); hoy en oficial, blue, MEP, CCL, A3500,
  brecha y canje. Las series con escala log en 5A/Máx tienen en su página el selector "Escala: Automática · Lineal ·
  Log" (`ESCALA_FORZADA` en el JS). Notas del dólar: ArgentinaDatos (que declara a DolarApi como fuente), sin
  empalmes. Acciones: "Panel líder de acciones" (`temas.PANEL_LIDER`, arriba de Acciones en /mercados/) de
  `acciones.py` desde `run._panel_lider`: universo = `leading-equity` de la API libre de BYMA (19 símbolos el
  04/12/2026; caché `data/panel_lider.json` si BYMA no responde), cierres de data912 (`/historical/stocks/<s>`,
  cruzados con el cierre de 24 hs de BYMA: warning > 1%), precio en pesos/MEP/CCL, variación 1 rueda/5 ruedas/1
  mes/en el año y mapa de calor (azul sube, bordó baja). Saltos de data912 sin ajustar (desdoblamientos, #38): `acciones.ajustar` divide los cierres previos por el factor verificado contra el histórico de BYMA (`chart/historical-series/history`, ajustado hacia atrás: cociente parejo en las 10 ruedas previas y fuentes iguales después); sin factor verificable, la variación que cruza el salto va sin dato. ECOG está en el panel de BYMA pero data912 no tiene su
  historia: va afuera y la nota lo dice. Tests: `tests/test_acciones.py`, `TestResumenDiario` en
  `tests/test_identidad_visual.py`.
- **Bonos en dólares** (ronda Twitter, Bloque 2.2, decisiones de Pedro del 02/12/2026): tema `/bonos-en-dolares/` (en
  el nav después de Mercado; la curva, el spread y el muro de AL30/GD30/GD35 se mudaron ahí desde Mercado). El "Panel
  de bonos en dólares" (`temas.BONOS`, ítem especial como la tabla de acciones) lo arma `bonos_usd.py` desde
  `run._panel_bonos`: universo en `bonos_usd:` del yaml (21 tickers verificados: Bonares, Globales y Bopreales; AN29 y
  BOPREAL Serie 4A/4B desde el 11/12/2026, #33 cerrado), precios en vivo de data912 (MEP `simbolo+"D"`, CCL `+"C"`, pesos = ticker; a las 06:30 es el cierre del hábil
  anterior; 11-17 h "rueda en curso"), MEP cruzado contra el cierre de BYMA (>1% -> warning y nota), flujos del MAE o,
  si el MAE no lo publica, de `fuentes/flujos_bonos_oficiales.yaml` (condiciones transcriptas del llamado oficial, con
  link). TIR/MD con la convención del #28, convexidad, Nelson-Siegel por familia, spread de ley (Bonar − Global con el
  mismo `par`) y TIR mediana por tramo (corte 3 años; Bopreales 1,5). Selector MEP/CCL/Pesos en el navegador. Nunca
  corta el pipeline. Tests: `tests/test_bonos_usd.py`. **Historia desde 2021** (`fuente: bono_usd`,
  `bonos_usd.serie`): cierres SIN ajustar de data912 (`/historical/bonds/<símbolo>D`, desde sep-2021) + el flujo
  completo (pagos ya hechos incluidos) de las condiciones oficiales: canje 2020 en `fuentes/condiciones_bonos_2020.yaml`
  (Decreto 676/2020, Anexo II rectificado por el 701/2020 para Globales y Anexo IV para Bonares; `flujos_2020`) y los
  AO en `flujos_bonos_oficiales.yaml`. En cada corrida, el flujo futuro reconstruido se compara con el del MAE (warning
  si difiere > 0,01 por pago; fixture `tests/fixtures/mae_flujos_soberanos.json`) y los cierres desde el último pago
  con BYMA (> 1%). Ex-cupón: el precio cae el día hábil anterior al pago, cuando la liquidación T+1 deja de incluirlo:
  la serie no salta. TIR AL30/GD30/GD35 y el spread GD30 vs. Treasury (con el plazo de 5 años, `H15_SERIE`) usan
  esta fuente desde el 02/12/2026; `byma_bono` quedó sin uso.
- **Secciones del sitio** (ronda Twitter, Bloque 1, nombres opción A, 30/11/2026): nav = Pulso (home, `/`) · Agenda
  (`/calendario/`, la URL no cambia: la usan los mails) · Actividad · Precios · Dólar y reservas · Comercio exterior
  (slug `sector-externo`) · Tasas · Dinero · Crédito · Fiscal y deuda · Empleo y salarios · Mercado (slug
  `mercados`) · Descargas. Rótulos en `sitio.NAV_HOME`/`NAV_AGENDA`. "Dinero y crédito" se partió en `tasas`,
  `dinero` y `credito`: `slug_anterior:` en un tema de `temas:` -> run.py escribe `docs/<viejo>/index.html` que
  redirige al primer tema que lo declara y cada `#<ancla de card>` al tema donde quedó esa card
  (`pagina_home.redirecciones_de_temas`). Pobreza y Estructural no se crean vacías: entran con sus series (Bloque 4).
- **Series macro nuevas** (ronda Twitter, Bloque 4, lista aprobada por Pedro el 07/12/2026; tanda 1 = Actividad y
  Precios). Actividad: IPI manufacturero (original + desestacionalizada, y tabla "IPI manufacturero por rubro" con las 16
  divisiones), ISAC y cemento portland, producción/exportaciones/ventas internas de ADEFA (automóviles y utilitarios por
  separado: el dataset 330 no documenta qué categorías suman el total), acero crudo, supermercados/autoservicios
  mayoristas/centros de compras a precios constantes, IPI minero, petróleo y gas (unidades físicas del IPI minero, API del
  INDEC), demanda de electricidad (CAMMESA) y faena de vacunos. Precios: IPC por región (v_m publicada, equivalencias
  regionales en `equivalencias_indec`), precios mayoristas (IPIM/IPIB/IPP, v_m) e ICC (nivel general y capítulos, v_m)
  sólo de la API del INDEC, e ICL del BCRA. Las publicaciones del INDEC de esas series están en `calendario.yaml` (ids
  `ipi_manufacturero`, `ipi_minero`, `isac`, `supermercados`, `autoservicios_mayoristas`, `centros_compras`, `sipm`,
  `icc`) con su apertura. NO VERIFICADO (afuera): capacidad instalada (datos.gob.ar terminó en 2015), escrituras,
  patentamientos, cosecha. **Tanda 2** (Comercio, Tasas y crédito, Fiscal): comercio por país (`fuente: indec_comex` +
  `flujo: expo|impo` + `pais:` código de `comercio_exterior_nomenclaturas`; `fetchers.fetch_indec_comex` suma las filas de
  cada mes de las tablas `comercio_exterior_*_bienes` de la API del INDEC, millones de USD; la suma de todos los países
  cuadra con el total del ICA), términos del intercambio (dataset 82, publicación `precios_cantidades_comex`), tasas
  activas por línea (dataset 89), préstamos en pesos por línea del BCRA (idVariable 110-115, promedio mensual, pesos
  constantes de oct-2026) y en dólares (119 y 125), y recaudación (dataset 142, pesos constantes de oct-2026). El dataset 91
  de datos.gob.ar mezcla desde ago-2025 promedios y saldos del día 1 (PENDIENTES #39): todas las cards de préstamos
  salen del BCRA (`fuente: bcra_prestamos_lineas` + `pesos: [idVariable]` + `dolares: [idVariable]` = pesos + dólares ×
  A3500 del día, promedio mensual; total = idVariable 127). Tests:
  `tests/test_series_b4.py`. **Tanda 3** (Empleo y Pobreza): trabajo registrado del SIPA (datos.gob.ar, dataset 151,
  series sin estacionalidad: total y por modalidad, sin calendario oficial), tasas de actividad, empleo y subocupación de
  la EPH (API del INDEC, `mercado_trabajo_eph`, publicación `mercado_trabajo`) y el tema nuevo `/pobreza/` (en el nav
  después de Empleo y salarios): pobreza e indigencia en personas (`pobreza_eph`, semestral, publicación `pobreza`) y
  canastas CBA/CBT (`valorizacion_canastas_cba_cbt`: variación mensual por adulto equivalente y valor del "Hogar 2", 4
  integrantes = 3,09 adultos equivalentes, verificado en los 127 meses; publicación `canastas`). **Frecuencia
  semestral** en todo el monitor: `frescura.semestre(anio, n)` arma el Period de 6 meses SIEMPRE desde enero o julio
  (pandas no tiene semestre anclado); en los JSON va con `frescura.periodo_str`/`periodo_desde_str` ("2026-S1", porque
  str() se leería como un mes); rótulos "1S-26"/"H1-26", "el 1.er semestre de 2026"; titular y apertura contra el mismo
  semestre del año anterior; rezago grave con 90 + 183 días. **Tanda 4** (Estructural, tema `/estructural/`, en el nav
  después de Pobreza; `fuentes_estructural.py`, `tests/test_estructural.py`): `fuente: arklems` + `campo:` (pbi_pc,
  pbi_constante, pbi_corriente, Y, K, L, PTF) = las dos planillas de largo plazo de ARKLEMS+LAND que linkea la portada
  de arklems.org (el nombre cambia: se toma el link), y `fuente: pwt` + `campo:` (rtfpna, ctfp, hc, rgdpo, pop) = Penn
  World Table 11.0 (Dataverse, doi:10.34894/FABVLR, CC-BY 4.0; una versión nueva trae otro DOI: cambiar `PWT_DOI`/
  `PWT_ARCHIVO` y revisar `PWT_VARIABLES`, que se validan contra la hoja Legend). Toda la historia (no se recortan con
  `start_date`), caché semanal en `data/_cache_estructural_<fuente>.csv` (+ `_meta.json`; si la descarga falla, la caché
  con warning). K y L de ARKLEMS no traen unidad: sólo como índice (`rebase_vista`). Las dos PTF rebasadas a 1954 = 100
  (primer año de la PWT). `rezago_normal_dias: 1460` (salen con 2 a 3 años de rezago). **Frecuencia anual** en todo el
  monitor (`frecuencia: anual`, Period "Y", rótulo "2023", contra el año anterior, rezago grave con 90 + 365 días).
  Bloque 4 cerrado; sigue el Bloque 5.
- **Transformaciones, Coyuntura y Datos** (ronda Twitter, Bloque 5, 07/12/2026). **Desestacionalización propia**
  (`desest.py`, método elegido por Pedro: STL robusto sobre el log, ventana estacional 13, statsmodels): sólo mensuales
  positivas, completas y de 5 años o más; rótulo "(desest. propia)" siempre; no corrige días hábiles ni Semana Santa.
  Validada contra las desestacionalizadas oficiales del INDEC (`docs_internos/DESEST_VALIDACION.md`: m/m correlación
  0,73, 3m/3m 0,89-0,98): **donde la fuente publica la desestacionalizada se usa la oficial**; la propia, sólo donde no
  hay. **Botones "Ver:"** en la página de cada serie (`transformaciones.py`, funciones puras; `dashboard._transformaciones_card`
  los calcula en Python alineados con `full_dates` y los deja en `sj["trans"]`; el JS cambia datos, unidad del tooltip
  y de la etiqueta y reaplica el rango activo, `reaplicarRango`): Nivel, m/m, i.a., acumulado en el año, media móvil
  3m, desest. propia, m/m y 3m/3m desest. (cards de UNA serie que no son ya desestacionalizadas), t/t (trimestrales),
  variación anual (anuales) y Real (`nominal_pesos: true`, deflactada por "IPC nivel general (índice)", un
  `solo_componente` del yaml, a pesos del último mes con IPC). Series que ya son %/pp/pb: sólo media móvil. Diarias y
  semestrales: sin botones. Con una transformación se ocultan máx/mín y la escala log (son del nivel) y aparece su nota
  (`transformaciones.NOTAS`). **Coyuntura** (`/coyuntura/`, en el nav después de Agenda, `coyuntura.py`): mapa de calor
  de las filas del bloque `coyuntura:` del yaml (`oficial: true` = ya desestacionalizada por la fuente; si no, STL
  sobre el último tramo continuo positivo, marca †), últimos 13 meses, selector m/m · 3m/3m desest.; color = variación
  / desvío ROBUSTO (1,4826 × MAD) de la fila en los 5 años anteriores, recortado a ±2 (la pandemia no aplana la
  escala); azul sube, bordó baja. **Datos** (el nav "Datos" sigue en `/descargas/`, la URL de siempre): diccionario de
  series desplegable por fila (descripción, código en la fuente `descargas.codigo`, cálculo `descargas.CALCULOS`
  —un `calculo:` nuevo se suma ahí, lo exige `tests/test_descargas.py`—, nota en ES/EN), tema
  (`descargas.tema_de_series`), buscador y filtro por tema; las mismas columnas en `catalogo.csv`. Tests:
  `tests/test_transformaciones.py`, `tests/test_coyuntura.py`, `TestDiccionario` en `tests/test_descargas.py`.
- **Inglés** (ronda Twitter, Bloque 1, 30/11/2026; etapa 1 de 3: interfaz, nombres, unidades, gráficos): un solo
  HTML por página, en español; el botón ES/EN de la firma (`i18n.BOTON`, `data-lang-toggle`) recarga con o sin
  `?lang=en` y lo recuerda en localStorage. `i18n/es.json` + `i18n/en.json` = mismas claves (los edita una persona;
  `tests/test_i18n.py` falla si no coinciden); `i18n.generar()` (run.py) arma `docs/i18n/en.js` (diccionario +
  `PATRONES` regex, `⟪$1⟫` = traducir ese grupo) y el `<head>` lo carga sólo en inglés (`sitio.head_i18n`). En el
  navegador: recorre los nodos de texto (diccionario exacto, partes separadas por " · ", patrones, y números
  1.625,3 → 1,625.3), `[data-en]` usa ese texto, y `window.i18nDatos` traduce SERIES/MINIS antes de dibujar
  (tooltips y etiquetas). Fechas y números del JS con `window.LOC`. **Todo texto nuevo de la interfaz se agrega en
  los dos JSON.** El mail queda en español. Etapa 2 (titulares): `titulares.titular_en`/`titular_aporte_en` aplican
  las MISMAS reglas con redacción en inglés; el sujeto sale de i18n (`i18n.traducir(titular_sujeto)`, sección
  `sujetos`; `tests/test_titulares_en.py` falla si un sujeto o `titular:` del yaml no tiene traducción) y va en
  `data-en` (`i18n.attr_en`). "Último dato, en contexto": `titular_en`/`detalle_en` en `calendario.yaml`
  (`agenda.armar_apertura`, mismas cifras). La frescura se traduce por patrones. Etapa 3 (notas): `i18n/notas_en.json`, clave = hash del
  texto en español (`i18n.nota_en`; si la nota en español cambia, queda en español hasta traducirla y
  `tests/test_i18n.py` falla: **toda nota nueva o editada se traduce en el mismo commit**, con los mismos links);
  `dashboard._NOTA_EN` le suma "Source: INDEC…"/CSV en inglés y va en `data-en-html` (el navegador reemplaza el
  HTML; también los párrafos con links de Acerca, Descargas y Agenda).
- **Estética del dashboard** (Bloque C, diseño aprobado por Pedro el 07/11/2026; mismo estilo en las dos
  páginas):
  - Colores y tipografía SÓLO de `tema.py` (`TEMA`): el CSS (variables `--principal-1`, …) y el JS (`TEMA`,
    `Chart.defaults` + plugins globales `etiquetasDirectas`, `tramoSinDatos`, `lineaCero`) se generan desde
    ahí. Ningún gráfico se estiliza por separado; la jerarquía la da el orden: protagonista `principal_1`,
    luego `principal_2`, `principal_3` (punteado), contexto `principal_contexto` (ciruela desde E5). En un overlay la protagonista es la
    ÚLTIMA serie de `series:` (la que resume la card). `ACENTO`/`AZUL_ENLACE` quedan sólo por compatibilidad.
  - `negativo` = SÓLO valores negativos (D2): bordó medio #A3505C desde el 09/11/2026 (decisión B de Pedro en el
    bloque de identidad visual; antes arena #C9A66B). Los textos dicen "bordó" vía `tema.NOMBRE_COLOR`. La variación bajo el valor va en gris azulado, sin
    juicio (D3): `sube_es_bueno`/`neutral` ya no pintan la card del dashboard (el mail los sigue usando
    hasta su Bloque 2).
  - Sin leyendas de Chart.js: etiquetas directas al final de cada serie + leyenda en prosa sobre el
    gráfico (`.cdesc`, la arma el JS con los colores reales). Campo opcional `etiqueta: "..."` en el yaml
    = texto corto de la etiqueta directa (si no hay y el nombre es largo, va sólo el valor).
  - Decimales según la unidad y pp para tasas (D4, `titulares.decimales`/`decDe` en JS). Fuente del
    sistema (Helvetica Neue/Helvetica/Arial), sin Google Fonts (D6).
  - Selector "Vista: desde mmm-aa · 6M · 1A · 5A · Máx · Rango…" (D5): la vista inicial es el `desde`.
  - Serie con franja ⏸ (rezago grave del B2): el eje sigue hasta hoy con nulls y el tramo sin datos va
    sombreado (D9, `_extender_hasta_hoy`). máx/mín van en el pie, junto a la fuente y el asterisco (D11).
  - La línea de frescura del B2 (`.cf`) NO se toca.
- **Identidad visual** (09/11/2026, decisiones de Pedro): paleta azul marino (`principal_1..3`, `principal_contexto` en
  tema.py; principal_3 = #7696C2 llega a 3:1 y su etiqueta directa va en principal_2; texto_3 = #677987, 4,5:1). Los
  textos que nombran un color salen de `tema.NOMBRE_COLOR` (nunca "bordó"/"azul" escritos a mano). Firma "por Pedro
  Thill" en la cabecera de todas las páginas (`sitio.firma`) (el botón chico de LinkedIn, `sitio.boton_linkedin`, va SÓLO en el pie y en el bloque de autor de Acerca: se sacó del header el 12/12/2026) y bloque de autor en /acerca/. Anclas: `[id] {
  scroll-margin-top }` en `sitio.CSS_IDENTIDAD` (la barra de navegación es sticky). **Escala de 5A/Máx**
  (`dashboard.escala_larga`): las series con `nominal_pesos: true` o `escala_log_largo: true` (dólares, depósitos,
  M2/M3) en niveles positivos pasan a escala logarítmica en 5A y Máx, con rótulo "escala logarítmica"; con negativos
  o ceros (resultado fiscal) la card no ofrece Máx. La vista inicial no cambia. Tests: `tests/test_identidad_visual.py`.
- `titulares.py` (funciones puras, tests en `tests/test_titulares.py`) — titular por reglas de cada card
  de la pestaña macro (sólo macro, D1; `generar(con_titulares=True)` desde run.py) y la variación bajo el
  valor, que compara contra lo mismo que el titular (D13). Campos del yaml: `titular_regla:
  direccion|signo|saldo|aporte`, `titular_sujeto` (con artículo: define género/número del verbo),
  `titular_formato` (ej. `"USD {} M"`), `titular` (texto fijo, override). Sin regla, en rezago grave o sin
  dato de comparación, la card muestra el nombre. Períodos: trimestrales siempre con año ("2.º trimestre
  de 2026"); mensuales con año sólo si no es el año en curso.
  - `comparar:` política por defecto (D7): las diarias contra el dato anterior; las mensuales y
    trimestrales (ninguna serie del dashboard está desestacionalizada, verificado en la metadata de
    datos.gob.ar) contra el MISMO período del año anterior, tanto la dirección como la racha, y sin
    "Máximo/Mínimo desde" (D12). **Excepción explícita en el yaml** con `comparar: anterior`: inflación
    mensual y núcleo/regulados/estacionales (decisión de Pedro del 07/11/2026: es como se comunica el
    dato, "La inflación mensual sube a 1,9% en septiembre"), más las series que ya son una variación
    interanual o una tasa real (inflación interanual, tasa real). Nunca hardcodear la excepción en el código.
  - Incidencia del IPC: `top_n: 3` + Resto (D8); titular `aporte` con la división de mayor aporte.
  - Rachas ("n.º mes seguido"), decisiones de Pedro: desde 3 períodos. Las de DIRECCIÓN (suba/baja, por
    encima/debajo del año anterior) se omiten si pasan de 24 (`MAX_RACHA`) y en series nominales en pesos,
    marcadas en el yaml con `nominal_pesos: true` (hoy: base monetaria, préstamos al sector privado, PBI
    nominal, resultado fiscal; el dólar no, es un tipo de cambio). Las de SIGNO (superávit, déficit, tasa
    negativa) van siempre: sin tope y también en pesos. Una serie nueva en pesos corrientes con titular
    → marcarla.
  - `titular:` con el mismo texto que el `nombre` = la card muestra sólo el nombre (sin antetítulo), y
    `ocultar_variacion: true` saca la variación bajo el valor. Se usan para no publicar un titular ni una
    variación sobre un dato dudoso mientras se revisa (base monetaria, PENDIENTES #14).
  - `unidad_linea:` en `vista: balance_cambiario` = unidad de la línea, que es también la del valor de la
    card (ej. reservas en millones de USD, con las barras de compras netas en millones de $).

- **Ronda post-Twitter, Bloque 0** (08/12/2026, `PROMPT_ronda_post_twitter.md`):
  - **Corte por servidor caído** (`red.py`, `red.instalar()` al principio de run.py y de verificar_calendario.py): envuelve
    `HTTPAdapter.send`; tras 3 fallas SEGUIDAS de un host (conexión, timeout o 500/502-504/520-524; un 404 no cuenta) el
    resto de la corrida falla al instante con `red.CircuitoAbierto` (subclase de `requests.ConnectionError`) y cada fuente
    usa su respaldo. Los bucles de reintento cortan con `red.abierto(e)`. Hosts cortados: `servidores_caidos` de
    `ultima_corrida.json`. Motivo: las corridas del 05-07/12/2026 se cancelaron por tiempo con apis.datos.gob.ar caída
    (`timeout-minutes` de coyuntura.yml: 50). Tests: `tests/test_red.py`.
  - **El día / La semana en 5 datos**: eliminado en el Bloque 10c (ver arriba).
  - **Menú** (`sitio.nav_sitio`, aprobado por Pedro): Pulso + desplegables Macro · Mercados · Agenda · Datos (`<details>`,
    `sitio.JS_MENU` cierra los otros, Esc y clic afuera). Tema -> menú en `sitio.MENU_DE` (un tema nuevo se agrega ahí:
    `tests/test_sitio_menu.py` lo exige), orden en `ORDEN_MACRO`/`ORDEN_MERCADOS`, rótulos en `ROTULO_MENU`. Datos:
    Descargas, Diccionario (`descargas/#diccionario`), Estado de las series, Acerca.
  - **Estado de las series** (`docs/estado/index.html`, `pagina_calendario.html_estado`): la tabla "Cada publicación en
    el monitor", datos demorados, sin calendario oficial y organismos sin calendario verificable salieron de la Agenda
    (sus anclas viejas redirigen, `ANCLAS_ESTADO`). Los "datos demorados" de la home linkean a `estado/#demorados`.
  - **Agenda de la home** (`pagina_home.html_agenda`, alternativa B elegida por Pedro): Hoy (o el feriado), Esta semana
    (de mañana al viernes) y Próxima semana (lunes a viernes), claves `esta_semana`/`proxima_semana` de
    `agenda.armar_calendario` (`agenda.semanas`; Bloque 1: también el mail y la Agenda; `semana` = alias de
    `esta_semana`); un día con su fecha en serif y sus eventos (organismo ·
    evento · hora, ↗ si hay link); sólo días con eventos, en la home, la Agenda y el mail.
  - **Filtros de la Agenda**: un solo estado (organismos ocultos) en la URL (`?ocultar=`); los chips de tipo prenden o
    apagan todos sus organismos; Todos/Ninguno; ocultos de entrada: `indec_otras` y `bcra_com_c`. Test en navegador:
    `tests/test_filtros_calendario_navegador.py` (Playwright; se saltea si no está).
  - **Organismos sólo con publicados** (`cal_publicados.py`, `solo_publicados: true` en `externos:`, decisión de Pedro):
    comunicaciones del BCRA (`bcra_com` = A y B, `bcra_com_c` = C, ~10 por día, oculta de entrada): HEAD a los números
    siguientes al último conocido (`desde:` del yaml la primera vez, después la caché) en
    `bcra.gob.ar/archivos/Pdfs/comytexord/<letra><n>.pdf`, fecha y asunto del encabezado del PDF; y CPI/empleo de la
    BLS (`bls`): una consulta diaria a api.bls.gov; un mes nuevo se registra con la fecha en que lo DETECTÓ el monitor
    (el título lo dice; la BLS no la informa). Sólo en /calendario/ (`en_mail: false`). ISM (captcha), Banco Central de
    Chile y FMI (anti-bot) y Secretaría de Comercio (sin calendario) siguen en `sin_calendario_externo:`. Tests:
    `tests/test_cal_publicados.py` (fixtures reales `tests/fixtures/cal_bcra_com_*`, `cal_bls_*`).

- **Datos de mercado en rueda** (ronda post-Twitter, Bloque 5, plan aprobado por Pedro el 08/12/2026): `vivo.py` (`JS` =
  librería `window.Vivo`, una vez por página; `html_sello`, `html_nota`, `feriados`). En el navegador, días hábiles de 11:00
  a 17:10 AR, pestaña visible, una consulta por fuente cada 30 s (Bloque 7, pedido de Pedro: lo más seguido posible; es lo que cachean las fuentes. `Vivo.json` comparte la respuesta 25 s entre paneles):
  data912 `/live/arg_bonds`, `/live/arg_notes`, `/live/arg_stocks` (CORS para el sitio; API "educativa", sin tiempo real) y
  DolarApi `/v1/dolares` (CORS abierto). Sin CORS, quedan con el cierre: A3 (futuros), MAE (caución), BYMA; también riesgo
  país, S&P Merval y el A3500 (el "mayorista" de DolarApi no es el A3500). Paneles: bonos en dólares (`flujos` por fila;
  TIR/MD/convexidad, Nelson-Siegel, spreads de ley y tramos recalculados; pesos / MEP de DolarApi), bonos en pesos (`vf` +
  `pago` o `flujos` de los CER con cupón: el pago final, el CER, el A3500 y la TAMAR del cierre), panel líder (`bases` por
  período para la rueda de `vivo_fecha`; otro día, queda el cierre) y los tiles con `vivo: [casas]` de `mercado_hoy:` del yaml
  (sólo si DolarApi actualizó la casa ese día). Sello "En rueda · consultado hace X s" (decisión de Pedro: no "en vivo") /
  texto del cierre; si falla, el dato de la corrida. Nada de la rueda se guarda. Liquidación T+1 con `feriados` del panel.
  `tests/test_vivo.py`: el JS da los mismos números que Python (Playwright).

- **Líneas de gobierno y variantes de card** (ronda post-Twitter, Bloque 6, decisiones de Pedro del 08/12/2026): `gobiernos.yaml` (fecha de asunción de la página oficial de cada presidente en Casa Rosada, `fuente:` por fila; Alberto Fernández y Milei, de la nota de asunción) + `gobiernos.py`. `gobiernos: true` en una card -> en su página de serie, botón "Gobiernos" (apagado de entrada, `localStorage` `coy_gobiernos`, vale para todas las series) que prende el plugin `lineasGobierno` (gris punteado, rótulo vertical, sólo en el rango visible) y la nota `gobiernos.NOTA_ES/EN`. Nunca en paneles de mercado ni minis. De facto: UNA línea por período, "Gobierno de facto (Onganía, Levingston, Lanusse)" (todos los de la galería oficial). Sin línea: reelecciones e interinos de períodos constitucionales (Lastiri; Puerta, Rodríguez Saá y Camaño: sólo Duhalde), nombrados en la nota. `variantes: [{clave, series, unidad}]` en una card = botones propios en "Ver:" (reemplazan a las transformaciones genéricas; `rotulo_base:` = rótulo del primero), una serie por serie de la card; hoy "Inflación mensual por categoría": m/m · i.a. (v_ia publicada por el INDEC, desde dic-2017), con el nivel general como línea de contexto. `fechas_mes: true` = fechas de las series al primer día del mes (la inflación mensual se guarda a fin de mes); `leyenda_corta: true` = la leyenda usa la `etiqueta:` de cada serie. Tests: `tests/test_gobiernos.py`.

- **Secciones flacas** (ronda post-Twitter, Bloque 8, lista aprobada por Pedro el 08/12/2026; NO: Gini ni brecha de deciles).
  Dinero: factores de explicación de la base (BCRA 47-59 agrupados en 4, `agregacion_mensual: suma` = flujo del mes) y su
  composición (17-19), en barras apiladas (`vista: incidencia_stack` + `apilar_valores: true`: apila los valores tal cual,
  sin variación ni `peso_nacional`); base y M2 transaccional privado (197) en pesos constantes y en % del PBI; pasivos
  remunerados (pases pasivos 152, LELIQ 155, LEFI 196); las 3 cards de depósitos pasaron de Crédito a Dinero. Tasas: tasa de
  política (160, termina el 10/07/2025, `marca_fecha`) y "Tasas del mercado de dinero" (call BAIBAR 146, pases entre terceros
  150, TM20 141 y la caución). Pobreza: hogares (`pobreza_eph`), canasta de crianza (`canasta-crianza`, columna de período
  `Periodo`: `indec: {columna_periodo:}`), salario mínimo/jubilación mínima/AUH en % de la CBT del hogar de 4 y CBA/CBT reales.
  Empleo: salario mínimo (57.1, `hasta_hoy`: la fuente publica meses futuros) y haber mínimo (58.1), corrientes y reales.
  Fiscal: gasto primario por partida (IMIG, distribución mensual 452.3; ojo: varios ids de esa distribución empiezan con
  "452.2_"), real y sumado 12 meses (`acumular_12m: true` en `calculo: real`), y presión tributaria. Estructural: inversión
  en % del PBI (total, construcción, equipo) y gasto consolidado en % del PBI (451.2, desde 1980: `desde_historia:` en una
  `fuente: datos_gob`). Mecanismos nuevos: `fuente: bcra` + `id_variables: [...]` (suma por fecha y después mensualiza);
  `calculo: pct_pbi` + `numerador` + `pbi_id` (+ `flujo: true`): **el PIB trimestral a precios corrientes del INDEC
  (4.4_OGP_2004_T_17) viene ANUALIZADO** (cada trimestre ~ un año de PBI), así que el PBI anual es el PROMEDIO de 4 trimestres;
  un stock mensual entra como promedio del trimestre, un flujo mensual como suma de 12 meses, una serie trimestral del mismo
  dataset como promedio de 4. Cualquier lado de `ratio`/`real`/`pct_pbi` puede ser `<lado>_id`, `<lado>_ids: [...]` (suma) o
  `<lado>: {fuente...}` (también `fuente_primaria: indec_api`), vía `run._lado`. Tests: `tests/test_series_b8.py`.

- **Código público, sin link desde el sitio** (ronda post-Twitter, Bloque 9; decisión FINAL de Pedro del 09/12/2026: NO se
  hace el repo privado, "no quiero tanto lío"). El repo `PedroTh31/Coyuntura-Pedro-Thill` sigue público con código y sitio.
  El sitio no linkea al repo (`sitio.URL_REPO` y `PRIMER_COMMIT` se sacaron), pero el pie y Acerca dicen "Proyecto
  iniciado el 9 de julio de 2026" a propósito: la prueba de autoría es el historial público del repo (primer commit
  730dd39, 09/07/2026); NO sacar esa fecha. Ninguna dirección de mail escrita en archivos versionados (las alertas van a
  GMAIL_USER o a ALERTA_MAIL_TO). Quedan sin usar, por si algún día se hace: el paso "Publicar el sitio en el repo
  público" de `coyuntura.yml` (no hace nada sin el secret `SITIO_DEPLOY_KEY` y la variable `SITIO_REPO`),
  `publicar_sitio.py` y la guía `docs_internos/CODIGO_PRIVADO.md`.

- **Expectativas y confianza** (ronda post-Twitter, Bloque 10, decisiones de Pedro del 08/12/2026): tema `/expectativas/` (menú
  Macro, antes de Estructural). Índice de Confianza en el Gobierno DIRECTO de la UTDT (`fuentes_utdt.py`, `fuente: utdt_icg` +
  `campo: icg|evaluacion|interes|eficiencia|honestidad|capacidad`): el índice general del Excel "Evolución Mensual del ICG"
  y los 5 componentes calculados por el monitor desde los microdatos oficiales (Stata, ~25 MB: promedio ponderado por ola
  con `ponderacion_UTDT`; la k-ésima ola es el k-ésimo mes del Excel). Verificado el 08/12/2026: los componentes de
  nov-2026 dan exacto los del informe y el índice de los microdatos coincide con el Excel en 291 de 301 meses (hasta 0,05).
  Los dos links cambian de nombre en cada publicación: se toman de la página de descarga; el Excel y los microdatos se
  bajan sólo si cambió un link (caché `data/_cache_utdt_icg.csv` + `_meta.json`). La copia de datos.gob.ar (dataset 370)
  está al día pero sólo se usó para validar. Confianza del Consumidor de la UTDT vía datos.gob.ar (dataset 380, ids del
  catálogo oficial). Sin titulares (`titular:` = nombre), variación contra el mes anterior, líneas de gobierno y
  `calculo: promedio_historico` + `base: {fuente...}` (línea de referencia = promedio de toda la serie).
  `transformaciones: [mm, ia, mm3]` en una card = sólo esos botones "Ver:" (un índice de opinión no tiene "acumulado").
  Agenda: la UTDT no anuncia fechas; el informe mensual entra como publicado (`cal_publicados.bajar_utdt`, organismo
  `utdt`, sólo en /calendario/) con la fecha en que lo detectó el monitor y el link al PDF. El encabezado "fuentes:" de
  un tema ahora suma las fuentes de las series que dibuja cada `vista:` (`dashboard._series_de_vista`). Unidad "escala de
  0 a 5" (con "puntos" la card saldría sin decimales). Tests: `tests/test_utdt.py`.

- **PBI real** (ronda post-Twitter, Bloque 10b, 08/12/2026): sección PBI de Actividad. La API del INDEC no publica cuentas nacionales: todo de datos.gob.ar (datasets 2, 3, 4 y 9, ids del catálogo oficial). PBI a precios de 2004 original y desestacionalizado OFICIAL del INDEC, variación interanual y trimestral desest., componentes de la demanda desest. (rebasados al dibujar), contribución al crecimiento interanual (`calculo: contribucion_ia` + `componentes: [{id, signo}]` + `pbi_id`, `resto: true` = PBI menos la suma: las barras suman el crecimiento; `run.contribucion_ia`), per cápita anual (9.1) e historia larga desde 1993 (`calculo: empalme` + `nueva_id`/`vieja_id` + `anio_enlace`: la vieja × cociente de promedios del año de enlace, `run.empalmar`; el INDEC no publica empalme oficial, va en la nota). Entra en la publicación `informe_avance` del calendario (Dato nuevo con la variación interanual). "Acumulando historia" sólo aplica a series diarias (una anual con 22 datos tiene toda su historia). Tests: `tests/test_pbi_real.py`.

- **Nombre: radAR** (ronda post-Twitter, Bloque 11: "Radar AR" el 09/12/2026; escrito "radAR" con subtítulo "Monitor de coyuntura" desde el 11/12/2026, decisión de Pedro): `sitio.NOMBRE_SITIO`, `BAJADA_SITIO` ("Monitor de coyuntura", en versalitas bajo la marca y arriba de la firma "por Pedro Thill", que se mantiene) y `TITULO_HOME`; las pestañas son "Página · radAR". En la cabecera la marca sale de `sitio.marca_html` (el "AR" en `principal_contexto`, clase `marca-ar`); lo mismo en el mail y en compartir.png. Nunca escribir el nombre a mano: usar `sitio.NOMBRE_SITIO` (`TestNombreRadar` en tests/test_identidad_visual.py busca el viejo). Favicon (`sitio.head_icono`, en `sitio.pagina` y en la plantilla de dashboard.py): R en serif con arcos de radar (un círculo entero parecía el ®), y la tarjeta para compartir con un radar: las arma `og_imagen.py` (Pillow, a mano) en docs/img/ (favicon.svg, favicon-32.png, apple-touch-icon.png, compartir.png). El nombre del repo NO cambia. **Dominio propio** (infra de lanzamiento, Bloque 2, 14/12/2026): https://radareconomico.com.ar/ (`docs/CNAME`; DNS en Cloudflare, sin proxy, A a las 4 IP de GitHub Pages y CNAME `www` → pedroth31.github.io; la URL de github.io redirige sola). La URL sale de `sitio.URL_SITIO` (= `enviar_mail.DASHBOARD_URL`: canonical, Open Graph, links del mail y del .ics); en textos visibles se escribe `sitio.DOMINIO_VISIBLE` = "radAReconomico.com.ar" (pie del sitio, mail, marca del PNG). Tests: `tests/test_dominio.py`.

- **Newsletter con Google Forms** (ronda post-Twitter, Bloque 4; infra de lanzamiento, Bloque 1, decisiones de Pedro del 12/12/2026: nada pago, script de la hoja en vez de cuenta de servicio, baja por mail). Formulario de alta (`sitio.URL_SUSCRIBIRSE`, caja "Suscribite al mail" en la home y link en el pie, en otra pestaña) en la hoja "radAR suscriptores"; el script `docs_internos/suscriptores.gs`, publicado como aplicación web, devuelve la lista vigente y la fecha de cada alta con `?token=`. Baja: "Darme de baja" del mail = mailto a GMAIL_USER con asunto BAJA; `enviar_mail.bajas()` los lee por IMAP (misma contraseña de aplicación, sólo encabezados, buzón \\All) y `enviar_mail.destinatarios` arma MAIL_TO + suscriptores − bajas (una baja saca siempre a MAIL_TO y a un suscriptor si es posterior a su alta). Si algo falla, sale igual con warning; nunca imprime direcciones, la URL ni el token. Desde 400 destinatarios, alerta a Pedro (tope de Gmail ~500/día). `sitio.URL_BAJA` queda vacío. Paso a paso: `docs_internos/NEWSLETTER.md`. Tests: `tests/test_newsletter.py`.

- **Resumen del comercio exterior** (ronda post-Twitter, Bloque 10d.6, 09/12/2026): sección "Resumen del mes" arriba de Comercio exterior (`temas.COMEX`, `comex_resumen.py` desde `run._panel_comex`, sin red: sale del histórico). Exportaciones, importaciones y saldo del último mes común a todas las series del ICA, con var. i.a. (el saldo, como diferencia en USD M); grandes rubros y usos económicos en barras horizontales con monto, participación y var. i.a.; botón mes / acumulado en el año. Reemplaza las tablas "Exportaciones por gran rubro" e "Importaciones por uso económico": sus 11 series quedaron `solo_componente` (siguen guardadas y descargables). Tests: `tests/test_comex_resumen.py`.
- **Pobreza de la UCA** (ronda post-Twitter, Bloque 10d.5, 09/12/2026): cards "Pobreza: INDEC y UCA" e "Indigencia: INDEC y UCA" en /pobreza/ (UCA = fuente PRIVADA, rotulada así). `fuente: uca_odsa` + `campo: pobreza|indigencia[_inf|_sup]` (`fuentes_uca.py`): la UCA no publica la serie en Excel/CSV; se lee del texto del PDF de su documento estadístico 2010-2025 (figuras 2.2 y 2.4, `URL_PDF`), falla ruidosamente (`UcaFormatoError`), caché `data/_cache_uca_pobreza.csv` (PDF cada 30 días). Anual, fechada el 1 de julio (campo de julio a octubre = 2.º semestre). La UCA presenta esa publicación como cierre del ciclo EDSA 2004-2025: un documento nuevo trae otra URL. Mecanismos nuevos de overlay: `banda: [inferior, superior]` (franja sombreada, intervalo de confianza; `banda_texto:` va en la leyenda) y `etiquetas: {serie: rótulo}` (rótulo de la serie en esa card). Tests: `tests/test_fuentes_uca.py` (fixtures `tests/fixtures/uca_figura_*.txt`).
- **Colocaciones del Tesoro en pesos** (ronda post-Twitter, Bloque 10e, 09/12/2026): sección "Colocaciones del Tesoro" de `/bonos-en-pesos/` (`temas.DEUDA_PESOS`, `deuda_pesos.py` desde `run._panel_deuda`). Fuente: los resultados oficiales de las licitaciones por efectivo de Finanzas (listado de noticias paginado con `?page=N`, `cal_tesoro.listado`); caché permanente `data/deuda_pesos_licitaciones.json` (sólo se bajan los nuevos). Valor efectivo adjudicado (no VNO), tipo por el nombre oficial (`TIPOS`; uno desconocido falla), sin títulos en dólares; de una nota con conversión sólo la parte "A) Licitación por efectivo". Control: la suma leída = "Total Valor Efectivo Adjudicado" de la página (±0,5%), si no falla (la página oficial trae errores: nombre partido en dos celdas el 29/07/2026, tabla repetida y un DL "en dólares" el 25/02/2026). Gráficos: lo colocado en el año que vence después del corte (`CORTES`: oct-2027 / 2028; cortes con el mismo resultado se unen), acumulado por licitación y por tipo, y el perfil de vencimientos por mes de lo colocado en el año. Tests: `tests/test_deuda_pesos.py` (fixtures reales `tests/fixtures/deuda_resultado_*`).

## Fuentes de datos y cómo se declaran en indicadores.yaml
- `fuente: datos_gob` + `id: "..."` → apis.datos.gob.ar/series (IPC, EMAE, monetarias,
  fiscal, empleo, comercio exterior). Es el backbone. **Fallback al CSV de distribución**
  (`fuentes_datos_gob.py`, decisión de Pedro del 08/11/2026, #21 de PENDIENTES): toda serie de datos.gob.ar
  (directa, componente de `calculo:` o fallback de una del INDEC) se compara con el CSV de distribución del
  mismo catálogo (`downloadURL` y título del campo de la metadata) y se usa el CSV si la API devuelve 0
  filas, menos filas que su `time_index_size`, si los últimos 12 períodos comunes difieren más de 1% (la
  mayor diferencia sobre el promedio de |CSV| en la ventana) o si el CSV tiene períodos más nuevos que la
  API. **Guarda anti-RIPTE:** si el período más nuevo del CSV repite EXACTAMENTE el valor del anterior, ese
  período no se usa (si era el único motivo, queda la API) y sale alerta semanal (clave
  `datos_gob_csv_descartados` de `ultima_corrida.json`). **Coherencia por card** (`grupos_por_card` +
  `ResolverDatosGob.preparar`, antes del loop de run.py): si un id cae al CSV, los demás ids de la MISMA
  distribución que dibuja la misma card (combos, espejos, overlays, tablas, componentes de `calculo:`)
  también usan el CSV; nada de mezclar API y CSV en un gráfico. La guarda no salta si la API publica ese
  mismo período con el mismo valor. Alertas a Pedro sólo por 0 filas, historia cortada, diferencia >
  tolerancia y la guarda; el disparador 4 y la coherencia quedan en `datos_gob_csv`, la racha y la nota. La API puede tener la metadata al día y aun
  así devolver vacío, historia cortada o valores erróneos (base monetaria jun-2026). Cada uso: clave
  `datos_gob_csv` de `data/ultima_corrida.json`, racha en `data/datos_gob_estado.json`, alerta a Pedro el
  primer día y semanal (máx. 1 mail por corrida) y la nota de la serie agrega "Datos vía CSV de
  distribución de datos.gob.ar". **API caída** (error de red/HTTP, ej. 521 el 07/12/2026): la metadata también
  viene de la API, así que la distribución y la columna salen del catálogo oficial
  (`fetchers.datos_gob_meta_catalogo`, infra.datos.gob.ar/catalog/sspm/data.json, una descarga por corrida) y se usa el
  CSV con alerta; tras el primer error la corrida no vuelve a esperar los reintentos de la API. `fallback_csv_excluir:` (top-level del yaml) = ids que nunca lo usan (hoy
  ninguno: el RIPTE, cuyo CSV traía ago-2026 con el valor de jun-2026, pasó a `fuente: trabajo_ripte`). Tests: `tests/test_fuentes_datos_gob.py`.
- `equivalencias_indec:` (top-level del yaml) → mapa `id de datos.gob → {tabla, filtros,
  columna?, variaciones?}` de la API del INDEC, cada uno verificado contra el catálogo real
  (`fuentes/indec_equivalencias.md`; regla dura #1 vale igual: nada se agrega sin verificar).
  Cualquier `_dg(id)` de run.py (series directas y componentes de `calculo:`) con equivalencia
  va primero a la API. `variaciones: {mensual: v_m, interanual: v_ia}` → `calculo:
  mensual`/`interanual` sobre ese id usa la variación PUBLICADA por el INDEC (no la recalcula
  desde el índice; si la API falla, la recalcula desde datos.gob como antes).
- `fuente_primaria: indec_api` + `fuente_fallback: datos_gob_ar|argentinadatos` → serie
  directa del INDEC. Con `datos_gob_ar` usa la equivalencia de su `id`; con `argentinadatos`
  declara `indec: {tabla, filtros}` propio + `endpoint` del fallback. `factor_fallback: N` →
  factor que se aplica SÓLO si se usó el fallback (ej. desempleo: la API publica %, datos.gob
  fracción). `fuente_fallback: ninguno` + `indec: {tabla, filtros}` → serie que sólo publica la API del INDEC (Bloque 4: ICC,
  precios mayoristas, IPI minero): si la API falla, la serie falla y el histórico queda intacto. `fecha_fin_mes: true` → normaliza las fechas a fin de mes (convención histórica
  de esa serie en el CSV, ej. inflación mensual de ArgentinaDatos). Empalme: `storage` pisa
  fechas repetidas con el dato nuevo y conserva las que la API no tiene (ej. inflación
  mensual GBA 2017-ene/may y desempleo hasta 3T-2015 quedan de la fuente vieja, documentado
  en la nota). Ojo: si un día se usa el fallback, vuelve a pisar con el dato viejo.
- Comercio exterior, PBI, ISAC, supermercados y turismo siguen en datos.gob.ar (la API no
  publica totales de comex ni esas series).
- `fuente: bcra` + `id_variable: N` → api.bcra.gob.ar (reservas diarias, etc.).
  Con `agregacion_mensual: promedio_corridos|promedio_habiles|fin_de_mes` la serie diaria se trae
  COMPLETA desde `start_date` (`fetch_bcra_historia`, en ventanas de 4 años; `fetch_bcra` no se toca) y se
  mensualiza (`agregar_mensual`, sin el mes en curso). `promedio_corridos` (fines de semana y feriados
  arrastran el último hábil) es el "promedio mensual" que publica datos.gob.ar: 0,000% de diferencia en
  base monetaria (idVariable 15, desde el 08/11/2026) y 0,001% en M2 (idVariable 109, "M2 " de
  Series.xlsm, desde el 08/11/2026) en 24 meses.
- `fuente: argentinadatos` + `endpoint: "..."` → api.argentinadatos.com (inflación, riesgo país).
- `fuente: dolar` + `casa: ...` → cotizaciones de dólar por casa (ArgentinaDatos).
- `fuente: byma` + `symbol: "..."` → índices históricos de BYMA (open.bymadata.com.ar,
  `fetch_byma_indice` en fetchers.py; `symbol: "M"` = S&P MERVAL, `"G"` = BURCAP), serie diaria
  completa en un solo request. El certificado de BYMA tiene una CA intermedia fuera del bundle
  estándar de certifi: el fetcher pide con `verify=False` (conexión sigue siendo TLS, sólo se
  salta la validación de cadena), mismo criterio que las librerías públicas de BYMA
  (`pyhomebroker`, `bymadata`).
- **Fechas y snapshots (bloque MAE, 08/11/2026):** el runner de Actions está en UTC; para "hoy" usar
  `fetchers.hoy_ar()` (fecha de Argentina), NUNCA `pd.Timestamp.today()`/`date.today()`/`datetime.now()` sin
  zona. Un snapshot del día se fecha con la fecha que informe la fuente (`fetchers.fecha_snapshot_mae`) o, si no
  la trae, con `hoy_ar()`, y run.py descarta los puntos de fines de semana y feriados de las fuentes
  snapshot (`run.FUENTES_SNAPSHOT`/`CALCULOS_SNAPSHOT`, `run.solo_habiles`). Un 0 de un snapshot del MAE es "sin
  operaciones", no un dato.
- `fuente: mae_bono` + `ticker: "..."` + `campo: tir|md` (opcional `letra`, default "H") →
  TIR o duración modificada de un bono hard-dollar, Mercado Abierto Electrónico
  (`fetch_mae_bono_campo`/`fetch_mae_flujofondos` en fetchers.py, endpoint
  `emisiones/flujofondoscotiz/{letra}`, no documentado oficialmente por el MAE, `letra: "H"` =
  bonos hard-dollar step-up tipo AL30/GD30/GD35, `"B"` = BOPREAL). Snapshot del día, SIN
  endpoint histórico ni fecha propia: la serie sólo acumula un punto por corrida, sin backfill posible. Viene
  vacío fines de semana y feriados, y también días hábiles si el bono no operó en el MAE. **Ya no lo usa ningún
  indicador** (desde el 08/11/2026 las TIR salen de `byma_bono`); sirve como referencia y para la verificación
  de la convención (`tests/manual_verificar_tir_mae.py`).
- `fuente: byma_bono` + `ticker: "..."` + `campo: tir|md` + `desde_historia` → TIR (% anual) o duración
  modificada (años) calculadas por el monitor (`fuentes_mercados.serie_bono`, #28, decisión de Pedro del
  08/11/2026): TIR efectiva anual, ACT/365, liquidación T+1 hábil, precio = cierre (`c`) de BYMA de
  "<ticker>D 24HS" tal cual (sin cupón corrido; sólo responde 24HS), flujos del MAE por 100 de VN original
  (`emisiones/flujofondos/{ticker}`, `cashFlow`); MD = Macaulay / (1 + TIR). **BYMA ajusta hacia atrás sus
  cierres en cada pago** (verificado: sin caída de precio en los pagos de jul-2025/ene-2026/jul-2026; GD30 a 49,3
  en BYMA y 73 en el MAE el 03/12/2024): sólo se calculan los días POSTERIORES al último pago
  (`ultimo_pago`: el pago listado con fecha <= hoy o, si el MAE ya lo sacó, el primero futuro menos el período),
  así que las filas anteriores a un pago, ya guardadas, no se recalculan nunca (test del reajuste en
  `tests/test_tir_bonos.py`). Historia desde el 10/07/2026 (primer hábil después del pago del 09/07: el 13/07).
  BYMA gratis sólo da 2 años móviles. **Convención verificada contra el MAE el 02/12/2026 (#28 cerrado):** con el
  precio del MAE la TIR difiere < 0,013 pp; la MD sigue la convención del MAE, Macaulay / (1 + TIR/2) (decisión de
  Pedro; antes / (1 + TIR), 0,1-0,3 años menos). Re-verificar cuando haga falta con
  `python tests/manual_verificar_tir_mae.py` un día hábil después de las 17 h (tolerancias 0,015 pp y 0,01 años).
- **Muro de vencimientos:** `fetch_mae_flujofondos_ticker(ticker)` (endpoint `emisiones/flujofondos/{ticker}`,
  el de la ficha del título): `detalle[]` con fechaPago, amortizacion (% del VN ORIGINAL), renta, cashFlow y
  valor residual. No depende de que el bono cotice (responde fines de semana).
- `fuente: mae_resumen` + `tipo: "..."` + `ticker: "..."` + `campo` (opcional, default
  "ultimo") → un campo de un instrumento puntual del resumen del MAE (`"RF"` = renta fija, `"DDF"` = dólar
  futuro, `"FOR"` = forwards). Snapshot del día, mismas limitaciones que `mae_bono`. Ya no se usa para las
  cauciones (ver `mae_caucion`).
- `fuente: mae_caucion` + `ticker: "CAARS"|"CAUSD"` + `desde_historia` → caución del MAE desde el histórico de
  cierre (`fuentes_mercados.serie_caucion`, endpoint `mercado/titulo/historicocauciones?oTitulo={"fechaDesde",
  "fechaHasta"}`, el que usa marketdata.mae.com.ar; ventanas de 3 meses: con un año da 400), hasta el día hábil
  anterior que informa `mercado/fechahabilanterior`. Por día: `tasaPP` (promedio ponderado) del plazo MÁS CORTO
  operado (001 de lunes a jueves, 003 los viernes, 004-006 antes de feriados); tasa o monto 0 = sin dato (el
  `ultimo` del cierre es siempre 0, #13). Historia: pesos desde ene-2024, dólares desde el 02/07/2025 (primer
  día del histórico del MAE). Umbral (`filtrar_monto_minimo`): si el monto del plazo más corto es < 5% de la
  mediana de los 20 días hábiles previos, el día queda sin dato, sin sustituto (decisión de Pedro, #13). Otros endpoints históricos
  del MAE sin clave, verificados: `mercado/titulo/historicorentafija` (+ `/detalle?oTitulo={"fecha"}`, precios
  por operación, sin TIR). La API oficial con clave (`api.mae.com.ar/MarketData/v1`) no se usa.
- `fuente: tesoro_ust` + `plazo: "10 Yr"` → rendimiento del Treasury (`fuentes_mercados.serie_ust`): CSV de la
  curva par del Tesoro de EE.UU. (`daily-treasury-rates.csv/{año}/all?type=daily_treasury_yield_curve`, un
  archivo por año) y, si falla, el H.15 de la Fed (`Output.aspx?rel=H15&series=bf17364827e38702b42a58cf8eaa3f78`,
  `from` y `to` juntos con las barras sin codificar) con alerta a Pedro; si fallan los dos, queda el histórico,
  con alerta. Mismos números que el DGS10 de FRED (verificado en 5.673 fechas). **FRED se sacó**: Akamai retiene
  la conexión desde GitHub Actions (nunca funcionó ahí, #8).
- `calculo: spread_bono_ust` + `ticker_bono: "..."` + `ust_plazos: ["6 Mo", "1 Yr", "2 Yr", "3 Yr"]` +
  `desde_historia` → (TIR del bono vía `byma_bono` − Treasury interpolado lineal en plazo a la MD del bono) × 100,
  en puntos básicos (`fuentes_mercados.spread_duracion`, decisión de Pedro del 08/11/2026, #8/#28). Cada plazo
  sale de `tesoro_ust` (CSV del Tesoro, respaldo H.15: `H15_SERIE` tiene los ids verificados de 6 Mo/1/2/3/10 Yr; el "UST 10Y
  (Treasury)" del yaml se sacó el 09/11/2026 y sus filas quedan huérfanas, #25);
  `pd.merge_asof` hacia atrás con tolerancia de 5 días (el Tesoro publica con el calendario de EE.UU.); una MD
  fuera del rango de los plazos usa el extremo, sin extrapolar. Card "Spread GD30 vs. Treasury de igual
  duración" (antes "Spread soberano GD30 vs. UST10Y (proxy)", contra el 10 años; `slug_anterior` redirige la
  URL vieja). Nunca llamarlo "riesgo país" a secas: no es el EMBI+. Verificado junto con la TIR (#28, 02/12/2026).
- `solo_referencia: true` → el indicador NO se fetchea (run.py lo saltea en el loop): reusa el
  dato que otro indicador de la MISMA corrida ya trajo con el mismo `nombre` (mismo `historico`
  compartido), sólo le agrega una tarjeta propia bajo su propio `bloque`/`grupo`. Pensado para
  mostrar el mismo indicador macro (ej. Dólar oficial, TAMAR) también en `indicadores_financiera`
  sin duplicar el fetch ni las filas del CSV.
- `fuente: rem_bcra` + `variable: "..."` + `referencia: "..."` → Relevamiento de Expectativas de
  Mercado (BCRA), a partir del Excel histórico que linkea la página del REM (`fetchers.rem_links`; el BCRA lo
  renombró en 2026 y el nombre viejo quedó congelado en ago-2026; la URL fija es sólo el respaldo). Arma la
  serie de "expectativa a un mes vista, siempre la encuesta más reciente disponible para cada
  mes": para cada encuesta se queda con el pronóstico cuyo Período es el mes inmediato siguiente
  al de la encuesta, indexado por ese Período (no por la fecha de la encuesta), normalizado a fin
  de mes. `variable`/`referencia` deben coincidir exactamente con las columnas "Variable"/
  "Referencia" de la hoja "Base de Datos Completa" del Excel (ej. "Precios minoristas (IPC nivel
  general; INDEC)" / "var. % mensual"). El Excel (~1,5 MB) se cachea en `data/_cache_rem.csv`
  (todas las variables de una sola descarga) y sólo se vuelve a bajar si la caché tiene más de
  `REM_FRESCURA_DIAS` (7) días — el BCRA lo actualiza una vez por mes, no hace falta pegarle todos
  los días.
- `calculo: suma` + `componentes: [id1, id2]` → suma de series (ej. M1).
- `calculo: resta` + `minuendo_id` + `sustraendo_id` → resta de dos series de datos_gob (ej.
  balance comercial energético = exportaciones de combustibles y energía menos importaciones
  de combustibles y lubricantes).
- `calculo: ratio` + `numerador_id` + `denominador_id` → cociente de dos series de datos_gob,
  sin rebase ni indexar (el valor crudo del cociente es la unidad que importa, ej. RIPTE medido en
  canastas = salario en pesos ÷ costo de una canasta en pesos = "canastas que compra un salario").
  Cualquiera de los dos lados puede ser una fuente propia en vez de un id: `numerador: {fuente: ...}`
  (se trae con `fetchers.traer`; hoy `{fuente: trabajo_ripte}`).
- `calculo: real` + `nominal_id` (o `nominal: {fuente: ...}`, ej. un idVariable del BCRA con `agregacion_mensual`) +
  `deflactor_id` → deflacta por IPC (ej. salario real). Por
  defecto rebasa a índice 100 al inicio de la serie. Con `base_fecha: "AAAA-MM-01"` devuelve
  en cambio PESOS CONSTANTES de ese mes (nominal × IPC(base) / IPC(t)), ej. Adelantos
  Transitorios / Transferencia de Utilidades. Mes base FIJO a propósito: la `nota` y la
  `unidad` lo nombran ("millones de $ de ago-2026"), así que moverlo implica actualizar
  también esos textos. Falla explícitamente si el IPC no tiene dato en `base_fecha`. Con el
  IPC 148.3_INIVELNAL_DICI_M_26 la serie real arranca en dic-2016 (inicio de ese IPC). Con `base_indice: "AAAA-MM-01"` el índice vale 100 en ese
  mes (fijo, nombrado en la `unidad`; falla si no hay dato): el salario real va con `base_indice: "2016-12-01"` y unidad
  "índice dic-2016 = 100" desde el 11/12/2026 (antes "índice base 100 al inicio").
- `calculo: brecha` + `casa_alta` + `casa_base` → (alta/base − 1)·100 (brecha cambiaria).
- `calculo: interanual` + `base_id` → variación % interanual de una serie de datos_gob.
- `calculo: acumulado_12m` + `base_id` → suma móvil de los últimos 12 meses de una serie de
  datos_gob (ej. resultado fiscal acumulado, para comparar con series de otra frecuencia). A
  diferencia de `interanual`, no filtra valores ≤ 0: series como el resultado fiscal son
  negativas en meses de déficit sin que eso sea un dato inválido.
- `calculo: mensual` + `base_id` → variación % mes a mes de una serie de datos_gob (nivel → tasa).
- `calculo: deuda_pbi` + `pbi_id` (sin parámetros propios de deuda, usa `fuente: deuda_bruta`
  internamente) → deuda pública bruta (USD, mensual) ÷ PBI nominal (pesos, trimestral, id en
  `pbi_id`) convertido a USD con el tipo de cambio oficial PROMEDIO de cada trimestre
  (decisión de Pedro: promedio, no cierre, mismo criterio que comparaciones internacionales
  tipo FMI), expresado en %. No es un cálculo genérico como `ratio`: mezcla 3 fuentes de
  frecuencias distintas (mensual/trimestral/diaria) con una conversión de moneda de por
  medio, específico para este ratio.
- `calculo: variacion_real_mensual` + `nominal_id` + `deflactor_id` + `media_movil` (opcional,
  meses) → deflacta por IPC, variación % mes a mes, con media móvil opcional.
- `calculo: tasa_real_expost` + `tasa_id_variable` + `ipc_base_id` → tasa nominal del BCRA
  (diaria, resampleada a fin de mes) menos inflación interanual (datos_gob, mensual, calculada
  con la misma lógica que `calculo: interanual`), en puntos porcentuales. EX-POST (mide contra
  la inflación YA ocurrida, no la esperada) -- la variante ex-ante necesitaría inflación
  esperada del REM, no implementada por esta vía.
- `calculo: reservas_ajustadas` (sin parámetros propios) → reservas brutas (BCRA, diario) menos
  swap de monedas con el PBOC (China) menos posición con organismos internacionales (FMI+BIS+
  otros, Balance Semanal del BCRA). NO es "reservas netas" (esa fórmula de mercado tiene 4
  componentes: encajes en USD, swap China, BIS aislado y repos a 1 año; acá sólo 2 de esos 4
  tienen fuente pública estable, ver la `nota` del indicador). El swap sale de la sección II.2 de
  la planilla mensual SDDS/NEDD del BCRA (`fetch_bcra_swap_china`, PDF con nombre predecible
  `temp{MM}{AA}.pdf`, cacheado por mes de forma permanente ya que los meses publicados no
  cambian) y sólo tiene datos desde dic-2022. Los organismos internacionales salen del Excel
  único "Serie Anual de Balances Semanales" (`fetch_bcra_organismos_internacionales`, cacheado
  como el REM).
- `fuente: bcra_morosidad_lineas` + `serie: "..."` → morosidad (cartera irregular, %) de
  Familias por línea de crédito, a partir del Anexo estadístico (Excel) del Informe sobre
  Bancos mensual del BCRA (bcra.gob.ar/informe-sobre-bancos/), hoja "Calidad de Cartera (por
  líneas)", sección fija "2. Familias - Total" (`fetch_bcra_morosidad_lineas` en
  fetchers.py). `serie` debe ser uno de `MOROSIDAD_LINEAS_SERIES`: "Cartera irregular total",
  "Personales" o "Tarjetas de crédito". No está en datos.gob.ar (dataset 332 sólo desagrega
  por tipo de banco, no por tipo de deudor/línea). Cacheado como el REM/organismos
  internacionales (máximo 1 descarga por semana).
- `fuente: deuda_bruta` (sin parámetros propios) → deuda bruta de la Administración Central
  (Secretaría de Finanzas, Ministerio de Economía), boletín mensual, hoja "A.1", fila "A-
  DEUDA BRUTA ( I + II + III)" (`fetch_deuda_bruta` en fetchers.py). No está en datos.gob.ar
  con datos vigentes (la única serie limpia, 161.1_TL_DEUDRAL_0_0_28, es sólo deuda EXTERNA y
  está discontinuada desde abr-2024). El nombre del Excel cambia cada mes (no es un patrón de
  URL predecible): se scrapea la página de descarga para encontrar el link vigente. Los
  últimos 1-4 meses marcados como provisorios por la fuente ("(*)") se excluyen. Cacheado
  como el REM/organismos internacionales/morosidad por líneas (máximo 1 descarga por semana).
- `fuente: trabajo_ripte` (sin parámetros) → RIPTE en pesos corrientes de la Secretaría de Trabajo
  (`fuentes_trabajo.py`, decisión de Pedro del 08/11/2026; sin fallback a datos.gob.ar, cuyo
  158.1_REPTE_0_0_5 dejó de devolver datos). Página
  https://www.argentina.gob.ar/trabajo/seguridadsocial/ripte: encabezado "Publicación <Mes> <Año>", valor
  destacado, PDF con la serie completa desde jul-1994 (nombre que cambia sin patrón en cada publicación: se
  toma el link de la página, que hoy viene como `href="blank:#/sites/..."`) y tabla HTML de los últimos 20
  meses. Controles que hacen fallar ruidosamente (nunca serie vacía): cada línea del PDF con un monto se
  tiene que leer (pdfplumber deja mes y año en la línea; pdftotext no), meses consecutivos desde jul-1994
  ($ 874,87), índice = monto / 874,87 × 100, variación % fila por fila, último mes = encabezado = título del
  PDF, último monto = destacado y los 20 meses de la tabla iguales al PDF. Escalón: si el PDF falla y la
  tabla pasa sus controles (meses consecutivos, variación fila por fila, último mes = encabezado), se usan
  las filas de la tabla (el merge conserva lo anterior) + alerta; si fallan los dos, `RipteError` ->
  `problemas` + alerta, histórico intacto. En cada corrida se baja la página; el PDF sólo si cambió su link
  o el mes respecto de `data/_cache_ripte.csv`/`_cache_ripte_meta.json` (sólo un PDF validado pisa la
  caché). Estado (racha sin PDF, avisos) en la clave `estado` del mismo meta; alerta a Pedro el primer día y
  semanal; resumen en `trabajo_ripte` de `ultima_corrida.json`. Sin calendario oficial (la página dice
  "hasta 45 días de finalizado el período": plazo, no fecha). Tests: `tests/test_trabajo_ripte.py`
  (fixtures en `tests/fixtures/ripte_*`).
- `vista: reservas_combo` → gráfico combinado (barras variación + línea stock).
- `vista: balance_cambiario` + `series: [indicador_barras, indicador_linea]` → combo de UN
  indicador ya existente como barras (eje izquierdo) + UN indicador ya existente como línea
  (eje derecho), ambos resampleados a fin de mes antes de graficar. Pensado originalmente para
  compras netas de divisas + stock de reservas, pero el mecanismo es genérico.
- `vista: combo_barras_linea` + `barras: [{serie: "...", signo: 1|-1}, ...]` (1 o 2) +
  `linea: "..."` (opcional `unidad_linea` si la línea usa otra unidad que las barras) → combo
  genérico de 1-2 indicadores ya existentes como barras (eje izquierdo) + 1 indicador ya
  existente como línea (eje derecho), dos ejes, con leyenda (a diferencia de `balance_cambiario`,
  que es siempre 1 barra + 1 línea sin leyenda). `signo: -1` invierte el signo SOLO para el
  gráfico (ej. mostrar un gasto como resta visual sobre una barra positiva, misma idea que
  `comercio_espejo` con las importaciones) sin tocar el dato guardado en el histórico. Todo se
  resamplea a fin de mes antes de unir fechas: necesario cuando barras y línea tienen frecuencias
  distintas (ej. resultado fiscal mensual + riesgo país diario) — unir fechas crudas sin
  resamplear deja un eje categórico dominado por la frecuencia más alta, con las barras de la
  frecuencia más baja reducidas a casi un pixel de ancho.
- `vista: combo_2lineas` + `linea_izq: "..."` + `linea_der: "..."` + `unidad_izq`/`unidad_der`
  → combo de DOS indicadores ya existentes, ambos como línea, cada uno en su propio eje --
  para cuando ninguno de los dos tiene sentido como barra y sus magnitudes no son comparables
  en un eje compartido (ej. un índice base 100 vs. un nivel concreto en otra unidad; a
  diferencia de `overlay`, que comparte un solo eje y sólo sirve si las series son de magnitud
  parecida). Mismo resampleo a fin de mes que `combo_barras_linea` por si las frecuencias
  difieren.
- `vista: comercio_espejo` + `series: [exportaciones, importaciones, saldo]` → gráfico espejo
  (mirror/diverging bars): exportaciones barras positivas arriba, importaciones barras negativas
  abajo (mismo valor de la fuente, sólo se invierte el signo para el gráfico), saldo comercial
  superpuesto como línea. Convención: exportaciones = divisas que "entran", arriba.
- `vista: overlay` + `series: ["Nombre indicador 1", "Nombre indicador 2", ...]` → líneas
  superpuestas de varios indicadores YA definidos (mismo nombre que su `nombre:`), un solo eje,
  leyenda para prender/apagar cada serie. La tarjeta resume con la ÚLTIMA serie de la lista.
  `grande: true` → tarjeta/gráfico más grandes (mismo tamaño que usan las burbujas), útil cuando
  varias líneas superpuestas quedan difíciles de distinguir en el tamaño chico estándar.
  `radio_punto: N` → dibuja un marcador de punto de radio N px en cada dato (por defecto 0, sin
  puntos, sólo la línea) — ayuda a distinguir series que están muy pegadas entre sí.
  `marcar_cruce_maximo: true` → marca con una línea vertical punteada (◆, con tooltip) la fecha
  en que la serie que termina liderando pasó a ser la más alta de forma DEFINITIVA (sin volver a
  perder el primer puesto). Se calcula solo en cada corrida (no una fecha fija); útil cuando el
  cruce entre líneas es el dato más importante del gráfico pero pasa en un ángulo demasiado
  cerrado para notarlo a simple vista.
  `escala_log: true` → eje Y logarítmico en vez de lineal, para overlays donde las series difieren
  en varios órdenes de magnitud (ej. Base monetaria vs. M3): a diferencia de rebasar a índice 100,
  preserva la relación de magnitud real entre las series mientras hace visibles los movimientos
  relativos de todas a la vez.
- `vista: incidencia_stack` + `series: [...]` → barras apiladas de incidencia mensual (variación %
  × `peso_nacional` de cada indicador referenciado) sobre un total (ej. divisiones del IPC).
  `top_n: N` (opcional) → en vez de apilar todas las series, muestra sólo las N de mayor
  `peso_nacional` (recalculado solo, no una lista fija) más una capa "Resto" con la suma del
  resto — con muchas categorías apiladas (ej. 12 divisiones del IPC) cada franja individual queda
  demasiado angosta para distinguirla a simple vista.
- `vista: sectores_bar` + `sectores: [{emae: "...", empleo: "..."}, ...]` → barras categóricas
  con burbuja (Chart.js `bar` + plugin propio `burbujaSectorPlugin`): eje X = sector (una
  columna por sector, ordenadas por el VALOR de `emae` de menor a mayor -- no por `empleo`),
  eje Y = variación % interanual de `emae`. Burbuja dibujada en la punta de cada columna: %
  que representa `empleo` sobre el total al último período común (radio ~ raíz cuadrada del %,
  para que sea el ÁREA la que quede proporcional al peso, no el radio) -- referencia visual:
  slide de MAP LATAM. El empleo ya no define el orden del eje (a diferencia de una versión
  anterior de este mismo mecanismo), sólo el tamaño de la burbuja. Barras coloreadas por signo
  (verde/rojo), mismo criterio que los combos de barra+línea. Si las frecuencias no coinciden
  (ej. EMAE mensual vs. empleo trimestral), el más frecuente se remuestrea al calendario del
  menos frecuente antes de comparar — documentarlo en la `nota`. Sin botones de filtro de rango
  de fecha (es una foto de un período, no una serie temporal). Reemplaza a una versión anterior
  en burbujas de dos ejes continuos (eje X/Y = actividad/empleo, tamaño = peso de empleo): con
  sólo ~15 sectores, el cluster central quedaba amontonado en el centro del cuadrante y
  necesitaba ejes recortados con la cerca de Tukey (Q3 + 1,5×RIC) más un toggle "Vista
  completa"/"Zoom al cluster" para que el grupo central no quedara ilegible — con una columna
  por sector no hay superposición posible, así que ninguno de los dos mecanismos hace falta.
- `calculo: combinado` + `componentes: [{id, peso}, ...]` + `rebase_fecha` (opcional) +
  `media_movil` (opcional, meses) → promedio ponderado de varios índices de nivel (los pesos se
  renormalizan solos, no hace falta que sumen 1), con rebase y/o media móvil. Ej.: EMAE
  Urbano/No urbano agrupando sectores.
- `barras: true` → un indicador normal (una sola serie) se grafica en barras en vez de línea.
  También funciona en `vista: overlay` (varias series): en vez de líneas superpuestas, barras
  agrupadas por fecha (una barra por serie, no apiladas) -- útil cuando las series son
  variaciones % mensuales de categorías comparables (ej. Núcleo/Regulados/Estacionales), donde
  el patrón visual estándar para esa lectura es de barras, no de líneas.
- `peso_nacional: N` → ponderador fijo (0-1) de un indicador para `vista: incidencia_stack`.
  Documentar SIEMPRE la fuente y fecha base del ponderador en la `nota`.
- `solo_componente: true` → el indicador se trae y guarda en el histórico normalmente, pero no
  genera tarjeta/gráfico propio: sólo alimenta un `vista: overlay`, `incidencia_stack` o
  `burbujas` que lo referencia.
- `semaforo: true` → alimenta la tabla-semáforo del EMAE (no hace gráfico de línea).
- `tabla: "Nombre"` → va a una tabla de valores (comercio exterior desagregado).
- `desde: "AAAA-MM-DD"` → desde cuándo se ve ese gráfico (default 2024).
- `grupo: "..."` → subtítulo bajo el que se agrupa en el dashboard.
- `factor: N` → multiplica el valor crudo de la fuente por N antes de guardarlo (ej. `factor:
  100` cuando la fuente publica una tasa como fracción 0-1 pese a declararla "Porcentaje").
  Usar siempre esto en vez de parchear el número a mano en el código.
- `rebase_vista: true` en un `vista: overlay` → las series se guardan en NIVELES y `dashboard.rebase_vista`
  las rebasa a 100 al dibujar, en el primer mes del `desde` de la card (decirlo en la `nota` y la
  `unidad`). Preferirlo a `rebase_100`: un valor guardado ya rebasado depende de la primera fila que
  devolvió la fuente, y si una corrida trae historia parcial el merge mezcla bases (pasó con M1/M2/M3,
  #23 de PENDIENTES). `reconstruir_series.py` borra (con backup fuera de data/) todas las filas de un
  indicador para que la corrida siguiente lo reescriba desde una sola fuente: única excepción al merge
  idempotente, sólo con OK de Pedro. Con `--solo-no-habiles` borra sólo las filas fechadas en fines de
  semana y feriados (snapshots sin historia en la fuente, bloque MAE).
- `cortar_comun: true` en un `vista: overlay` → la card y el gráfico llegan sólo hasta el último período
  que tienen TODAS sus series (`dashboard.cortar_comun`, sobre la copia del histórico de la página; lo
  guardado no se toca). Para series que sólo dibuja ese overlay (`solo_componente`): ej. M2 del BCRA va un
  mes adelante de M3 de datos.gob.ar.
- `rebase_100: true` → rebasa la serie a 100 en su primer valor disponible antes de guardarla
  (aplica sobre el resultado de cualquier `fuente:`/`calculo:`, es un paso genérico, no un
  cálculo propio). Para cuando un indicador sólo tiene sentido combinado en un `vista: overlay`
  con otros de magnitud muy distinta (ej. M1/M2/M3: M3 es varias veces más grande que M1 en
  pesos, así que mostrarlos en niveles absolutos aplastaría a los más chicos contra el eje).
- `marca_fecha: true` → si la serie lleva más de `UMBRAL_DISCONTINUADA_DIAS` sin datos
  nuevos, el dashboard muestra un badge dinámico "Sin datos nuevos desde MM/AAAA" (se
  recalcula cada corrida; desaparece solo si la fuente retoma la publicación). También
  excluye al indicador del chequeo de frescura de `run.py` (ya avisa por otra vía).
- `sin_alerta_rezago: true` → excluye la serie del chequeo de frescura de `run.py` (alertas de rezago), SIN
  badge (a diferencia de `marca_fecha`). Para una serie en revisión cuyo atraso ya se conoce. NO se ata al
  `aviso` (decisión de Pedro: apagaría también la alerta del S&P MERVAL). Hoy: ninguna (el spread GD30 lo tuvo hasta
  el cierre del #28).
- `slug_anterior: "..."` → al renombrar una card, run.py escribe `docs/serie/<slug viejo>/index.html` como
  redirección a la página nueva (`pagina_home.generar_redireccion`, igual que `financiera.html`), y la página de
  su tema manda `#<slug viejo>` a `#<slug nuevo>` (`sitio.js_anclas`, el mismo script de las anclas viejas de la
  home).
- `hasta_hoy: true` → descarta los datos con fecha posterior a hoy (`hoy_ar()`): para fuentes que publican por
  adelantado (ICL del BCRA, idVariable 40).
- `tabla:` con `etiqueta:` (rótulo de la fila en vez del nombre) y `columna_tabla:` (encabezado del valor; default
  "Último (USD M)" de comercio exterior). Ej.: "IPI manufacturero por rubro" (16 divisiones, Bloque 4).
- `sin_valor` (en la card que arma run.py, no en el yaml) → la card no muestra valor ni unidad (muro de
  vencimientos: un gráfico por año no tiene valor único; opción A de Pedro, 08/11/2026).
- `rezago_normal_dias: N` → para series con un rezago de publicación estructural conocido
  (ej. el TCR multilateral depende del IPC de varios países); pone un piso al umbral del
  chequeo de frescura para no repetir la misma alerta todos los días.
- `variacion_real: true` → la variación bajo el valor de la card es la interanual REAL (deflactada por "IPC nivel general
  (índice)", `titulares.cambio_real_ia`), sólo si los dos meses son positivos; si no, sin variación. Hoy: resultado fiscal
  (pre-lanzamiento, 11/12/2026: antes mostraba +204,9% nominal).
- `indicadores: [...]` en un evento de `externos:` de calendario.yaml → esas series toman la frescura (al día / atrasado /
  próximo DD/MM (Organismo)) y la caja "Próximo dato" de ese calendario oficial (`frescura.asociar_externos`; período =
  el mes del título anterior a la fecha). Hoy: resultado fiscal de Hacienda (pre-lanzamiento, 11/12/2026). Misma regla
  que el INDEC: sólo si esa publicación agrega el período nuevo (no la recaudación real, que espera al IPC).
- `sube_es_bueno: true` → la flecha de variación se pinta verde cuando el indicador SUBE y
  roja cuando baja (ej. EMAE, reservas, salario real). Por defecto (sin este flag) es al
  revés: verde si baja, roja si sube (ej. inflación, dólar). Mismo criterio en dashboard.py y
  enviar_mail.py (leen el flag del mismo yaml, una sola fuente de verdad). No es una decisión
  técnica: para cualquier indicador donde "subir" no tenga un signo obvio (agregados
  monetarios, tasas, crédito, depósitos nominales, TCR), preguntarle a Pedro antes de
  marcarlo — no resolver el juicio económico por cuenta propia.
- `neutral: true` → la flecha de variación se muestra sin pintar (gris, misma clase que "sin
  cambio significativo"), para indicadores donde ni `sube_es_bueno: true` ni el default rojo
  aplican con claridad (ej. Base monetaria/M1/M2/M3, TAMAR, préstamos, depósitos bancarios,
  TCR multilateral — decisión de Pedro en cada caso, ver punto anterior). Se lee del mismo
  yaml en dashboard.py y enviar_mail.py.
- `nota: "..."` → aclaración metodológica; se muestra como asterisco bajo el gráfico y en el
  pie de la página. Obligatoria en toda serie calculada, estimada, proxy o rascada de Excel,
  o con `factor` aplicado.
- `aviso: "..."` → línea visible (franja gris del B2) en la card, tanto en la página de tema como en la
  de la serie, para un dato EN REVISIÓN que no se corrige (regla dura #4). Genérico: va junto con
  `ocultar_variacion: true` mientras esté abierto el pendiente. Hoy: S&P MERVAL ("Dato en revisión: posible
  cambio de escala en la fuente desde el 19/10/2026", PENDIENTES #12). Sacar los dos campos al cerrarlo.
- `subtitulo: "..."` → aclaración corta (una línea) visible directamente debajo del nombre de
  la tarjeta, sin tener que abrir la nota al pie. Usar cuando el nombre solo no alcanza para
  distinguir un indicador de otros parecidos (ej. el grupo "Reservas", donde varios gráficos
  con nombres similares se confundían entre sí antes de agregarlo).

## REGLAS DURAS (no negociables)
1. **NUNCA inventar IDs de series.** Antes de agregar un indicador de datos.gob.ar,
   verificar el ID en la ficha oficial del dataset (página `datos.gob.ar/dataset/.../archivo/...`,
   sección "Campos de este recurso"). Si no se puede verificar, NO se agrega: se avisa.
2. **Todo dinámico.** Gráficos SIEMPRE con Chart.js (interactivos, con tooltip al hover).
   Prohibido volver a imágenes estáticas (matplotlib/PNG).
3. **No romper la automatización.** El pipeline tiene que seguir corriendo solo en GitHub
   Actions. Probar `python run.py` localmente antes de cada commit.
4. **Calcular sí, inventar no.** Muchos datos (reservas netas, compras spot del BCRA,
   morosidad, consumo por rubro, proyecciones REM) NO están en APIs limpias: viven en
   Excel/PDF. Ante uno de esos: primero buscar API; si no hay, está bien calcularlo, estimarlo
   o rascar la fuente oficial, PERO con método legítimo basado en datos reales y **documentado
   con una `nota`** (asterisco bajo el gráfico + entrada en el pie de la página). Nunca
   inventar números sin base.
5. **Merge idempotente:** no tocar la lógica de `storage.py` que preserva el histórico.

## Reglas de trabajo con git
- **Antes de cualquier push**, correr `git fetch` + `git log origin/main..HEAD` y mostrarle a Pedro TODOS los
  commits que van a subir (hash, mensaje completo y `--stat`). Si hay alguno que no es el de la ronda actual,
  frenar y preguntar antes de pushear.
- Nunca `pull --rebase` + push en el mismo paso sin ese chequeo: un rebase puede arrastrar commits locales
  viejos que nunca se aprobaron para subir. Pasó el 08/11/2026: el commit de la ronda anterior (fd5d1f5,
  fallback al CSV de datos.gob.ar) estaba sólo en local y salió junto con el del RIPTE. Pedro decidió dejarlo.
- Commit y push, sólo con el OK explícito de Pedro para cada uno.

## Estado actual (ya implementado)
Precios (inflación mensual/interanual, IPC nivel general, incidencia por división de consumo);
Dólar (oficial/blue/MEP/CCL); Brecha cambiaria; Tipo de
cambio real (planilla del BCRA + estimación propia, y bilaterales); Riesgo país; Reservas (BCRA diario, combo,
compras netas de divisas por contraparte); Agregados monetarios (base monetaria; M1, M2,
M2 privado y M3 en un overlay rebasado a 100 al dibujar; el M1 volvió al gráfico el 23/12/2026 con la serie del
Informe Monetario Diario del BCRA, PENDIENTES #23 cerrado); Tasas (TAMAR total bancos, reemplaza a BADLAR); Crédito (préstamos
al sector privado, variación % real mensual, por tipo de
deudor Familias/Empresas; tasa de interés real ex-post (TAMAR - inflación interanual, opción A,
ex-ante con REM pendiente de confirmación de Pedro); semáforo del EMAE por 16 sectores +
actividad por sector en barras con burbuja de empleo (puestos asalariados registrados de la Cuenta de
Generación del Ingreso del INDEC, no SIPA), ordenadas por variación de actividad -- EMAE general, EMAE Urbano vs. No urbano e IPI manufacturero se sacaron del dashboard
a pedido de Pedro (siguen en indicadores.yaml donde hace falta, ver `solo_componente`); Sector
externo (expo/impo/saldo en gráfico espejo + tablas de desagregado por rubro y por uso); Social
(desempleo, tasa de informalidad laboral, salario real por tipo de empleo, salario real
combinado con capacidad de compra RIPTE/CBT en un combo de dos ejes); Fiscal (resultado
primario y financiero del Sector Público Nacional, superávit gemelos fiscal/comercial,
resultado primario acumulado 12 meses vs. riesgo país, resultado primario vs. intereses de
deuda, deuda pública bruta, PBI nominal trimestral, deuda/PBI vs. tipo de cambio real,
asistencia monetaria del BCRA al Tesoro -- Adelantos Transitorios + Transferencia de
Utilidades, ubicación en Fiscal y sin normalizar por PBI/Base Monetaria pendientes de
confirmación de Pedro). Depósitos y morosidad se reclasificaron a la pestaña financiera (ver
más abajo), ya no están en `docs/index.html`.

**Pestaña financiera** (`docs/financiera.html`, Rondas 1-2 de `PROMPT_pestana_financiera.md`):
página separada con nav cruzado hacia/desde la macro. FX/brechas y TAMAR (total bancos, 135)
referenciados desde la pestaña macro (`solo_referencia`, mismo dato, sin refetch); CER (BCRA,
idVariable 30); S&P MERVAL (BYMA, serie histórica diaria); TAMAR bancos privados (idVariable
44, variante que referencian los bonos duales) y BADLAR (idVariable 7), plazo fijo a 30 días,
cauciones pesos/USD (MAE, histórico de cierre, plazo más corto del día); curva de rendimientos
AL30/GD30/GD35 (verificada contra el MAE, #28; TIR en el tiempo calculada con cierres de BYMA + flujo del MAE, no
snapshot puntual -- el pedido original de un gráfico X=duración/Y=TIR se cambió por una serie
temporal de las 3 TIR, ver la nota del indicador); spread GD30 vs. Treasury de igual duración (verificado,
NO es el EMBI+ oficial); muro de vencimientos de AL30/GD30/GD35 (barras agrupadas por año, % del
valor nominal de cada bono, vía el flujo de fondos del MAE); depósitos y morosidad
RECLASIFICADOS desde la macro (ver la nota sobre mover vs. retaguear en Arquitectura), con
nuevo corte de depósitos por moneda (pesos/USD, privado/público); acciones y CEDEARs más
operados (tablas, ranking por monto vía data912, recalculado en cada corrida); dólar futuro
(DDF, curva de contratos vía MAE, gráfico de barras -- reemplazó a la tabla de Ronda 1).
Universo de renta fija acotado a AL30/GD30/GD35 por decisión de Pedro (no todo el set
disponible en el MAE). Canje MEP/CCL (`calculo: brecha` sobre CCL/MEP en vez de CCL/oficial).
Pendiente de rondas siguientes (ver `PROMPT_pestana_financiera (1).md` sección 8):
LECAPs/BONCAPs/ONs en la curva de rendimientos, fiscal dentro de esta misma pestaña,
combinadas (tasa real vs. EMAE, TAMAR vs. CER ex-post, etc.), divisas internacionales, FED,
licitaciones (el panel líder completo ya está: Bloque 2.5 de la ronda Twitter).

## Pendientes / a mejorar
Ver el prompt de tareas. En general: filtros de años por gráfico, más desagregados, y series que
todavía no tienen fuente confiable identificada: patentamientos exactos (ACARA, sin datos
abiertos), turismo, escrituras, ISAC.

**Token del INDEC (para `PROMPT_ronda_macro_indec.md`):** el prompt (punto A5) asume que el
token vence a los 12 meses de `INDEC_TOKEN_FECHA`, pero vence a los **180 días** (el actual,
el 04/05/2027, según el campo `exp` del propio token). Al implementar el aviso de
vencimiento, conviene leer `exp` del token en vez de calcular un plazo fijo; confirmarlo con
Pedro antes.

**Filtro de noticias — ejemplos marcados por Pedro para la próxima ronda (NO tocados todavía):**
- Zona horaria de las notas (PENDIENTES #29): `published_parsed` (UTC) se compara contra un límite en hora AR.
- NO va en Internacional (2026-11-05, BBC Mundo, feeds.bbci.co.uk/mundo/rss.xml). Pasa
  `evaluar_intl` por `"ee.uu"` en la bajada (KW_INTERNACIONAL); no es economía. Convertirlo en
  test de `tests/test_noticias.py` antes de ajustar nada. Texto textual:
  - título: `"Soy morra, cis y hetero, pero creo que es mejor tener menos novios y más amigas"`
  - bajada: `La escritora mexicana y ganadora del Premio Biblioteca Breve 2026, conversa con BBC
    Mundo sobre su obra y cómo es vivir al lado de la frontera con EE.UU.`
- Decisión de Pedro: "De la Espriella adapta a Colombia el modelo de Milei de gabelas
  tributarias a inversionistas" SÍ puede entrar en Argentina (pasa por "milei"); no es un error.

**Hallazgos de `PROMPT_ronda_canje_y_macro.md` sin implementar (reportados, no forzados):**
- **Historia larga de reservas**: `api.bcra.gob.ar` v4.0 SÍ soporta paginación real encadenando
  `hasta` = (mínima fecha del batch anterior − 1 día) -- confirmado en vivo, historia real de
  reservas (idVariable 1) al menos desde 2014-05-07, muy por encima de la ventana de ~2 años
  que trae `fetch_bcra()` hoy (diseño propio, no una limitación real de la API). NO migrado:
  `fetch_bcra()` alimenta reservas Y "Reservas ajustadas" (notas *7/*10 de index.html, que
  documentan la ventana deslizante actual) -- cualquier cambio necesita confirmación de Pedro
  antes de tocar el fetcher en producción.
- **Calendario de licitaciones del Tesoro**: el único endpoint de licitaciones del MAE
  confirmado en vivo (`mercado/licitaciones`) no tiene campo de monto y mezcla eventos
  municipales/corporativos (ONs)/nacionales sin filtro -- no alcanza para "próxima fecha +
  monto que vence". Pendiente encontrar una fuente mejor (ej. calendario propio de la
  Secretaría de Finanzas, posible candidato a scrapear tipo `deuda_bruta`).
