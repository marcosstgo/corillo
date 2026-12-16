"""Convierte «corillo» en Outfit 700 a trazos SVG (con el espaciado de la fuente vía HarfBuzz)."""
import sys, json
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
src, texto, peso, tracking = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])  # tracking en milésimas de em
f = instantiateVariableFont(TTFont(src), {'wght': peso}); f.save('/tmp/claude-1001/s/148734039995/scratchpad/fuente-outfit/Outfit-%d.ttf' % peso)
data = open('/tmp/claude-1001/s/148734039995/scratchpad/fuente-outfit/Outfit-%d.ttf' % peso, 'rb').read()
face = hb.Face(data); font = hb.Font(face); upem = face.upem
buf = hb.Buffer(); buf.add_str(texto); buf.guess_segment_properties(); hb.shape(font, buf, {'kern': True, 'liga': True})
gs = f.getGlyphSet(); order = f.getGlyphOrder()
x = 0; partes = []
for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
    nombre = order[info.codepoint]
    pen = SVGPathPen(gs)
    gs[nombre].draw(TransformPen(pen, (1, 0, 0, -1, x + pos.x_offset, 0)))
    partes.append(pen.getCommands())
    x += pos.x_advance + tracking / 1000 * upem
x -= tracking / 1000 * upem
os2 = f['OS/2']
print(json.dumps({'d': ' '.join(partes), 'ancho': x, 'upem': upem, 'xh': os2.sxHeight, 'cap': os2.sCapHeight, 'asc': f['hhea'].ascent}))
