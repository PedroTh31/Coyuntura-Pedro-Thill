"""Ronda dic-26, Bloque 2: perfil de vencimientos de la deuda (vencimientos_deuda.py). Sin red."""
import copy
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import vencimientos_deuda as V  # noqa: E402
from deuda_tenedores import FinanzasFormatoError  # noqa: E402

PER = ["2027", "2028"]


def _filas(ajuste=0.0):
    """Hoja de perfil detallado chica, con la misma jerarquía que la de Finanzas (verificada el 22/12/2026)."""
    return [
        ("TOTAL ", [200.0 + ajuste, 100.0]),
        ("   CORTO PLAZO", [10.0, 0.0]),
        ("PRÉSTAMOS", [60.0, 30.0]),
        ("Organismos Internacionales", [40.0, 20.0]),
        (" . BIRF", [5.0, 2.0]), (" . BID", [10.0, 3.0]), (" . FMI", [20.0, 12.0]), (" . Otros", [5.0, 3.0]),
        ("Banca Comercial", [5.0, 0.0]),
        (" . En moneda extranjera", [5.0, 0.0]),
        ("     Otros", [5.0, 0.0]),          # un "Otros" que NO es el de los organismos
        ("Organismos Oficiales ", [15.0, 10.0]),
        ("ADELANTOS TRANSITORIOS BCRA", [10.0, 0.0]),
        ("TÍTULOS PÚBLICOS Y LETRAS DEL TESORO", [130.0, 70.0]),
        ("PAR", [3.0, 3.0]),
        ("Par/$+CER/T.Fija/2038", [2.0, 2.0]),
        ("Emisión Canje 2005", [2.0, 2.0]),
        ("Par/U$S/T.Fija/2038", [1.0, 1.0]),
        ("Leg. Nueva York", [1.0, 1.0]),
        ("BONO GLOBAL/U$S/STEP UP/09-07-2035", [20.0, 20.0]),
        ("BONCER/$/0%+CER/15-12-2027", [30.0, 0.0]),
        ("BONTE/DLK/30-06-2027", [7.0, 0.0]),
        ("BONTE DUAL CER/TAMAR/$/30-6-28", [0.0, 25.0]),
        ("BONCAP/$/15-01-2027", [20.0, 0.0]),
        ("LETRA INTRANSFERIBLE - BCRA", [0.0, 20.0]),
        ("Letras en Garantía", [1.0, 1.0]),
        ("LETRAS DEL TESORO", [48.0, 0.0]),
        (" . En moneda nacional", [48.0, 0.0]),
        ("OTROS (1)", [1.0, 1.0]),
        ("TOTAL DEUDA DENOMINADA EN PESOS", [117.0, 47.0]),
        ("     · Deuda ajustable por CER", [32.0, 27.0]),
        ("     · Deuda no ajustable por CER", [85.0, 20.0]),
        ("TOTAL DEUDA EN MONEDA EXTRANJERA", [83.0, 53.0]),
    ]


class TestTipoBono(unittest.TestCase):
    def test_por_denominacion(self):
        self.assertEqual(V.tipo_bono("BONO GLOBAL/U$S/STEP UP/09-07-2035"), "bonos_me")
        self.assertEqual(V.tipo_bono("BONO GLOBAL/EUR/0,125%/09-07-2030"), "bonos_me")
        self.assertEqual(V.tipo_bono("Discount/JPY/4,33%/2033"), "bonos_me")
        self.assertEqual(V.tipo_bono("BONCER/$/0%+CER/15-12-2027"), "bonos_cer")
        self.assertEqual(V.tipo_bono("CUASIPAR/$+CER/3,31%/2045"), "bonos_cer")
        self.assertEqual(V.tipo_bono("BONTE/DLK/30-06-2027"), "bonos_dl")
        self.assertEqual(V.tipo_bono("BONTE DUAL CER/TAMAR/$/30-6-28"), "bonos_otros")
        self.assertEqual(V.tipo_bono("BONCAP/$/TAMAR+6,5%/25-02-2028"), "bonos_otros")
        self.assertEqual(V.tipo_bono("BONTE /$/ BADLAR/22-12-2026"), "bonos_otros")

    def test_desconocido_falla(self):
        with self.assertRaises(FinanzasFormatoError):
            V.tipo_bono("BONO RARO/XYZ/2030")


class TestAperturas(unittest.TestCase):
    def test_aperturas_suman_el_total(self):
        a = V.aperturas_hoja(PER, _filas())
        self.assertEqual(a["total"], [200.0, 100.0])
        for ap in ("acreedor", "moneda", "instrumento"):
            suma = [round(sum(v[i] for v in a[ap].values()), 1) for i in range(2)]
            self.assertEqual(suma, a["total"], ap)
        self.assertEqual(a["acreedor"]["fmi"], [20.0, 12.0])
        self.assertEqual(a["acreedor"]["otros_org"], [5.0, 3.0])     # el de los organismos, no el de la banca
        self.assertEqual(a["acreedor"]["bcra"], [10.0, 20.0])         # adelantos + letra intransferible
        self.assertEqual(a["acreedor"]["titulos"], [130.0, 50.0])     # sin la letra intransferible
        self.assertEqual(a["instrumento"]["bonos_me"], [21.0, 21.0])  # Global + Par en dólares
        self.assertEqual(a["instrumento"]["bonos_cer"], [32.0, 2.0])  # BONCER + Par en pesos CER
        self.assertEqual(a["moneda"], {"me": [83.0, 53.0], "cer": [32.0, 27.0], "pesos": [85.0, 20.0]})

    def test_total_que_no_cierra_falla(self):
        with self.assertRaises(FinanzasFormatoError):
            V.aperturas_hoja(PER, _filas(ajuste=5.0))

    def test_falta_una_fila_falla(self):
        filas = [f for f in _filas() if not f[0].startswith("TOTAL DEUDA EN MONEDA")]
        with self.assertRaises(FinanzasFormatoError):
            V.aperturas_hoja(PER, filas)


def _anual():
    a = V.aperturas_hoja(PER, _filas())
    return {"periodos": PER, "capital": copy.deepcopy(a), "interes": copy.deepcopy(a)}


class TestTenedor(unittest.TestCase):
    def test_diferencia_va_como_sector_publico_fuera(self):
        an = _anual()
        g = {"publico": 50.0, "privado": 100.0, "multilateral": 40.0, "privado_mn": 70.0, "privado_me": 30.0}
        V.unir_tenedor(an, {"capital": {"2027": g}, "interes": {"2027": g}})
        t = an["capital"]["tenedor"]
        self.assertEqual(t["publico_fuera"], [10.0, None])     # 200 - (50 + 70 + 30 + 40); 2028 sin gráfico
        self.assertEqual(t["privado_me"], [30.0, None])

    def test_grafico_mayor_que_el_total_falla(self):
        an = _anual()
        g = {"publico": 150.0, "privado": 100.0, "multilateral": 40.0, "privado_mn": 70.0, "privado_me": 30.0}
        with self.assertRaises(FinanzasFormatoError):
            V.unir_tenedor(an, {"capital": {"2027": g}, "interes": {"2027": g}})


class _Pagina:
    """Página falsa de pdfplumber: palabras y rectángulos como los del informe de Finanzas."""
    width = 792

    def __init__(self, words, rects):
        self._w, self.rects = words, rects

    def extract_words(self):
        return self._w


def _w(text, x, y):
    return {"text": text, "x0": x, "x1": x + 20, "top": y - 4, "bottom": y + 4}


def _r(x, top, bottom, color):
    return {"x0": x, "x1": x + 8, "top": top, "bottom": bottom, "non_stroking_color": color}


class TestGrafico(unittest.TestCase):
    ROJO, VERDE, GRIS = (0.91, 0.243, 0.549), (0.506, 0.757, 0.494), (0.851, 0.851, 0.851)

    def _pagina(self, color_ley=None):
        # eje: 0 en y=400, 10.000 en y=200 (50 por punto)
        words = [_w("0", 40, 400), _w("5.000", 40, 300), _w("10.000", 40, 200),
                 _w("2026", 90, 410), _w("2027", 120, 410), _w("2028", 150, 410), _w("2029", 180, 410),
                 _w("2030", 210, 410), _w("Sector", 300, 450), _w("Privado", 325, 450), _w("Multilaterales", 450, 450)]
        rects = [_r(95, 300, 400, self.ROJO), _r(103, 380, 400, self.VERDE),     # 2026: 5.000 y 1.000
                 _r(125, 250, 400, self.ROJO),                                   # 2027: 7.500 (sin verde)
                 _r(100, 395, 396, self.GRIS),                                   # línea de grilla: se ignora
                 _r(285, 446, 454, color_ley or self.ROJO), _r(435, 446, 454, self.VERDE)]
        return _Pagina(words, rects)

    def test_calibra_con_el_eje(self):
        ley, bar = V._leer_grafico(self._pagina())
        self.assertEqual(ley["Sector Privado"], self.ROJO)
        self.assertAlmostEqual(bar[2026][self.ROJO], 5000.0)
        self.assertAlmostEqual(bar[2026][self.VERDE], 1000.0)
        self.assertAlmostEqual(bar[2027][self.ROJO], 7500.0)

    def test_leyenda_de_tono_apenas_distinto(self):
        ley, _ = V._leer_grafico(self._pagina(color_ley=(0.9, 0.25, 0.55)))
        self.assertEqual(ley["Sector Privado"], self.ROJO)
        self.assertEqual(V._color(ley, r"SECTOR PRIVADO"), self.ROJO)
        self.assertEqual(V._color(ley, r"MULTILATERAL"), self.VERDE)


class TestArmar(unittest.TestCase):
    def _datos(self):
        an = _anual()
        g = {"publico": 50.0, "privado": 100.0, "multilateral": 40.0, "privado_mn": 70.0, "privado_me": 30.0}
        V.unir_tenedor(an, {"capital": {"2027": g}, "interes": {"2027": g}})
        me = V.aperturas_hoja(["2026-11", "2026-12"], _filas())
        return {"fecha": "2026-06-30", "links": {"xlsx": "https://x/a.xlsx", "pdf": "https://x/b.pdf"},
                "anual": an, "mensual": {"periodos": ["2026-11", "2026-12"], "capital": me, "interes": me}}

    def test_meses_desde_el_actual_y_resumen(self):
        p = V.armar(self._datos(), date(2026, 12, 22))
        self.assertEqual(p["mensual"]["periodos"], ["2026-12"])
        self.assertEqual(p["mensual"]["capital"]["total"], [100.0])
        self.assertEqual(p["resumen"]["anio"], "2027")
        self.assertEqual(p["resumen"]["privado"], 200.0)            # (70 + 30) de capital y de interés
        self.assertEqual(p["ultimo_tenedor"], "2027")

    def test_rotulo_del_primer_anio_parcial(self):
        self.assertEqual(V.rotulo_primer_anio("2026-06-30", {"periodos": ["2026", "2027"]}),
                         {"es": "jul-dic 26", "en": "Jul-Dec 26"})                  # cierre 30/06: medio año
        self.assertIsNone(V.armar(self._datos(), date(2026, 12, 22))["rot_primero"])   # empieza en 2027: entero
        self.assertIsNone(V.rotulo_primer_anio("2026-12-31", {"periodos": ["2026", "2027"]}))
        self.assertIsNone(V.rotulo_primer_anio("2026-12-31", {"periodos": ["2027"]}))

    def test_sin_meses_vigentes(self):
        p = V.armar(self._datos(), date(2027, 3, 1))
        self.assertIsNone(p["mensual"])

    def test_html(self):
        h = V.html(V.armar(self._datos(), date(2026, 12, 22)))
        self.assertIn('id="vencimientos-deuda"', h)
        self.assertIn("data-en=", h)
        self.assertIn("https://x/b.pdf", h)
        self.assertIn("no disponible", V.html(None))


if __name__ == "__main__":
    unittest.main()
