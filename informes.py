"""Sección "Informes" (ronda dic-26, Bloque 5, plan aprobado por Pedro el 23/12/2026).

Cada informe es un Markdown en informes/coyuntura/ o informes/financiero/ con front-matter YAML:

    ---
    titulo: ...            (obligatorio)
    fecha: 2026-12-23      (obligatorio; con fecha futura se publica ese día)
    resumen: ...           (obligatorio, 1-2 líneas)
    autor: Pedro Thill     (opcional, por defecto sitio.AUTOR)
    tags: [inflación, ...] (opcional)
    idioma: es | en        (opcional, por defecto es)
    pdf: archivo.pdf       (opcional, en la misma carpeta)
    imagen: archivo.png    (opcional, tarjeta para compartir; si no, la del sitio)
    slug: ...              (opcional; si no, año-mes + título)
    traduccion: ...        (opcional: slug o nombre de archivo de la versión en el otro idioma)
    borrador: true         (opcional: no se publica)
    ---

Gráficos del sitio: una línea {{grafico: <slug de la serie>, desde: 2023-12, hasta: 2025-06}} (desde/hasta opcionales)
dibuja el gráfico de /serie/<slug>/, interactivo. Los archivos que empiezan con "_" no se publican (_ejemplo.md).

Genera docs/informes/ (índice general), docs/informes/<sección>/ (índice, más reciente arriba) y
docs/informes/<sección>/<slug>/ (cada informe), y el sitemap del sitio (sitemap.xml + robots.txt). Nunca corta el
pipeline: un informe con error sale con ::warning y no se publica.
"""
from __future__ import annotations

import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

import markdown
import yaml

import i18n
import sitio

RAIZ = Path(__file__).resolve().parent
FUENTE = RAIZ / "informes"
DOCS = RAIZ / "docs"
# (carpeta, rótulo, rótulo en inglés): el orden del menú.
SECCIONES = [("coyuntura", "Coyuntura", "Macro"), ("financiero", "Financiero", "Markets")]
OBLIGATORIOS = ("titulo", "fecha", "resumen")
MARCA = re.compile(r"\{\{\s*gr[aá]fico\s*:\s*([^}]*)\}\}", re.I)
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


class InformeError(ValueError):
    pass


@dataclass
class Informe:
    seccion: str
    archivo: Path
    titulo: str
    fecha: date
    resumen: str
    autor: str
    tags: list[str]
    idioma: str
    slug: str
    texto: str
    pdf: str | None = None
    imagen: str | None = None
    traduccion: str | None = None
    borrador: bool = False
    par: "Informe | None" = field(default=None, repr=False)

    @property
    def ruta(self) -> str:
        return f"informes/{self.seccion}/{self.slug}/"


# ------------------------------------------------------------------------------------------- lectura
def _sin_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _fecha(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip())
    except ValueError:
        raise InformeError(f"fecha inválida: {v!r} (formato AAAA-MM-DD)") from None


def leer(texto: str, seccion: str, archivo: Path) -> Informe:
    """Front-matter + cuerpo de un Markdown. Falla con InformeError si falta algo obligatorio."""
    m = re.match(r"\ufeff?---\s*\n(.*?)\n---\s*(\n|$)", texto, re.S)
    if not m:
        raise InformeError("falta el front-matter (bloque entre líneas ---)")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise InformeError(f"front-matter inválido: {e}") from None
    if not isinstance(meta, dict):
        raise InformeError("el front-matter no es un diccionario")
    meta = {_sin_acentos(str(k)).lower(): v for k, v in meta.items()}   # "título" = "titulo"
    falta = [k for k in OBLIGATORIOS if not meta.get(k)]
    if falta:
        raise InformeError(f"falta {', '.join(falta)} en el front-matter")
    titulo, fecha = str(meta["titulo"]).strip(), _fecha(meta["fecha"])
    idioma = str(meta.get("idioma") or "es").strip().lower()
    if idioma not in ("es", "en"):
        raise InformeError(f"idioma {idioma!r}: tiene que ser es o en")
    tags = meta.get("tags") or []
    tags = [str(t).strip() for t in (tags if isinstance(tags, list) else str(tags).split(","))]
    slug = sitio.slug(str(meta["slug"])) if meta.get("slug") else f"{fecha.year}-{fecha.month:02d}-{sitio.slug(titulo)}"
    return Informe(seccion=seccion, archivo=archivo, titulo=titulo, fecha=fecha, resumen=str(meta["resumen"]).strip(),
                   autor=str(meta.get("autor") or sitio.AUTOR).strip(), tags=[t for t in tags if t], idioma=idioma,
                   slug=slug, texto=texto[m.end():], pdf=meta.get("pdf") or None, imagen=meta.get("imagen") or None,
                   traduccion=str(meta["traduccion"]).strip() if meta.get("traduccion") else None,
                   borrador=bool(meta.get("borrador")))


def cargar(hoy: date, fuente: Path = FUENTE) -> list[Informe]:
    """Los informes publicables (sin borradores, sin "_", con fecha <= hoy), del más reciente al más viejo. Un
    archivo con error o una URL repetida van con ::warning y quedan afuera."""
    out: list[Informe] = []
    for carpeta, _, _ in SECCIONES:
        for arch in sorted((fuente / carpeta).glob("*.md")):
            if arch.name.startswith("_"):
                continue
            try:
                inf = leer(arch.read_text(encoding="utf-8"), carpeta, arch)
            except (InformeError, OSError, UnicodeDecodeError) as e:
                print(f"::warning title=Informes::{carpeta}/{arch.name} no se publica: {e}")
                continue
            if inf.borrador or inf.fecha > hoy:
                continue
            if any(o.seccion == inf.seccion and o.slug == inf.slug for o in out):
                print(f"::warning title=Informes::{carpeta}/{arch.name} no se publica: la URL {inf.ruta} ya es de "
                      "otro informe (cambiá el título o poné slug:)")
                continue
            out.append(inf)
    for inf in out:   # versión en el otro idioma: por slug o por nombre de archivo, en la misma sección
        if inf.traduccion:
            inf.par = next((o for o in out if o is not inf and o.seccion == inf.seccion and o.idioma != inf.idioma
                            and inf.traduccion in (o.slug, o.archivo.stem)), None)
            if inf.par is None:
                print(f"::warning title=Informes::{inf.seccion}/{inf.archivo.name}: traducción "
                      f"'{inf.traduccion}' no encontrada (o no publicada todavía)")
    return sorted(out, key=lambda i: (i.fecha, i.titulo), reverse=True)


def menu(informes: list[Informe]) -> list[tuple[str, str, str]]:
    """Subsecciones con al menos un informe publicado, para sitio.INFORMES_MENU."""
    con = {i.seccion for i in informes}
    return [s for s in SECCIONES if s[0] in con]


# ------------------------------------------------------------------------------------------- Markdown
def marcas(texto: str) -> tuple[str, list[dict]]:
    """Cambia cada {{grafico: ...}} por un marcador y devuelve los gráficos pedidos [{slug, desde, hasta}]."""
    graficos: list[dict] = []

    def _uno(m):
        partes = [p.strip() for p in m.group(1).split(",") if p.strip()]
        g = {"slug": partes[0] if partes else ""}
        for p in partes[1:]:
            k, _, v = p.partition(":")
            k = k.strip().lower()
            if k in ("desde", "hasta") and v.strip():
                v = v.strip()
                g[k] = v + "-01" if re.fullmatch(r"\d{4}-\d{2}", v) else (v + "-01-01" if re.fullmatch(r"\d{4}", v) else v)
        graficos.append(g)
        return f"\n\nINFGRAF{len(graficos) - 1}X\n\n"
    return MARCA.sub(_uno, texto), graficos


def a_html(texto: str) -> tuple[str, list[dict]]:
    """Markdown -> HTML, con <!--GRAF{k}--> donde va cada gráfico."""
    texto, graficos = marcas(texto)
    html = markdown.markdown(texto, extensions=["extra", "sane_lists"], output_format="html",
                             extension_configs={"extra": {"footnotes": {"BACKLINK_TITLE": "Volver al texto (nota %d)"}}})
    for k in range(len(graficos)):
        html = html.replace(f"<p>INFGRAF{k}X</p>", f"<!--GRAF{k}-->").replace(f"INFGRAF{k}X", f"<!--GRAF{k}-->")
    return html, graficos


def archivos_locales(html: str, inf: Informe) -> list[str]:
    """Imágenes y links relativos del cuerpo (más pdf e imagen del front-matter) que existen en la carpeta del
    informe: se copian a su carpeta del sitio."""
    refs = re.findall(r'(?:src|href)="([^"]+)"', html) + [x for x in (inf.pdf, inf.imagen) if x]
    base = inf.archivo.parent
    out = []
    for r in refs:
        if re.match(r"^([a-z]+:|/|#)", r, re.I) or ".." in r:
            continue
        if (base / r).is_file() and r not in out:
            out.append(r)
    return out


# ------------------------------------------------------------------------------------------- HTML
def fecha_es(f: date) -> str:
    return f"{f.day} de {MESES[f.month - 1]} de {f.year}"


def fecha_en(f: date) -> str:
    return f"{MONTHS[f.month - 1]} {f.day}, {f.year}"


def compartir(inf: Informe) -> str:
    """Links para compartir en X y LinkedIn (sin scripts de terceros)."""
    url = quote(sitio.URL_SITIO + inf.ruta, safe="")
    x = f"https://twitter.com/intent/tweet?text={quote(inf.titulo, safe='')}&url={url}"
    li = f"https://www.linkedin.com/sharing/share-offsite/?url={url}"
    return (f'<div class="inf-compartir"><span{i18n.attr_en("Share:")}>Compartir:</span> '
            f'<a href="{escape(x)}" target="_blank" rel="noopener">X</a> · '
            f'<a href="{escape(li)}" target="_blank" rel="noopener">LinkedIn</a></div>')


def _rotulo(seccion: str) -> tuple[str, str]:
    return next((r, e) for c, r, e in SECCIONES if c == seccion)


CSS = """<style>
  .informe .inf-art { max-width:820px; }
  .informe .inf-kick { font-size:var(--t-xs); text-transform:uppercase; letter-spacing:.08em; color:var(--texto-3); margin-top:14px; }
  .informe h1.inf-tit { font-size:var(--t-xxl); line-height:1.2; margin:6px 0 8px; }
  .informe .inf-res { font-size:var(--t-l); color:var(--texto-2); margin:0 0 10px; }
  .informe .inf-dat { font-size:var(--t-s); color:var(--texto-3); display:flex; flex-wrap:wrap; gap:6px 16px; align-items:center;
    border-bottom:1px solid var(--linea); padding-bottom:12px; margin-bottom:18px; }
  .informe .inf-txt { font-size:var(--t-m); line-height:1.65; }
  .informe .inf-txt h2 { font-size:var(--t-xl) !important; margin:28px 0 8px; border:0; padding:0; }
  .informe .inf-txt h3 { font-size:var(--t-l); margin:22px 0 6px; }
  .informe .inf-txt img { max-width:100%; height:auto; }
  .informe .inf-txt table { border-collapse:collapse; font-size:var(--t-s); margin:12px 0; }
  .informe .inf-txt th, .informe .inf-txt td { border-bottom:1px solid var(--linea); padding:4px 10px; text-align:left; }
  .informe .inf-txt blockquote { margin:12px 0; padding:2px 16px; border-left:3px solid var(--principal-1); color:var(--texto-2); }
  .informe .inf-graf { margin:18px 0 2px; }
  .informe .inf-serie { font-size:var(--t-s); margin:0 0 18px; }
  .informe .inf-falta { padding:18px; margin:14px 0; border:1px dashed var(--texto-3); color:var(--texto-3); font-size:var(--t-s); }
  .informe .inf-pdf { font-weight:600; }
  .inf-tags span, .inf-tag { display:inline-block; font-size:var(--t-xs); color:var(--texto-2); border:1px solid var(--linea);
    border-radius:2px; padding:0 6px; margin-right:4px; }
</style>"""


def texto_y_graficos(html_txt: str) -> str:
    """El texto del informe va sin traducir (data-no-i18n: lo escribió una persona en su idioma); los gráficos, entre
    los tramos de texto, sí se traducen (la interfaz del gráfico)."""
    partes = re.split(r"(<!--GRAF\d+-->)", html_txt)
    return "".join(p if p.startswith("<!--GRAF") else (f'<div class="inf-txt" data-no-i18n>{p}</div>' if p.strip() else "")
                   for p in partes)


def cuerpo_informe(inf: Informe, html_txt: str, raiz: str) -> str:
    r_es, r_en = _rotulo(inf.seccion)
    pdf = (f'<a class="inf-pdf" href="{escape(inf.pdf)}" download{i18n.attr_en("Download PDF")}>Descargar PDF</a>'
           if inf.pdf else "")
    par = ""
    if inf.par is not None:
        txt = "Read in English →" if inf.par.idioma == "en" else "Leer en español →"
        par = f'<a href="{raiz}{inf.par.ruta}" data-no-i18n>{txt}</a>'
    tags = "".join(f'<span>{escape(t)}</span>' for t in inf.tags)
    return (CSS + f'<article class="inf-art" lang="{inf.idioma}">'
            f'<div class="inf-kick"><span data-en="Reports">Informes</span> · '
            f'<span data-en="{escape(r_en)}">{escape(r_es)}</span></div>'
            f'<h1 class="inf-tit" data-no-i18n>{escape(inf.titulo)}</h1>'
            f'<p class="inf-res" data-no-i18n>{escape(inf.resumen)}</p>'
            f'<div class="inf-dat"><span data-en="{escape(fecha_en(inf.fecha))}">{fecha_es(inf.fecha)}</span>'
            f'<span data-no-i18n>{escape(inf.autor)}</span>{f"<span class=inf-tags data-no-i18n>{tags}</span>" if tags else ""}'
            f'{pdf}{par}{compartir(inf)}</div>'
            + texto_y_graficos(html_txt) +
            f'<div class="inf-dat" style="border:0;border-top:1px solid var(--linea);padding-top:12px">{pdf}{compartir(inf)}</div>'
            '</article>')


def head_idioma(inf: Informe, raiz: str) -> str:
    """Si existe la versión en el otro idioma: hreflang y, con el botón ES/EN, salto a esa versión."""
    if inf.par is None:
        return ""
    url_par = sitio.URL_SITIO + inf.par.ruta
    destino = raiz + inf.par.ruta + ("?lang=en" if inf.par.idioma == "en" else "")
    return (f'\n<link rel="alternate" hreflang="{inf.par.idioma}" href="{escape(url_par)}">'
            f'<script>if(window.LANG&&window.LANG!=="{inf.idioma}")location.replace("{destino}");</script>')


def generar_informe(inf: Informe, temas_nav=None, docs: Path = DOCS) -> list[str]:
    """Escribe docs/informes/<sección>/<slug>/index.html (+ sus archivos). Devuelve los gráficos que no existen."""
    import dashboard
    raiz = "../../../"
    html_txt, graficos = a_html(inf.texto)
    salida = docs / inf.ruta
    salida.mkdir(parents=True, exist_ok=True)
    for r in archivos_locales(html_txt, inf):
        (salida / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(inf.archivo.parent / r, salida / r)
    r_es, _ = _rotulo(inf.seccion)
    miga = (f'<a href="{raiz}">{sitio.NAV_HOME}</a> › <a href="{raiz}informes/" data-en="Reports">Informes</a> › '
            f'<a href="{raiz}informes/{inf.seccion}/">{escape(r_es)}</a>')
    imagen = (inf.imagen if inf.imagen and inf.imagen.startswith("http") else
              (inf.ruta + inf.imagen if inf.imagen else None))
    return dashboard.escribir_informe(
        f"{inf.ruta}index.html", cuerpo_informe(inf, html_txt, raiz), graficos, titulo=inf.titulo,
        meta_desc=inf.resumen, miga=miga, nav_activo=f"informes/{inf.seccion}", temas_nav=temas_nav, raiz=raiz,
        og_imagen=imagen, head_extra=head_idioma(inf, raiz)
        + f'\n<meta property="article:published_time" content="{inf.fecha.isoformat()}">')


def _item(inf: Informe, pref: str) -> str:
    tags = "".join(f'<span class="inf-tag">{escape(t)}</span>' for t in inf.tags)
    en = ' <span class="inf-tag">EN</span>' if inf.idioma == "en" else ""
    par = f' data-par="{inf.par.idioma}"' if inf.par is not None else ""
    return (f'<li class="inf-item" data-idioma="{inf.idioma}"{par}>'
            f'<div class="inf-f" data-en="{escape(fecha_en(inf.fecha))}">{fecha_es(inf.fecha)}</div>'
            f'<a class="inf-t" href="{pref}{inf.slug}/" data-no-i18n>{escape(inf.titulo)}</a>{en}'
            f'<p class="inf-r" data-no-i18n>{escape(inf.resumen)}</p>{f"<div data-no-i18n>{tags}</div>" if tags else ""}</li>')


CSS_INDICE = """
  .inf-lista { list-style:none; padding:0; margin:10px 0 0; max-width:820px; }
  .inf-item { padding:14px 0; border-bottom:1px solid var(--linea); }
  .inf-f { font-size:var(--t-xs); color:var(--texto-3); text-transform:uppercase; letter-spacing:.06em; }
  .inf-t { font-size:var(--t-l); font-weight:700; color:var(--texto); }
  .inf-r { margin:4px 0 6px; color:var(--texto-2); font-size:var(--t-m); }
  .inf-tag { display:inline-block; font-size:var(--t-xs); color:var(--texto-2); border:1px solid var(--linea);
    border-radius:2px; padding:0 6px; margin-right:4px; }
  .inf-sec { margin-top:26px; }
"""
# Si un informe tiene su versión en el otro idioma, el índice muestra sólo la del idioma elegido.
JS_INDICE = ("document.querySelectorAll('.inf-item[data-par]').forEach(function(li){"
             "if(li.dataset.idioma!==(window.LANG||'es'))li.hidden=true;});")


def generar_indices(informes: list[Informe], temas_nav=None, docs: Path = DOCS, ahora_txt: str = "") -> list[Path]:
    """docs/informes/ (todas las secciones) y docs/informes/<sección>/ (sólo las que tienen informes)."""
    escritos = []
    secs = menu(informes)
    general = ""
    for c, r, e in secs:
        lista = [i for i in informes if i.seccion == c]
        items = "".join(_item(i, f"{c}/") for i in lista)
        general += (f'<h2 class="inf-sec"><a href="{c}/" data-en="{escape(e)}">{escape(r)}</a></h2>'
                    f'<ul class="inf-lista">{items}</ul>')
        cuerpo = (f'<div class="miga"><a href="../../">{sitio.NAV_HOME}</a> › <a href="../" data-en="Reports">Informes</a></div>'
                  f'<h2 data-en="Reports: {escape(e)}">Informes: {escape(r)}</h2>'
                  f'<ul class="inf-lista">{"".join(_item(i, "") for i in lista)}</ul>')
        ruta = docs / "informes" / c / "index.html"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(sitio.pagina(f"Informes: {r} · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO,
                                     f"Actualizado {escape(ahora_txt)}" if ahora_txt else "",
                                     sitio.nav_sitio("../../", f"informes/{c}", temas_nav), cuerpo, css=CSS_INDICE,
                                     js=JS_INDICE, pie=sitio.pie_sitio("../../"), inicio="../../",
                                     ruta=f"informes/{c}/", descripcion=f"Informes de {r.lower()} de {sitio.NOMBRE_SITIO}."),
                        encoding="utf-8")
        escritos.append(ruta)
    if secs:
        ruta = docs / "informes" / "index.html"
        cuerpo = (f'<div class="miga"><a href="../">{sitio.NAV_HOME}</a></div><h2 data-en="Reports">Informes</h2>' + general)
        ruta.write_text(sitio.pagina(f"Informes · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO,
                                     f"Actualizado {escape(ahora_txt)}" if ahora_txt else "",
                                     sitio.nav_sitio("../", "informes", temas_nav), cuerpo, css=CSS_INDICE, js=JS_INDICE,
                                     pie=sitio.pie_sitio("../"), inicio="../", ruta="informes/",
                                     descripcion=f"Informes de coyuntura y financieros de {sitio.NOMBRE_SITIO}."),
                        encoding="utf-8")
        escritos.append(ruta)
    return escritos


def limpiar(informes: list[Informe], docs: Path = DOCS) -> None:
    """Borra de docs/informes/ lo que ya no se publica (informe borrado, vuelto a borrador o renombrado)."""
    base = docs / "informes"
    if not base.is_dir():
        return
    vigentes = {i.ruta.rstrip("/") for i in informes}
    secs = {c for c, _, _ in menu(informes)}
    for sec in base.iterdir():
        if not sec.is_dir():
            continue
        if sec.name not in secs:
            shutil.rmtree(sec)
            continue
        for d in sec.iterdir():
            if d.is_dir() and f"informes/{sec.name}/{d.name}" not in vigentes:
                shutil.rmtree(d)
    if not informes:
        shutil.rmtree(base)


def generar(informes: list[Informe], temas_nav=None, docs: Path = DOCS, ahora_txt: str = "") -> None:
    limpiar(informes, docs)
    for inf in informes:
        try:
            faltan = generar_informe(inf, temas_nav, docs)
            for s in faltan:
                print(f"::warning title=Informes::{inf.seccion}/{inf.archivo.name}: no existe la serie '{s}' "
                      "(gráfico no disponible)")
        except Exception as e:
            print(f"::warning title=Informes::{inf.seccion}/{inf.archivo.name} no se pudo generar: {type(e).__name__}: {e}")
    generar_indices(informes, temas_nav, docs, ahora_txt)


# ------------------------------------------------------------------------------------------- sitemap
def sitemap(docs: Path = DOCS, informes: list[Informe] | None = None) -> str:
    """sitemap.xml de todo el sitio: cada index.html que no es una redirección. lastmod sólo en los informes."""
    fechas = {i.ruta: i.fecha.isoformat() for i in (informes or [])}
    urls = []
    for p in sorted(docs.rglob("index.html")):
        rel = p.parent.relative_to(docs).as_posix()
        ruta = "" if rel == "." else rel + "/"
        try:
            ini = p.read_text(encoding="utf-8", errors="ignore")[:1500]
        except OSError:
            continue
        if 'http-equiv="refresh"' in ini:
            continue
        lm = f"<lastmod>{fechas[ruta]}</lastmod>" if ruta in fechas else ""
        urls.append(f"<url><loc>{escape(sitio.URL_SITIO + ruta)}</loc>{lm}</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(urls) + "\n</urlset>\n")


def escribir_sitemap(docs: Path = DOCS, informes: list[Informe] | None = None) -> None:
    (docs / "sitemap.xml").write_text(sitemap(docs, informes), encoding="utf-8")
    (docs / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {sitio.URL_SITIO}sitemap.xml\n", encoding="utf-8")
