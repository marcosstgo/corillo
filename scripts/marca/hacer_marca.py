import json
from fontTools.ttLib import TTFont
from fontTools.pens.boundsPen import BoundsPen
wm = json.load(open('wm.json'))
# límites reales del texto (fuente instanciada a 700)
f = TTFont('fuente-outfit/Outfit-700.ttf'); gs = f.getGlyphSet()
xh = wm['xh']; ancho = wm['ancho']
yb = []  # altura de la «l» y bajada
for g in ('l','o'):
    bp = BoundsPen(gs); gs[g].draw(bp); yb.append(bp.bounds)
top = -yb[0][3]          # la «l» sube hasta aquí (negativo = arriba)
bot = -min(b[1] for b in yb)   # el «o» baja un poco de la línea
NOCHE, HUESO, NARANJA = '#06143f', '#f5f8ff', '#ff6a3d'
# símbolo: cinco puntos en «C»; en unidades del símbolo (0-100)
P = [(67,79.4),(33,79.4),(16,50),(33,20.6)]; N = (67,20.6); R = 11.5
def puntos(color, cx, cy, s, r=R):   # s = escala, (cx,cy) = esquina del cuadro 100x100
    c = ''.join(f'<circle cx="{cx+x*s:.1f}" cy="{cy+y*s:.1f}" r="{r*s:.1f}" fill="{color}"/>' for x,y in P)
    return c + f'<circle cx="{cx+N[0]*s:.1f}" cy="{cy+N[1]*s:.1f}" r="{r*s:.1f}" fill="{NARANJA}"/>'
# tamaño del símbolo: su alto visible (81.8 de 100) = 1.65 × altura de la x
s = 1.5 * xh / 81.8
vis_x0, vis_x1, vis_y0, vis_y1 = 4.5*s, 78.5*s, 9.1*s, 90.9*s
cy_x = -xh/2                                  # centro de la altura de la x
sy = cy_x - 50*s                               # esquina superior del cuadro del símbolo
sx = -vis_x0
hueco = 0.30 * xh * 1.0 + 60                   # aire entre símbolo y texto
tx = vis_x1 - vis_x0 + hueco
y0 = min(sy + vis_y0, top); y1 = max(sy + vis_y1, bot)
W = tx + ancho; H = y1 - y0
def logo(texto, nombre):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {y0:.1f} {W:.1f} {H:.1f}" role="img" aria-label="Corillo">'
           f'<title>Corillo</title>{puntos(texto, sx, sy, s)}'
           f'<path transform="translate({tx:.1f} 0)" fill="{texto}" d="{wm["d"]}"/></svg>')
    open(f'marca-final/{nombre}.svg','w').write(svg)
logo(HUESO, 'corillo-logo')            # para fondos oscuros (el normal)
logo(NOCHE, 'corillo-logo-oscuro')     # para fondos claros
def simbolo(color, nombre, fondo=None, rx=0, pad=0.0, r=R):
    t = 100; inner = t*(1-2*pad); s2 = inner/100
    # centrar el contenido visible (4.5..78.5 x, 9.1..90.9 y)
    x0, x1, y0b, y1b = 16-r, 67+r, 20.6-r, 79.4+r
    vw, vh = (x1-x0)*s2, (y1b-y0b)*s2
    k = min(1, inner/max(vw, vh)*s2) if False else 1
    cx = (t-vw)/2 - x0*s2; cy = (t-vh)/2 - y0b*s2
    bg = f'<rect width="100" height="100" rx="{rx}" fill="{fondo}"/>' if fondo else ''
    open(f'marca-final/{nombre}.svg','w').write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" aria-label="Corillo"><title>Corillo</title>{bg}{puntos(color, cx, cy, s2, r)}</svg>')
simbolo(HUESO, 'corillo-simbolo')
simbolo(NOCHE, 'corillo-simbolo-oscuro')
simbolo(HUESO, 'favicon', NOCHE, 20, .05, 16.5)   # pequeño: puntos más gordos
simbolo(HUESO, 'icono-app', NOCHE, 0, .22)        # sin esquinas: el teléfono las recorta
simbolo(HUESO, 'avatar-discord', NOCHE, 0, .25)   # Discord lo recorta en círculo
print('logo', round(W), 'x', round(H), 'relación', round(W/H,2))
