"""Imagen para compartir la página de Streamer Pro (WhatsApp, Facebook, X, Discord), en español y en inglés.

Uso:  python3 scripts/sp4_og.py
Sale: public/streamer-pro/v4/og-sp4-es.jpg y og-sp4-en.jpg (1200x630).
La captura real de la app va de fondo, oscurecida; el ícono, el nombre y la frase van en los 630 px del centro
porque WhatsApp a veces recorta la vista previa en cuadrado (lo mismo que news_cover.compartir).
El ícono sale del .ico de la app (repo marcosstgo/Streamer, StreamerPro4/StreamerPro4/Assets/streamer.ico),
copiado a scripts/assets/sp4-icono.png.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parent.parent
FONTS = REPO / 'scripts' / 'fonts'
OW, OH, COL = 1200, 630, 600
INK, BONE, NARANJA, MUTED = (8, 14, 40), (245, 248, 255), (255, 106, 61), (170, 185, 225)

TEXTOS = {
    'es': ('Programa gratis para hacer streaming', 'Twitch · YouTube · TikTok · Kick · Corillo', 'Windows · en español · sin anuncios'),
    'en': ('Free streaming software for Windows', 'Twitch · YouTube · TikTok · Kick · Corillo', 'Horizontal + vertical · no ads'),
}


def fuente(nombre, tam, peso):
    f = ImageFont.truetype(str(FONTS / nombre), tam)
    try: f.set_variation_by_axes([min(tam, 96), peso, 100] if nombre == 'bricolage.ttf' else [min(tam, 40), peso])
    except Exception: pass
    return f


def hacer(lang):
    sub, plataformas, extra = TEXTOS[lang]
    fondo = Image.open(REPO / 'public/streamer-pro/v4/ui-en-vivo.webp').convert('RGB')
    esc = max(OW / fondo.width, OH / fondo.height)
    fondo = fondo.resize((round(fondo.width * esc), round(fondo.height * esc)), Image.LANCZOS)
    x, y = (fondo.width - OW) // 2, (fondo.height - OH) // 2
    im = fondo.crop((x, y, x + OW, y + OH))
    mascara = Image.new('L', (OW, OH), 120)
    ImageDraw.Draw(mascara).rectangle((OW // 2 - COL // 2 - 30, 0, OW // 2 + COL // 2 + 30, OH), fill=215)
    im = Image.composite(Image.new('RGB', (OW, OH), INK), im, mascara.filter(ImageFilter.GaussianBlur(80)))
    d = ImageDraw.Draw(im)

    icono = Image.open(REPO / 'scripts/assets/sp4-icono.png').convert('RGBA').resize((112, 112), Image.LANCZOS)
    ft, fs, fp, fe = fuente('bricolage.ttf', 84, 800), fuente('bricolage.ttf', 38, 700), fuente('dmsans.ttf', 26, 600), fuente('dmsans.ttf', 24, 500)
    alto = 112 + 26 + 84 + 20 + 40 + 28 + 28 + 12 + 26
    yy = (OH - alto) // 2
    im.paste(icono, ((OW - 112) // 2, yy), icono); yy += 112 + 26
    # «Streamer Pro 4» con el 4 en anaranjado, centrado como un solo bloque
    a, b = 'Streamer Pro ', '4'
    w = d.textlength(a, font=ft) + d.textlength(b, font=ft)
    x0 = (OW - w) / 2
    d.text((x0, yy), a, font=ft, fill=BONE)
    d.text((x0 + d.textlength(a, font=ft), yy), b, font=ft, fill=NARANJA)
    yy += 84 + 20
    d.text((OW / 2, yy), sub, font=fs, fill=BONE, anchor='ma'); yy += 40 + 28
    d.text((OW / 2, yy), plataformas, font=fp, fill=NARANJA, anchor='ma'); yy += 28 + 12
    d.text((OW / 2, yy), extra, font=fe, fill=MUTED, anchor='ma')
    salida = REPO / f'public/streamer-pro/v4/og-sp4-{lang}.jpg'
    im.save(salida, 'JPEG', quality=86, optimize=True, progressive=True)
    return salida


if __name__ == '__main__':
    for l in TEXTOS: print(hacer(l))
