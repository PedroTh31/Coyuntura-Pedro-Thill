"""Secciones del Bloque B3 en el mail diario (mail_agenda.py + enviar_mail.armar_html). Sin red."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import enviar_mail as M  # noqa: E402
import mail_agenda as MA  # noqa: E402

URL = "https://ejemplo/"


def _pub(periodo, estado="al_dia", **kw):
    base = {"nombre_corto": "IPC", "periodo": periodo, "titulo": "IPC de septiembre", "estado": estado,
            "linea": "sep-26 · ✓ al día · próximo 12/11, 16 h", "titulo_publicado": "IPC de septiembre",
            "publicado": "13/10, 16 h", "fuente": "INDEC", "ancla": "precios",
            "apertura": {"titular": "Inflación de septiembre: 1,9% mensual", "detalle": None,
                         "filas": [{"etiqueta": "Mensual", "valor": "1,9%", "ref": "agosto 1,7%", "var": "▲ 0,2 pp"}]}}
    base.update(kw)
    return base


def _grave(n, dias):
    return {"clave": f"{n}|may-26", "nombre": n, "texto": f"⏸ {n}: may-26 · sin datos nuevos hace 5 meses", "dias": dias}


def uc(fecha="2026-11-11", pubs=None, atrasados=None, graves=None, **cal):
    calendario = {"fecha": fecha, "estado": "ok", "bajado": None, "feriado_hoy": None, "primer_habil_semana": False,
                  "hoy": [], "semana": [{"dia": "jue 12/11", "hora": "16 h", "titulos": ["IPC de octubre"]}],
                  "hasta": "mar 17/11", "proxima": None}
    calendario.update(cal)
    return {"fecha": fecha, "agenda": {"calendario": calendario, "publicaciones": pubs or {},
                                       "atrasados": atrasados or [], "graves": graves or []}}


class TestSeleccion(unittest.TestCase):

    def test_primer_envio_inicializa_sin_anunciar(self):
        vista, est = MA.seleccionar(uc(pubs={"ipc": _pub("2026-09")}), "2026-11-11", {})
        self.assertEqual(vista["nuevos"], [])
        self.assertEqual(est["periodos_anunciados"], {"ipc": "2026-09"})

    def test_dato_nuevo_una_sola_vez(self):
        u = uc(fecha="2026-11-13", pubs={"ipc": _pub("2026-10")})
        vista, est = MA.seleccionar(u, "2026-11-13", {"periodos_anunciados": {"ipc": "2026-09"}})
        self.assertEqual([p["periodo"] for p in vista["nuevos"]], ["2026-10"])
        u = uc(fecha="2026-11-16", pubs={"ipc": _pub("2026-10")})
        vista, _ = MA.seleccionar(u, "2026-11-16", est)
        self.assertEqual(vista["nuevos"], [])

    def test_levantado_tarde_abre_igual_el_primer_dia_que_esta(self):
        est = {"periodos_anunciados": {"ipc": "2026-09"}}
        u = uc(fecha="2026-11-13", pubs={"ipc": _pub("2026-09", "publicado", linea="sep-26 · oct-26 publicado el 12/11, "
                                                     "entra en la próxima actualización", titulo_publicado="IPC de octubre")})
        vista, est2 = MA.seleccionar(u, "2026-11-13", est)
        self.assertEqual((vista["nuevos"], len(vista["pendientes"])), ([], 1))
        self.assertEqual(est2["periodos_anunciados"], {"ipc": "2026-09"})
        u = uc(fecha="2026-11-17", pubs={"ipc": _pub("2026-10")})
        vista, _ = MA.seleccionar(u, "2026-11-17", est2)
        self.assertEqual(len(vista["nuevos"]), 1)

    def test_trimestral_compara_strings_de_periodo(self):
        u = uc(pubs={"eph": _pub("2026Q3")})
        vista, _ = MA.seleccionar(u, "2026-11-11", {"periodos_anunciados": {"eph": "2026Q2"}})
        self.assertEqual(len(vista["nuevos"]), 1)

    def test_agenda_de_otro_dia_no_se_muestra(self):
        vista, est = MA.seleccionar(uc(fecha="2026-11-10"), "2026-11-11", {"periodos_anunciados": {"ipc": "2026-09"}})
        self.assertEqual(vista["calendario"], {"estado": "no_disponible"})
        self.assertEqual(est, {})   # no se toca lo anunciado

    def test_sin_ultima_corrida(self):
        vista, est = MA.seleccionar({}, "2026-11-11", {})
        self.assertEqual((vista["calendario"]["estado"], est), ("no_disponible", {}))

    def test_la_seleccion_no_arma_datos_demorados(self):
        graves = [_grave(f"S{i}", 400) for i in range(5)]
        atr = [{"clave": "a", "publicacion": "x", "texto": "t"}]
        vista, est = MA.seleccionar(uc(graves=graves, atrasados=atr, primer_habil_semana=True), "2026-11-11", {})
        self.assertFalse({"atrasados", "graves"} & set(vista))
        self.assertEqual(set(est), {"periodos_anunciados"})


class TestHtml(unittest.TestCase):
    """Mail rediseñado (Bloque 10c post-Twitter): Indicadores clave, Dato nuevo en una línea, Agenda (hoy y esta
    semana, máx. 5), noticias y pie con la baja."""

    def html(self, u, hoy="2026-11-11", est=None, **kw):
        vista, _ = MA.seleccionar(u, hoy, est or {})
        return M.armar_html([], [], [], agenda=vista, **kw)

    def test_dia_sin_publicaciones(self):
        h = self.html(uc())
        self.assertIn("Hoy: sin publicaciones.", h)
        self.assertIn("IPC de octubre", h)
        self.assertIn("Ver agenda completa →", h)
        self.assertIn(f"{M.DASHBOARD_URL}calendario/", h)
        self.assertNotIn("Datos demorados", h)

    def test_hoy(self):
        h = self.html(uc(hoy=[{"titulo": "IPC de octubre", "fuente": "INDEC", "hora": "16 h"}]))
        self.assertIn(">Hoy</td>", h)
        self.assertNotIn("Hoy: sin publicaciones.", h)

    def test_orden_de_las_secciones(self):
        u = uc(fecha="2026-11-13", pubs={"ipc": _pub("2026-10", url="serie/inflacion-mensual/")})
        h = self.html(u, "2026-11-13", {"periodos_anunciados": {"ipc": "2026-09"}})
        pos = [h.index(x) for x in ("Dato nuevo", "Agenda", "Noticias de Argentina", "Noticias internacionales",
                                     "Ver el radAR completo")]
        self.assertEqual(pos, sorted(pos))
        self.assertIn("Inflación de septiembre: 1,9% mensual", h)
        self.assertIn(f'{M.DASHBOARD_URL}serie/inflacion-mensual/', h)
        self.assertNotIn("El día en 5 datos", h)

    def test_datos_demorados_nunca_va_en_el_mail(self):
        # Decisión de Pedro del 11/11/2026: ni con atrasados ni con series sin datos hace más de un año.
        graves = [_grave(f"S{i}", 400 + i) for i in range(6)]
        atr = [{"clave": f"a{i}", "publicacion": "x", "texto": f"Serie {i} · ⚠ atrasado"} for i in range(5)]
        h = self.html(uc(graves=graves, atrasados=atr))
        for txt in ("Datos demorados", "⚠ atrasado", "sin datos nuevos hace", "calendario/#demorados"):
            self.assertNotIn(txt, h)

    def test_dato_nuevo_sin_card_no_tiene_link(self):
        u = uc(pubs={"emae": _pub("2026-09", ancla=None)})
        h = self.html(u, est={"periodos_anunciados": {"emae": "2026-08"}})
        self.assertIn("Dato nuevo", h)
        self.assertNotIn("Inflación de septiembre: 1,9% mensual</a>", h)

    def test_publicado_sin_incorporar_no_va(self):
        u = uc(pubs={"ipc": _pub("2026-09", "publicado", titulo_publicado="IPC de octubre")})
        h = self.html(u, est={"periodos_anunciados": {"ipc": "2026-09"}})
        self.assertNotIn("entra en la próxima actualización", h)
        self.assertNotIn("Dato nuevo", h)

    def test_semana_vacia(self):
        h = self.html(uc(semana=[], hasta="mar 01/12",
                         proxima={"titulo": "IPC de noviembre", "dia": "mar 15/12", "hora": "16 h"}))
        self.assertIn("Sin eventos en lo que queda de la semana. Próxima: IPC de noviembre · mar 15/12 · 16 h.", h)

    def test_calendario_no_disponible(self):
        h = self.html(uc(estado="no_disponible"))
        self.assertIn("Calendario del INDEC no disponible hoy: no se muestran fechas de publicación.", h)

    def test_cache_vieja(self):
        h = self.html(uc(estado="cache_vieja", bajado="02/11"))
        self.assertIn("Fechas según el calendario del INDEC bajado el 02/11 (no se pudo actualizar desde entonces).", h)

    def test_feriado(self):
        h = self.html(uc(feriado_hoy="Visita de Su Santidad el Papa León XIV"))
        self.assertIn("Hoy es feriado (Visita de Su Santidad el Papa León XIV): no publica el INDEC ni operan el "
                      "BCRA y BYMA.", h)

    def test_sin_agenda(self):
        h = M.armar_html([], [], [])
        self.assertNotIn("Agenda", h)
        self.assertIn("Ver el radAR completo →", h)

    def test_baja(self):
        h = self.html(uc(), baja="remitente@ejemplo.com")
        self.assertIn('href="mailto:remitente@ejemplo.com?subject=BAJA"', h)
        self.assertIn("Darme de baja", h)
        self.assertIn("respondé este mail con el asunto BAJA", M.armar_html([], [], []))


class TestAgendaCompacta(unittest.TestCase):
    def test_maximo_5_por_relevancia_en_orden_de_fecha(self):
        semana = [
            {"dia": "mié 09/12", "hora": "", "titulos": ["Pagos de deuda: vencen TTD26"], "fuente": "Deuda"},
            {"dia": "mié 09/12", "hora": "16 h", "titulos": ["IPI manufacturero de octubre", "ISAC de octubre"]},
            {"dia": "mié 09/12", "hora": "16:00 AR (14:00 ET)", "titulos": ["Decisión de tasa (FOMC)"], "fuente": "FED"},
            {"dia": "mié 09/12", "hora": "", "titulos": ["Informe Monetario Mensual"], "fuente": "BCRA"},
            {"dia": "jue 10/12", "hora": "", "titulos": ["Decisión de tasa (BoE)"], "fuente": "BoE"},
            {"dia": "vie 11/12", "hora": "", "titulos": ["Licitación del Tesoro — 11/12"], "fuente": "Finanzas"},
            {"dia": "vie 11/12", "hora": "", "titulos": ["Resultado fiscal de noviembre"], "fuente": "Hacienda"},
        ]
        ev = MA.seleccion_agenda({"hoy": [], "esta_semana": semana})
        self.assertEqual([e["org"] for e in ev], ["INDEC", "FED", "BCRA", "Finanzas", "Hacienda"])
        h = MA.html_calendario({"calendario": {"estado": "ok", "hoy": [], "esta_semana": semana}}, "https://x/calendario/")
        self.assertIn("IPI manufacturero de octubre · ISAC de octubre", h)
        self.assertNotIn("Pagos de deuda", h)
        self.assertNotIn("BoE", h)
        self.assertNotIn("Próxima semana", h)


class TestIndicadores(unittest.TestCase):
    def df(self):
        import pandas as pd
        filas = []
        def serie(n, u, vals, desde="2026-12-03", freq="B"):
            for f, v in zip(pd.date_range(desde, periods=len(vals), freq=freq), vals):
                filas.append({"fecha": f, "indicador": n, "valor": v, "unidad": u})
        serie("Dólar oficial", "$/USD (venta)", [1600, 1645])
        serie("Dólar blue", "$/USD (venta)", [1660, 1660])
        serie("Brecha cambiaria (CCL/oficial)", "%", [6.0, 6.33])
        serie("Riesgo país (EMBI)", "puntos básicos", [923, 951], desde="2026-12-02")
        serie("Reservas internacionales (BCRA)", "millones de USD", [49371, 48805])
        serie("S&P MERVAL", "puntos", [81288, 83318])
        serie("Inflación mensual (IPC)", "% mensual", [1.9, 2.2], desde="2026-09-30", freq="ME")
        return pd.DataFrame(filas)

    def test_filas(self):
        f = {x["nombre"]: x for x in M.resumen_indicadores(self.df())}
        self.assertEqual((f["Dólar oficial"]["valor"], f["Dólar oficial"]["var"]), ("$ 1.645", "▲ 2,8%"))
        self.assertEqual(f["Dólar oficial"]["color"], M.TEMA["negativo"])          # sube el dólar: empeora
        self.assertEqual(f["Dólar blue"]["var"], "= 0,0%")
        self.assertEqual(f["Dólar blue"]["color"], M.TEMA["texto_3"])
        self.assertEqual(f["Brecha cambiaria (CCL/oficial)"]["var"], "▲ 0,3 pp")
        self.assertEqual((f["Riesgo país (EMBI)"]["valor"], f["Riesgo país (EMBI)"]["unidad"],
                          f["Riesgo país (EMBI)"]["var"]), ("951", "pb", "▲ 28 pb"))
        self.assertEqual(f["Reservas internacionales (BCRA)"]["var"], "▼ 1,1%")
        self.assertEqual(f["Reservas internacionales (BCRA)"]["color"], M.TEMA["negativo"])   # bajan: empeora
        self.assertEqual(f["S&P MERVAL"]["var"], "en revisión")                    # aviso en el yaml
        self.assertEqual(f["Inflación mensual (IPC)"]["var"], "▲ 0,3 pp")
        self.assertNotIn("Dólar CCL", f)                                           # sin datos: no hay fila
        self.assertLessEqual(len(M.INDICADORES_MAIL), 10)
        self.assertEqual(f["Dólar oficial"]["grupo"], "Dólar")

    def test_emae_contra_un_anio_antes_y_tamar_sin_juicio(self):
        import pandas as pd
        df = pd.DataFrame([{"fecha": pd.Timestamp(f), "indicador": "EMAE (actividad económica)", "valor": v, "unidad": "índice"}
                           for f, v in [("2025-09-01", 150.0), ("2026-08-01", 170.0), ("2026-09-01", 153.0)]] +
                          [{"fecha": pd.Timestamp(f), "indicador": "Tasa TAMAR (total bancos)", "valor": v, "unidad": "%"}
                           for f, v in [("2026-12-02", 24.0), ("2026-12-03", 24.56)]])
        f = {x["nombre"]: x for x in M.resumen_indicadores(df)}
        self.assertEqual(f["EMAE (actividad económica)"]["var"], "")              # serie original: sin m/m
        self.assertEqual(f["EMAE (actividad económica)"]["var2"], "▲ 2,0% i.a.")
        self.assertEqual(f["EMAE (actividad económica)"]["color2"], M.VERDE)
        self.assertEqual(f["Tasa TAMAR (total bancos)"]["var"], "▲ 0,6 pp")
        self.assertEqual(f["Tasa TAMAR (total bancos)"]["color"], M.TEMA["texto_3"])   # sin juicio
        self.assertIn(">Tasas y riesgo</td>", M.armar_html(list(f.values()), [], []))

    def test_html_fecha_si_no_es_la_rueda(self):
        h = M.armar_html(M.resumen_indicadores(self.df()), [], [])
        self.assertIn("cierre del viernes 04/12", h)
        self.assertIn("Riesgo país<span", h)
        self.assertIn(" · 03/12</span>", h)        # el riesgo país es de la rueda anterior
        self.assertIn(" · oct</span>", h)          # la inflación lleva el mes
        self.assertIn(M.VERDE, M.armar_html([dict(nombre="x", rotulo="x", valor="1", unidad="", fecha="2026-12-04",
                                                  mensual=False, var="▲ 1,0%", color=M.VERDE)], [], []))


class TestDosColumnas(unittest.TestCase):
    """Infra de lanzamiento, Bloque 3: vs. rueda anterior y vs. 1 semana; en las mensuales, i.a."""

    def df(self):
        import pandas as pd
        filas = []
        for f, v in zip(pd.bdate_range("2026-12-01", "2026-12-11"), [1600, 1610, 1620, 1630, 1640, 1650, 1660, 1670, 1680]):
            filas.append({"fecha": f, "indicador": "Dólar oficial", "valor": v, "unidad": "$/USD (venta)"})
        for f, v in [("2026-12-01", 920), ("2026-12-03", 900), ("2026-12-10", 950)]:   # huecos: semana por fecha
            filas.append({"fecha": pd.Timestamp(f), "indicador": "Riesgo país (EMBI)", "valor": v, "unidad": "puntos básicos"})
        for f, m, ia in [("2025-10-31", 2.7, 31.3), ("2026-09-30", 1.9, 30.1), ("2026-10-31", 2.2, 29.5)]:
            filas.append({"fecha": pd.Timestamp(f), "indicador": "Inflación mensual (IPC)", "valor": m, "unidad": "% mensual"})
            filas.append({"fecha": pd.Timestamp(f), "indicador": "Inflación interanual (IPC)", "valor": ia, "unidad": "% i.a."})
        return pd.DataFrame(filas)

    def test_semana_por_fecha(self):
        f = {x["nombre"]: x for x in M.resumen_indicadores(self.df())}
        # 11/12 vs 04/12 (7 días corridos antes): 1680 / 1630
        self.assertEqual(f["Dólar oficial"]["var"], "▲ 0,6%")
        self.assertEqual(f["Dólar oficial"]["var2"], "▲ 3,1%")
        self.assertEqual(f["Dólar oficial"]["color2"], M.TEMA["negativo"])
        # riesgo país del 10/12: el último dato de hasta el 03/12
        self.assertEqual(f["Riesgo país (EMBI)"]["var2"], "▲ 50 pb")

    def test_mensual_ia(self):
        f = {x["nombre"]: x for x in M.resumen_indicadores(self.df())}
        self.assertEqual(f["Inflación mensual (IPC)"]["var"], "▲ 0,3 pp")
        self.assertEqual(f["Inflación mensual (IPC)"]["var2"], "i.a. 29,5%")

    def test_sin_semana_raya(self):
        import pandas as pd
        df = pd.DataFrame([{"fecha": pd.Timestamp("2026-12-10"), "indicador": "Dólar blue", "valor": 1660, "unidad": "$"},
                           {"fecha": pd.Timestamp("2026-12-11"), "indicador": "Dólar blue", "valor": 1670, "unidad": "$"}])
        h = M.armar_html(M.resumen_indicadores(df), [], [])
        self.assertIn("vs. rueda<br>anterior", h)
        self.assertIn("vs. 1<br>semana", h)
        self.assertIn(">—</td>", h)


class TestRegistro(unittest.TestCase):

    def test_registrar_envio_mergea_el_estado(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "mail_enviado.json"
            ruta.write_text(json.dumps({"fecha": "2026-11-11", "periodos_anunciados": {"ipc": "2026-09"},
                                        "graves_vistos": ["X|may-26"]}), encoding="utf-8")
            with mock.patch.object(M, "MAIL_ENVIADO", ruta), mock.patch.object(M, "RAIZ", Path(d)):
                M.registrar_envio(False, {})   # agenda no disponible: se conserva lo anterior
                datos = json.loads(ruta.read_text(encoding="utf-8"))
                self.assertEqual(datos["periodos_anunciados"], {"ipc": "2026-09"})
                M.registrar_envio(False, {"periodos_anunciados": {"ipc": "2026-10"}})
                datos = json.loads(ruta.read_text(encoding="utf-8"))
                self.assertEqual(datos["periodos_anunciados"], {"ipc": "2026-10"})
                self.assertNotIn("graves_vistos", datos)   # era de "Datos demorados", que ya no va en el mail


if __name__ == "__main__":
    unittest.main()
