"""
Tests de regresión del filtro de noticias del mail (Bloque 3 de PROMPT_mail_v3.md).

Cada caso es una nota REAL (título y bajada textuales, tomados de los feeds del
2026-11-05): los que "no tienen que pasar" son notas que se colaron en el mail y los que
"tienen que seguir pasando" protegen contra arreglar un caso rompiendo otro. Regla del
Bloque 3: todo ajuste de keywords arranca agregando acá el ejemplo real que lo justifica.

Correr con:  python -m unittest discover tests
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import enviar_mail as em  # noqa: E402

# Se colaron en el mail del 2026-11-05: Banco Central DE PARAGUAY, sin ninguna mención
# a Argentina -- 'banco central' contaba como contexto argentino.
PARAGUAY = [
    ('Instituciones paraguayas pidieron calma ante los rumores de nuevas intervenciones financieras',
     'La Asociación de Bancos del Paraguay, el Banco Central y legisladores salieron a contener el pánico bancario desatado tras la resolución de Ueno Bank, que dejó a casi 3 millones de ahorristas sin acceso a sus depósitos'),
    ('La Fiscalía de Paraguay pidió prisión preventiva para el fundador del intervenido Ueno Bank',
     'Miguel Vásquez, mayor accionista de la entidad clausurada por el Banco Central, compareció junto a otros siete directivos ante el Ministerio Público'),
    ('Santiago Peña anunció cambios en el Banco Central y una ley de emergencia para devolver los ahorros del Ueno Bank',
     'El mandatario paraguayo prometió pagos a los depositantes desde esta semana y advirtió que los responsables del colapso bancario ya responden ante la justicia'),
    ('Qué pasó en Paraguay con la intervención del Ueno Bank: ¿Es un corralito?',
     'La crisis de Ueno Bank provocó la detención de ocho ejecutivos y la renuncia del titular del Banco Central; hay preocupación por los depósitos de los ahorristas y fondos jubilatorios por US$380 millones'),
    ('El Senado de Paraguay aprobó adelantar el pago a los ahorristas de Ueno Bank en 24 horas: cómo cobrarán',
     'La Cámara Alta modificó la ley de garantía de depósitos para habilitar un anticipo de hasta 40 salarios mínimos. El Banco Central dividió a los depositantes en tres tramos, aunque aún faltan precisar fechas y requisitos'),
]

# Mismo error con el banco central de México (no llegó al mail por el corte en 6, pero pasaba).
MEXICO = [
    ('Analistas ven más riesgos que beneficios si Banxico decide recortar la tasa de interés',
     'Un ajuste a la baja en la tasa de interés se tomaría como sorpresivo en un momento en el que se desvanece el argumento del banco central de la holgura económica.'),
]

# Notas argentinas legítimas. La primera depende SOLO de 'banco central' como contexto argentino
# (por eso no se borra 'banco central' de la lista); la tercera menciona Brasil pero tiene
# contexto argentino propio. Las 4 últimas estaban en el mail del 2026-11-05.
AR_LEGITIMAS = [
    ('Tras dos días sin sumar divisas, el Banco Central volvió a comprar dólares',
     'La autoridad monetaria adquirió USD 9 millones luego de un comienzo de noviembre sin compras oficiales. Las reservas internacionales se acercaron a USD 50.500 millones'),
    ('La visita del Papa dejará hasta US$ 270 millones en la Argentina y ya impacta en el turismo',
     'Miles de turistas se preparan para un evento histórico con reservas colmadas, promociones y ciudades en alerta ante una ola de visitantes'),
    ('La incertidumbre política aleja a los inversores de los activos argentinos y el riesgo país alcanzó un nuevo máximo anual',
     'Los bonos soberanos no pudieron acoplarse al rally global de los mercados. A las dudas que generó la elección de Brasil ahora se suma la incertidumbre por el futuro respaldo de Estados Unidos al Gobierno en materia…'),
    ('Reactivar sin hacer un “plan platita”: qué medidas anunció el Gobierno para impulsar la economía y sostener el superávit',
     'Desde agosto, el ministro de Economía, Luis Caputo, encabezó una serie de anuncios para impulsar el nivel de actividad. Las nuevas iniciativas en las que trabaja el Banco Central y la Comisión Nacional de Valores…'),
    ('Fin del serrucho: el Santander proyecta cuatro años seguidos de crecimiento para Argentina y un "amortiguador" frente a los shocks',
     'En un contexto global condicionado por mayor deuda pública e inflación, los analistas sostienen que el país contará con un "colchón" inédito de dólares. Por qué Argentina es una "rara avis" en un contexto volátil.'),
]

# Notas internacionales sobre otro país (Brasil, México) que pasan el filtro internacional: la
# lista de 'otros países' se aplica SOLO en evaluar_ar, nunca en el filtro internacional.
INTL_OTRO_PAIS = [
    ('Telefónica Brasil negocia la compra del operador de fibra Vero en medio de la consolidación del sector',
     'Vivo busca ampliar su red fija en el país, aunque la compañía brasileña arrastra un fuerte endeudamiento'),
]

# Bloque 10c post-Twitter (decisión de Pedro del 08/12/2026): internacionales SÓLO de economía y mercados.
# No entran: la nota de los restos de indígenas salió en el mail del 07/12 (BBC Mundo; título textual, la bajada no
# quedó en el log); la de Bobby Pulido (05/11) es política, antes entraba por "Estados Unidos".
INTL_NO_ECONOMICAS = [
    ('Los restos de 6 indígenas devueltos por Francia a Sudamérica que rememoran la infame historia de los zoológicos humanos', ''),
    ('Quién es Bobby Pulido, la estrella de la música tejana que devolvió a los demócratas un condado de Texas fronterizo con México',
     'Su triunfo se suma a la ola que este martes llevó a los demócratas a hacerse con el control de ambas cámaras del Congreso de Estados Unidos y dejó victorias clave en Texas, incluidas la de Gina Hinojosa como gobernadora…'),
    ('Europa debate el envío de tropas a Ucrania', ''),   # "euro" es palabra entera: Europa no es economía
]
# Sí entran: las económicas del mail del 08/12 (El País, título textual).
INTL_ECONOMICAS = [
    ('La Reserva Federal se dispone a subir los tipos mientras Trump vuelve a la carga para que los baje', ''),
    ('La vieja economía de Wall Street recupera el brillo gracias a las dudas tecnológicas', ''),
]


class TestFiltroArgentina(unittest.TestCase):
    def test_paraguay_no_entra(self):
        for titulo, bajada in PARAGUAY:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_ar(titulo, bajada)
                self.assertFalse(entra, f"entró por {regla}: {detalle}")
                self.assertEqual(regla, "banco_central_otro_pais")

    def test_mexico_no_entra(self):
        for titulo, bajada in MEXICO:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_ar(titulo, bajada)
                self.assertFalse(entra, f"entró por {regla}: {detalle}")
                self.assertEqual(regla, "banco_central_otro_pais")

    def test_argentinas_legitimas_siguen_entrando(self):
        for titulo, bajada in AR_LEGITIMAS:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_ar(titulo, bajada)
                self.assertTrue(entra, f"quedó afuera por {regla}: {detalle}")

    def test_mexico_con_tilde(self):
        # "mexic" tiene que reconocer "México" (con tilde) además de "mexicano".
        entra, regla, _ = em.evaluar_ar("El Banco Central de México subió la tasa de interés", "")
        self.assertEqual((entra, regla), (False, "banco_central_otro_pais"))


class TestFiltroInternacional(unittest.TestCase):
    def test_notas_de_otro_pais_siguen_pasando(self):
        for titulo, bajada in INTL_OTRO_PAIS:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_intl(titulo, bajada)
                self.assertTrue(entra, f"quedó afuera por {regla}: {detalle}")

    def test_economicas_entran(self):
        for titulo, bajada in INTL_ECONOMICAS:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_intl(titulo, bajada)
                self.assertTrue(entra, f"quedó afuera por {regla}: {detalle}")

    def test_no_economicas_no_entran(self):
        for titulo, bajada in INTL_NO_ECONOMICAS:
            with self.subTest(titulo=titulo):
                entra, regla, _ = em.evaluar_intl(titulo, bajada)
                self.assertFalse(entra)
                self.assertIn(regla, ("sin_KW_ECONOMICO_INTL", "sin_KW_INTERNACIONAL"))

    def test_feeds_en_espanol(self):
        for u in em.FEEDS_INTERNACIONAL:
            self.assertNotRegex(u, r"economist|ft\.com|foreignpolicy|foreignaffairs|project-syndicate|news/business")


# Pre-lanzamiento (11/12/2026, pedido de Pedro): ~6 + ~6; economía, finanzas y mercados, más elecciones en países
# relevantes para Argentina (EE.UU., Brasil, China, UE y socios comerciales grandes); nada de cultura, sociedad,
# policiales o deportes; sin notas de "cotización del día". Todos los títulos son REALES, de los feeds del 05 al
# 11/12/2026 (data/noticias_log.jsonl y la corrida del 11/12).
INTL_GLOBALES_ENTRAN = [   # económicas sin nombre de país en KW_INTERNACIONAL: antes quedaban afuera
    ('Philip Lane: el BCE solo ayudará a Francia ante un pánico "injustificado" en los mercados', ''),
    ('América Latina crece 2.2% pero pierde terreno frente a otras regiones emergentes', ''),
    ('El acuerdo presupuestario de la UE debe alcanzarse antes de marzo, dice Macron', ''),
]
INTL_ELECCIONES_ENTRAN = [   # España y Francia son de la UE
    ('Elecciones en España: el conservador Partido Popular logra la victoria y podrá gobernar con el apoyo de la extrema derecha de Vox', ''),
    ('Regla de oro, presupuesto y elecciones: la inverosímil ruta de Francia hacia la estabilidad', ''),
]
INTL_NO_ENTRAN = [
    # elecciones o votaciones de países que no están entre los relevantes
    ('Gadi Eisenkot se convierte en el nuevo primer ministro de Israel en reemplazo de Netanyahu tras ganar la votación en el Parlamento', ''),
    ('Asfura cumple un año de su elección, pero la inflación golpea a Honduras', ''),
    # deportes ("selección" no es "elección")
    ('Así quedaron los grupos para el Mundial Femenino de Fútbol Brasil 2027: ¿contra quién se enfrenta tu selección?', ''),
    # mercado local de España (no es relevante para la Argentina)
    ('El Ibex se deja un 0,51% y pierde los 19.400 puntos', ''),
    ('Euríbor hoy, 11 de diciembre: rompe la racha bajista y se acerca de nuevo al 3,3%', ''),
    # cotización del día
    ('El precio del Bitcoin hoy, 11 de diciembre: el Bitcoin se recupera y asciende de los 47.000 dólares', ''),
    # cultura (pendiente marcado por Pedro el 05/11: entraba por "ee.uu" en la bajada)
    ('"Soy morra, cis y hetero, pero creo que es mejor tener menos novios y más amigas"',
     'La escritora mexicana y ganadora del Premio Biblioteca Breve 2026, conversa con BBC Mundo sobre su obra y cómo es vivir al lado de la frontera con EE.UU.'),
    ('La crítica de la BBC de "Dune: Parte 3": la última entrega de la trilogía es un éxito de taquilla "sorprendentemente sombrío" y "superficial"', ''),
]
AR_COTIZACION_DEL_DIA = [
    ('Plazo fijo: cuál es la tasa de interés banco por banco este viernes 11 de diciembre', ''),
]


class TestFiltroPreLanzamiento(unittest.TestCase):
    def test_globales_y_elecciones_entran(self):
        for titulo, bajada in INTL_GLOBALES_ENTRAN + INTL_ELECCIONES_ENTRAN:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_intl(titulo, bajada)
                self.assertTrue(entra, f"quedó afuera por {regla}: {detalle}")

    def test_no_entran(self):
        for titulo, bajada in INTL_NO_ENTRAN:
            with self.subTest(titulo=titulo):
                entra, regla, detalle = em.evaluar_intl(titulo, bajada)
                self.assertFalse(entra, f"entró: {detalle}")

    def test_cotizacion_del_dia_no_entra_en_argentina(self):
        for titulo, bajada in AR_COTIZACION_DEL_DIA:
            entra, regla, _ = em.evaluar_ar(titulo, bajada)
            self.assertEqual((entra, regla), (False, "cotizacion_del_dia"))

    def test_seis_y_seis(self):
        import inspect
        self.assertEqual(inspect.signature(em.obtener_noticias).parameters["n_ar"].default, 6)
        self.assertEqual(inspect.signature(em.obtener_noticias).parameters["n_intl"].default, 6)

    def test_dedup_por_palabras(self):
        ahora = datetime(2026, 12, 11)
        items = [dict(titulo="El BCE mantiene las tasas y advierte por la inflación en la eurozona", pub=ahora, rank=0),
                 dict(titulo="La eurozona: el BCE mantiene tasas, advierte inflación", pub=ahora, rank=1),
                 dict(titulo="China exporta más acero", pub=ahora, rank=0)]
        self.assertEqual([x["titulo"] for x in em._deduplicar(items)],
                         ["El BCE mantiene las tasas y advierte por la inflación en la eurozona", "China exporta más acero"])


class TestTopePorMedio(unittest.TestCase):
    # Caso real del 12/12/2026: 5 de las notas argentinas que entraban eran del evento "RDEco" de un mismo medio.
    def test_maximo_dos_por_medio(self):
        items = [dict(titulo=f"RDEco: nota {k}", feed="www.ambito.com") for k in range(5)] + [
            dict(titulo="Otra de Infobae", feed="www.infobae.com"), dict(titulo="Otra de Clarín", feed="www.clarin.com"),
            dict(titulo="Una más de Infobae", feed="www.infobae.com"), dict(titulo="Tercera de Infobae", feed="www.infobae.com")]
        elegidas, fuera = em._elegir(items, 6)
        self.assertEqual([x["titulo"] for x in elegidas],
                         ["RDEco: nota 0", "RDEco: nota 1", "Otra de Infobae", "Otra de Clarín", "Una más de Infobae"])
        self.assertEqual(len(fuera), 4)


class TestLogNoticias(unittest.TestCase):
    def test_conserva_solo_14_dias(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = em.LOG_NOTICIAS
            em.LOG_NOTICIAS = Path(tmp) / "noticias_log.jsonl"
            try:
                ahora = datetime.now(em.ZONA_AR)
                viejas = [{"corrida": (ahora - timedelta(days=d)).isoformat(timespec="seconds"), "titulo": f"hace {d} días"}
                          for d in (20, 14, 13, 1)]
                em.LOG_NOTICIAS.write_text("\n".join(json.dumps(v) for v in viejas) + "\nlinea corrupta\n", encoding="utf-8")
                em.escribir_log_noticias([dict(bloque="ar", titulo="hoy", fuente="x", link="#", entro=True, regla="entra", detalle=None)])
                titulos = [json.loads(l)["titulo"] for l in em.LOG_NOTICIAS.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(titulos, ["hace 13 días", "hace 1 días", "hoy"])
            finally:
                em.LOG_NOTICIAS = original


if __name__ == "__main__":
    unittest.main()
