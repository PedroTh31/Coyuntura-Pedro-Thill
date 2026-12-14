"""
enviar_mail.py  ·  Arma y envía por Gmail un resumen diario (lun-vie):
  - indicadores clave con su variación de la semana
  - titulares económicos más relevantes (RSS público, gratis)

Necesita 3 variables de entorno (se cargan desde GitHub Secrets):
  GMAIL_USER           -> tu dirección de Gmail
  GMAIL_APP_PASSWORD   -> "contraseña de aplicación" de Google (no la común)
  MAIL_TO              -> a quién más enviar, en copia oculta (opcional; "Para" es siempre GMAIL_USER)
"""
import os
import re
import ssl
import sys
import json
import smtplib
import imaplib
import email as email_lib
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
import unicodedata
from difflib import SequenceMatcher
from html import escape
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlparse
import pandas as pd
import requests
import yaml

import mail_agenda
import sitio
from tema import TEMA

RAIZ = Path(__file__).resolve().parent
CSV = RAIZ / "data" / "series_largo.csv"
CONFIG = RAIZ / "indicadores.yaml"
DASHBOARD_URL = "https://radareconomico.com.ar/"   # = sitio.URL_SITIO (dominio propio desde el 14/12/2026)
DOMINIO_VISIBLE = "radAReconomico.com.ar"   # = sitio.DOMINIO_VISIBLE
ZONA_AR = ZoneInfo("America/Argentina/Buenos_Aires")

# Indicadores clave del mail (ronda post-Twitter, Bloque 10c, decisión de Pedro del 08/12/2026): máx. 8 filas, variación
# contra el dato anterior (la rueda anterior en las diarias, el mes anterior en la inflación). (serie del histórico,
# rótulo, sentido: +1 = subir mejora (verde), -1 = subir empeora (bordó), variación: pct | pp | pb). Una serie con
# `aviso`/`ocultar_variacion` en el yaml va "en revisión", sin variación.
# Bloque 10d.3 post-Twitter: filas agrupadas. (serie, rótulo, sentido, tipo de variación, contra qué compara):
# sentido 1 = subir mejora, -1 = subir empeora, 0 = sin juicio (gris); "anterior" = el dato anterior, "ia" = el mismo
# mes del año anterior (EMAE: la serie original no se compara contra el mes previo, es estacional).
GRUPOS_MAIL = [
    ("Dólar", [
        ("Dólar oficial", "Dólar oficial", -1, "pct", "anterior"),
        ("Dólar blue", "Dólar blue", -1, "pct", "anterior"),
        ("Dólar CCL", "Dólar CCL", -1, "pct", "anterior"),
        ("Brecha cambiaria (CCL/oficial)", "Brecha CCL/oficial", -1, "pp", "anterior"),
        ("Reservas internacionales (BCRA)", "Reservas BCRA", 1, "pct", "anterior")]),
    ("Tasas y riesgo", [
        ("Tasa TAMAR (total bancos)", "TAMAR", 0, "pp", "anterior"),
        ("Riesgo país (EMBI)", "Riesgo país", -1, "pb", "anterior"),
        ("S&P MERVAL", "S&P Merval", 1, "pct", "anterior")]),
    ("Actividad y precios", [
        ("Inflación mensual (IPC)", "Inflación mensual", -1, "pp", "anterior"),
        ("EMAE (actividad económica)", "Actividad (EMAE)", 1, "pct", "ia")]),
]
INDICADORES_MAIL = [(n, r, s, t) for _, filas in GRUPOS_MAIL for n, r, s, t, _c in filas]
COMPARAR_MAIL = {n: c for _, filas in GRUPOS_MAIL for n, _r, _s, _t, c in filas}
GRUPO_DE = {n: g for g, filas in GRUPOS_MAIL for n, *_ in filas}
MENSUALES_MAIL = {"Inflación mensual (IPC)", "EMAE (actividad económica)"}
VERDE = "#2F7A5C"   # sólo el mail: "mejora" en Indicadores clave (el sitio no juzga, D3)
URL_AGENDA = "calendario/"

# feeds de medios argentinos que SÍ traen bajada (verificados con feedparser antes de sumarlos;
# si alguno cambia su URL más adelante, se ignora sin romper -- ver _recolectar)
FEEDS_MEDIOS = [
    "https://www.pagina12.com.ar/rss/secciones/economia/notas",
    "https://www.ambito.com/rss/economia.xml",
    "https://www.cronista.com/files/rss/economia.xml",
    "https://www.iprofesional.com/rss/economia.xml",
    "https://www.perfil.com/feed/economia",
    "https://www.infobae.com/arc/outboundfeeds/rss/category/economia/",
    "https://www.lanacion.com.ar/arc/outboundfeeds/rss/category/economia/",
    "https://www.clarin.com/rss/economia/",
    "https://www.bloomberglinea.com/arc/outboundfeeds/rss/category/economia/?outputType=xml",
]

# feeds internacionales: la sección editorial NO alcanza como filtro por sí sola (verificado
# con el primer mail real: hasta BBC Business/The Economist traen notas de consumo/lifestyle
# sin relación con macro/geopolítica, ej. "Ironing board seats to be replaced on Thameslink") --
# todas, sin excepción, pasan por el filtro de evaluar_intl (internacional Y económica).
# Bloque 10c post-Twitter (decisión de Pedro del 08/12/2026): SÓLO feeds en español (sin traducir nada ni mandar texto
# a un servicio externo). Verificados el 08/12/2026 (responden y traen economía); los de inglés (FT, Economist, BBC
# Business, Foreign Policy, Foreign Affairs, Project Syndicate) se sacaron.
FEEDS_INTERNACIONAL = [
    "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/economia/portada",
    "https://rss.dw.com/xml/rss-sp-eco",
    "https://www.france24.com/es/econom%C3%ADa/rss",
    "https://e00-expansion.uecdn.es/rss/mercados.xml",
    "https://es.investing.com/rss/news_14.rss",
    "http://feeds.bbci.co.uk/mundo/rss.xml",
]
# Nombre del medio en el mail (la mayoría de los feeds no trae `source`).
NOMBRE_MEDIO = {
    "www.pagina12.com.ar": "Página/12", "www.ambito.com": "Ámbito", "www.cronista.com": "El Cronista",
    "www.iprofesional.com": "iProfesional", "www.perfil.com": "Perfil", "www.infobae.com": "Infobae",
    "www.lanacion.com.ar": "La Nación", "www.clarin.com": "Clarín", "www.bloomberglinea.com": "Bloomberg Línea",
    "feeds.elpais.com": "El País", "rss.dw.com": "DW", "www.france24.com": "France 24",
    "e00-expansion.uecdn.es": "Expansión", "es.investing.com": "Investing.com", "feeds.bbci.co.uk": "BBC Mundo",
}

# si el título/copete contiene alguna de estas, se considera internacional/geopolítico:
# (a) saca una nota Argentina del bloque argentino si igual menciona esto, y
# (b) es el filtro de relevancia obligatorio para TODAS las fuentes internacionales de arriba
KW_INTERNACIONAL = ["trump", "china", "ee.uu", "eeuu", "estados unidos", "wall street",
    "reserva federal", " fed ", "europa", "alemania", "japón", "brasil", "lula",
    "nvidia", "apple", "petróleo brent", "unión europea", "rusia", "israel", "bitcoin",
    "otan", "sanciones", "guerra comercial", "geopolític", "conflicto", "cumbre",
    "aranceles"]

# palabras que, si aparecen en título o bajada de una nota ARGENTINA, confirman que es
# noticia económica real: filtro POSITIVO (además del negativo de KW_EXCLUIR_TIPS más abajo)
# -- un feriado o un calendario de pagos de ANSES no matchea ningún patrón "tips", pero
# tampoco es economía, así que el filtro negativo solo nunca alcanza para excluirlo
KW_ECONOMICO_AR = [
    "inflación", "dólar", "bcra", "banco central", "riesgo país", "pbi",
    "producto bruto", "actividad económica", "emae", "reservas", "deuda", "fmi",
    "superávit", "déficit", "tasa de interés", "tasas de interés", "desempleo",
    "pobreza", "canasta básica", "comercio exterior", "exportaciones",
    "importaciones", "balanza comercial", "merval", "bolsa", "acciones", "bonos",
    "salario", "paritaria", "recesión", "tarifa", "impuesto", "recaudación",
    "fiscal", "presupuesto", "milei",
]
# "inversión", "consumo", "industria", "producción" se sacaron de la lista de arriba
# (Ronda 2 del mail): son demasiado genéricos -- aparecen tal cual en notas de
# management/franquicias sin nada de macro (ej. "Radiografía de un negocio"), dejaban
# pasar contenido fuera de tema aunque el resto del filtro funcionara bien.

# Además del tema económico, una nota ARGENTINA tiene que mencionar Argentina en algún
# lado (Ronda 2): "deuda" o "desempleo" solos no alcanzan si la nota es sobre Colombia,
# México, etc. -- caso real que se coló: "Deuda de las EPS en Colombia llegó a...".
# "Milei"/"Caputo" ya están acá, pero sólo cuentan junto con un match de
# KW_ECONOMICO_AR (las dos listas se exigen en conjunto, ver _es_economico_ar).
KW_ARGENTINA_CONTEXTO = [
    "argentina", "argentino", "argentina", "bcra", "banco central", "indec",
    "ministerio de economía", "peso argentino", "gobierno nacional", "milei", "caputo",
    "buenos aires", "córdoba", "santa fe", "mendoza", "tucumán", "salta",
    "entre ríos", "chaco", "corrientes", "misiones", "san juan", "jujuy",
    "río negro", "neuquén", "formosa", "chubut", "san luis", "catamarca",
    "la rioja", "santa cruz", "santiago del estero", "la pampa", "tierra del fuego",
]

# "banco central" es contexto argentino DÉBIL (Bloque 3 de PROMPT_mail_v3.md): sólo cuenta si
# la nota no menciona otro país de esta lista. Caso real (2026-11-05): notas sobre el Banco
# Central de Paraguay (Ueno Bank) y Banxico entraban al bloque Argentina porque "banco
# central" cumplía a la vez el filtro económico y el de contexto. No se borra de
# KW_ARGENTINA_CONTEXTO: muchas notas argentinas dicen sólo "el Banco Central" (ej. "Tras dos
# días sin sumar divisas, el Banco Central volvió a comprar dólares"). Lista de Pedro; se
# compara SIN tildes (para que "mexic" reconozca "México"). Se aplica SOLO en evaluar_ar: el
# filtro internacional no la usa, una nota sobre estos países puede seguir en Internacional.
# Tests: tests/test_noticias.py.
KW_OTRO_PAIS_BANCO_CENTRAL = ["paragua", "urugua", "chile", "brasil", "bolivia", "mexic", "banxico"]

# notas tipo "consejo/listicle" o de relleno que no son noticia económica real (ej. "cómo
# pagar reservas de hotel en dólares", "Dólar EN VIVO minuto a minuto", "qué significa esto
# para tu factura"): filtro heurístico, ajustar según lo que se cuele
KW_EXCLUIR_TIPS = [
    "la mejor forma de", "cómo pagar", "cómo ahorrar", "consejos para",
    "trucos para", "paso a paso para", "todo lo que tenés que saber para",
    "todo lo que necesitás saber para", "cuidar tu bolsillo",
    "cuánto cobra", "cuánto se cobra", "a cuánto llega", "de cuánto es",
    "a cuánto cotiza", "aumento confirmado", "en vivo", "minuto a minuto", "hora a hora",
    "cronograma de pagos", "calendario de pagos", "esquema de cobros",
    "quiénes cobran", "quiénes perciben",
    "what does this mean for", "what will this mean for", "mean for my bills",
    "mean for your",
    "denuncia periodística", "investigación periodística", "ronda de investigación",
]
_RE_LISTICLE = re.compile(r"^\d+\s+(formas?|tips?|claves?|trucos?|maneras?)\s+", re.I)
# Acrónimos cortos (ej. "CIA") con \b: si se buscaran como substring suelto ("cia")
# matchean falsos positivos adentro de palabras comunes ("diferencia", "resistencia").
# Caso real que se coló (Ronda 2): nota sobre Peter Thiel/Palantir/CIA con referencias
# a la AMIA -- investigación periodística/política, no una noticia económica.
_RE_EXCLUIR_ACRONIMOS = re.compile(r"\b(cia|amia|espionaje|inteligencia)\b", re.I)

# Ronda 2 del mail: priorizar (no excluir del todo) noticias internacionales con
# contenido económico/de mercados por sobre las puramente geopolíticas (guerra,
# elecciones, diplomacia) que no tengan ningún término de esta lista.
# Bloque 10c post-Twitter (decisión de Pedro): pasó de priorizar a ser OBLIGATORIO (sólo economía y mercados; el mail
# del 07/12 traía "Los restos de 6 indígenas devueltos por Francia..."). Se suman términos económicos generales, con
# los ejemplos reales en tests/test_noticias.py. Las de 4 letras o menos van como palabra entera ("euro" no es
# "Europa", "fed" no es "federal").
KW_ECONOMICO_INTL = [
    "fed", "reserva federal", "fomc", "tasa de interés", "tasas de interés", "tipos de interés",
    "banco central", "bce", "banco de inglaterra", "banco de japón", "pboc",
    "futuros", "bonos", "rendimientos", "wall street", "nasdaq", "s&p 500",
    "nikkei", "yuan", "yen", "euro",
    "inflación", "pib", "desempleo", "manufactura", "exportaciones",
    "econom", "mercado", "bolsa", "acciones", "deuda", "endeudamiento", "comercio", "arancel", "petróleo",
    "crecimiento", "crece", "presupuestari", "recesión", "salario", "empresa", "compañía", "fusión", "compra", "inversi", "préstamo", "dólar",
    "precio", "fiscal", "presupuesto", "impuesto", "subir los tipos", "bajar los tipos", "bitcoin",
]
_RE_ECONOMICO_INTL = re.compile("|".join(rf"\b{re.escape(k)}\b" if len(k) <= 4 else re.escape(k)
                                         for k in KW_ECONOMICO_INTL), re.I)

# Pre-lanzamiento (11/12/2026, pedido de Pedro; ejemplos reales en tests/test_noticias.py, TestFiltroPreLanzamiento).
# (a) Temas económicos GLOBALES que cuentan como internacionales aunque no nombren un país de KW_INTERNACIONAL.
KW_GLOBAL_ECON = ["bce", "fmi", "banco mundial", "ocde", "américa latina", "latinoamérica", "eurozona", "zona euro",
                  "g20", "g7", "opep", "emergentes", "ue", "argentina"]
# (b) Elecciones: entran aunque no sean economía, sólo en países relevantes para la Argentina (EE.UU., Brasil, China,
#     la UE y socios comerciales grandes).
KW_ELECCION = ["elecci", "comicios", "votación", "balotaje", "segunda vuelta", "urnas", "primarias", "candidat"]
KW_PAIS_RELEVANTE = ["ee.uu", "eeuu", "ee. uu", "estados unidos", "brasil", "china", "unión europea", "ue",
                     "parlamento europeo", "europa", "españa", "francia", "alemania", "italia", "portugal",
                     "países bajos", "polonia", "chile", "méxico", "india", "paraguay", "uruguay", "bolivia"]
# (c) Fuera, por el título: mercado local de España (los feeds internacionales son españoles) y temas que no son
#     economía (cultura, deportes, policiales, sociedad).
KW_LOCAL_ESPANA = ["ibex", "euríbor", "euribor", "cnmv", "renta 4", "hipotec"]
KW_OTROS_TEMAS = ["fútbol", "mundial femenino", "película", "taquilla", "trilogía", "novela", "escritor", "escritora",
                  "concierto", "festival de", "receta", "horóscopo", "asesin", "homicid", "femicid", "crimen",
                  "secuestr", "sobredosis", "telescopio", "prehistóric", "cáncer"]
# (d) "Cotización del día": precio de hoy de un activo o tasas banco por banco (servicio, no noticia).
_RE_COTIZACION_DIA = re.compile(r"\bhoy,? \d{1,2} de [a-záéíóú]+|\beste (lunes|martes|miércoles|jueves|viernes|sábado|domingo) "
                                r"\d{1,2} de [a-záéíóú]+", re.I)


def _re_kw(lista):
    return re.compile("|".join(rf"\b{re.escape(k)}\b" if len(k) <= 4 else re.escape(k) for k in lista), re.I)


_RE_GLOBAL_ECON, _RE_ELECCION = _re_kw(KW_GLOBAL_ECON), re.compile(r"\b(" + "|".join(map(re.escape, KW_ELECCION)) + ")", re.I)
_RE_PAIS_RELEVANTE, _RE_LOCAL_ESPANA, _RE_OTROS_TEMAS = _re_kw(KW_PAIS_RELEVANTE), _re_kw(KW_LOCAL_ESPANA), _re_kw(KW_OTROS_TEMAS)


def _fuera_de_tema(titulo):
    """Regla que saca una nota por su título (pre-lanzamiento) o None."""
    if _RE_COTIZACION_DIA.search(titulo):
        return "cotizacion_del_dia"
    if _RE_OTROS_TEMAS.search(titulo):
        return "otro_tema"
    return None


def _limpiar(texto):
    """Saca etiquetas HTML y espacios sobrantes de una bajada, y la recorta."""
    import html as _html
    if not texto:
        return ""
    t = re.sub(r"<[^>]+>", " ", texto)
    t = _html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 220:
        t = t[:220].rsplit(" ", 1)[0] + "…"
    return t


def _motivo_tip(titulo):
    """Qué regla de 'tip/relleno' excluye el título (None si ninguna). Filtra notas tipo
    consejo/listicle/relleno, y (Ronda 2) notas de investigación política/periodística
    que no son noticia económica real aunque mencionen de pasada algún término
    económico (ej. una nota sobre la CIA y la AMIA)."""
    t = titulo.lower().strip()
    if _RE_LISTICLE.match(t):
        return "listicle"
    if t.startswith("firstft:"):
        return "firstft"  # boletín embolsado de FT, agrupa varias notas sin relación
    if _RE_EXCLUIR_ACRONIMOS.search(t):
        return "acronimos"
    if any(k in t for k in KW_EXCLUIR_TIPS):
        return "KW_EXCLUIR_TIPS"
    return None


def _es_tip(titulo):
    return _motivo_tip(titulo) is not None


def _coincidencias(lista, texto):
    t = " " + texto.lower() + " "
    return [k for k in lista if k in t]


def evaluar_ar(titulo, bajada):
    """Decide si una nota de un medio argentino entra al bloque Argentina. Devuelve
    (entra, regla, detalle): 'regla' es la que decidió (para el log de noticias y los
    tests de regresión), 'detalle' las palabras que coincidieron. Mismo orden de reglas
    que el filtro histórico: internacional (sólo título) -> tip -> tema económico (un
    feriado o un calendario de pagos no matchea 'tips', pero tampoco es economía) ->
    contexto argentino ('deuda' o 'desempleo' solos no alcanzan si la nota es de otro
    país, caso real: deuda de obras sociales en Colombia)."""
    texto = titulo + " " + bajada
    intl = _coincidencias(KW_INTERNACIONAL, titulo)
    if intl:
        return False, "KW_INTERNACIONAL", intl
    motivo = _motivo_tip(titulo) or _fuera_de_tema(titulo)
    if motivo:
        return False, motivo, None
    econ = _coincidencias(KW_ECONOMICO_AR, texto)
    if not econ:
        return False, "sin_KW_ECONOMICO_AR", None
    contexto = _coincidencias(KW_ARGENTINA_CONTEXTO, texto)
    if not contexto:
        return False, "sin_KW_ARGENTINA_CONTEXTO", {"economico": econ}
    if contexto == ["banco central"]:
        # Único contexto = "banco central" (débil): no alcanza si la nota es de otro país.
        sin_tildes = _normalizar_titulo(texto)
        otros = [p for p in KW_OTRO_PAIS_BANCO_CENTRAL if p in sin_tildes]
        if otros:
            return False, "banco_central_otro_pais", {"economico": econ, "otro_pais": otros}
    return True, "entra", {"economico": econ, "contexto": contexto}


def evaluar_intl(titulo, bajada):
    """Decide si una nota de un feed internacional pasa el filtro de relevancia (antes de
    dedup/prioridad/corte). Mismo contrato que evaluar_ar."""
    motivo = _motivo_tip(titulo) or _fuera_de_tema(titulo)
    if motivo:
        return False, motivo, None
    if _RE_LOCAL_ESPANA.search(titulo):
        return False, "local_espana", None
    texto = titulo + " " + bajada
    # Elecciones en un país relevante: entran aunque no hablen de economía (se mira el título: la bajada de una nota
    # de cultura puede nombrar a EE.UU. de pasada).
    if _RE_ELECCION.search(titulo):
        paises = [m.group(0).lower() for m in _RE_PAIS_RELEVANTE.finditer(titulo)]
        return (True, "eleccion", {"pais": paises}) if paises else (False, "eleccion_otro_pais", None)
    intl = _coincidencias(KW_INTERNACIONAL, texto) + [m.group(0).lower() for m in _RE_GLOBAL_ECON.finditer(texto)]
    if not intl:
        return False, "sin_KW_INTERNACIONAL", None
    if not _es_economico_intl(texto):
        return False, "sin_KW_ECONOMICO_INTL", {"internacional": intl}
    return True, "entra", {"internacional": intl}


def _es_economico_intl(texto):
    """¿Tiene contenido económico o de mercados? Obligatorio para entrar (Bloque 10c post-Twitter)."""
    return bool(_RE_ECONOMICO_INTL.search(texto))


def _normalizar_titulo(texto):
    """Normaliza un título para comparar similitud entre notas (Ronda 2, dedup):
    minúsculas, sin tildes, sin puntuación."""
    t = texto.lower().strip()
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _jaccard(a, b):
    """Palabras de 4 letras o más en común sobre el total (pre-lanzamiento: la misma noticia con las palabras en otro
    orden, que SequenceMatcher no ve)."""
    pa, pb = {w for w in a.split() if len(w) >= 4}, {w for w in b.split() if len(w) >= 4}
    return len(pa & pb) / len(pa | pb) if pa and pb else 0.0


def _deduplicar(items, umbral=0.6, descartes=None):
    """Colapsa notas que son la misma noticia contada por distintas fuentes (Ronda 2;
    ej. dos notas de la cotización del dólar, una con foco en Córdoba y otra en Buenos
    Aires). Compara títulos normalizados con SequenceMatcher; ante un grupo de
    duplicados se queda con el de fuente de mayor jerarquía (el orden en que aparece
    la fuente en FEEDS_MEDIOS/FEEDS_INTERNACIONAL, guardado en 'rank' por
    _recolectar) y, si empatan, con el más reciente. Preserva el orden relativo
    original de los sobrevivientes (ya viene pre-ordenado por _recolectar).
    'descartes' (lista opcional): se le agregan (descartada, ganadora) para el log."""
    normalizados = [_normalizar_titulo(x["titulo"]) for x in items]
    usados = [False] * len(items)
    resultado = []
    for i in range(len(items)):
        if usados[i]:
            continue
        grupo = [i]
        usados[i] = True
        for j in range(i + 1, len(items)):
            if usados[j]:
                continue
            if (SequenceMatcher(None, normalizados[i], normalizados[j]).ratio() > umbral
                    or _jaccard(normalizados[i], normalizados[j]) >= 0.5):
                grupo.append(j)
                usados[j] = True
        if len(grupo) == 1:
            resultado.append(items[i])
        else:
            ganador = min(grupo, key=lambda k: (items[k].get("rank", 0), -items[k]["pub"].timestamp()))
            resultado.append(items[ganador])
            if descartes is not None:
                descartes.extend((items[k], items[ganador]) for k in grupo if k != ganador)
    return resultado


def _limite(es_argentina):
    """Ventana de tiempo por categoría: Argentina 1-2 días (lunes cubre el fin de
    semana), internacional hasta 7 días (menos volumen de fuentes, más colchón)."""
    hoy_ar = datetime.now(ZONA_AR)
    if es_argentina:
        dias = 3 if hoy_ar.weekday() == 0 else 1   # lunes=0
    else:
        dias = 7
    return hoy_ar.replace(tzinfo=None) - timedelta(days=dias)


def _recolectar(feeds, es_argentina):
    """Junta notas de una lista de feeds RSS directos, con bajada y fecha. 'rank' guarda
    la posición del feed en la lista (jerarquía de fuente, usada por _deduplicar)."""
    import feedparser
    limite = _limite(es_argentina)
    vistos, items = set(), []

    def procesar(feed, rank):
        for e in getattr(feed, "entries", []):
            t = getattr(e, "title", "").strip()
            if not t or t in vistos:
                continue
            try:
                pub = datetime(*e.published_parsed[:6])
            except Exception:
                pub = datetime.now(ZONA_AR).replace(tzinfo=None)
            if pub < limite:
                continue
            bajada = _limpiar(getattr(e, "summary", "") or getattr(e, "description", ""))
            if bajada.lower().startswith(t.lower()[:25]) or len(bajada) < 40:
                bajada = ""
            fuente = ""
            src = getattr(e, "source", None)
            if src is not None:
                fuente = getattr(src, "title", "") or (src.get("title", "") if isinstance(src, dict) else "")
            vistos.add(t)
            items.append(dict(titulo=t, link=getattr(e, "link", "#"),
                              fuente=fuente, bajada=bajada, pub=pub, rank=rank,
                              feed=urlparse(feeds[rank]).netloc))

    for rank, url in enumerate(feeds):
        try:
            # feedparser.parse(url) no tiene timeout: se baja con requests y se parsea el contenido
            r = requests.get(url, headers={"User-Agent": "coyuntura-tracker/1.0 (uso academico)"}, timeout=20)
            procesar(feedparser.parse(r.content), rank)
        except Exception:
            continue

    items.sort(key=lambda x: (x["bajada"] == "", -x["pub"].timestamp()))
    return items


MAX_POR_MEDIO = 2   # pre-lanzamiento (12/12/2026, decisión de Pedro): el mail traía 5 notas de un mismo evento de un medio


def _elegir(items, n, maximo=MAX_POR_MEDIO):
    """Las primeras n notas (ya ordenadas) con a lo sumo `maximo` por medio: (elegidas, [(nota, regla) descartadas])."""
    elegidas, fuera, por_medio = [], [], {}
    for x in items:
        medio = x.get("feed", "")
        if len(elegidas) >= n:
            fuera.append((x, f"corte_top_{n}"))
        elif por_medio.get(medio, 0) >= maximo:
            fuera.append((x, "tope_por_medio"))
        else:
            elegidas.append(x)
            por_medio[medio] = por_medio.get(medio, 0) + 1
    return elegidas, fuera


def obtener_noticias(n_ar=6, n_intl=6, registro=None):
    """Devuelve (argentinas, internacionales): n_ar y n_intl (pre-lanzamiento, 11/12/2026: 6 + 6; antes 3 + 2). 'registro' (lista opcional):
    se le agrega una entrada por CADA nota evaluada con la regla que decidió (ver
    escribir_log_noticias) -- sale de las mismas decisiones que arman el mail, no de un
    cálculo paralelo."""
    try:
        import feedparser  # noqa: F401
    except Exception:
        return [], []

    def _reg(x, bloque, entro, regla, detalle=None):
        if registro is not None:
            registro.append(dict(bloque=bloque, titulo=x["titulo"], fuente=x.get("feed", ""),
                                 link=x["link"], entro=entro, regla=regla, detalle=detalle))

    arg_crudo = []
    for x in _recolectar(FEEDS_MEDIOS, es_argentina=True):
        entra, regla, detalle = evaluar_ar(x["titulo"], x["bajada"])
        if entra:
            x["_detalle"] = detalle
            arg_crudo.append(x)
        else:
            _reg(x, "ar", False, regla, detalle)
    descartes = []
    arg_crudo = _deduplicar(arg_crudo, descartes=descartes)
    for x, ganador in descartes:
        _reg(x, "ar", False, "dedup", {"duplicado_de": ganador["titulo"]})
    arg, fuera = _elegir(arg_crudo, n_ar)
    for x in arg:
        _reg(x, "ar", True, "entra", x.pop("_detalle", None))
    for x, regla in fuera:
        _reg(x, "ar", False, regla, x.pop("_detalle", None))
    titulos_arg = {x["titulo"] for x in arg}

    intl_crudo = []
    for x in _recolectar(FEEDS_INTERNACIONAL, es_argentina=False):
        if x["titulo"] in titulos_arg:
            _reg(x, "intl", False, "ya_en_AR")
            continue
        entra, regla, detalle = evaluar_intl(x["titulo"], x["bajada"])
        if entra:
            x["_detalle"] = detalle
            intl_crudo.append(x)
        else:
            _reg(x, "intl", False, regla, detalle)
    descartes = []
    intl_crudo = _deduplicar(intl_crudo, descartes=descartes)
    for x, ganador in descartes:
        _reg(x, "intl", False, "dedup", {"duplicado_de": ganador["titulo"]})
    intl, fuera = _elegir(intl_crudo, n_intl)
    for x in intl:
        _reg(x, "intl", True, "entra", x.pop("_detalle", None))
    for x, regla in fuera:
        _reg(x, "intl", False, regla, x.pop("_detalle", None))
    return arg, intl


# Bloque 3 de PROMPT_mail_v3.md: log de decisiones del filtro de noticias, una línea JSON por
# nota evaluada y por corrida. Se conservan sólo los últimos DIAS_LOG_NOTICIAS días (decisión
# de Pedro: ~370 notas/día, ~110 KB/día) para que el repo no crezca sin límite.
LOG_NOTICIAS = RAIZ / "data" / "noticias_log.jsonl"
DIAS_LOG_NOTICIAS = 14


def escribir_log_noticias(registro):
    ahora = datetime.now(ZONA_AR)
    corte = (ahora - timedelta(days=DIAS_LOG_NOTICIAS - 1)).date().isoformat()
    previas = []
    if LOG_NOTICIAS.exists():
        for linea in LOG_NOTICIAS.read_text(encoding="utf-8").splitlines():
            try:
                if json.loads(linea).get("corrida", "")[:10] >= corte:
                    previas.append(linea)
            except json.JSONDecodeError:
                continue  # una línea corrupta no tira abajo el log entero
    corrida = ahora.isoformat(timespec="seconds")
    nuevas = [json.dumps({"corrida": corrida, **r}, ensure_ascii=False) for r in registro]
    LOG_NOTICIAS.write_text("\n".join(previas + nuevas) + "\n", encoding="utf-8")
    entraron = sum(r["entro"] for r in registro)
    print(f"Log de noticias -> data/{LOG_NOTICIAS.name} ({len(registro)} notas evaluadas, "
          f"{entraron} entraron; {len(previas)} líneas previas conservadas)")


def _fmt(v):
    if v is None or pd.isna(v):
        return "s/d"
    if abs(v) >= 1000:
        return f"{v:,.0f}".replace(",", ".")
    s = f"{v:,.1f}" if abs(v) >= 10 else f"{v:,.2f}"
    return s.replace(",", "@").replace(".", ",").replace("@", ".")


MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_LARGO = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
               "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _en_revision():
    """Series con `aviso` u `ocultar_variacion` en el yaml: dato en revisión, sin variación (regla dura #4)."""
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    todos = (cfg.get("indicadores") or []) + (cfg.get("indicadores_financiera") or [])
    return {i["nombre"] for i in todos if i.get("aviso") or i.get("ocultar_variacion")}


def _fmt_var(v, tipo):
    """Variación con flecha: ▲/▼ y '=' si no se movió (menos de lo que se muestra)."""
    if tipo == "pb":
        n = round(v)
        txt = f"{abs(n):,.0f} pb".replace(",", ".")
    else:
        n = round(v, 1)
        txt = f"{abs(n):.1f}".replace(".", ",") + ("%" if tipo == "pct" else " pp")
    if n == 0:
        return "=", "= " + txt.replace("-", "")
    return ("▲" if n > 0 else "▼"), ("▲ " if n > 0 else "▼ ") + txt


def _fmt_valor(v, nombre, unidad):
    s = _fmt(v)
    if unidad.startswith("$"):
        return f"$ {s}", ""
    if "%" in unidad:
        return f"{v:.1f}".replace(".", ",") + "%", ""
    if "básicos" in unidad:
        return f"{v:,.0f}".replace(",", "."), "pb"
    if "millones de USD" in unidad:
        return s, "USD M"
    return s, ""


# Infra de lanzamiento, Bloque 3 (12/12/2026): la segunda columna de una mensual es la interanual. Inflación mensual:
# el nivel de la inflación interanual del mismo mes (lo que se lee como "i.a."), no una variación de la tasa.
IA_DE_SERIE = {"Inflación mensual (IPC)": "Inflación interanual (IPC)"}


def _variacion(ult, ant, tipo, sentido):
    """(texto, color) de ult contra ant: ▲/▼ con el color del sentido (verde mejora, bordó empeora, gris sin juicio)."""
    if ant is None or pd.isna(ant):
        return "", TEMA["texto_3"]
    d = (ult / ant - 1) * 100 if tipo == "pct" else ult - ant
    if tipo == "pct" and not ant:
        return "", TEMA["texto_3"]
    flecha, txt = _fmt_var(d, tipo)
    color = TEMA["texto_3"]
    if flecha != "=" and sentido:
        color = VERDE if (flecha == "▲") == (sentido > 0) else TEMA["negativo"]
    return txt, color


def resumen_indicadores(df):
    """Filas de "Indicadores clave" (Bloque 10c post-Twitter; dos columnas desde la infra de lanzamiento, Bloque 3):
    último dato y dos variaciones con color según el sentido de INDICADORES_MAIL (verde mejora, bordó empeora, gris sin
    cambio o en revisión). `var`: contra la rueda anterior (en una mensual, contra el dato anterior; "—" en el EMAE, que
    es la serie original con estacionalidad). `var2`: contra una semana antes (el último dato de hasta 7 días corridos
    antes); en una mensual, la interanual rotulada "i.a." (en la inflación mensual, la inflación interanual)."""
    revision = _en_revision()
    filas = []
    serie = lambda n: df[df["indicador"] == n].dropna(subset=["valor"]).sort_values("fecha")   # noqa: E731
    for nombre, rotulo, sentido, tipo in INDICADORES_MAIL:
        s = serie(nombre)
        if s.empty:
            continue
        ult = s.iloc[-1]
        f_ult = pd.Timestamp(ult["fecha"])
        unidad = str(ult.get("unidad", "") or "")
        valor, unidad_txt = _fmt_valor(ult["valor"], nombre, unidad)
        mensual = nombre in MENSUALES_MAIL
        fila = dict(nombre=nombre, rotulo=rotulo, valor=valor, unidad=unidad_txt, fecha=ult["fecha"], mensual=mensual,
                    var="", color=TEMA["texto_3"], var2="", color2=TEMA["texto_3"], grupo=GRUPO_DE.get(nombre, ""))
        if nombre in revision:
            fila["var"] = "en revisión"
            filas.append(fila)
            continue
        if COMPARAR_MAIL.get(nombre) != "ia" and len(s) >= 2:
            fila["var"], fila["color"] = _variacion(ult["valor"], s.iloc[-2]["valor"], tipo, sentido)
        if mensual:
            if nombre in IA_DE_SERIE:
                ia = serie(IA_DE_SERIE[nombre])
                ia = ia[pd.to_datetime(ia["fecha"]).dt.to_period("M") == f_ult.to_period("M")]
                if len(ia):
                    fila["var2"] = "i.a. " + f"{ia.iloc[-1]['valor']:.1f}".replace(".", ",") + "%"
            else:
                prev = s[pd.to_datetime(s["fecha"]).dt.to_period("M") == (f_ult - pd.DateOffset(years=1)).to_period("M")]
                if len(prev):
                    txt, fila["color2"] = _variacion(ult["valor"], prev.iloc[-1]["valor"], tipo, sentido)
                    fila["var2"] = f"{txt} i.a." if txt else ""
        else:
            prev = s[pd.to_datetime(s["fecha"]) <= f_ult - pd.Timedelta(days=7)]
            if len(prev):
                fila["var2"], fila["color2"] = _variacion(ult["valor"], prev.iloc[-1]["valor"], tipo, sentido)
        filas.append(fila)
    return filas


def _referencia(indicadores):
    """Rueda de referencia del mail: la fecha que tienen MÁS filas diarias de la tabla (empate: la más nueva). Sale de los
    datos usados, no del calendario: el 11/12/2026 el encabezado decía "cierre del jueves 10/12" porque el S&P Merval
    traía el 10/12 y todo lo demás era del 09/12. Las filas con otra fecha la muestran al lado."""
    fechas = [pd.Timestamp(f["fecha"]) for f in indicadores if not f.get("mensual")]
    if not fechas:
        return None
    cuenta = pd.Series(fechas).value_counts()
    return max(cuenta[cuenta == cuenta.max()].index)


def _html_indicadores(indicadores):
    """Tabla de "Indicadores clave": rótulo · valor · vs. rueda anterior · vs. 1 semana (infra de lanzamiento, Bloque 3).
    Pensada para 320 px de ancho: las variaciones van en 13 px, sin decimales de más, y el rótulo es lo que se parte."""
    if not indicadores:
        return ""
    ref = _referencia(indicadores)
    b = f"border-top:1px solid {TEMA['principal_contexto']}"
    cab = f"font-size:11px;font-weight:600;color:{TEMA['texto_3']};text-align:right;padding:0 0 3px 6px;line-height:1.2"
    filas = (f'<tr><td></td><td></td><td style="{cab};width:62px">vs. rueda<br>anterior</td>'
             f'<td style="{cab};width:62px">vs. 1<br>semana</td></tr>')
    grupo = None
    var = lambda t, c: (f'<td style="padding:6px 0 6px 4px;{b};text-align:right;font-size:12px;font-weight:600;color:{c};'   # noqa: E731
                        f'white-space:nowrap;font-variant-numeric:tabular-nums">{escape(t) or "—"}</td>')
    for f in indicadores:
        if f.get("grupo") and f["grupo"] != grupo:   # Bloque 10d.3: subtítulo de grupo
            grupo = f["grupo"]
            filas += (f'<tr><td colspan="4" style="padding:12px 0 3px;font-size:11px;font-weight:700;letter-spacing:.05em;'
                      f'text-transform:uppercase;color:{TEMA["texto_3"]}">{escape(grupo)}</td></tr>')
        fecha = pd.Timestamp(f["fecha"])
        nota = (MESES[fecha.month - 1] if f.get("mensual") else
                (fecha.strftime("%d/%m") if ref is not None and fecha != ref else ""))
        nota = f'<span style="color:{TEMA["texto_3"]};font-size:11px"> · {nota}</span>' if nota else ""
        unidad = (f'<br><span style="font-weight:400;color:{TEMA["texto_3"]};font-size:11px">{escape(f["unidad"])}</span>'
                  if f["unidad"] else "")
        filas += (f'<tr><td style="padding:6px 0;{b};font-size:14px">{escape(f["rotulo"])}{nota}</td>'
                  f'<td style="padding:6px 0 6px 6px;{b};text-align:right;font-size:15px;font-weight:700;white-space:nowrap;line-height:1.2;'
                  f'font-variant-numeric:tabular-nums">{escape(f["valor"])}{unidad}</td>'
                  + var(f.get("var", ""), f.get("color", TEMA["texto_3"]))
                  + var(f.get("var2", ""), f.get("color2", TEMA["texto_3"])) + "</tr>")
    rueda = f" del {ref:%d/%m}" if ref is not None else ""
    return (_h3("Indicadores clave") + _tabla_mail(filas) +
            f'<div style="font-size:11px;color:{TEMA["texto_3"]};margin-top:5px">Verde: mejora · bordó: empeora · '
            f'gris: sin cambio o en revisión. En las mensuales, la primera columna es contra el mes anterior y la '
            f'segunda, interanual (i.a.). Al lado del nombre, la fecha del dato si no es la rueda{rueda}.</div>')


def _h3(texto, sub=""):
    sub = (f'<span style="font-weight:400;color:{TEMA["texto_3"]};font-size:12px;text-transform:none;'
           f'letter-spacing:0"> · {escape(sub)}</span>') if sub else ""
    return (f'<div style="margin:26px 0 6px;font-size:12px;font-weight:700;letter-spacing:.06em;'
            f'text-transform:uppercase;color:{TEMA["principal_1"]}">{escape(texto)}{sub}</div>')


def _tabla_mail(filas):
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;'
            f'font-family:{TEMA["fuente"]};color:{TEMA["texto"]}">{filas}</table>')


def _render_noticias(lista):
    if not lista:
        return f'<p style="color:{TEMA["texto_3"]};font-size:13px;margin:4px 0">Sin novedades hoy.</p>'
    filas = ""
    for x in lista:
        medio = x.get("fuente") or NOMBRE_MEDIO.get(x.get("feed", ""), x.get("feed", ""))
        medio = f'<span style="color:{TEMA["texto_3"]};font-size:12px"> · {escape(medio)}</span>' if medio else ""
        filas += (f'<tr><td style="padding:7px 0;border-top:1px solid {TEMA["principal_contexto"]};font-size:14px;'
                  f'line-height:1.35"><a href="{escape(x["link"])}" style="color:{TEMA["texto"]};text-decoration:none">'
                  f'{escape(x["titulo"])}</a>{medio}</td></tr>')
    return _tabla_mail(filas)


def _fecha_larga(d):
    return f"{DIAS[d.weekday()].capitalize()} {d.day} de {MESES_LARGO[d.month - 1]} de {d.year}"


def armar_html(indicadores, argentinas, internacionales, datos_al_envio=False, agenda=None, baja=None):
    """Mail diario, rediseño del Bloque 10c post-Twitter (aprobado por Pedro el 08/12/2026): cabecera con la fecha y el
    contexto (rueda de referencia, feriado), Indicadores clave, Dato nuevo (una línea, sólo si hay), Agenda (hoy y esta
    semana, máx. 5), noticias (3 + 2), botón al sitio y pie con la baja (`baja` = dirección a la que se responde)."""
    hoy = datetime.now(ZONA_AR)
    ref = _referencia(indicadores)
    contexto = [_fecha_larga(hoy)]
    if ref is not None:
        contexto.append(f"cierre del {DIAS[ref.weekday()]} {ref:%d/%m}")
    lineas = ""
    if agenda is not None:
        lineas += mail_agenda.html_feriado(agenda)
    # Bloque 1.2: si el pipeline no dejó datos frescos y el mail corrió run.py por su cuenta, se avisa con una línea.
    if datos_al_envio:
        lineas += (f'<p style="color:{TEMA["texto_3"]};font-size:12px;margin:8px 0 0">Datos actualizados al momento '
                   'del envío.</p>')
    if agenda is None:
        dato_nuevo = calendario = ""
    else:
        dato_nuevo = mail_agenda.html_apertura(agenda, DASHBOARD_URL)
        calendario = mail_agenda.html_calendario(agenda, DASHBOARD_URL + URL_AGENDA)
    if sitio.URL_BAJA:   # Bloque 4: el formulario de baja de Google
        pie_baja = (f'Recibís este mail porque te suscribiste a radAR. <a href="{escape(sitio.URL_BAJA)}" '
                    f'style="color:{TEMA["texto_3"]}">Darte de baja</a> (o respondé este mail con la palabra BAJA).')
    elif baja:
        pie_baja = (f'Recibís este mail porque te suscribiste a radAR. <a href="mailto:{escape(baja)}?subject={ASUNTO_BAJA}" '
                    f'style="color:{TEMA["texto_3"]}">Darme de baja</a> (abre un mail con el asunto {ASUNTO_BAJA}: '
                    'mandalo y salís de la lista desde el próximo envío).')
    else:
        pie_baja = f"Recibís este mail porque te suscribiste a radAR. Para darte de baja, respondé este mail con el asunto {ASUNTO_BAJA}."
    serif = "Georgia,'Times New Roman',serif"
    return f"""<div style="background:#F3F5F8;padding:0"><div style="max-width:600px;margin:0 auto;background:#fff;font-family:{TEMA['fuente']};color:{TEMA['texto']}">
 <div style="background:{TEMA['principal_1']};color:#fff;padding:18px 24px 16px">
  <div style="font-family:{serif};font-size:24px;font-weight:700">rad<span style="color:{TEMA['principal_contexto']}">AR</span></div>
  <div style="font-size:13px;color:{TEMA['principal_contexto']};margin-top:3px">{escape(" · ".join(contexto))}</div>
 </div>
 <div style="padding:2px 24px 22px">{lineas}
  {_html_indicadores(indicadores)}
  {dato_nuevo}
  {calendario}
  {_h3("Noticias de Argentina")}
  {_render_noticias(argentinas)}
  {_h3("Noticias internacionales")}
  {_render_noticias(internacionales)}
  <div style="margin-top:26px;text-align:center"><a href="{DASHBOARD_URL}" style="display:inline-block;background:{TEMA['principal_1']};color:#fff;padding:11px 20px;border-radius:4px;text-decoration:none;font-size:14px">Ver el radAR completo →</a><div style="margin-top:8px;font-size:13px"><a href="{DASHBOARD_URL}" style="color:{TEMA['texto_3']};text-decoration:none">{DOMINIO_VISIBLE}</a></div></div>
 </div>
 <div style="background:{TEMA['franja_fondo']};padding:14px 24px;font-size:11px;color:{TEMA['texto_3']};line-height:1.5">
  Fuentes: INDEC, BCRA, BYMA, ArgentinaDatos y los medios citados. Generado automáticamente.<br>{pie_baja}
 </div>
</div></div>"""


_RE_MAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def _fecha_iso(x) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=ZONA_AR)


def suscriptores(get=requests.get) -> dict[str, datetime | None]:
    """Suscriptores del Google Form (Bloque 4 post-Twitter; infra de lanzamiento, Bloque 1): {mail: fecha del alta}.
    Los da la aplicación web de la hoja (docs_internos/suscriptores.gs) con SUSCRIPTORES_URL y SUSCRIPTORES_TOKEN; la
    fecha (clave "altas" de la respuesta) sirve para que una baja vieja no tape una suscripción nueva. Sin los secrets,
    o si falla, {} con un warning (el mail sale igual a MAIL_TO). Nunca imprime direcciones ni la URL (lleva el token)."""
    url, token = os.environ.get("SUSCRIPTORES_URL"), os.environ.get("SUSCRIPTORES_TOKEN")
    if not url or not token:
        return {}
    try:
        r = get(url, params={"token": token}, timeout=30)
        r.raise_for_status()
        datos = r.json()
        if "emails" not in datos:
            raise ValueError(datos.get("error", "respuesta sin 'emails'"))
        altas = datos.get("altas") if isinstance(datos.get("altas"), dict) else {}
        lista = {m.strip().lower(): _fecha_iso(altas.get(m.strip().lower()))
                 for m in datos["emails"] if isinstance(m, str) and _RE_MAIL.match(m.strip())}
    except Exception as e:   # noqa: BLE001
        print(f"::warning title=Suscriptores::no se pudo leer la lista de la hoja ({type(e).__name__}); "
              "se manda sólo a MAIL_TO")
        return {}
    print(f"Suscriptores de la hoja: {len(lista)}")
    return lista


ASUNTO_BAJA = "BAJA"
_RE_PREFIJO = re.compile(r"^\s*(re|rv|fw|fwd|reenviado)\s*:\s*", re.I)


def es_asunto_baja(asunto: str) -> bool:
    """El asunto del link "Darme de baja" (BAJA), también respondido o reenviado; mayúsculas y espacios no importan."""
    a = (asunto or "").strip()
    while _RE_PREFIJO.match(a):
        a = _RE_PREFIJO.sub("", a, count=1)
    return a.strip().lower() == ASUNTO_BAJA.lower()


def _buzon_todos(imap) -> str | None:
    """El buzón con el atributo \\All de Gmail ("Todos", "All Mail"...: el nombre depende del idioma de la cuenta)."""
    typ, lineas = imap.list()
    for ln in lineas or []:
        t = ln.decode("utf-8", "replace") if isinstance(ln, bytes) else str(ln)
        m = re.match(r'\((?P<f>[^)]*)\) +(?:"[^"]*"|NIL) +(?P<n>.+)$', t)
        if m and "\\all" in m.group("f").lower():
            return m.group("n").strip()
    return None


def bajas(imap_cls=imaplib.IMAP4_SSL) -> dict[str, datetime]:
    """{mail: fecha del pedido más reciente} de los mails con asunto BAJA que llegaron a la cuenta remitente (link "Darme
    de baja" del pie; infra de lanzamiento, Bloque 1, decisión de Pedro del 12/12/2026). Lee por IMAP con la misma
    contraseña de aplicación, sólo encabezados y sin marcar nada como leído, en "Todos" (un pedido archivado vale
    igual). Sin credenciales o si falla, {} con un warning. Nunca imprime direcciones."""
    user, pw = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD")
    if not user or not pw:
        return {}
    out: dict[str, datetime] = {}
    try:
        imap = imap_cls("imap.gmail.com", 993)
        try:
            imap.login(user, pw)
            caja = _buzon_todos(imap) or "INBOX"
            imap.select(caja, readonly=True)
            typ, data = imap.search(None, "SUBJECT", f'"{ASUNTO_BAJA}"')
            ids = (data[0] or b"").split() if data else []
            if ids:
                typ, partes = imap.fetch(b",".join(ids[-2000:]), "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                for p in partes or []:
                    if not isinstance(p, tuple):
                        continue
                    msg = email_lib.message_from_bytes(p[1])
                    asunto = str(make_header(decode_header(msg.get("Subject", ""))))
                    remitente = parseaddr(msg.get("From", ""))[1].strip().lower()
                    if not es_asunto_baja(asunto) or not _RE_MAIL.match(remitente) or remitente == user.lower():
                        continue
                    try:
                        f = parsedate_to_datetime(msg.get("Date"))
                        f = f if f.tzinfo else f.replace(tzinfo=ZONA_AR)
                    except (TypeError, ValueError):
                        f = datetime.now(ZONA_AR)
                    if remitente not in out or f > out[remitente]:
                        out[remitente] = f
        finally:
            try:
                imap.logout()
            except Exception:   # noqa: BLE001
                pass
    except Exception as e:   # noqa: BLE001
        print(f"::warning title=Bajas::no se pudieron leer los pedidos de baja ({type(e).__name__}); "
              "se manda sin descontarlos")
        return {}
    print(f"Pedidos de baja por mail: {len(out)}")
    return out


def destinatarios(mail_to_raw: str | None, subs: dict[str, datetime | None], pedidos_baja: dict[str, datetime]) -> list[str]:
    """MAIL_TO + suscriptores, sin repetir (mayúsculas no cuentan), con formato válido y sin los que pidieron la baja.
    Una baja descarta a una dirección de MAIL_TO siempre y a un suscriptor si es posterior a su alta (quien se da de
    baja y vuelve a anotarse en el formulario, vuelve a recibir)."""
    vistos, out = set(), []
    fijos = [(x.strip(), None) for x in re.split(r"[,\n\r]+", mail_to_raw or "") if x.strip()]
    for m, alta in fijos + list(subs.items()):
        k = m.lower()
        if k in vistos or not _RE_MAIL.match(m):
            continue
        b = pedidos_baja.get(k)
        if b is not None and (alta is None or b >= alta):
            continue
        vistos.add(k)
        out.append(m)
    return out


TOPE_GMAIL = 500        # destinatarios por día de una cuenta de Gmail común
AVISO_TOPE = 400        # desde acá, aviso a Pedro


def armar_mensaje(html: str, user: str, to_raw: str | None) -> tuple[MIMEMultipart, list[str]]:
    """(mensaje, destinatarios del sobre). Ronda post-Twitter, Bloque 2: "Para" = la propia cuenta (GMAIL_USER) y la
    lista de MAIL_TO va en copia oculta: sólo en el sobre SMTP, sin header Cc ni Bcc, así nadie ve a quién más le
    llega. MAIL_TO acepta coma o salto de línea como separador (un secret con una dirección por renglón metía un
    salto de línea en el header y el envío cortaba con HeaderWriteError)."""
    ocultos = [x.strip() for x in re.split(r"[,\n\r]+", to_raw or "") if x.strip()]
    sobre = [user] + [x for x in dict.fromkeys(ocultos) if x.lower() != user.lower()]
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"radAR · {datetime.now(ZONA_AR):%d/%m}"   # Bloque 11: nombre del sitio
    msg["From"] = formataddr(("radAR", user))
    msg["To"] = user
    msg.attach(MIMEText(html, "html", "utf-8"))
    return msg, sobre


def enviar(html):
    user = os.environ["GMAIL_USER"]
    pw = os.environ["GMAIL_APP_PASSWORD"]
    lista = destinatarios(os.environ.get("MAIL_TO"), suscriptores(), bajas())
    msg, sobre = armar_mensaje(html, user, ",".join(lista))
    if len(sobre) >= AVISO_TOPE:
        import fuentes_indec
        fuentes_indec.enviar_alerta(f"radAR: el mail diario va a {len(sobre)} destinatarios (tope de Gmail: ~{TOPE_GMAIL}/día)",
                                    "Nos acercamos al límite diario de Gmail. Hay que pasar el envío a otro servicio "
                                    "antes de llegar a 500.", titulo="Tope de Gmail")
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=60) as srv:
        srv.login(user, pw)
        srv.sendmail(user, sobre, msg.as_string())
    # sin direcciones en el log (el de Actions puede ser público): sólo cuántas
    print(f"Mail enviado: Para = la cuenta remitente, {len(sobre) - 1} destinatario(s) en copia oculta")


# --- Bloque 1 de PROMPT_mail_v3.md: frescura de datos + guardia anti-duplicado ---------------
# El workflow del mail ya no corre run.py siempre: lee lo que dejó commiteado coyuntura.yml
# (06:30 AR) y sólo corre run.py como fallback si data/ultima_corrida.json no es de hoy.
# data/mail_enviado.json registra el último envío: si ya es de hoy, no se manda otro (cubre
# el disparo externo + el schedule de respaldo + disparos manuales).
ULTIMA_CORRIDA = RAIZ / "data" / "ultima_corrida.json"
MAIL_ENVIADO = RAIZ / "data" / "mail_enviado.json"


def _hoy_ar():
    return datetime.now(ZONA_AR).date().isoformat()


def _leer_json(ruta):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"[aviso] no se pudo leer {ruta.relative_to(RAIZ)}: {e}")
        return {}


def ya_enviado_hoy():
    return _leer_json(MAIL_ENVIADO).get("fecha") == _hoy_ar()


def datos_frescos():
    """(bool, motivo): True si la última corrida exitosa de run.py (la principal de las 17:30 del día hábil anterior o
    la de respaldo de las 06:30) es posterior a las 17:00 del día hábil anterior (Bloque 7 post-Twitter, corridas.py).
    Si no, el workflow corre run.py antes de mandar."""
    import calendario_indec
    import corridas
    try:
        no_habiles = calendario_indec.feriados(calendario_indec.cargar_config())
    except Exception as e:   # noqa: BLE001 -- sin feriados, sólo fines de semana
        print(f"::warning title=Mail::no se pudo leer calendario.yaml: {e}")
        no_habiles = set()
    return corridas.datos_frescos(datetime.now(ZONA_AR), no_habiles, _leer_json(ULTIMA_CORRIDA))


def registrar_envio(datos_al_envio, estado_agenda=None):
    """Se llama sólo después de un envío exitoso. `estado_agenda` (Bloque B3, mail_agenda.seleccionar):
    periodos_anunciados. Se mergea con lo anterior para no perderlo los días en que la
    agenda no está disponible."""
    ahora = datetime.now(ZONA_AR)
    previo = _leer_json(MAIL_ENVIADO)
    datos = {k: previo[k] for k in ("periodos_anunciados",) if k in previo}
    datos.update(estado_agenda or {})
    datos.update({
        "fecha": ahora.date().isoformat(),
        "hora_envio": ahora.strftime("%H:%M:%S"),
        "zona": "America/Argentina/Buenos_Aires",
        "disparo": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "datos_al_momento_del_envio": datos_al_envio,
    })
    MAIL_ENVIADO.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# Ventana de envío (12/12/2026, pedido de Pedro): el cron de GitHub llegó a disparar con 14 a 18 horas de demora y el
# mail salió a la 01:47 (11/12), las 22:46 (09/12) y las 19:38 (08/12). Nunca antes de las 07:00 ni desde las 12:00 AR,
# sólo de lunes a viernes, venga de donde venga; sólo `force` (workflow_dispatch) la saltea.
VENTANA_DESDE, VENTANA_HASTA = 7, 12


def decidir_envio(ahora, ya_enviado, forzar=False):
    """(enviar, motivo) para un disparo a la hora `ahora` (datetime con hora AR). La guardia anti-duplicado vale
    siempre, también con `forzar`."""
    if ya_enviado:
        return False, "ya se envió el mail de hoy"
    if forzar:
        return True, "envío forzado (force=true)"
    if ahora.weekday() >= 5:
        return False, "fin de semana: el mail sale de lunes a viernes"
    if not (VENTANA_DESDE <= ahora.hour < VENTANA_HASTA):
        return False, (f"fuera de la ventana de envío ({VENTANA_DESDE:02d}:00 a {VENTANA_HASTA:02d}:00 AR): "
                       f"disparo a las {ahora:%H:%M}")
    return True, "dentro de la ventana de envío"


def _forzado():
    return os.environ.get("FORZAR_ENVIO", "").lower() in ("1", "true")


def estado():
    """Para el workflow: imprime y exporta a $GITHUB_OUTPUT si ya se mandó hoy y si los datos
    commiteados están frescos. No manda nada."""
    enviado = ya_enviado_hoy()
    enviar_ahora, motivo_envio = decidir_envio(datetime.now(ZONA_AR), enviado, _forzado())
    frescos, motivo = datos_frescos()
    print(f"Disparo: {os.environ.get('GITHUB_EVENT_NAME', 'local')} · "
          f"hora real: {datetime.now(ZONA_AR):%Y-%m-%d %H:%M:%S} AR")
    if enviado:
        print(f"Ya se envió el mail de hoy ({_leer_json(MAIL_ENVIADO).get('hora_envio')}): no se reenvía.")
    print(f"Envío: {'sí' if enviar_ahora else 'no'} -- {motivo_envio}")
    print(f"Datos: {'frescos' if frescos else 'VIEJOS'} -- {motivo}")
    if enviar_ahora and not frescos:
        # Sin fallback silencioso: queda como warning visible en el resumen del run.
        print(f"::warning::Datos commiteados viejos ({motivo}): se corre run.py como fallback antes de mandar.")
    salida = os.environ.get("GITHUB_OUTPUT")
    if salida:
        with open(salida, "a", encoding="utf-8") as f:
            f.write(f"ya_enviado={'true' if enviado else 'false'}\n")
            f.write(f"datos_frescos={'true' if frescos else 'false'}\n")
            f.write(f"enviar={'true' if enviar_ahora else 'false'}\n")


def main(dry_run=False):
    print(f"Disparo: {os.environ.get('GITHUB_EVENT_NAME', 'local')} · "
          f"inicio: {datetime.now(ZONA_AR):%Y-%m-%d %H:%M:%S} AR")
    if not dry_run:
        # VENTANA_VERIFICADA: el workflow ya evaluó la ventana al arrancar (el fallback de run.py puede tardar)
        verificada = os.environ.get("VENTANA_VERIFICADA") == "1"
        enviar_ahora, motivo = decidir_envio(datetime.now(ZONA_AR), ya_enviado_hoy(), _forzado() or verificada)
        if not enviar_ahora:
            print(f"No se envía: {motivo}.")
            return
    datos_al_envio = os.environ.get("DATOS_AL_ENVIO") == "1"
    df = pd.read_csv(CSV, parse_dates=["fecha"])
    indicadores = resumen_indicadores(df)
    registro = []
    argentinas, internacionales = obtener_noticias(registro=registro)
    vista, estado_agenda = mail_agenda.seleccionar(_leer_json(ULTIMA_CORRIDA), _hoy_ar(), _leer_json(MAIL_ENVIADO))
    # la baja se pide respondiendo a la cuenta que manda (hasta Kit, Bloque 4); la dirección nunca va al log
    html = armar_html(indicadores, argentinas, internacionales, datos_al_envio=datos_al_envio, agenda=vista,
                      baja=os.environ.get("GMAIL_USER"))
    if dry_run:
        destino = Path(os.environ.get("MAIL_DRY_RUN_HTML", RAIZ / "_mail_preview.html"))
        destino.write_text(html, encoding="utf-8")
        print(f"[dry-run] no se envió ni se registró nada; HTML en {destino} "
              f"({len(registro)} notas evaluadas, log de noticias sin escribir)")
        return
    enviar(html)
    registrar_envio(datos_al_envio, estado_agenda)
    escribir_log_noticias(registro)
    print(f"Hora real de envío: {datetime.now(ZONA_AR):%Y-%m-%d %H:%M:%S} AR")


if __name__ == "__main__":
    if "--estado" in sys.argv:
        estado()
    else:
        main(dry_run="--dry-run" in sys.argv)
