"""Armazón común de las páginas nuevas del sitio (Bloque E de organización): cabecera, navegación, pie
y estilos base, todo con los colores y la tipografía de tema.py.

Lo usan el calendario (E1), la home y la página "Acerca" (E2); las páginas de tema (dashboard.py) toman de
acá la navegación y el pie. La identidad (E5: serif + banda de color + sello; azul marino desde el bloque de identidad visual) está
en CSS_IDENTIDAD, con las variables de tema.py: acá no hay colores fijos.
"""
from __future__ import annotations

import functools
import json
import re
from html import escape

import i18n

from tema import TEMA


def css_variables() -> str:
    """Las mismas variables CSS que el template de dashboard.py (--principal-1, --texto-2, ...)."""
    return "\n".join(f"    --{k.replace('_', '-')}: {v};" for k, v in TEMA.items() if k != "fuente")


CSS_BASE = """
  * { box-sizing:border-box; }
  html { scroll-behavior:smooth; }
  body { margin:0; background:var(--fondo); color:var(--texto); font-family:__FUENTE__; line-height:1.45; -webkit-font-smoothing:antialiased; }
  a { color:var(--principal-2); text-decoration:none; } a:hover { text-decoration:underline; }
  .wrap { max-width:1180px; margin:0 auto; padding:0 32px; }
  main.wrap { padding-bottom:60px; }
  header.masthead { border-top:4px solid var(--principal-1); padding:26px 0 16px; }
  header h1 { font-size:30px; line-height:1.15; margin:0; font-weight:700; letter-spacing:-.01em; }
  header h1 a { color:inherit; }
  header .sub { font-size:14px; color:var(--texto-2); margin-top:6px; }
  nav.secciones { position:sticky; top:0; z-index:20; background:var(--fondo); border-bottom:1px solid var(--linea); }
  nav.secciones .wrap { display:flex; align-items:center; gap:22px; overflow-x:auto; scrollbar-width:none; }
  nav.secciones .wrap::-webkit-scrollbar { display:none; }
  nav.secciones a { flex:none; font-size:14px; color:var(--texto-2); padding:12px 0 10px; border-bottom:3px solid transparent; }
  nav.secciones a.activo { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  nav.secciones a:hover { color:var(--texto); text-decoration:none; }
  h3.grupo { font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:var(--texto-3); font-weight:700;
    margin:30px 0 4px; padding-top:8px; border-top:1px solid var(--texto); }
  .bajada { font-size:14px; color:var(--texto-2); margin:6px 0 0; max-width:820px; }
  .tabla { width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }
  .tabla th { text-align:left; color:var(--texto-3); font-weight:600; font-size:11px; text-transform:uppercase;
    letter-spacing:.04em; padding:6px 8px; border-bottom:1px solid var(--texto); }
  .tabla td { padding:7px 8px; border-bottom:1px solid var(--linea); vertical-align:top; }
  /* Línea de frescura (Bloque B2): mismas reglas que en dashboard.py. */
  .cf { font-size:11px; color:var(--texto-3); line-height:1.35; }
  .cf .per { color:var(--texto-2); font-weight:600; }
  .cf .ok { color:var(--principal-2); font-weight:600; }
  .cf .atr { color:var(--atrasado); font-weight:700; }
  .cf.grave { color:var(--atrasado); background:var(--franja-fondo); border-left:3px solid var(--franja-borde);
    padding:4px 8px; border-radius:0 4px 4px 0; }
  footer.pie { margin-top:40px; padding-top:12px; border-top:1px solid var(--texto); font-size:11px; color:var(--texto-3); }
  @media (max-width:760px) {
    .wrap { padding:0 16px; }
    header.masthead { padding:18px 0 12px; }
    header h1 { font-size:23px; }
    header .sub { font-size:13px; }
    nav.secciones a { font-size:13px; }
  }
"""


# Identidad del sitio (Bloque E5, variante A+B+C aprobada por Pedro): A = cabecera, títulos y titulares en
# serif (`fuente_titulares` de tema.py); B = banda de color (`principal_1`) en la cabecera y el pie; C = la
# frescura y el calendario como sello (estampilla de la card, frescura.html_sello, y estampillas de fecha,
# tile()). Va al final del <style> de TODAS las páginas (sitio.pagina y la plantilla de dashboard.py), así
# que pisa lo anterior. Los colores salen de las variables de tema.py: acá no hay ningún hex de la paleta.
CSS_IDENTIDAD = """
  /* --- E5 · A+B: cabecera en principal-1 con título en serif y filete doble --- */
  header.masthead { background:var(--principal-1); color:#fff; border-top:0; padding:22px 0 14px; text-align:center; }
  header.masthead .wrap { padding-bottom:12px; border-bottom:3px double rgba(255,255,255,.65); }
  header.masthead h1 { font-family:var(--fuente-marca); font-size:36px; letter-spacing:-.005em; color:#fff; }
  header.masthead h1 a { color:#fff; } header.masthead h1 a:hover { text-decoration:none; }
  header.masthead .sub { color:rgba(255,255,255,.82); }
  header.masthead .sub a { color:#fff; }
  /* C1 (bloque de identidad visual): firma bajo el título, serif itálica; el nombre en redonda y negrita. */
  header.masthead .firma { font-family:var(--fuente-titulares); font-size:15px; color:#fff; margin-top:4px; }
  header.masthead .firma a { color:#fff; font-style:normal; font-weight:700; }
  .h-suscribite { margin:18px 0 0; padding:10px 14px; background:var(--principal-contexto); font-size:var(--t-m);
    display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px 14px; }
  .h-suscribite a.btn-suscribite { font-weight:700; background:var(--principal-1); color:#fff; text-decoration:none;
    padding:0 16px; min-height:44px; display:inline-flex; align-items:center; border-radius:4px; white-space:nowrap; }
  header.masthead .bajada-sitio { font-size:13px; color:var(--principal-contexto); margin-top:2px; text-transform:uppercase;
    letter-spacing:.14em; font-weight:700; }
  /* Botón de LinkedIn (pre-lanzamiento, 11/12/2026): en el pie y en Acerca; fuera del header desde el 12/12/2026. */
  .li-btn { display:inline-block; margin-left:6px; vertical-align:-2px; line-height:0; color:inherit; text-decoration:none !important; opacity:.9; }
  .li-btn:hover { opacity:1; }
  .li-btn rect { fill:currentColor; }
  .li-btn text { fill:#fff; font:700 10px Arial, Helvetica, sans-serif; }
  footer .li-btn text { fill:var(--principal-1); }
  .autor-n .li-btn { vertical-align:6px; margin-left:10px; }
  .autor-n .li-btn svg { width:24px; height:24px; }
  /* Marca "radAR" (11/12/2026): el AR en el celeste de contexto. */
  header.masthead h1 .marca-ar { color:var(--principal-contexto); }
  header.masthead .firma a:hover { text-decoration:underline; text-decoration-color:rgba(255,255,255,.45); }
  /* Ronda Twitter, Bloque 1: botón ES/EN junto a la firma. */
  header.masthead .firma .idioma { font-family:var(--fuente, inherit); font-style:normal; font-size:11px; font-weight:700;
    letter-spacing:.06em; color:#fff; background:transparent; border:1px solid rgba(255,255,255,.6); border-radius:3px;
    padding:2px 7px; margin-left:10px; vertical-align:3px; cursor:pointer; }
  header.masthead .firma .idioma:hover { background:rgba(255,255,255,.15); border-color:#fff; }
  /* C3: el nombre como encabezado de Acerca. */
  .autor { border-top:3px double var(--principal-1); border-bottom:1px solid var(--linea); padding:18px 0 16px; margin:8px 0 22px; }
  .autor-k { font-size:11px; text-transform:uppercase; letter-spacing:.08em; color:var(--texto-3); }
  .autor-n { font-family:var(--fuente-titulares); font-size:40px; font-weight:700; color:var(--principal-1); line-height:1.1; margin:4px 0; }
  .autor-d { font-size:15px; color:var(--texto-2); }
  /* Centrado seguro: con justify-content:center, si los ítems no entran se cortan a los dos lados y el primero
     (Pulso) queda inalcanzable; con márgenes automáticos se centra si entra y si no arranca en el borde. */
  nav.secciones .wrap > a:first-child { margin-left:auto; } nav.secciones .wrap > a:last-child { margin-right:auto; }
  @media (min-width:1100px) {
    nav.secciones .wrap { gap:0 15px; flex-wrap:wrap; justify-content:center; overflow-x:visible; }
    nav.secciones a { font-size:13px; }
    nav.secciones .wrap > a:first-child, nav.secciones .wrap > a:last-child { margin:0; }
  }
  /* Menú (ronda post-Twitter, Bloque 0.3): Pulso + 4 desplegables en un renglón, también en el celular. */
  nav.secciones .wrap { overflow:visible; justify-content:center; gap:0 26px; flex-wrap:nowrap; }
  nav.secciones .wrap > a:first-child, nav.secciones .wrap > a:last-child { margin:0; }
  nav.secciones details.menu { position:relative; flex:none; }
  nav.secciones details.menu > summary { list-style:none; cursor:pointer; font-size:14px; color:var(--texto-2);
    padding:12px 0 10px; border-bottom:3px solid transparent; user-select:none; }
  nav.secciones details.menu > summary::-webkit-details-marker { display:none; }
  nav.secciones details.menu > summary::after { content:"▾"; font-size:10px; margin-left:4px; vertical-align:1px; }
  nav.secciones details.menu[open] > summary::after { content:"▴"; }
  nav.secciones details.menu > summary:hover, nav.secciones details.menu[open] > summary { color:var(--texto); }
  nav.secciones details.menu.activo > summary { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
  nav.secciones .menu-l { position:absolute; top:100%; left:-14px; z-index:30; min-width:230px; background:var(--fondo);
    border:1px solid var(--linea); border-top:3px solid var(--principal-1); box-shadow:0 8px 22px rgba(0,0,0,.12);
    padding:6px 0; display:flex; flex-direction:column; }
  nav.secciones .menu-l a { padding:8px 16px; border:0; font-size:14px; white-space:nowrap; color:var(--texto-2); }
  nav.secciones .menu-l a:hover { background:var(--principal-contexto); color:var(--texto); }
  nav.secciones .menu-l a.activo { color:var(--texto); font-weight:700; border:0; box-shadow:inset 3px 0 0 var(--principal-1); }
  @media (max-width:760px) {
    nav.secciones .wrap { position:relative; justify-content:space-between; gap:0 8px; }
    nav.secciones details.menu { position:static; }
    nav.secciones details.menu > summary, nav.secciones .wrap > a { font-size:13px; }
    nav.secciones .menu-l { left:0; right:0; min-width:0; max-height:70vh; overflow-y:auto; }
    nav.secciones .menu-l a { white-space:normal; padding:11px 16px; }
  }
  @media (min-width:1100px) { nav.secciones .wrap { flex-wrap:nowrap; } }
  /* Anclas: la barra de navegación es fija (sticky), así que todo destino de un #ancla (cards, secciones,
     notas) se detiene debajo de ella y no queda tapado. Alto de la barra ~45px + aire. */
  [id] { scroll-margin-top:60px; }
  /* --- E5 · A: titulares y títulos de página en serif; kickers, valores y datos siguen en sans --- */
  .ct, .s-tit, section.bloque > h2, .h-tit h2, .tm-h b, .cal-h2, .acerca h2, .acerca h3 {
    font-family:var(--fuente-titulares); letter-spacing:0; }
  .ct { font-weight:700; }
  /* --- E5 · B: pie en principal-1 a todo el ancho (sin scroll horizontal: box-shadow + clip-path) --- */
  main.wrap { padding-bottom:0; }
  footer, footer.pie { background:var(--principal-1); color:rgba(255,255,255,.85); border-top:0; margin-top:48px;
    padding:18px 0 22px; box-shadow:0 0 0 100vmax var(--principal-1); clip-path:inset(0 -100vmax); font-size:12px; }
  footer a, footer.pie a { color:#fff; text-decoration:underline; text-decoration-color:rgba(255,255,255,.45); }
  /* --- E5 · C: estampillas de fecha (franja Hoy/Esta semana de la home y calendario) --- */
  .tile { display:inline-flex; flex-direction:column; align-items:center; justify-content:center; width:40px; flex:none;
    border:1px solid var(--principal-1); background:var(--fondo); color:var(--principal-1); line-height:1; padding:3px 0 4px; }
  .tile-d { font-size:9px; text-transform:uppercase; letter-spacing:.06em; }
  .tile-n { font-size:16px; font-weight:700; margin:2px 0 1px; }
  .tile-m { font-size:9px; text-transform:uppercase; color:var(--texto-3); }
  /* --- E5 · C: sello de frescura en la card del tema (mismo código que la línea del B2: borde lleno = al
     día, punteado = atrasado, gris con fondo = sin datos nuevos, gris claro = sin calendario) --- */
  .cc-cab { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; }
  .cc-tx { min-width:0; }
  a.cc.con-sello > .cf:not(.grave) { display:none; }   /* la línea completa sigue en la página de la serie */
  .sello { flex:none; display:flex; flex-direction:column; align-items:flex-end; width:max-content; max-width:118px;
    border:1px solid var(--principal-1); background:var(--fondo); padding:3px 6px 4px; font-size:10px; line-height:1.25; text-align:right; }
  .sello .se-per { font-size:13px; font-weight:700; color:var(--principal-1); letter-spacing:.02em; }
  .sello .se-est { color:var(--principal-2); font-weight:700; text-transform:uppercase; letter-spacing:.05em; font-size:9px; }
  .sello .se-det { color:var(--texto-3); }
  .sello-atr { border-style:dashed; border-color:var(--atrasado); } .sello-atr .se-est { color:var(--atrasado); }
  .sello-grave { border-color:var(--franja-borde); background:var(--franja-fondo); }
  .sello-grave .se-per, .sello-grave .se-est { color:var(--atrasado); }
  .sello-neutro { border-color:var(--linea); } .sello-neutro .se-per { color:var(--texto-2); }
  .s-prox { background:var(--fondo); border:1px solid var(--principal-1); }
  /* Revisión en celular (ronda Twitter, Bloque 1, 02/12/2026): en la página de serie los botones PNG y pantalla
     completa flotan a la derecha y la leyenda los rodea (en posición absoluta la tapaban); tablas con scroll propio. */
  .cell:has(> .png-btn) > .fs-btn, .cell > .png-btn { position:static; float:right; margin-left:2px; }
  .cell > .png-btn ~ .cbox { clear:both; }
  .tabla-scroll { overflow-x:auto; }
  @media (max-width:760px) {
    header.masthead { padding:16px 0 10px; }
    header.masthead h1 { font-size:27px; }
    header.masthead .firma { font-size:16px; }
    .autor-n { font-size:30px; }
    /* botones de al menos ~32 px de alto para el dedo; nada de letra de 9 px */
    header.masthead .firma .idioma { padding:6px 10px; }
    .filtro, .rezago-btn { padding:7px 7px; }
    .tile-d, .tile-m, .sello .se-est, .org { font-size:10px; }
  }
  /* --- 10d.1 post-Twitter (decisión de Pedro, 09/12/2026): escala tipográfica única. Una familia (sans; la serif sólo
     en la marca) y 7 tamaños, cada uno con un rol: 36 marca · 28 título de página · 22 sección y valor · 18 titular de
     card · 15 texto · 13 secundario · 11 rótulos y pies. Va al final y con !important porque cada módulo traía sus
     tamaños propios; un estilo nuevo usa estas variables en vez de un tamaño suelto. --- */
  :root { --t-xs:11px; --t-s:13px; --t-m:15px; --t-l:18px; --t-xl:22px; --t-xxl:28px; }
  .ct, .s-tit, section.bloque > h2, .h-tit h2, .tm-h b, .cal-h2, .acerca h2, .acerca h3, article.acerca h2, main h2,
  .autor-n, .ag-d .dd { font-family:var(--fuente-titulares) !important; font-style:normal; }
  section.bloque > h2, main h2, .s-tit { font-size:var(--t-xxl) !important; font-weight:700 !important;
    letter-spacing:-.015em !important; line-height:1.2 !important; }
  .h-tit h2, article.acerca h2 { font-size:var(--t-xl) !important; font-weight:700 !important; letter-spacing:-.01em !important; }
  .ct, a.cc .ct, .tm-h b, .s-ctx-tit { font-size:var(--t-l) !important; font-weight:700 !important;
    letter-spacing:-.005em !important; line-height:1.3 !important; }
  h3.grupo, .kicker, .tabla th, .ag-ev .org, .autor-k, .se-est, .tile-d, .tile-m, .s-prox-l { font-size:var(--t-xs) !important;
    font-weight:600 !important; letter-spacing:.06em !important; }
  .cv, a.cc .cv, .dk-v .cv { font-size:var(--t-xl) !important; font-weight:700 !important; }
  .bajada, .tema-bajada, .s-desc, .sub, ul.lee li, .ag-ev, .filtros, .rezago-btns, nav.secciones a,
  nav.secciones details.menu > summary, nav.secciones .menu-l a, article.acerca p { font-size:var(--t-m) !important; }
  .cdesc, .csub, .chg, .uni, .dk-n, .h-sub, .miga, .nota, .notas-list, .tabla, a.tm p, .trans-nota, .gob-nota, .avisos,
  .h-nada, .ver, header .sub, header.masthead .bajada-sitio { font-size:var(--t-s) !important; }
  .cf, .cn, .cc-pie, .fuente-pie, footer, footer.pie, .sello, .sello .se-per, .ag-ev .hr { font-size:var(--t-xs) !important; }
  @media (max-width:760px) {
    section.bloque > h2, main h2, .s-tit { font-size:24px !important; }
    nav.secciones details.menu > summary, nav.secciones .wrap > a { font-size:var(--t-s) !important; }
  }
  /* --- Revisión mobile (12/12/2026, pre-lanzamiento) --- */
  /* Tablas: scroll horizontal DENTRO de la tabla con la primera columna fija; sombra a la derecha si hay más. */
  /* Un canvas todavía sin dibujar (carga diferida) no puede ensanchar la página: su ancho intrínseco es 300 px. */
  .mbox canvas, .cbox canvas { display:block; max-width:100%; }
  .tabla-scroll { overflow-x:auto; -webkit-overflow-scrolling:touch; overscroll-behavior-x:contain; }
  .tabla-scroll.desborda { box-shadow:inset -14px 0 12px -12px rgba(0,0,0,.28); }
  .tabla-scroll.desborda .tabla th:first-child, .tabla-scroll.desborda .tabla td:first-child {
    position:sticky; left:0; z-index:1; background:var(--fondo); box-shadow:1px 0 0 var(--linea); }
  .tabla-scroll.desborda .tabla td, .tabla-scroll.desborda .tabla th { white-space:nowrap; }
  @media (max-width:760px) {
    /* Header compacto: marca, bajada y firma en ~100 px (antes 150-170, un cuarto de la pantalla). */
    header.masthead { padding:10px 0 6px !important; }
    header.masthead .wrap { padding-bottom:6px; }
    header.masthead h1 { font-size:var(--t-xxl) !important; line-height:1.1; }
    header.masthead .bajada-sitio { font-size:var(--t-xs) !important; letter-spacing:.14em; margin-top:1px; }
    header.masthead .firma { font-size:var(--t-s) !important; margin-top:2px; }
    header.masthead .sub { font-size:var(--t-xs) !important; line-height:1.3; margin-top:3px; }
    /* El botón ES/EN se ve chico pero el área táctil es de 44 px. */
    header.masthead .firma .idioma { position:relative; padding:2px 8px !important; }
    header.masthead .firma .idioma::after { content:""; position:absolute; inset:-12px -10px; }
    /* Menú: cada renglón de los desplegables y cada título, de 44 px o más para el dedo. */
    nav.secciones details.menu > summary, nav.secciones .wrap > a { padding:13px 0 11px !important; min-height:44px; box-sizing:border-box; }
    nav.secciones .menu-l a { padding:13px 18px !important; min-height:44px; box-sizing:border-box; }
    nav.secciones .wrap > a, nav.secciones details.menu > summary { min-width:44px; text-align:center; }
    header.masthead .firma > a { position:relative; }
    header.masthead .firma > a::after { content:""; position:absolute; inset:-14px -4px; }
    nav.secciones .menu-l { max-height:calc(100dvh - 160px); }
  }
  /* Objetivos táctiles de 44 px (botones de vista, transformaciones, escala, gobiernos, PNG, pantalla completa, filtros
     de la Agenda) en pantallas táctiles y angostas. */
  @media (pointer:coarse), (max-width:760px) {
    .filtros, .rezago-btns { gap:6px 6px !important; align-items:center !important; }
    .filtro, .rezago-btn, .btn-vista, .tab, .chip, .chip-t, .sem-nav button, .mh-sel button, .al-sel button, .bu-sel button, .ce-sel button, .cp-sel button,
    .dp-sel button, .fu-sel button, .pg-sel select, .pg-sel button {
      min-height:44px; min-width:44px; box-sizing:border-box; }
    .filtro, .rezago-btn { padding:0 10px !important; }
    .chip { padding:0 12px; }
    .fs-btn, .png-btn { min-height:44px; min-width:44px; height:44px !important; }
    .fs-btn { width:44px !important; font-size:var(--t-l) !important; }
    /* Agenda: copiar enlace / descargar .ics / suscribirse, y las filas del diccionario de Descargas. */
    .acciones button, .acciones a { min-height:44px; display:inline-flex; align-items:center; }
    .acciones { gap:0 16px !important; }
    details.dic summary { min-height:44px; display:flex; align-items:center; }
    /* Coyuntura: el link a la serie ocupa toda la celda del nombre de la fila (antes sólo el texto, 14 px de alto). */
    .hm th.hm-fila a::after { content:""; position:absolute; inset:0; }   /* th.hm-fila es sticky: es la referencia */
  }
  /* Flechas de variación y día de la semana de la agenda de la home: el mínimo de la escala (antes 10-10,5 px). */
  .chg .tri, .ag-d .dn { font-size:var(--t-xs) !important; }
  /* Segunda pasada mobile (12/12/2026). iOS agranda la página al tocar un campo con letra de menos de 16 px. */
  @media (pointer:coarse), (max-width:760px) {
    input, select, textarea { font-size:16px !important; }
  }
  /* Una palabra larga de una nota (fórmulas, links) no puede ensanchar la página. */
  .nota, .notas-list, .cdesc, .csub, .trans-nota, .gob-nota, .avisos, main p, main li { overflow-wrap:anywhere; }
  /* Rótulos de organismo de la Agenda: el mínimo de la escala (antes 9-10 px). */
  .org { font-size:var(--t-xs) !important; }
"""


def tile(dia: str, numero: int | str, mes: str) -> str:
    """Estampilla de fecha (E5, variante C): día de la semana / número / mes."""
    dia_en = {"lun": "Mon", "mar": "Tue", "mié": "Wed", "jue": "Thu", "vie": "Fri", "sáb": "Sat", "dom": "Sun"}.get(dia.lower())
    return (f'<span class="tile"><span class="tile-d"{i18n.attr_en(dia_en)}>{escape(dia)}</span><span class="tile-n">{numero}</span>'
            f'<span class="tile-m">{escape(mes)}</span></span>')


URL_SITIO = "https://radareconomico.com.ar/"   # dominio propio (infra de lanzamiento, Bloque 2, 14/12/2026); docs/CNAME
# Cómo se escribe el dominio en los textos visibles (decisión de Pedro): la URL real va siempre en minúsculas.
DOMINIO_VISIBLE = "radAReconomico.com.ar"
NOMBRE_SITIO = "radAR"   # Bloque 11 post-Twitter (09/12/2026); escrito "radAR" desde el 11/12/2026 (decisión de Pedro)
BAJADA_SITIO = "Monitor de coyuntura"   # subtítulo bajo la marca (decisión de Pedro del 11/12/2026)
TITULO_HOME = f"{NOMBRE_SITIO} · {BAJADA_SITIO}"


def marca_html(texto: str) -> str:
    """La marca de la cabecera con el "AR" destacado (rad<b>AR</b>); cualquier otro texto, escapado tal cual."""
    if texto != NOMBRE_SITIO:
        return escape(texto)
    return 'rad<span class="marca-ar">AR</span>'
IMAGEN_COMPARTIR = "img/compartir.png"
# Newsletter (ronda post-Twitter, Bloque 4, Google Forms: decisión de Pedro del 09/12/2026). Links PÚBLICOS de los dos
# formularios; vacíos = el sitio no muestra "Suscribite" y el mail usa la baja por respuesta. Ver docs_internos/NEWSLETTER.md.
URL_SUSCRIBIRSE = "https://docs.google.com/forms/d/e/1FAIpQLSfru-d7NkUjgkyUdtMt-o9hNBpc9q88bI8Hit_B9gnEoGSYCQ/viewform"   # infra de lanzamiento, Bloque 1 (12/12/2026)
URL_BAJA = ""   # 1200 × 630, versionada en docs/ (og_imagen.py)


def meta_compartir(titulo: str, descripcion: str = "", ruta: str = "", imagen: str | None = None,
                   tipo: str = "website") -> str:
    """Metadatos para compartir (ronda Twitter, Bloque 1): descripción, Open Graph y tarjeta de Twitter/X.
    `ruta`: la de la página dentro del sitio ("", "precios/", "serie/emae/"); va absoluta en og:url.
    Imagen: la fija del sitio (docs/img/compartir.png, la arma og_imagen.py; opción (a) de Pedro, sin datos)."""
    limpio = lambda t: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t or "")).strip()
    titulo, descripcion = limpio(titulo), limpio(descripcion)[:300]
    url = URL_SITIO + ruta
    # Informes (ronda dic-26, Bloque 5): imagen propia (`imagen:` del informe, absoluta o dentro del sitio) y tipo
    # "article"; sin imagen propia, la del sitio.
    img = imagen if imagen and imagen.startswith("http") else URL_SITIO + (imagen or IMAGEN_COMPARTIR)
    tags = [("name", "description", descripcion), ("property", "og:type", tipo),
            ("property", "og:site_name", NOMBRE_SITIO), ("property", "og:title", titulo),
            ("property", "og:description", descripcion), ("property", "og:url", url),
            ("property", "og:locale", "es_AR"), ("property", "og:image", img),
            ("property", "og:image:width", "" if imagen else "1200"), ("property", "og:image:height", "" if imagen else "630"),
            ("property", "og:image:alt", f"{NOMBRE_SITIO}, por {AUTOR}"),
            ("name", "twitter:card", "summary_large_image"),
            ("name", "twitter:title", titulo), ("name", "twitter:description", descripcion)]
    salto = "\n"
    return ("".join(f'{salto}<meta {a}="{k}" content="{escape(v, quote=True)}">' for a, k, v in tags if v)
            + f'{salto}<link rel="canonical" href="{escape(url, quote=True)}">')
AUTOR = "Pedro Thill"
LINKEDIN = "https://www.linkedin.com/in/pedro-thill-286076218/"
# Mail de contacto, como mailto: común (pre-lanzamiento, pedido de Pedro del 11/12/2026: antes iba ofuscado y el link
# se veía como "#"). Es el único mail que va escrito en el sitio; ningún otro (alertas, suscriptores) va al repo.
MAIL_CONTACTO = "pedrothill31@gmail.com"


def boton_linkedin(clase: str = "") -> str:
    """Ícono chico de LinkedIn al lado de "Pedro Thill" (pre-lanzamiento, 11/12/2026: cabecera, pie y Acerca). Abre el
    perfil en otra pestaña. El cuadrado toma el color del texto de alrededor (currentColor); las letras, el fondo."""
    return (f'<a class="li-btn{" " + clase if clase else ""}" href="{LINKEDIN}" target="_blank" rel="noopener" '
            f'title="LinkedIn" aria-label="LinkedIn: {AUTOR}">'
            '<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><rect width="16" height="16" rx="3"/>'
            '<text x="8" y="12.2" text-anchor="middle">in</text></svg></a>')

# (título, carpeta) de las páginas de tema, en el orden del nav. Lo completa run.py desde el bloque
# `temas:` de indicadores.yaml (temas.py); este default es el mismo orden, para tests y para el calendario.
# Ronda Twitter, Bloque 1 (30/11/2026): orden nuevo y "Dinero y crédito" partido en Tasas, Dinero y Crédito.
TEMAS_NAV = [("Actividad", "actividad"), ("Precios", "precios"), ("Dólar y reservas", "dolar-y-reservas"),
             ("Comercio exterior", "sector-externo"), ("Tasas", "tasas"), ("Dinero", "dinero"), ("Crédito", "credito"),
             ("Fiscal y deuda", "fiscal-y-deuda"), ("Empleo y salarios", "empleo-y-salarios"),
             ("Pobreza", "pobreza"), ("Estructural", "estructural"), ("Expectativas y confianza", "expectativas"),
             ("Mercado", "mercados"),
             ("Bonos en dólares", "bonos-en-dolares"), ("Bonos en pesos", "bonos-en-pesos"),
             ("Futuros", "futuros"), ("Pagos", "pagos"),
             ("Cruces", "cruces")]
# Nombres propios de las secciones fijas (ronda Twitter, opción A): la home es "Pulso" y el calendario "Agenda".
# Sólo cambia el rótulo: las URLs (/, /calendario/) quedan, las usan los mails ya enviados.
NAV_HOME, NAV_AGENDA, NAV_COYUNTURA, NAV_DATOS = "Pulso", "Agenda", "Coyuntura", "Datos"

# Anclas del dashboard viejo (index.html#<bloque>, las usan los mails ya enviados) -> página de tema.
REDIRECCION_ANCLAS = {"precios": "precios/", "monetario_financiero": "dolar-y-reservas/", "externo": "sector-externo/",
                      "real": "actividad/", "social": "empleo-y-salarios/", "fiscal": "fiscal-y-deuda/",
                      "mercados": "mercados/"}


def js_anclas(mapa: dict[str, str]) -> str:
    """Script que manda un ancla vieja (`#<clave>`) a su destino (`location.replace`): las anclas del dashboard
    viejo en la home y las de una card renombrada (`slug_anterior:`) en su página de tema."""
    if not mapa:
        return ""
    return (f"<script>(function(){{var m={json.dumps(mapa)},h=location.hash.slice(1);"
            "if(m[h])location.replace(m[h]);})();</script>")


def slug(nombre: str, ind: dict | None = None) -> str:
    """Slug de URL/ancla de una card (D7): sale del nombre, sin lo que va entre paréntesis; `slug:` en el
    yaml lo congela si un día se renombra la card."""
    if ind and ind.get("slug"):
        return ind["slug"]
    s = nombre.lower()
    for a, b in zip("áéíóúñü", "aeiounu"):
        s = s.replace(a, b)
    s = re.sub(r"\(.*?\)", "", s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60]


# Menú (ronda post-Twitter, Bloque 0.3, aprobado por Pedro el 08/12/2026): Pulso + 4 desplegables en un renglón.
# Cada tema del yaml va al menú de MENU_DE (carpeta -> menú); uno sin asignar cae en Macro (tests/test_sitio_menu.py
# lo exige explícito). ROTULO_MENU: el rótulo en el menú si no es el título del tema.
MENU_DE = {"mercados": "mercados", "dolar-y-reservas": "mercados", "tasas": "mercados", "bonos-en-dolares": "mercados",
           "bonos-en-pesos": "mercados", "futuros": "mercados", "cruces": "mercados", "pagos": "agenda",
           "actividad": "macro", "precios": "macro", "empleo-y-salarios": "macro", "pobreza": "macro",
           "sector-externo": "macro", "fiscal-y-deuda": "macro", "dinero": "macro", "credito": "macro",
           "estructural": "macro", "expectativas": "macro"}
ORDEN_MACRO = ["actividad", "precios", "empleo-y-salarios", "pobreza", "sector-externo", "fiscal-y-deuda", "dinero",
               "credito", "expectativas", "estructural"]
ORDEN_MERCADOS = ["mercados", "dolar-y-reservas", "tasas", "bonos-en-dolares", "bonos-en-pesos", "futuros", "cruces"]
ROTULO_MENU = {"mercados": "Hoy en el mercado", "cruces": "Cruces macro-finanzas", "pagos": "Calendario de pagos de deuda"}
NAV_MACRO, NAV_MERCADOS = "Macro", "Mercados"
NAV_INFORMES = "Informes"
# [(carpeta, rótulo, rótulo en inglés)] de las subsecciones de Informes con algo publicado (informes.menu, desde run.py).
INFORMES_MENU: list[tuple[str, str, str]] = []

# Revisión mobile (12/12/2026): toda tabla .tabla va dentro de un .tabla-scroll (scroll propio, nunca rompe el ancho de
# la página) y el contenedor lleva .desborda cuando la tabla es más ancha que la pantalla (primera columna fija y sombra
# a la derecha, en sitio.CSS_IDENTIDAD). Las tablas que arman los paneles en el navegador se revisan al cambiar.
JS_TABLAS = ("<script>(function(){function rev(){document.querySelectorAll('table.tabla').forEach(function(t){"
             "var w=t.parentElement;if(!w.classList.contains('tabla-scroll')){w=document.createElement('div');w.className='tabla-scroll';"
             "t.parentNode.insertBefore(w,t);w.appendChild(t);}w.classList.toggle('desborda',t.scrollWidth>w.clientWidth+1);});}"
             "function ini(){rev();window.addEventListener('resize',rev);"
             "if(window.MutationObserver){var p=null;new MutationObserver(function(){clearTimeout(p);p=setTimeout(rev,150);})"
             ".observe(document.body,{childList:true,subtree:true});}}"
             "if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ini);else ini();})();</script>")


JS_MENU = ("<script>(function(){var ms=document.querySelectorAll('nav.secciones details.menu');"
           "ms.forEach(function(d){d.addEventListener('toggle',function(){if(d.open)ms.forEach(function(o){if(o!==d)o.open=false;});});});"
           "document.addEventListener('click',function(e){ms.forEach(function(d){if(d.open&&!d.contains(e.target))d.open=false;});});"
           "document.addEventListener('keydown',function(e){if(e.key==='Escape')ms.forEach(function(d){d.open=false;});});"
           "})();</script>" + JS_TABLAS)


def menu_temas(temas_nav=None) -> dict[str, list[tuple[str, str]]]:
    """{"macro": [(rótulo, carpeta)], "mercados": [...], "agenda": [...]} en el orden del menú."""
    out = {"macro": [], "mercados": [], "agenda": []}
    for titulo, carpeta in (temas_nav or TEMAS_NAV):
        out[MENU_DE.get(carpeta, "macro")].append((ROTULO_MENU.get(carpeta, titulo), carpeta))
    for k, orden in (("macro", ORDEN_MACRO), ("mercados", ORDEN_MERCADOS)):
        out[k].sort(key=lambda x: orden.index(x[1]) if x[1] in orden else len(orden))
    return out


def _desplegable(rotulo: str, links: list[tuple[str, str, bool]], abierto_activo: bool,
                 en: dict[str, str] | None = None) -> str:
    """<details> con los links [(texto, href, activo)]; el menú que contiene la página actual va marcado. `en`:
    {texto: rótulo en inglés} para los que el diccionario traduciría distinto (ej. "Coyuntura" de Informes)."""
    act = ' class="activo"'
    en = en or {}
    lis = "".join(f'<a href="{escape(h)}"{act if a else ""}{i18n.attr_en(en.get(t))}>{escape(t)}</a>' for t, h, a in links)
    return (f'<details class="menu{" activo" if abierto_activo else ""}"><summary>{escape(rotulo)}</summary>'
            f'<div class="menu-l">{lis}</div></details>')


def nav_sitio(raiz: str, activo: str, temas_nav=None) -> str:
    """Pulso · Macro ▾ · Mercados ▾ · Agenda ▾ · Datos ▾ (Bloque 0.3 post-Twitter). `raiz`: ruta relativa a docs/
    desde la página ("" o "../"); `activo`: el título de la página actual (tema, NAV_AGENDA, NAV_DATOS, ...)."""
    m = menu_temas(temas_nav)
    titulo_de = {c: t for t, c in (temas_nav or TEMAS_NAV)}
    tema = lambda r, c: (r, f"{raiz}{c}/", titulo_de.get(c) == activo)   # noqa: E731
    macro = [(NAV_COYUNTURA, f"{raiz}coyuntura/", activo == NAV_COYUNTURA)] + [tema(r, c) for r, c in m["macro"]]
    mercados = [tema(r, c) for r, c in m["mercados"]]
    agenda = [("Esta semana", f"{raiz}calendario/?vista=semana", False), ("Mes", f"{raiz}calendario/?vista=mes", False)]
    agenda += [tema(r, c) for r, c in m["agenda"]]
    agenda.append(("Suscribirse al calendario (.ics)", f"{raiz}calendario/agenda.ics", False))
    datos = [("Descargas (CSV)", f"{raiz}descargas/", False), ("Diccionario de series", f"{raiz}descargas/#diccionario", False),
             ("Estado de las series", f"{raiz}estado/", False), ("Acerca y metodología", f"{raiz}acerca/", False)]
    act = ' class="activo"'
    pulso = f'<a href="{escape(raiz or "./")}"{act if activo == NAV_HOME else ""}>{escape(NAV_HOME)}</a>'
    # Informes (ronda dic-26, Bloque 5): sólo las subsecciones con algún informe publicado (INFORMES_MENU lo llena
    # run.py antes de armar las páginas); sin ninguna, el menú no aparece.
    informes = [(r, f"{raiz}informes/{c}/", activo == f"informes/{c}") for c, r, _ in INFORMES_MENU]
    return (pulso
            + _desplegable(NAV_MACRO, macro, any(a for _, _, a in macro))
            + _desplegable(NAV_MERCADOS, mercados, any(a for _, _, a in mercados))
            + (_desplegable(NAV_INFORMES, informes, any(a for _, _, a in informes),
                            {r: e for _, r, e in INFORMES_MENU}) if informes else "")
            + _desplegable(NAV_AGENDA, agenda, activo == NAV_AGENDA or any(a for _, _, a in agenda))
            + _desplegable(NAV_DATOS, datos, activo == NAV_DATOS)
            + JS_MENU)




def pie_sitio(raiz: str, extra: str = "") -> str:
    """Pie común: fecha de inicio del proyecto (sin link: el código es privado desde el Bloque 9 post-Twitter),
    contacto (mailto y LinkedIn) y Acerca. `extra`: texto propio de la página, antes."""
    return (f'{extra}{"<br>" if extra else ""}'
            f'<a href="{URL_SITIO}">{DOMINIO_VISIBLE}</a> · '
            f'{NOMBRE_SITIO}, por {AUTOR}{boton_linkedin()}. Proyecto iniciado el '
            '<span>9 de julio de 2026</span>. '
            + (f'<a href="{escape(URL_SUSCRIBIRSE)}" target="_blank" rel="noopener">Suscribite al mail diario</a> · ' if URL_SUSCRIBIRSE else "")
            + f'<a href="{raiz}acerca/">Acerca del monitor</a> · <a href="{raiz}descargas/">Descargas (CSV)</a> · Contacto: '
            f'<a href="mailto:{MAIL_CONTACTO}">mail</a> · <a href="{LINKEDIN}" rel="noopener">LinkedIn</a>')


@functools.lru_cache(maxsize=1)
def _version_i18n() -> str:
    try:
        return i18n.version_actual()
    except Exception:   # diccionario roto: la página sale igual en español (run.py avisa)
        return ""


def head_i18n(raiz: str) -> str:
    """Script de idioma de la cabecera (i18n.head_js) con la versión vigente de en.js."""
    return i18n.head_js(raiz, _version_i18n())


def firma(inicio: str) -> str:
    """Firma de la cabecera (C1 del bloque de identidad visual, decisión de Pedro): "por Pedro Thill", en serif,
    bajo el título de todas las páginas, con link a Acerca. `inicio`: ruta a la home desde la página ("./", "../")."""
    return (f'<div class="bajada-sitio">{escape(BAJADA_SITIO)}</div>'
            f'<div class="firma">por <a href="{escape(inicio)}acerca/">{escape(AUTOR)}</a> {i18n.BOTON}</div>')


def head_icono(raiz: str) -> str:
    """Favicon (Bloque 11): SVG + PNG de 32 y 180 px (los arma og_imagen.py, versionados en docs/img/)."""
    return (f'<link rel="icon" type="image/svg+xml" href="{raiz}img/favicon.svg">'
            f'<link rel="icon" type="image/png" sizes="32x32" href="{raiz}img/favicon-32.png">'
            f'<link rel="apple-touch-icon" href="{raiz}img/apple-touch-icon.png">')


def nav(items: list[tuple[str, str]], activo: str) -> str:
    """items: [(texto, href)]."""
    activa = ' class="activo"'
    return "".join(f'<a href="{escape(h)}"{activa if t == activo else ""}>{escape(t)}</a>' for t, h in items)


def pagina(titulo: str, titulo_sitio: str, sub: str, nav_html: str, cuerpo: str, css: str = "", js: str = "",
           pie: str = "", inicio: str = "../", head: str = "", descripcion: str = "", ruta: str | None = None) -> str:
    """`ruta` (dentro del sitio, ej. "calendario/") + `descripcion`: metadatos para compartir (meta_compartir).
    Sin `ruta` (None) la página no los lleva (ej. una redirección)."""
    if ruta is not None:
        head = meta_compartir(titulo, descripcion or sub, ruta) + head
    fuente_css = '"Helvetica Neue", ' + TEMA["fuente"]
    return f"""<!doctype html><html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(titulo)}</title>{head_icono("" if inicio == "./" else inicio)}{head_i18n("" if inicio == "./" else inicio)}{head}
<style>
  :root {{
{css_variables()}
    --linea:#E3E8ED;
  }}
{CSS_BASE.replace("__FUENTE__", fuente_css)}
{css}
{CSS_IDENTIDAD}
</style></head>
<body>
<header class="masthead"><div class="wrap">
  <h1><a href="{inicio}">{marca_html(titulo_sitio)}</a></h1>
  {firma(inicio)}
  <div class="sub">{sub}</div>
</div></header>
<nav class="secciones"><div class="wrap">{nav_html}</div></nav>
<main class="wrap">
{cuerpo}
<footer class="pie">{pie}</footer>
</main>
{f"<script>{js}</script>" if js else ""}
{i18n.PIE_JS}
</body></html>
"""
