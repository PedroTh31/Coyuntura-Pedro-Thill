"""
vencimientos_deuda.py
---------------------
Ronda dic-26, Bloque 2: perfil de vencimientos de la deuda bruta de la Administración Central (capital e interés), por
año y por mes, con su composición por tenedor, acreedor, moneda e instrumento. Va en Fiscal y deuda.

Fuente: "Datos trimestrales de la deuda" de la Secretaría de Finanzas (los mismos links que deuda_tenedores.links),
verificado el 22/12/2026:
- Excel deuda_publica_<dd-mm-aaaa>.xlsx. Hojas de perfil, reconocidas por su título (no por el nombre de la hoja):
  "PERFIL ANUAL DE VENCIMIENTOS DE CAPITAL|INTERÉS DE LA DEUDA BRUTA..." (A.3.7 y A.3.8: una columna por año) y
  "PERFIL MENSUAL DE VENCIMIENTOS DE CAPITAL|INTERÉS..." (A.3.2 a A.3.5: una columna por mes, hasta diciembre del año
  siguiente al cierre). En millones de USD, con el stock, el tipo de cambio y el CER del cierre (perfil estático).
  Filas: TOTAL, préstamos (organismos internacionales con FMI, BID, BIRF y otros; organismos oficiales; banca
  comercial; avales...), adelantos transitorios del BCRA, títulos y letras bono por bono (denominación oficial,
  ej. "BONO GLOBAL/U$S/STEP UP/09-07-2035") y los totales por moneda ("TOTAL DEUDA DENOMINADA EN PESOS", con y sin
  CER, y "TOTAL DEUDA EN MONEDA EXTRANJERA").
- Tenedor (sector público / privado / multilaterales y bilaterales): Finanzas NO lo publica en tablas. Sale de los
  gráficos "Deuda Bruta de la Administración Central por Acreedor" y "... en poder del Sector Privado" (capital e
  interés, por año) del informe trimestral (presentacion_grafica_*.pdf), leídos de sus rectángulos vectoriales y
  calibrados con los rótulos del eje (decisión A de Pedro, 22/12/2026). Controles: el sector privado del gráfico por
  acreedor tiene que coincidir con el de los gráficos del sector privado por moneda (dibujados aparte); la suma no
  puede pasar el total del Excel. El gráfico excluye los adelantos transitorios, las letras intransferibles y las
  letras con el sector público (nota (2) del informe): esa diferencia con el total del Excel va como "sector
  público, fuera del gráfico".
Falla ruidosamente (`FinanzasFormatoError`) si un formato cambia; la caché (data/vencimientos_deuda.json) sólo se pisa
con un resultado que pasó todos los controles.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
from datetime import date, datetime
from html import escape
from pathlib import Path

import i18n
from deuda_tenedores import FinanzasFormatoError, URL_PAGINA, links
from tema import TEMA

RAIZ = Path(__file__).resolve().parent
CACHE = RAIZ / "data" / "vencimientos_deuda.json"
TOL = 1.0              # millones de USD: suma de las partes contra el total del Excel
TOL_GRAFICO = 60.0     # millones de USD (o 1%): lectura de los gráficos del informe

# Aperturas: clave, rótulo ES, rótulo EN, color. El orden es el de las capas (de abajo hacia arriba).
GRIS_1, GRIS_2 = TEMA["texto_2"], "#A7B3BE"
APERTURAS = {
    "concepto": [("capital", "Capital", "Principal", TEMA["principal_1"]),
                 ("interes", "Interés", "Interest", TEMA["principal_3"])],
    "tenedor": [("privado_me", "Privados, en moneda extranjera", "Private, foreign currency", TEMA["principal_1"]),
                ("privado_mn", "Privados, en pesos", "Private, pesos", TEMA["principal_2"]),
                ("multilateral", "Organismos multilaterales y bilaterales", "Multilateral and bilateral lenders",
                 TEMA["principal_3"]),
                ("publico", "Sector público", "Public sector", GRIS_1),
                ("publico_fuera", "Sector público: adelantos y letras del BCRA y del sector público",
                 "Public sector: BCRA advances and bills held by the public sector", GRIS_2)],
    "acreedor": [("fmi", "FMI", "IMF", TEMA["principal_1"]), ("bid", "BID", "IDB", TEMA["principal_2"]),
                 ("birf", "Banco Mundial (BIRF)", "World Bank (IBRD)", TEMA["principal_3"]),
                 ("otros_org", "Otros organismos internacionales", "Other international organisations", "#A9BCD6"),
                 ("bilaterales", "Organismos oficiales (bilaterales)", "Official bilateral lenders", "#2E4D73"),
                 ("otros_prest", "Bancos, avales y otros préstamos", "Banks, guarantees and other loans", "#C9D3DD"),
                 ("bcra", "BCRA (adelantos y letras intransferibles)", "BCRA (advances and non-transferable bills)",
                  GRIS_2),
                 ("titulos", "Bonos y letras (privados y sector público)", "Bonds and bills (private and public holders)",
                  GRIS_1)],
    "moneda": [("me", "Moneda extranjera", "Foreign currency", TEMA["principal_1"]),
               ("cer", "Pesos ajustables por CER", "CER-linked pesos", TEMA["principal_2"]),
               ("pesos", "Pesos no ajustables por CER", "Non-CER-linked pesos", TEMA["principal_3"])],
    "instrumento": [("bonos_me", "Bonos en moneda extranjera", "Foreign-currency bonds", TEMA["principal_1"]),
                    ("bonos_cer", "Bonos en pesos CER", "CER-linked peso bonds", TEMA["principal_2"]),
                    ("bonos_dl", "Bonos dollar linked", "Dollar-linked bonds", "#2E4D73"),
                    ("bonos_otros", "Otros bonos en pesos (tasa fija, TAMAR, duales)",
                     "Other peso bonds (fixed rate, TAMAR, dual)", TEMA["principal_3"]),
                    ("letras", "Letras del Tesoro", "Treasury bills", "#A9BCD6"),
                    ("org_int", "Préstamos de organismos internacionales", "International organisation loans", GRIS_1),
                    ("otros_prest", "Otros préstamos", "Other loans", "#C9D3DD"),
                    ("bcra", "BCRA (adelantos y letras intransferibles)", "BCRA (advances and non-transferable bills)",
                     GRIS_2),
                    ("otros", "Otros (letras en garantía, bonos de consolidación)",
                     "Other (collateral bills, consolidation bonds)", "#E3E8ED")],
}
MONEDAS_EXT = {"U$S", "USD", "EUR", "JPY", "CHF", "GBP", "DEG"}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"^[\s.·]+", "", s)).strip().upper()


# --------------------------------------------------------------------------------------------- Excel
def _hojas(wb) -> dict:
    """{(frecuencia, concepto): hoja} por el título de cada hoja de perfil detallado."""
    out = {}
    for n in wb.sheetnames:
        for r in wb[n].iter_rows(min_row=1, max_row=8, values_only=True):
            t = next((_norm(x) for x in r if isinstance(x, str) and "PERFIL" in _norm(x)), None)
            if not t:
                continue
            m = re.match(r"PERFIL (ANUAL|MENSUAL) DE VENCIMIENTOS DE (CAPITAL|INTERES) DE LA DEUDA BRUTA", t)
            if m:
                out.setdefault((m.group(1).lower(), "capital" if m.group(2) == "CAPITAL" else "interes"), []).append(n)
            break
    return out


def _filas(ws, frecuencia: str) -> tuple[list[str], list[tuple[str, list[float]]]]:
    """Períodos (AAAA o AAAA-MM) y filas (rótulo, valores) de una hoja de perfil detallado."""
    rows = list(ws.iter_rows(values_only=True))
    for k, r in enumerate(rows):
        if frecuencia == "mensual":
            cols = [(i, f"{x.year}-{x.month:02d}") for i, x in enumerate(r) if isinstance(x, datetime)]
        else:
            cols = [(i, str(int(x))) for i, x in enumerate(r)
                    if isinstance(x, (int, float)) and not isinstance(x, bool) and 2000 < x < 2200 and x == int(x)]
        if len(cols) >= 2:
            break
    else:
        raise FinanzasFormatoError(f"hoja {ws.title}: no se encontró la fila de períodos")
    filas = []
    for r in rows[k + 1:]:
        lab = next((x for x in r[:3] if isinstance(x, str) and x.strip()), None)
        if lab is None:
            continue
        vals = []
        for i, _ in cols:
            v = r[i] if i < len(r) else None
            vals.append(float(v) if isinstance(v, (int, float)) else 0.0)
        filas.append((lab, vals))
    return [p for _, p in cols], filas


def tipo_bono(nombre: str) -> str:
    """Instrumento de un título por su denominación oficial. Desconocido -> FinanzasFormatoError."""
    n = _norm(nombre)
    partes = {p.strip() for p in n.split("/")}
    if partes & MONEDAS_EXT:
        return "bonos_me"
    if "DUAL" in n:
        return "bonos_otros"
    if "DLK" in partes or "DLK" in n.split():
        return "bonos_dl"
    if "CER" in n:
        return "bonos_cer"
    if any(p.startswith("$") for p in partes):
        return "bonos_otros"
    raise FinanzasFormatoError(f"no se reconoce la moneda del título {nombre!r}")


def aperturas_hoja(periodos: list[str], filas: list[tuple[str, list[float]]]) -> dict:
    """Total y aperturas (acreedor, moneda, instrumento) de una hoja, con los controles de suma."""
    n = len(periodos)
    cero = [0.0] * n
    idx = {}
    for i, (lab, _) in enumerate(filas):
        idx.setdefault(_norm(lab), i)

    def fila(nombre, requerida=True, desde=0):
        k = _norm(nombre)
        for i in range(desde, len(filas)):
            if _norm(filas[i][0]) == k:
                return filas[i][1], i
        if requerida:
            raise FinanzasFormatoError(f"falta la fila {nombre!r}")
        return cero, None

    def suma(*xs):
        return [sum(v) for v in zip(*xs)]

    def resta(a, *bs):
        return [x - sum(v) for x, *v in zip(a, *bs)]

    total, _ = fila("TOTAL")
    prest, ip = fila("PRÉSTAMOS")
    org, io_ = fila("Organismos Internacionales")
    sub = {}
    for k in ("BIRF", "BID", "FMI", "Otros"):
        v, _ = fila(k, desde=io_ + 1)
        sub[k] = v
    if any(abs(a - b) > TOL for a, b in zip(org, suma(*sub.values()))):
        raise FinanzasFormatoError("organismos internacionales != BIRF + BID + FMI + otros")
    ofic, _ = fila("Organismos Oficiales")
    adel, _ = fila("ADELANTOS TRANSITORIOS BCRA", requerida=False)
    tit, it = fila("TÍTULOS PÚBLICOS Y LETRAS DEL TESORO")
    intr, _ = fila("LETRA INTRANSFERIBLE - BCRA", requerida=False)
    garant, _ = fila("Letras en Garantía", requerida=False)
    letras, il = fila("LETRAS DEL TESORO", desde=it + 1)
    otros_t, _ = fila("OTROS (1)", requerida=False)
    pesos, ipes = fila("TOTAL DEUDA DENOMINADA EN PESOS")
    cer, _ = fila("Deuda ajustable por CER", desde=ipes + 1)
    nocer, _ = fila("Deuda no ajustable por CER", desde=ipes + 1)
    me, _ = fila("TOTAL DEUDA EN MONEDA EXTRANJERA")

    # Títulos, bono por bono: las filas con "/" entre el encabezado de títulos y la letra intransferible / las letras
    # (las "Emisión Canje" y "Leg." de los Par y Discount no llevan "/"; los encabezados PAR y DESCUENTO tampoco).
    fin = min(i for i in (idx.get(_norm("LETRA INTRANSFERIBLE - BCRA")), idx.get(_norm("Letras en Garantía")), il)
              if i is not None and i > it)
    bonos = {k: list(cero) for k in ("bonos_me", "bonos_cer", "bonos_dl", "bonos_otros")}
    for lab, vals in filas[it + 1:fin]:
        if "/" in lab:
            b = bonos[tipo_bono(lab)]
            for j, v in enumerate(vals):
                b[j] += v
    partes_tit = suma(*bonos.values(), intr, garant, letras, otros_t)
    if any(abs(a - b) > TOL for a, b in zip(tit, partes_tit)):
        raise FinanzasFormatoError("los títulos bono por bono no suman el total de títulos y letras")
    if any(abs(a - b) > TOL for a, b in zip(total, suma(prest, adel, tit))):
        raise FinanzasFormatoError("préstamos + adelantos + títulos != TOTAL")
    if any(abs(a - b) > TOL for a, b in zip(total, suma(pesos, me))):
        raise FinanzasFormatoError("pesos + moneda extranjera != TOTAL")
    if any(abs(a - b) > TOL for a, b in zip(pesos, suma(cer, nocer))):
        raise FinanzasFormatoError("pesos CER + no CER != pesos")
    bcra = suma(adel, intr)
    r = lambda xs: [round(x, 1) for x in xs]
    return {
        "total": r(total),
        "acreedor": {"fmi": r(sub["FMI"]), "bid": r(sub["BID"]), "birf": r(sub["BIRF"]), "otros_org": r(sub["Otros"]),
                     "bilaterales": r(ofic), "otros_prest": r(resta(prest, org, ofic)), "bcra": r(bcra),
                     "titulos": r(resta(tit, intr))},
        "moneda": {"me": r(me), "cer": r(cer), "pesos": r(nocer)},
        "instrumento": {**{k: r(v) for k, v in bonos.items()}, "letras": r(letras), "org_int": r(org),
                        "otros_prest": r(resta(prest, org)), "bcra": r(bcra), "otros": r(suma(garant, otros_t))},
    }


def parsear_excel(contenido: bytes) -> dict:
    """{"anual"|"mensual": {"periodos": [...], "capital": aperturas, "interes": aperturas}}."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    hojas = _hojas(wb)
    out = {}
    for frec in ("anual", "mensual"):
        res = {}
        for conc in ("capital", "interes"):
            ns = hojas.get((frec, conc))
            if not ns:
                raise FinanzasFormatoError(f"no está la hoja de perfil {frec} de {conc}")
            periodos, partes = [], []
            for n in ns:       # el perfil mensual viene en varias hojas (resto del año y año siguiente)
                p, f = _filas(wb[n], frec)
                periodos += p
                partes.append(aperturas_hoja(p, f))
            if len(set(periodos)) != len(periodos) or periodos != sorted(periodos):
                raise FinanzasFormatoError(f"períodos del perfil {frec} de {conc} repetidos o desordenados")
            junto = {"total": sum((a["total"] for a in partes), [])}
            for ap in ("acreedor", "moneda", "instrumento"):
                junto[ap] = {k: sum((a[ap][k] for a in partes), []) for k in partes[0][ap]}
            res[conc] = junto
            res.setdefault("periodos", periodos)
            if res["periodos"] != periodos:
                raise FinanzasFormatoError(f"el perfil {frec} de capital y el de interés no tienen los mismos períodos")
        out[frec] = res
    return out


# --------------------------------------------------------------------------------------------- informe (PDF)
def _leer_grafico(pagina) -> tuple[dict, dict]:
    """({rótulo de la leyenda: color}, {año: {color: millones}}) de un gráfico de barras vectorial del informe."""
    ws = pagina.extract_words()
    ticks = sorted((float(w["text"].replace(".", "")), (w["top"] + w["bottom"]) / 2) for w in ws
                   if re.fullmatch(r"\d{1,3}(\.\d{3})*", w["text"]) and w["x1"] < pagina.width * 0.12)
    if len(ticks) < 3:
        raise FinanzasFormatoError("gráfico del informe sin rótulos en el eje")
    (v0, y0), (v1, y1) = ticks[0], ticks[-1]
    if v0 != 0 or y1 >= y0:
        raise FinanzasFormatoError("eje del gráfico del informe con un formato desconocido")
    k = (v1 - v0) / (y0 - y1)
    for v, y in ticks:   # todos los rótulos sobre la misma recta
        if abs((y0 - y) * k - v) > (v1 - v0) * 0.005:
            raise FinanzasFormatoError("los rótulos del eje del gráfico del informe no son lineales")
    anios = [(int(w["text"]), (w["x0"] + w["x1"]) / 2) for w in ws
             if re.fullmatch(r"20\d\d", w["text"]) and w["top"] > y0]
    if len(anios) < 5:
        raise FinanzasFormatoError("gráfico del informe sin años en el eje")
    paso = min(b[1] - a[1] for a, b in zip(anios, anios[1:]))

    def col(r):
        c = r.get("non_stroking_color")
        return tuple(round(x, 3) for x in c) if isinstance(c, (list, tuple)) and len(c) == 3 else None
    barras, leyenda = {}, {}
    for r in pagina.rects:
        c = col(r)
        if c is None or len(set(c)) == 1:    # grises (líneas de la grilla) y blanco
            continue
        if r["top"] > y0 + 2:                 # debajo del eje: cuadrito de la leyenda
            near = sorted((w for w in ws if abs((w["top"] + w["bottom"]) / 2 - (r["top"] + r["bottom"]) / 2) < 6
                           and 0 <= w["x0"] - r["x1"] < 120), key=lambda w: w["x0"])
            txt = " ".join(w["text"] for w in near[:3])
            leyenda[txt] = c
            continue
        if abs(r["bottom"] - y0) > 1.5 and r["top"] < y1 - 2:
            continue
        cx = (r["x0"] + r["x1"]) / 2
        a, ax = min(anios, key=lambda t: abs(t[1] - cx))
        if abs(ax - cx) > paso / 2:
            raise FinanzasFormatoError("barra del gráfico del informe que no cae en ningún año")
        barras.setdefault(a, {}).setdefault(c, 0.0)
        barras[a][c] += (r["bottom"] - r["top"]) * k
    if not barras:
        raise FinanzasFormatoError("gráfico del informe sin barras")
    # El cuadrito de la leyenda puede tener un tono apenas distinto del de sus barras (pasa en el gráfico de interés
    # del sector privado): cada rótulo va al color de barra más cercano, uno a uno.
    colores = {c for b in barras.values() for c in b}
    asignado = {t: min(colores, key=lambda b: sum((x - y) ** 2 for x, y in zip(b, c))) for t, c in leyenda.items()}
    if len(set(asignado.values())) != len(asignado) or set(asignado.values()) != colores:
        raise FinanzasFormatoError(f"la leyenda del gráfico del informe no corresponde a sus barras: {list(leyenda)}")
    return asignado, barras


def _color(leyenda: dict, patron: str) -> tuple:
    cs = [c for t, c in leyenda.items() if re.match(patron, _norm(t))]   # el rótulo arranca así
    if len(cs) != 1:
        raise FinanzasFormatoError(f"la leyenda del gráfico del informe no tiene un único {patron!r}: {list(leyenda)}")
    return cs[0]


def parsear_informe(contenido: bytes) -> dict:
    """{"capital"|"interes": {año: {publico, privado, multilateral, privado_mn, privado_me}}} de los gráficos del
    informe trimestral, en millones de USD, con el control cruzado del sector privado."""
    import pdfplumber
    pdf = pdfplumber.open(io.BytesIO(contenido))
    graf = {}
    for i, p in enumerate(pdf.pages):    # de a una página, liberando cada una (el informe tiene ~40)
        try:
            if len(p.rects) < 50:            # sin barras: no es un gráfico
                continue
            t = _norm(p.extract_text() or "")
        finally:
            p.close()
        m = re.search(r"\b(CAPITAL|INTERES) ?-?[A-Z]{3}\. \d{4} A [A-Z]{3}\. \d{4}", t)
        if not m:
            continue
        conc = "capital" if m.group(1) == "CAPITAL" else "interes"
        if "ADMINISTRACION CENTRAL POR ACREEDOR" in t:
            graf[("acreedor", conc)] = i
        elif "EN PODER DEL SECTOR PRIVADO" in t:
            graf[("privado", conc)] = i

    def leer(i):
        p = pdf.pages[i]
        try:
            return _leer_grafico(p)
        finally:
            p.close()
    out = {}
    for conc in ("capital", "interes"):
        if ("acreedor", conc) not in graf or ("privado", conc) not in graf:
            raise FinanzasFormatoError(f"el informe no tiene los gráficos de {conc} por acreedor y del sector privado")
        ley, bar = leer(graf[("acreedor", conc)])
        cpub, cpriv, cmul = _color(ley, r"SECTOR PUBLICO"), _color(ley, r"SECTOR PRIVADO"), _color(ley, r"MULTILATERAL")
        ley2, bar2 = leer(graf[("privado", conc)])
        cmn, cme = _color(ley2, r"MONEDA NACIONAL"), _color(ley2, r"MONEDA EXTRANJERA")
        res = {}
        for a in sorted(set(bar) | set(bar2)):     # un año sin barras en un gráfico = 0 (se controla igual)
            b1, b2 = bar.get(a, {}), bar2.get(a, {})
            priv = b1.get(cpriv, 0.0)
            mn, me = b2.get(cmn, 0.0), b2.get(cme, 0.0)
            if abs(priv - (mn + me)) > max(TOL_GRAFICO, 0.01 * priv):
                raise FinanzasFormatoError(f"{conc} {a}: el sector privado del gráfico por acreedor ({priv:.0f}) no "
                                           f"coincide con el del gráfico por moneda ({mn + me:.0f})")
            res[str(a)] = {"publico": round(b1.get(cpub, 0.0), 1), "privado": round(priv, 1),
                           "multilateral": round(b1.get(cmul, 0.0), 1),
                           "privado_mn": round(mn, 1), "privado_me": round(me, 1)}
        out[conc] = res
    return out


def unir_tenedor(anual: dict, informe: dict) -> None:
    """Agrega la apertura "tenedor" al perfil anual (años del informe). La diferencia con el total del Excel es la
    deuda que el gráfico excluye (adelantos, letras intransferibles y letras con el sector público)."""
    for conc in ("capital", "interes"):
        tot = anual[conc]["total"]
        ten = {k: [] for k, *_ in APERTURAS["tenedor"]}
        for i, p in enumerate(anual["periodos"]):
            g = informe[conc].get(p)
            if g is None:
                for v in ten.values():
                    v.append(None)
                continue
            leido = g["publico"] + g["privado_mn"] + g["privado_me"] + g["multilateral"]
            fuera = tot[i] - leido
            if fuera < -max(TOL_GRAFICO, 0.01 * tot[i]):
                raise FinanzasFormatoError(f"{conc} {p}: el gráfico del informe ({leido:.0f}) supera el total del "
                                           f"Excel ({tot[i]:.0f})")
            ten["privado_me"].append(g["privado_me"])
            ten["privado_mn"].append(g["privado_mn"])
            ten["multilateral"].append(g["multilateral"])
            ten["publico"].append(g["publico"])
            ten["publico_fuera"].append(round(max(fuera, 0.0), 1))
        anual[conc]["tenedor"] = ten


# --------------------------------------------------------------------------------------------- caché y armado
def cargar_cache() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def actualizar() -> dict | None:
    """Perfil del trimestre más reciente: baja el Excel y el informe sólo si cambiaron los links. Si algo falla,
    devuelve la caché (con warning) o None."""
    import fetchers
    cache = cargar_cache()
    try:
        ln = links(fetchers._get(URL_PAGINA).content.decode("utf-8", errors="replace"))
        if cache and cache.get("links") == ln:
            return cache
        datos = parsear_excel(fetchers._get(ln["xlsx"]).content)
        unir_tenedor(datos["anual"], parsear_informe(fetchers._get(ln["pdf"]).content))
        nuevo = {"links": ln, "fecha": ln["fecha"], **datos}
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(nuevo, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  [finanzas] perfil de vencimientos al {ln['fecha']}")
        return nuevo
    except Exception as e:
        print(f"::warning title=Vencimientos de la deuda (Finanzas)::no se pudo actualizar ({type(e).__name__}: {e})"
              + (f"; se usa la caché al {cache.get('fecha')}" if cache else ""))
        return cache


def armar(datos: dict | None, hoy: date) -> dict | None:
    """Lo que dibuja el navegador: años desde el del cierre, meses desde el actual (el perfil es estático al cierre:
    los meses ya pasados se omiten). Sin meses vigentes, sólo la vista anual."""
    if not datos:
        return None
    an, me = datos["anual"], datos["mensual"]
    desde = f"{hoy.year}-{hoy.month:02d}"
    k = next((i for i, p in enumerate(me["periodos"]) if p >= desde), len(me["periodos"]))
    mensual = None
    if k < len(me["periodos"]):
        corte = lambda xs: xs[k:]
        mensual = {"periodos": me["periodos"][k:]}
        for conc in ("capital", "interes"):
            mensual[conc] = {"total": corte(me[conc]["total"]),
                             **{ap: {c: corte(v) for c, v in me[conc][ap].items()}
                                for ap in ("acreedor", "moneda", "instrumento")}}
    aps = {ap: [{"k": c, "es": es, "en": en, "color": col} for c, es, en, col in v] for ap, v in APERTURAS.items()}
    anio = next((p for p in an["periodos"] if int(p) > hoy.year), an["periodos"][0])
    i = an["periodos"].index(anio)
    resumen = {"anio": anio, "capital": an["capital"]["total"][i], "interes": an["interes"]["total"][i]}
    ten = an["capital"].get("tenedor")
    if ten and ten["privado_me"][i] is not None:
        resumen["privado"] = sum(an[c]["tenedor"][x][i] for c in ("capital", "interes")
                                 for x in ("privado_me", "privado_mn"))
    ult_ten = max((p for j, p in enumerate(an["periodos"]) if ten and ten["privado_me"][j] is not None), default=None)
    return {"fecha": datos["fecha"], "anual": an, "mensual": mensual, "aperturas": aps, "resumen": resumen,
            "ultimo_tenedor": ult_ten, "links": datos["links"], "rot_primero": rotulo_primer_anio(datos["fecha"], an)}


_MES_ES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
_MES_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def rotulo_primer_anio(fecha: str, anual: dict) -> dict | None:
    """El primer año del perfil anual es el del cierre y sólo cubre los meses que siguen al cierre (al 30/06/2026,
    jul-dic 2026): se rotula así para no leerlo como el año entero. Cierre al 31/12: el primer año ya es entero."""
    f = date.fromisoformat(fecha)
    if not anual["periodos"] or anual["periodos"][0] != str(f.year) or f.month == 12:
        return None
    yy = str(f.year)[2:]
    return {"es": f"{_MES_ES[f.month]}-dic {yy}", "en": f"{_MES_EN[f.month]}-Dec {yy}"}


# --------------------------------------------------------------------------------------------- HTML
def _n(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


NOTA_ES = ("Fuente: Secretaría de Finanzas, datos trimestrales de la deuda al {fecha} (perfil de vencimientos de "
           "capital e interés de la deuda bruta de la Administración Central en situación de pago normal). Perfil "
           "estático: la deuda vigente al cierre, con el tipo de cambio, el CER y las tasas de esa fecha; no incluye "
           "la deuda emitida después ni las renovaciones, y las letras que vencen pronto pesan mucho en el primer "
           "año. No incluye los Bopreales (son deuda del BCRA) ni el pago eventual de los cupones PBI. Por mes, "
           "desde el mes en curso hasta el último que publica Finanzas. Tenedor: Finanzas no lo publica en tablas; "
           "sale de los gráficos \"por acreedor\" y \"en poder del sector privado\" de su informe trimestral, leídos "
           "por el monitor de sus barras (sector privado de los dos gráficos coincidente dentro de USD 60 millones). "
           "Ese gráfico excluye los adelantos transitorios, las letras intransferibles y las letras con el sector "
           "público nacional: van como sector público, por diferencia con el total. Acreedor, moneda e instrumento, "
           "de las filas del Excel (instrumento según la denominación oficial de cada título).")
NOTA_EN = ("Source: Finance Secretariat, quarterly debt data as of {fecha} (principal and interest maturity profile of "
           "the Central Administration's gross debt in normal payment status). Static profile: debt outstanding at "
           "the cutoff, at that date's exchange rate, CER and interest rates; it excludes debt issued later and "
           "rollovers, and bills maturing soon weigh heavily in the first year. Excludes Bopreal bonds (BCRA debt) "
           "and any GDP-warrant payment. Monthly, from the current month to the last one published by the "
           "Secretariat. Holder: the Secretariat does not publish it in tables; it comes from the \"by creditor\" and "
           "\"held by the private sector\" charts in its quarterly report, read by the monitor from their bars "
           "(private sector in both charts matching within USD 60 million). That chart excludes BCRA advances, "
           "non-transferable bills and bills held by the national public sector: they are shown as public sector, by "
           "difference with the total. Creditor, currency and instrument from the spreadsheet rows (instrument from "
           "each security's official name).")

CSS = """<style>
.vd-sel { display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center; margin:6px 0 2px; font-size:14px; color:var(--texto-2); }
.vd-sel button { font:inherit; background:none; border:0; border-bottom:2px solid transparent; padding:4px 7px; cursor:pointer; color:var(--texto-2); }
.vd-sel button.on { color:var(--texto); font-weight:700; border-bottom-color:var(--principal-1); }
.vd-sel button[hidden] { display:none; }
.vd-box { position:relative; height:360px; margin:6px 0 4px; }
.vd-res { font-size:15px; margin:8px 0 2px; } .vd-res b { color:var(--principal-1); }
.vd-ley { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:13px; color:var(--texto-2); margin:4px 0; }
.vd-ley i { display:inline-block; width:12px; height:12px; margin-right:5px; vertical-align:-1px; }
@media (max-width:760px) { .vd-box { height:300px; } }
</style>"""

JS = r"""<script>
window.addEventListener('load', function () {
  const P = __PANEL__, en = () => document.documentElement.lang === 'en', L = (a, b) => en() ? b : a;
  const loc = () => window.LOC || 'es-AR', n = (v, d) => v.toLocaleString(loc(), {minimumFractionDigits:d, maximumFractionDigits:d});
  const MES = L(['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic'], ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']);
  const root = document.getElementById('vencimientos-deuda');
  const st = { frec:'anual', ap:'concepto', conc:'ambos' };
  const r = P.resumen;
  root.querySelector('.vd-res').innerHTML = L(
    `En ${r.anio} vencen <b>USD ${n((r.capital + r.interes) / 1000, 1)} mil millones</b> (capital ${n(r.capital / 1000, 1)}, interés ${n(r.interes / 1000, 1)})` +
      (r.privado != null ? `; <b>${n(r.privado / 1000, 1)}</b> con el sector privado.` : '.'),
    `<b>USD ${n((r.capital + r.interes) / 1000, 1)} billion</b> falls due in ${r.anio} (principal ${n(r.capital / 1000, 1)}, interest ${n(r.interes / 1000, 1)})` +
      (r.privado != null ? `; <b>${n(r.privado / 1000, 1)}</b> with private holders.` : '.'));
  if (!P.mensual) root.querySelector('[data-frec="mensual"]').hidden = true;
  const U = L('miles de millones de USD', 'USD billion');
  let g = null;
  function series() {
    const D = st.frec === 'anual' ? P.anual : P.mensual;
    let per = D.periodos, cats = P.aperturas[st.ap], ds;
    const conc = st.conc === 'ambos' ? ['capital', 'interes'] : [st.conc];
    if (st.ap === 'concepto') {
      ds = cats.map(c => ({ c, data: D[c.k].total }));
    } else {
      ds = cats.map(c => ({ c, data: per.map((_, i) => {
        let s = 0, nulo = false;
        conc.forEach(k => { const v = D[k][st.ap][c.k][i]; if (v == null) nulo = true; else s += v; });
        return nulo ? null : s; }) }));
    }
    if (st.ap === 'tenedor') {   // sólo los años con gráfico del informe
      const ult = per.indexOf(P.ultimo_tenedor) + 1;
      per = per.slice(0, ult); ds.forEach(d => d.data = d.data.slice(0, ult));
    }
    const lab = st.frec === 'anual' ? per.map((p, i) => i === 0 && P.rot_primero ? L(P.rot_primero.es, P.rot_primero.en) : p) : per.map(p => MES[+p.slice(5, 7) - 1] + '-' + p.slice(2, 4));
    return { lab, ds };
  }
  function dibujar() {
    if (st.frec === 'mensual' && st.ap === 'tenedor') st.ap = 'concepto';
    root.querySelectorAll('[data-frec]').forEach(b => b.classList.toggle('on', b.dataset.frec === st.frec));
    root.querySelectorAll('[data-ap]').forEach(b => { b.classList.toggle('on', b.dataset.ap === st.ap);
      if (b.dataset.ap === 'tenedor') b.hidden = st.frec === 'mensual'; });
    root.querySelector('.vd-conc').hidden = st.ap === 'concepto';
    root.querySelectorAll('[data-conc]').forEach(b => b.classList.toggle('on', b.dataset.conc === st.conc));
    const { lab, ds } = series();
    const vivos = ds.filter(d => d.data.some(v => v));
    root.querySelector('.vd-ley').innerHTML = vivos.map(d => `<span><i style="background:${d.c.color}"></i>${L(d.c.es, d.c.en)}</span>`).join('');
    if (g) g.destroy();
    g = new Chart(root.querySelector('canvas'), { type:'bar',
      data:{ labels:lab, datasets:vivos.map(d => ({ label:L(d.c.es, d.c.en), data:d.data.map(v => v == null ? null : v / 1000),
        backgroundColor:d.c.color, stack:'s', borderWidth:0 })) },
      options:{ responsive:true, maintainAspectRatio:false, animation:false,
        plugins:{ legend:{ display:false }, tooltip:{ mode:'index', intersect:false, filter:c => c.raw,
          callbacks:{ label:c => `${c.dataset.label}: ${n(c.raw, 2)}`,
            footer:it => L('Total: ', 'Total: ') + n(it.reduce((s, c) => s + (c.raw || 0), 0), 2) + ' ' + U } } },
        scales:{ x:{ stacked:true, grid:{ display:false } }, y:{ stacked:true, title:{ display:true, text:U } } } } });
    const t = root.querySelector('.vd-tenedor');
    t.hidden = st.ap !== 'tenedor';
  }
  root.querySelectorAll('[data-frec]').forEach(b => b.addEventListener('click', () => { st.frec = b.dataset.frec; dibujar(); }));
  root.querySelectorAll('[data-ap]').forEach(b => b.addEventListener('click', () => { st.ap = b.dataset.ap; dibujar(); }));
  root.querySelectorAll('[data-conc]').forEach(b => b.addEventListener('click', () => { st.conc = b.dataset.conc; dibujar(); }));
  dibujar();
});
</script>"""

BOTONES = {
    "frec": [("anual", "Por año", "By year"), ("mensual", "Por mes", "By month")],
    "ap": [("concepto", "Capital e interés", "Principal and interest"), ("tenedor", "Tenedor", "Holder"),
           ("acreedor", "Acreedor", "Creditor"), ("moneda", "Moneda", "Currency"),
           ("instrumento", "Instrumento", "Instrument")],
    "conc": [("ambos", "Capital + interés", "Principal + interest"), ("capital", "Sólo capital", "Principal only"),
             ("interes", "Sólo interés", "Interest only")],
}


def _botones(grupo: str) -> str:
    return "".join(f'<button type="button" data-{grupo}="{k}"{i18n.attr_en(en)}>{escape(es)}</button>'
                   for k, es, en in BOTONES[grupo])


def html(panel: dict | None) -> str:
    if not panel:
        return '<p class="nota">Perfil de vencimientos de la deuda no disponible en esta corrida.</p>'
    f = date.fromisoformat(panel["fecha"]).strftime("%d/%m/%Y")
    nota, nota_en = NOTA_ES.format(fecha=f), NOTA_EN.format(fecha=f)
    ln = panel["links"]
    fuentes = (f' <a href="{escape(ln["xlsx"])}">Excel</a> · <a href="{escape(ln["pdf"])}">'
               'informe trimestral</a>.')
    fuentes_en = f' <a href="{escape(ln["xlsx"])}">Spreadsheet</a> · <a href="{escape(ln["pdf"])}">quarterly report</a>.'
    ten = (f'Tenedor hasta {panel["ultimo_tenedor"]}, el último año de los gráficos del informe.'
           if panel.get("ultimo_tenedor") else "")
    ten_en = (f'Holder up to {panel["ultimo_tenedor"]}, the last year in the report\'s charts.'
              if panel.get("ultimo_tenedor") else "")
    return (CSS + '<div id="vencimientos-deuda">'
            f'<h3 class="sub"{i18n.attr_en("Central Administration debt maturities")}>'
            'Vencimientos de la deuda de la Administración Central</h3>'
            f'<p class="vd-res"></p>'
            f'<div class="vd-sel">{_botones("frec")}</div>'
            f'<div class="vd-sel"><span{i18n.attr_en("Breakdown:")}>Apertura:</span>{_botones("ap")}</div>'
            f'<div class="vd-sel vd-conc">{_botones("conc")}</div>'
            '<div class="vd-ley"></div><div class="vd-box"><canvas></canvas></div>'
            f'<p class="nota vd-tenedor" hidden{i18n.attr_en(ten_en)}>{escape(ten)}</p>'
            f'<p class="nota"{i18n.attr_en_html(escape(nota_en) + fuentes_en)}>{escape(nota)}{fuentes}</p></div>'
            + JS.replace("__PANEL__", json.dumps(panel, ensure_ascii=False)))
