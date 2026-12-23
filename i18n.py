"""Inglés del sitio (ronda Twitter, Bloque 1): un solo HTML por página (en español) + botón ES/EN.

- i18n/es.json e i18n/en.json: los textos, con la MISMA clave en los dos (secciones ui, meses, temas, unidades,
  series, ...). Se editan a mano. Todo texto nuevo del yaml (nombre, unidad, subtítulo, etiqueta, secciones,
  temas) tiene que estar en los dos: lo controla tests/test_i18n.py.
- PATRONES: los textos con partes variables (fechas, "próximo 15/12, 16 h", "desde ene-24", ...): regex sobre el
  texto, `$1` = grupo, `⟪…⟫` = traducir ese pedazo con el diccionario.
- generar() escribe docs/i18n/en.js: diccionario + patrones + el JS que traduce la página. Sólo lo baja quien eligió
  inglés (el script de la cabecera, `head_js`, lo carga sincrónico antes de los gráficos).
- Números: en inglés, 1.625,3 -> 1,625.3 (en el texto, `numeros`) y `LOC` = 'en-US' en los gráficos.
Los textos que se arman por reglas (titulares, frescura) llevan su versión en inglés en `data-en` (etapa 2).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

RAIZ = Path(__file__).parent
CARPETA = RAIZ / "i18n"
DOCS = RAIZ / "docs"

# (regex en sintaxis JS, flags, reemplazo). Se aplican en orden a cada texto que no está tal cual en el
# diccionario. `⟪$1⟫` = traducir ese grupo con el diccionario (si no está, queda igual).
_DIAS = {"lun": "Mon", "mar": "Tue", "mié": "Wed", "jue": "Thu", "vie": "Fri", "sáb": "Sat", "dom": "Sun"}
_MESES_L = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"
_TRIM = "primer|segundo|tercer|cuarto"
_TESORO = "Llamado a licitación del Tesoro|Licitación del Tesoro|Liquidación de la licitación del Tesoro"
PATRONES: list[tuple[str, str, str]] = [
    (r"^También en (.+)$", "", "Also in ⟪$1⟫"),
    (r"^› (.+)$", "", "› ⟪$1⟫"),
    (r"^⏸ ([^·]+):(?= |$)", "", "⏸ ⟪$1⟫:"),   # hasta los últimos dos puntos antes del primer " · ": hay nombres con ":" ("Pasivos remunerados: LEFI")
    (r"^Oficial del BCRA hasta el (\d{2}/\d{2}/\d{4}); después, estimación propia$", "", "Official BCRA data up to $1; our own estimate afterwards"),
    # Pagos de deuda de la agenda (pagos.eventos_agenda; partes separadas por " · ")
    (r"^Pagos de deuda: ", "", "Debt payments: "),
    (r"(^|· |: )en dólares: ", "g", "$1in dollars: "),
    (r"(^|· |: )en pesos: ", "g", "$1in pesos: "),
    (r"(^|· |: )vencen ", "g", "$1maturing: "),
    (r"^(.+) \(eje derecho\)$", "", "⟪$1⟫ (right axis)"),
    (r"^(.+) \(eje izquierdo\)$", "", "⟪$1⟫ (left axis)"),
    (r"^(.+) \(puntos, eje derecho\)$", "", "⟪$1⟫ (points, right axis)"),
    (r"^(.+) de (" + _MESES_L + r")$", "", "⟪$1⟫, ⟪$2⟫"),
    (r"^(.+) de (" + _MESES_L + r") de (\d{4})$", "", "⟪$1⟫, ⟪$2⟫ $3"),   # agenda: "IPC de enero de 2027"
    (r"^(.+) del (" + _TRIM + r") trimestre$", "", "⟪$1⟫, ⟪$2 trimestre⟫"),
    (r"^(.+) del (primer|segundo) semestre$", "", "⟪$1⟫, ⟪$2 semestre⟫"),
    (r"^(" + _MESES_L + r") de (\d{4})$", "", "⟪$1⟫ $2"),
    (r"^(" + _MESES_L + r") de (\d{4}) ", "", "⟪$1⟫ $2 "),   # "Último dato, en contexto": "septiembre 1,9% · ▲ 0,3 pp"
    (r"^(" + _MESES_L + r") ", "", "⟪$1⟫ "),
    (r"^(" + _TESORO + r") — ", "", "⟪$1⟫ — "),
    (r" \(resultados el mismo día por la tarde\)", "g", " (results the same afternoon)"),
    (r"^Feriado · (.+)$", "", "Holiday · ⟪$1⟫"),
    (r"^Esta semana · hasta el ", "", "This week · through "),
    (r"^This week · hasta el ", "", "This week · through "),
    (r"^Calendario de publicaciones · actualizado ", "", "Release calendar · updated "),
    (r" · actualizado ", "g", " · updated "),
    (r"^Sin calendario oficial \((\d+) series\)$", "", "No official calendar ($1 series)"),
    (r"^⏳ Acumulando historia — disponible en unas semanas \((\d+)/(\d+) observaciones\)$", "",
     "⏳ Building history — available in a few weeks ($1/$2 observations)"),
    (r"^(\d+) series en CSV: fecha ISO, punto decimal, UTF-8 \(en las mensuales y trimestrales, la fecha es el "
     r"primer día del período\)\. El$", "",
     "$1 series in CSV: ISO date, decimal point, UTF-8 (for monthly and quarterly series, the date is the first day "
     "of the period). The"),
    (r"próxima publicación del INDEC: (.+?) de (" + _MESES_L + r"),", "g", "next INDEC release: ⟪$1⟫, ⟪$2⟫,"),
    (r"próxima publicación del INDEC: (.+?) del (" + _TRIM + r") trimestre,", "g",
     "next INDEC release: ⟪$1⟫, ⟪$2 trimestre⟫,"),
    (r"próxima publicación del INDEC: (.+?) del (primer|segundo) semestre,", "g",
     "next INDEC release: ⟪$1⟫, ⟪$2 semestre⟫,"),
    (r"(\d+) al día con el calendario del INDEC", "g", "$1 up to date with INDEC's calendar"),
    (r"\b1 serie sin datos nuevos de la fuente hace más de 3 meses", "g",
     "1 series with no new data from the source for more than 3 months"),
    (r"(\d+) series sin datos nuevos de la fuente hace más de 3 meses", "g",
     "$1 series with no new data from the source for more than 3 months"),
    (r"(\d+) sin datos nuevos de la fuente hace más de 3 meses", "g",
     "$1 with no new data from the source for more than 3 months"),
    (r"API del INDEC", "g", "INDEC API"),
    (r"Secretaría de Finanzas", "g", "Finance Secretariat"),
    (r"Secretaría de Trabajo", "g", "Labor Secretariat"),
    (r"Tesoro de EE\.UU\.", "g", "US Treasury"),
    (r"\bActualizado el\b", "g", "Updated on"),
    (r"\bActualizado\b", "g", "Updated"),
    (r"\bfuentes:", "g", "sources:"),
    (r"\bFuentes:", "g", "Sources:"),
    (r"\bFuente:", "g", "Source:"),
    (r"macro y cierres: corrida completa del (\d\d/\d\d) (\d\d:\d\d)", "g", "macro and closing prices: full run of $1 $2"),
    (r"macro: días hábiles a las ([\d:, ]+) y (\d\d:\d\d)", "g", "macro: business days at $1 and $2"),
    (r"\(última, (\d\d/\d\d) (\d\d:\d\d)\)", "g", "(latest, $1 $2)"),
    (r"mercado: en rueda, cada 30 s", "g", "markets: live during trading, every 30 s"),
    (r"mercado: cierre del (lun|mar|mié|jue|vie|sáb|dom) (\d\d/\d\d)", "g", "markets: close of ⟪$1⟫ $2"),
    (r"próximo: sin calendario oficial", "g", "next: no official calendar"),
    (r"sin calendario oficial", "g", "no official calendar"),
    (r"próximo (\d\d/\d\d) \(estimado\)", "g", "next $1 (estimated)"),
    (r"próximo (\d\d/\d\d) \(Hacienda\)", "g", "next $1 (Treasury)"),
    (r"próximo (\d\d/\d\d), (\d\d?) h", "g", "next $1, $2:00"),
    (r"(\d\d/\d\d), (\d\d?) h\b", "g", "$1, $2:00"),
    (r"sin datos nuevos hace (\d+) meses", "g", "no new data for $1 months"),
    (r"sin datos nuevos hace 1 mes", "g", "no new data for 1 month"),
    (r"Sin datos nuevos desde", "g", "No new data since"),
    (r"(\S+) se publicó el (\d\d/\d\d)", "g", "$1 was released on $2"),
    (r"publicado el (\d\d/\d\d), entra en la próxima actualización", "g",
     "released on $1, enters the next update"),
    (r"según el calendario oficial del INDEC", "g", "according to INDEC's official calendar"),
    (r"según el calendario oficial de Hacienda", "g", "according to the Treasury's official calendar"),
    (r"todavía sin fecha", "g", "no date yet"),
    (r"\(estimado\)", "g", "(estimated)"),
    (r"\bdesde ([a-z]{3}-\d\d)\b", "g", "since $1"),
    (r"^desde (\d{4})$", "", "since $1"),
    (r"^(.+) \(desest\. propia\)$", "", "⟪$1⟫ (own SA)"),
    (r"^(.+) de ([a-z]{3}-\d\d)$", "", "⟪$1⟫, constant pesos of ⟪$2⟫"),
    (r"\bmáx\. ", "g", "max. "),
    (r"\bmín\. ", "g", "min. "),
    (r"\b(\d+) series\b", "g", "$1 series"),
    (r"\b(\d+) paneles\b", "g", "$1 panels"),
    (r"^1 publicación atrasada$", "", "1 delayed release"),
    (r"^(\d+) publicaciones atrasadas$", "", "$1 delayed releases"),
    (r"\b1 serie\b", "g", "1 series"),
    (r"\b([1-4])T-(\d\d)\b", "g", "Q$1-$2"),
    (r"\b([12])S-(\d\d)\b", "g", "H$1-$2"),
    (r"\b([12])\.(?:er|º) semestre de (\d{4})\b", "g", "H$1 $2"),
    (r"\b([1-4])\.º trimestre de (\d{4})\b", "g", "Q$1 $2"),
] + [
    (rf"(^|[^\wáéíóú]){d} (\d\d/\d\d)", "g", f"$1{en} $2") for d, en in _DIAS.items()
] + [
    (r"\b(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)-(\d{2,4})\b", "g", "⟪$1⟫-$2"),
    (r"\b(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)/(\d{4})\b", "g", "⟪$1⟫/$2"),
]


def cargar(carpeta: Path = CARPETA) -> tuple[dict, dict]:
    es = json.loads((carpeta / "es.json").read_text(encoding="utf-8"))
    en = json.loads((carpeta / "en.json").read_text(encoding="utf-8"))
    return es, en


def problemas(es: dict, en: dict) -> list[str]:
    """Claves que faltan en uno de los dos, traducciones vacías o un mismo texto en español con dos traducciones."""
    out, visto = [], {}
    for sec in sorted(set(es) | set(en)):
        a, b = es.get(sec, {}), en.get(sec, {})
        for k in sorted(set(a) - set(b)):
            out.append(f"falta en en.json: {sec}.{k} ({a[k]!r})")
        for k in sorted(set(b) - set(a)):
            out.append(f"falta en es.json: {sec}.{k} ({b[k]!r})")
        for k in sorted(set(a) & set(b)):
            if not str(b[k]).strip():
                out.append(f"traducción vacía: {sec}.{k}")
            elif a[k] in visto and visto[a[k]] != b[k]:
                out.append(f"{a[k]!r} tiene dos traducciones: {visto[a[k]]!r} y {b[k]!r}")
            visto.setdefault(a[k], b[k])
    return out


def mapa(es: dict, en: dict) -> dict[str, str]:
    """{texto en español: texto en inglés}, todas las secciones juntas."""
    return {es[s][k]: en[s][k] for s in es for k in es[s] if k in en.get(s, {})}


_MAPA: dict[str, str] | None = None


def traducir(texto: str | None) -> str | None:
    """Traducción exacta del diccionario (lado Python: titulares en inglés, etapa 2), o None si no está."""
    global _MAPA
    if _MAPA is None:
        _MAPA = mapa(*cargar())
    return _MAPA.get(texto) if texto else None


NOTAS = CARPETA / "notas_en.json"
_NOTAS: dict | None = None


def clave_nota(nota_es: str) -> str:
    return hashlib.sha1(nota_es.encode("utf-8")).hexdigest()[:12]


def nota_en(nota_es: str | None) -> str | None:
    """Nota metodológica en inglés (etapa 3): i18n/notas_en.json, por el hash del texto en español. Si la nota en
    español cambió, no hay traducción (None) hasta actualizarla: nunca se muestra una traducción vieja."""
    global _NOTAS
    if not nota_es:
        return None
    if _NOTAS is None:
        _NOTAS = json.loads(NOTAS.read_text(encoding="utf-8")) if NOTAS.exists() else {}
    e = _NOTAS.get(clave_nota(nota_es))
    return e["en"] if e else None


def attr_en_html(html_en: str | None) -> str:
    """` data-en-html="..."`: el navegador reemplaza el contenido del elemento por este HTML en inglés (notas con links)."""
    if not html_en:
        return ""
    from html import escape
    return f' data-en-html="{escape(html_en, quote=True)}"'


def attr_en(texto_en: str | None) -> str:
    """` data-en="..."` (escapado) para un elemento cuyo texto en inglés arma Python; "" si no hay."""
    if not texto_en:
        return ""
    from html import escape
    return f' data-en="{escape(texto_en, quote=True)}"'


JS_RUNTIME = r"""
(function () {
  var M = __MAPA__, P = __PATRONES__;
  var RE = P.map(function (p) { return [new RegExp(p[0], p[1]), p[2]]; });
  function dic(s) { return Object.prototype.hasOwnProperty.call(M, s) ? M[s] : null; }
  function patrones(t) {
    RE.forEach(function (p) {
      p[0].lastIndex = 0;
      t = t.replace(p[0], function () {
        var g = arguments;
        return p[1].replace(/\$(\d)/g, function (_, n) { return g[n] == null ? '' : g[n]; })
                   .replace(/⟪([^⟫]*)⟫/g, function (_, x) { var d = dic(x); return d == null ? x : d; });
      });
    });
    return t;
  }
  // 1.625,3 -> 1,625.3 (todo número escrito en formato argentino)
  function numeros(t) {
    return t.replace(/\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+/g, function (m) {
      return m.replace(/[.,]/g, function (c) { return c === '.' ? ',' : '.'; });
    });
  }
  function texto(s) {
    if (s == null) return s;
    var k = String(s).replace(/\s+/g, ' ').trim();
    if (!k) return s;
    var o = dic(k);
    if (o == null) {   // partes separadas por " · " que estén tal cual en el diccionario, y después los patrones
      o = patrones(k.split(' · ').map(function (x) { var d = dic(x); return d == null ? x : d; }).join(' · '));
    }
    o = numeros(o);
    if (o === k) return s;
    var m1 = String(s).match(/^\s*/)[0], m2 = String(s).match(/\s*$/)[0];
    return m1 + o + m2;
  }
  window.tx = texto;
  // Datos de los gráficos (SERIES, MINIS): se traducen los textos (unidades, nombres de series, fechas con mes)
  // antes de dibujar, así los tooltips y las etiquetas salen en inglés. Las claves técnicas no se tocan.
  var NO = { kind: 1, tipo: 1, slug: 1, id: 1, color: 1, vista: 1, escala_larga: 1, rango: 1 };
  function datos(x, k) {
    if (typeof x === 'string') return NO[k] ? x : texto(x);
    if (Array.isArray(x)) return x.map(function (v) { return datos(v, k); });
    if (x && typeof x === 'object') {
      var o = {}; Object.keys(x).forEach(function (c) { o[c] = datos(x[c], c); }); return o;
    }
    return x;
  }
  window.i18nDatos = function (x) { return datos(x, ''); };
  function aplicar(raiz) {
    raiz = raiz || document.body;
    raiz.querySelectorAll('[data-en]').forEach(function (el) { el.textContent = el.getAttribute('data-en'); });
    raiz.querySelectorAll('[data-en-html]').forEach(function (el) { el.innerHTML = el.getAttribute('data-en-html'); });
    var w = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        var p = n.parentElement;
        return p && !p.closest('script,style,[data-no-i18n],[data-en],[data-en-html]') ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }
    });
    var nodos = []; while (w.nextNode()) nodos.push(w.currentNode);
    nodos.forEach(function (n) { var t = texto(n.nodeValue); if (t !== n.nodeValue) n.nodeValue = t; });
    raiz.querySelectorAll('[title],[aria-label]').forEach(function (el) {
      ['title', 'aria-label'].forEach(function (a) { var v = el.getAttribute(a); if (v) el.setAttribute(a, texto(v)); });
    });
  }
  function graficos() {
    if (!window.Chart || !Chart.instances) return;
    Object.values(Chart.instances).forEach(function (ch) {
      if (ch.data.labels) ch.data.labels = ch.data.labels.map(function (l) { return typeof l === 'string' ? texto(l) : l; });
      ch.data.datasets.forEach(function (d) { if (typeof d.label === 'string') d.label = texto(d.label); });
      ch.update('none');
    });
  }
  window.i18nAplicar = function () {
    document.title = texto(document.title);
    aplicar(document.body);
    graficos();
    document.querySelectorAll('[data-lang-toggle]').forEach(function (b) { b.textContent = 'ES'; b.title = 'Ver en español'; });
  };
})();
"""


def js(es: dict, en: dict) -> str:
    return (JS_RUNTIME.replace("__MAPA__", json.dumps(mapa(es, en), ensure_ascii=False, sort_keys=True))
            .replace("__PATRONES__", json.dumps(PATRONES, ensure_ascii=False)))


def version(contenido: str) -> str:
    return hashlib.sha1(contenido.encode("utf-8")).hexdigest()[:10]


def generar(docs: Path = DOCS, carpeta: Path = CARPETA) -> str:
    """Escribe docs/i18n/en.js y devuelve su versión (hash corto, para que el navegador no use uno viejo)."""
    es, en = cargar(carpeta)
    malos = problemas(es, en)
    if malos:
        raise ValueError("i18n: " + "; ".join(malos[:10]))
    contenido = js(es, en)
    (docs / "i18n").mkdir(parents=True, exist_ok=True)
    (docs / "i18n" / "en.js").write_text(contenido, encoding="utf-8")
    return version(contenido)


def version_actual(carpeta: Path = CARPETA) -> str:
    """La versión que van a llevar las páginas de esta corrida (la misma que generar())."""
    es, en = cargar(carpeta)
    return version(js(es, en))


def head_js(raiz: str, ver: str = "") -> str:
    """Script de la cabecera: idioma (?lang= > elegido antes > español), `LANG`/`LOC` para los gráficos, carga
    sincrónica de en.js en inglés y el botón ES/EN (cualquier elemento con data-lang-toggle). `raiz`: ruta a
    docs/ desde la página ("", "../", "../../")."""
    src = f"{raiz}i18n/en.js" + (f"?v={ver}" if ver else "")
    return ("<script>(function(){var L='es',q=null;"
            "try{q=new URLSearchParams(location.search).get('lang');}catch(e){}"
            "if(q!=='en'&&q!=='es')q=null;"
            "try{if(q)localStorage.setItem('lang',q);L=q||localStorage.getItem('lang')||'es';}catch(e){L=q||'es';}"
            "if(L!=='en')L='es';window.LANG=L;window.LOC=L==='en'?'en-US':'es-AR';window.tx=function(s){return s;};"
            "document.documentElement.lang=L;"
            f"if(L==='en')document.write('<script src=\"{src}\"><\\/script>');"
            "document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-lang-toggle]');"
            "if(!b)return;e.preventDefault();var n=window.LANG==='en'?'es':'en';"
            "try{localStorage.setItem('lang',n);}catch(_){}"
            "var u=new URL(location.href);u.searchParams.delete('lang');if(n==='en')u.searchParams.set('lang','en');"
            "location.replace(u.toString());});})();</script>")


PIE_JS = "<script>window.i18nAplicar&&window.i18nAplicar();</script>"
BOTON = ('<button type="button" class="idioma" data-lang-toggle title="Read in English" '
         'aria-label="Cambiar idioma / change language">EN</button>')
