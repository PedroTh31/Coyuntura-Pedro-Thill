"""Imagen fija para compartir (og:image / tarjeta de Twitter), ronda Twitter, Bloque 1, opción (a) de Pedro:
sin datos (no es un gráfico; la regla dura #2 sigue: los gráficos son Chart.js). 1200 × 630 px, colores de
tema.py. Se corre a mano UNA vez (`python og_imagen.py`, necesita Pillow, que NO está en requirements.txt:
el pipeline no la regenera) y la imagen queda versionada en docs/img/compartir.png. Volver a correrla si
cambia el nombre, la paleta o la tipografía.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from sitio import AUTOR, NOMBRE_SITIO
from tema import TEMA

SALIDA = Path(__file__).parent / "docs" / "img" / "compartir.png"
FUENTES = Path("C:/Windows/Fonts")


def _fuente(nombres, tam):
    for n in nombres:
        for base in (FUENTES, Path("/usr/share/fonts/truetype/dejavu")):
            if (base / n).exists():
                return ImageFont.truetype(str(base / n), tam)
    raise FileNotFoundError(f"ninguna de {nombres}")


def generar(salida: Path = SALIDA) -> Path:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), TEMA["fondo"])
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 300], fill=TEMA["principal_1"])
    serif = lambda t: _fuente(["georgiab.ttf", "DejaVuSerif-Bold.ttf"], t)
    serif_i = lambda t: _fuente(["georgiai.ttf", "DejaVuSerif.ttf"], t)
    sans = lambda t: _fuente(["arial.ttf", "DejaVuSans.ttf"], t)
    titulo, lugar = NOMBRE_SITIO.split(" · ")
    d.text((80, 92), titulo, font=serif(72), fill="#FFFFFF")
    d.text((80, 182), lugar, font=serif(72), fill="#FFFFFF")
    d.text((80, 340), "Los datos de la economía argentina, al día.", font=sans(40), fill=TEMA["texto"])
    d.text((80, 400), "Precios · actividad · empleo · dólar · tasas · fiscal · mercados", font=sans(30),
           fill=TEMA["texto_2"])
    d.text((80, 452), "Fuentes oficiales, calendario de publicaciones y descargas en CSV.", font=sans(30),
           fill=TEMA["texto_2"])
    d.text((80, 540), f"por {AUTOR}", font=serif_i(34), fill=TEMA["principal_1"])
    d.rectangle([0, H - 12, W, H], fill=TEMA["principal_1"])
    salida.parent.mkdir(parents=True, exist_ok=True)
    img.save(salida, optimize=True)
    return salida


if __name__ == "__main__":
    print(generar())
