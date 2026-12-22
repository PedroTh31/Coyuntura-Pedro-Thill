"""
deuda_tenedores.py
------------------
Mejoras de Norberto, Bloque 3: cuánto paga en total cada bono del Tesoro en dólares y quién tiene la deuda.

Fuente: "Datos trimestrales de la deuda" de la Secretaría de Finanzas
(https://www.argentina.gob.ar/economia/finanzas/datos-trimestrales-de-la-deuda), verificado el 21/12/2026:
- Excel deuda_publica_<dd-mm-aaaa>*.xlsx, hoja A.1.9 "Títulos públicos, letras del tesoro y pagarés emitidos en moneda
  extranjera": por título, el VALOR NOMINAL ORIGINAL EN CIRCULACIÓN (miles de USD). Los flujos del calendario de pagos
  son por 100 de VN original, así que pago total = VNO en circulación / 100 × pago por 100. Cada fila se asocia a un
  ticker por ley y fecha de vencimiento final (GLOBAL = ley Nueva York; R.A. y BONTE = ley argentina), nunca por nombre.
- Informe (presentacion_grafica_*.pdf), cuadro "Deuda Bruta de la Administración Central por acreedor": Agencias del
  Sector Público, Sector Privado y Multilaterales y Bilaterales, en millones de USD. Es el AGREGADO de toda la deuda
  (todas las monedas): Finanzas NO publica la tenencia por bono, así que no se reparte bono por bono.
Trimestral (sale unos 3 meses después del cierre): entre medio, un título emitido después del cierre no tiene VN y va
sin monto total. Falla ruidosamente (`FinanzasFormatoError`) si cambia el formato; la caché
(data/deuda_tenedores.json) sólo se pisa con un resultado que pasó los controles.
"""
from __future__ import annotations

import io
import json
import re
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
URL_PAGINA = "https://www.argentina.gob.ar/economia/finanzas/datos-trimestrales-de-la-deuda"
BASE = "https://www.argentina.gob.ar"
CACHE = RAIZ / "data" / "deuda_tenedores.json"
HOJA_VN = "A.1.9"


class FinanzasFormatoError(ValueError):
    """La página, el Excel o el informe trimestral de la deuda no tienen el formato verificado."""


def _ruta(href: str) -> str:
    m = re.search(r"(/sites/default/files/[^\"'#?\s]+)", href)
    return BASE + m.group(1) if m else href


def links(html: str) -> dict:
    """El Excel y el informe del trimestre más reciente que lista la página."""
    xl = []
    for h in re.findall(r'href="([^"]*deuda_publica_(\d{2})-(\d{2})-(\d{4})[^"]*\.xlsx)"', html, re.I):
        xl.append((date(int(h[3]), int(h[2]), int(h[1])), _ruta(h[0])))
    pdfs = []
    for h in re.findall(r'href="([^"]*presentacion_grafica_(\d)\w{0,3}_trim_(\d{2})[^"]*\.pdf)"', html, re.I):
        pdfs.append(((2000 + int(h[2]), int(h[1])), _ruta(h[0])))
    if not xl or not pdfs:
        raise FinanzasFormatoError(f"la página no lista el Excel ({len(xl)}) o el informe ({len(pdfs)}) trimestral")
    f, url_xl = max(xl)
    (anio, trim), url_pdf = max(pdfs)
    if (anio, trim) != (f.year, (f.month - 1) // 3 + 1):
        raise FinanzasFormatoError(f"el Excel más reciente es del {f} y el informe del {trim}.º trimestre de {anio}")
    return {"fecha": f.isoformat(), "xlsx": url_xl, "pdf": url_pdf}


def _fecha_den(den: str) -> date | None:
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})", den)
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def parsear_vn(contenido: bytes) -> dict:
    """{'fecha': 'AAAA-MM-DD', 'titulos': [{denominacion, ley, vencimiento, vno_miles}]}, sólo títulos en U$S con
    ley identificable (Globales, Bonares y BONTE)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    if HOJA_VN not in wb.sheetnames:
        raise FinanzasFormatoError(f"falta la hoja {HOJA_VN}")
    filas = list(wb[HOJA_VN].iter_rows(values_only=True))
    fecha = None
    for f in filas[:12]:
        for x in f:
            m = re.search(r"DATOS AL (\d{2})/(\d{2})/(\d{4})", str(x or ""), re.I)
            if m:
                fecha = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    enc = next((k for k, f in enumerate(filas[:20]) if any(str(x or "").strip() == "Denominación" for x in f)), None)
    if fecha is None or enc is None:
        raise FinanzasFormatoError(f"{HOJA_VN}: sin 'DATOS AL dd/mm/aaaa' o sin el encabezado 'Denominación'")
    h = [str(x or "").strip().lower() for x in filas[enc]]
    try:
        c_den = h.index("denominación")
        c_vno = next(j for j, x in enumerate(h) if x.startswith("valor nominal original en circulaci"))
    except (ValueError, StopIteration):
        raise FinanzasFormatoError(f"{HOJA_VN}: falta la columna de denominación o de VN original en circulación")
    out = []
    for f in filas[enc + 1:]:
        den = str(f[c_den] or "").strip() if len(f) > c_vno else ""
        if "U$S" not in den or not isinstance(f[c_vno], (int, float)):
            continue
        ley = "NY" if den.startswith("BONO GLOBAL/") else ("ARG" if den.startswith(("BONO R.A./", "BONTE/")) else None)
        venc = _fecha_den(den)
        if ley and venc:
            out.append({"denominacion": den, "ley": ley, "vencimiento": venc.isoformat(), "vno_miles": float(f[c_vno])})
    if len(out) < 10:
        raise FinanzasFormatoError(f"{HOJA_VN}: sólo {len(out)} títulos en U$S de ley identificable")
    return {"fecha": fecha.isoformat(), "titulos": out}


def _num(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def parsear_acreedores(texto: str) -> dict:
    """Del informe: millones de USD y % del total de Agencias del Sector Público y Sector Privado al cierre más
    reciente (la segunda columna del cuadro, que compara con el cierre del año anterior)."""
    if "por acreedor" not in texto.lower():
        raise FinanzasFormatoError("el informe no tiene el cuadro 'Deuda Bruta ... por acreedor'")
    num, pct = r"(-?[\d.]+)", r"(-?[\d,]+)%"
    fila = rf"\s+{num}\s+{pct}\s+{pct}\s+{pct}\s+{num}\s+{pct}"
    out = {}
    for clave, rot in (("publico", r"Agencias del Sector P[úu]blico"), ("privado", r"Sector Privado"),
                       ("total", r"Total Deuda P[úu]blica Bruta")):
        m = re.search(rot + fila, texto)
        if not m:
            raise FinanzasFormatoError(f"el cuadro por acreedor no tiene la fila {rot!r} con el formato esperado")
        out[clave] = {"musd": _num(m.group(5)), "pct": _num(m.group(6))}
    # "por acreedor" aparece primero en el índice del informe: vale la aparición que trae las dos fechas de cierre.
    fechas = []
    for m_ac in re.finditer(r"por acreedor", texto, re.I):
        fechas = re.findall(r"(\d{2})-(\d{2})-(\d{4})", texto[m_ac.end():m_ac.end() + 60])
        if len(fechas) >= 2:
            break
    if len(fechas) < 2:
        raise FinanzasFormatoError("el cuadro por acreedor no trae las dos fechas de cierre")
    d, m_, a = fechas[1]
    out["fecha"] = f"{a}-{m_}-{d}"
    suma = out["publico"]["musd"] + out["privado"]["musd"]
    if not 0 < suma < out["total"]["musd"]:
        raise FinanzasFormatoError("público + privado no cierra contra el total del cuadro")
    return out


def vn_por_ticker(titulos: list[dict], bonos: list[dict]) -> dict[str, float]:
    """{ticker: VNO en circulación (miles de USD)} uniendo por ley y vencimiento final. `bonos`: [{ticker, ley,
    vencimiento}]. Un título del Excel que coincide con dos tickers no se asigna (nunca se adivina)."""
    out = {}
    for b in bonos:
        c = [t for t in titulos if t["ley"] == b.get("ley") and t["vencimiento"] == b.get("vencimiento")]
        if len(c) == 1:
            out[b["ticker"]] = c[0]["vno_miles"]
    return out


def cargar_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def actualizar() -> dict | None:
    """Datos del trimestre más reciente: baja el Excel y el informe sólo si cambiaron los links. Si algo falla,
    devuelve la caché (con warning) o None."""
    import fetchers
    from fuentes_trabajo import texto_pdf
    cache = cargar_cache()
    try:
        ln = links(fetchers._get(URL_PAGINA).content.decode("utf-8", errors="replace"))
        if cache and cache.get("links") == ln:
            return cache
        vn = parsear_vn(fetchers._get(ln["xlsx"]).content)
        acr = parsear_acreedores(texto_pdf(fetchers._get(ln["pdf"]).content))
        if vn["fecha"] != acr["fecha"]:
            raise FinanzasFormatoError(f"el Excel es al {vn['fecha']} y el informe al {acr['fecha']}")
        nuevo = {"links": ln, "fecha": vn["fecha"], "titulos": vn["titulos"], "acreedores": acr}
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(nuevo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"  [finanzas] deuda por título y por acreedor al {vn['fecha']} ({len(vn['titulos'])} títulos en USD)")
        return nuevo
    except Exception as e:
        print(f"::warning title=Deuda por tenedor (Finanzas)::no se pudo actualizar ({type(e).__name__}: {e})"
              + (f"; se usa la caché al {cache.get('fecha')}" if cache else ""))
        return cache
