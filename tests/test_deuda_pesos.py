"""Ronda post-Twitter, Bloque 10e: colocaciones del Tesoro en pesos (deuda_pesos.py). Sin red: fixtures reales de las
páginas de resultados de la Secretaría de Finanzas."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import deuda_pesos as D  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def leer(nombre):
    return (FIX / f"deuda_resultado_{nombre}.html").read_text(encoding="utf-8")


class TestParseo(unittest.TestCase):
    def test_resultado_normal(self):
        r = D.parsear(leer("2026-11-26"))
        self.assertEqual(len(r), 8)
        self.assertAlmostEqual(sum(x["ve"] for x in r), 26_713_608, delta=5)   # = total que publica la página
        s = r[0]
        self.assertEqual((s["ticker"], s["tipo"], s["vencimiento"], s["ve"]), ("S16F7", "fija", "2027-02-16", 7_000_000))
        tipos = {x["ticker"]: x["tipo"] for x in r}
        self.assertEqual(tipos["TZX28"], "cer")
        self.assertEqual(tipos["M10Y7"], "tamar")
        self.assertEqual(tipos["TMVE8"], "dual_tamar_dl")
        self.assertEqual(tipos["D12M7"], "dl")

    def test_nombre_partido_en_dos_celdas(self):
        """Página oficial del 29/07/2026: el TXMD8 tiene el año del vencimiento en la celda siguiente."""
        r = D.parsear(leer("2026-07-29"))
        txmd8 = next(x for x in r if x["ticker"] == "TXMD8")
        self.assertEqual((txmd8["vencimiento"], txmd8["ve"], txmd8["tipo"]), ("2028-12-15", 867_189, "dual_tamar_cer"))

    def test_tabla_repetida_y_dollar_linked_en_dolares(self):
        """25/02/2026: la tabla de BONCER está dos veces y el TZV27 dice "en dólares estadounidenses" pero está en la
        tabla de dólar linked; el AO27 (Bonar en dólares) queda afuera."""
        r = D.parsear(leer("2026-02-25"))
        self.assertEqual(sum(x["ticker"] == "TZX27" for x in r), 1)
        self.assertEqual(next(x for x in r if x["ticker"] == "TZV27")["tipo"], "dl")
        self.assertNotIn("AO27", [x["ticker"] for x in r])
        self.assertAlmostEqual(sum(x["ve"] for x in r), 6_743_573, delta=5)

    def test_con_conversion_solo_la_parte_por_efectivo(self):
        r = D.parsear(leer("2026-03-27"))
        self.assertAlmostEqual(sum(x["ve"] for x in r), 11_042_622, delta=5)

    def test_falla_ruidosa(self):
        with self.assertRaises(D.DeudaFormatoError):
            D.parsear("<html><p>sin tablas</p></html>")
        with self.assertRaises(D.DeudaFormatoError):
            D.tipo_de("LETRA DEL TESORO NACIONAL EN PESOS A TASA DESCONOCIDA CON VENCIMIENTO 1 DE ENERO DE 2027")
        malo = leer("2026-11-26").replace("$ 7.000.000", "$ 9.000.000", 2)   # la suma deja de cuadrar con el total
        with self.assertRaises(D.DeudaFormatoError):
            D.parsear(malo)

    def test_titulos(self):
        self.assertTrue(D.es_efectivo("Resultado de la licitación por efectivo de instrumentos del Tesoro Nacional"))
        self.assertTrue(D.es_efectivo("Resultado de la Licitación de Instrumentos del Tesoro Nacional en Pesos"))
        self.assertTrue(D.es_efectivo("Resultado de la licitación por efectivo de instrumentos del Tesoro Nacional "
                                      "denominados en pesos y dólar linked y de la conversión de TZX26"))
        self.assertFalse(D.es_efectivo("Resultado de la licitación para la conversión de la LELINK D30N6"))
        self.assertFalse(D.es_efectivo("Resultado de la segunda vuelta de la licitación de BONAR 2029 (AO29)"))


def _cache():
    t = lambda tk, tipo, vto, ve: {"ticker": tk, "nombre": tk, "tipo": tipo, "vencimiento": vto, "ve": ve}   # noqa: E731
    return {"u1": {"fecha": "2026-01-14", "titulo": "x", "titulos": [t("A", "fija", "2026-06-30", 1e6),
                                                                      t("B", "cer", "2028-06-30", 2e6)]},
            "u2": {"fecha": "2026-01-28", "titulo": "x", "titulos": [t("C", "tamar", "2027-12-15", 3e6),
                                                                      t("D", "dl", "2027-06-30", 4e6)]},
            "u0": {"fecha": "2025-12-10", "titulo": "x", "titulos": [t("Z", "fija", "2029-01-01", 9e6)]}}


class TestArmar(unittest.TestCase):
    def test_acumulado_por_corte(self):
        p = D.armar(_cache(), 2026, date(2026, 12, 9))
        self.assertEqual(p["fechas"], ["2026-01-14", "2026-01-28"])   # sólo el año pedido
        self.assertEqual(p["acum_total"], [3.0, 10.0])               # billones de $
        self.assertEqual(p["acum"]["oct27"]["cer"], [2.0, 2.0])
        self.assertEqual(p["acum"]["oct27"]["tamar"], [0.0, 3.0])     # dic-2027: después del corte de oct-2027
        self.assertEqual(p["acum"]["y28"]["tamar"], [0.0, 0.0])       # ... pero no del de 2028
        self.assertEqual([c["k"] for c in p["cortes"]], ["oct27", "y28"])
        self.assertAlmostEqual(p["resumen"]["oct27"]["pct"], 50.0)
        self.assertEqual((p["meses"][0], p["meses"][-1], len(p["meses"])), ("2026-06", "2028-06", 25))   # sin huecos
        self.assertEqual(p["venc"]["dl"][12], 4.0)                    # jun-2027
        self.assertEqual(sum(p["venc"]["dl"]), 4.0)

    def test_cortes_iguales_se_unen(self):
        c = _cache()
        c["u2"]["titulos"][0]["vencimiento"] = "2028-01-15"
        p = D.armar(c, 2026, date(2026, 12, 9))
        self.assertEqual([x["k"] for x in p["cortes"]], ["oct27"])
        self.assertEqual(p["cortes"][0]["es"], "Vence después de oct-2027 (desde ene-2028)")

    def test_html(self):
        h = D.html(D.armar(_cache(), 2026, date(2026, 12, 9)))
        self.assertIn('id="deuda-pesos"', h)
        self.assertIn("Secretaría de Finanzas", h)
        self.assertIn('data-en="Cutoff:"', h)
        self.assertIn("no disponibles", D.html(None))


class TestActualizar(unittest.TestCase):
    def test_baja_solo_lo_nuevo(self):
        pagina0 = [{"url": "n1", "fecha": date(2026, 11, 26), "titulo": "Resultado de la licitación por efectivo de instrumentos"},
                   {"url": "x", "fecha": date(2026, 11, 20), "titulo": "Otra noticia"}]
        pagina1 = [{"url": "n0", "fecha": date(2025, 12, 10), "titulo": "Resultado de la licitación por efectivo de instrumentos"}]
        pedidos = []

        def bajar(url):
            pedidos.append(url)
            return {"n1": leer("2026-11-26")}.get(url, url)
        listado = lambda html: pagina0 if html.endswith("page=0") else pagina1   # noqa: E731
        cache, nuevos = D.actualizar(bajar, listado, date(2026, 1, 1), {})
        self.assertEqual((nuevos, list(cache)), (1, ["n1"]))
        self.assertNotIn("n0", pedidos)                                  # de 2025: no se baja
        pedidos.clear()
        cache, nuevos = D.actualizar(bajar, listado, date(2026, 1, 1), cache)
        self.assertEqual(nuevos, 0)
        self.assertNotIn("n1", pedidos)                                  # ya en la caché


if __name__ == "__main__":
    unittest.main()
