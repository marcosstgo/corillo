#!/usr/bin/env python3
"""update-eventos.py — eventos en Puerto Rico para corillo.live/eventos/ y El Bochinchero (1-nov-2026; lista ampliada el 28-dic-2026).

Qué entra (aprobado por Marcos el 28-dic-2026), y su `tipo`:
  convenciones  convenciones, geek y eSports (videojuegos, anime, cómics, cosplay, torneos)
  cine          festivales de cine
  cultura       festivales culturales y de pueblos
  musica        música: gamer/anime, festivales grandes y conciertos importantes
  tecnologia    tecnología y creadores
Fuera: político, religioso, privado, y lo que no tenga fuente confirmable (sin fuente_url no entra, ni siquiera lo propio).

Fuente automática: el calendario público del Salón de la Fama del Gaming en Puerto Rico (se usan solo los hechos: nombre, fecha
y lugar; siempre con crédito y enlace). Fuente a mano: src/data/eventos-propios.json, verificada con el organizador, que gana.

Lo que solo sale del calendario queda confirmado=false: se enseña en la página con esa advertencia, pero el bot no lo dice y Google no
lo recibe como Event. Se saltan cartas y ligas de tienda (TCG, VGC, Pokémon): Marcos quiere eventos de videojuegos.
No usar fuentes que bloqueen programas (Discover Puerto Rico, Ticketera) ni copiar texto de Yo Soy Un Gamer sin su permiso escrito.

Uso:  python3 scripts/update-eventos.py [--publicar]   (--publicar = si cambió, commit + publicar_corillo.sh main)
      python3 scripts/update-eventos.py --probar      (lee el calendario y enseña qué entra y qué no; no escribe nada)
"""
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

REPO = Path(os.environ.get('CORILLO_REPO', Path.home() / 'Corillo/web'))
SALIDA = REPO / 'src/data/eventos.json'
PROPIOS = REPO / 'src/data/eventos-propios.json'
PASADOS = REPO / 'src/data/eventos-pasados.json'   # confirmados que ya pasaron: su ficha se queda (8-dic-2026)
SERVER = Path.home() / 'Corillo/server/scripts/server'
FUENTE_NOMBRE = 'Salón de la Fama del Gaming en Puerto Rico'
FUENTE_URL = 'https://salonfamagamingpr.org/calendario-de-eventos-de-videojuegos-y-esports-en-puerto-rico/'
API = 'https://salonfamagamingpr.org/wp-json/wp/v2/pages'
AGENTE = 'Mozilla/5.0 (compatible; CorilloBot/1.0; +https://corillo.live)'
ZONA = ZoneInfo('America/Puerto_Rico')
MESES = {m: i + 1 for i, m in enumerate(['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre',
                                         'octubre', 'noviembre', 'diciembre'])}
MINIMO_FILAS = 10            # menos que esto: la página cambió; mejor fallar y avisar que borrar los eventos

_VIDEOJUEGOS = re.compile(r'videojuego|e-?sports?\b|\bgaming\b|\bgamer|\barcade\b|\bfgc\b|fighting game|lan party|street fighter|tekken|'
                          r'smash bros|mortal kombat|guilty gear|2xko|call of duty|warzone|fortnite|valorant|rocket league|apex legends|'
                          r'battlefield|league of legends|counter-?strike|overwatch|rainbow six|\bpubg\b|\bea sports\b|\bfc ?2\d\b|nba ?2k|'
                          r'\bsmash\b|mlb the show|\be-?baseball\b|madden', re.I)
_NO = re.compile(r'\bTCG\b|\bVGC\b|League (Challenge|Cup)|Pre-?Release|Pok[eé]mon|Yu-?Gi-?Oh|Magic: |Lorcana|One Piece Card|'
                 r'\bcasino|\bapuesta', re.I)
_LIGA = re.compile(r'League (Challenge|Cup)|Pre-?Release|Gym Leader', re.I)   # ligas de tienda: fuera aunque la tienda se llame «Anime…»
# Fuera de la lista aprobada (28-dic-2026): político, religioso y privado.
_FUERA = re.compile(r'\bmisa\b|iglesia|parroquia|\bculto\b|retiro espiritual|evangel|cristian[oa]s?\b|religios|adoraci[oó]n|\bcongreso (de|del) (j[oó]venes|mujeres|damas)|'
                    r'pol[ií]tic|\bmitin\b|caravana|\bPNP\b|\bPPD\b|\bMVC\b|\bPIP\b|candidat|campa[nñ]a electoral|recaudaci[oó]n de fondos|'
                    r'privad[oa]|solo (por )?invitaci[oó]n|\bboda\b|cumplea[nñ]os|quincea[nñ]er|baby shower|reuni[oó]n familiar', re.I)
TIPOS = {   # el orden importa: gana el primero que case (un festival de anime es «convenciones», no «música»)
    'convenciones': re.compile(r'anime|manga|cosplay|c[oó]mic|(comic|anime|game|gamer|geek|otaku|toy|sekaiju)[ -]?con\b|\bgeek|otaku|'
                               r'convenci[oó]n|\bexpo\b', re.I),
    'cine': re.compile(r'festival (internacional )?de cine|film ?fest|\bcine(fiesta)?\b|cortometraje|muestra de cine|documental', re.I),
    'tecnologia': re.compile(r'tecnolog|\btech\b|hackat[oó]n|hackathon|startup|innovaci[oó]n|\bIA\b|inteligencia artificial|'
                             r'creadores? de contenido|programaci[oó]n|desarrollador|developer|\bmaker', re.I),
    'musica': re.compile(r'concierto|m[uú]sica|festival de (jazz|salsa|bomba|reggaet[oó]n|m[uú]sica)|sinf[oó]ni|orquesta|\bgira\b|\btour\b|\bvgm\b', re.I),
    'cultura': re.compile(r'festival|fiestas? patronal|fiestas? de (la |el )?pueblo|artesan|feria (artesanal|cultural|del libro|de (la )?cultura)|'
                          r'tradicional|folcl|bomba y plena|carnaval|cultura puertorrique|cultural', re.I),
}


def _texto(fragmento: str) -> str:
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'(?s)<[^>]+>', ' ', fragmento))).strip()


def slug_de(nombre: str) -> str:
    t = unicodedata.normalize('NFKD', nombre).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')[:70]


def filas(contenido: str) -> list[dict]:
    """Calendario → filas. Formato: <h2>🗓️ Noviembre 2026</h2> y <li><strong>14–15 de noviembre</strong> — <em>Nombre</em> | lugar | …</li>."""
    salida, anio = [], None
    for m in re.finditer(r'(?is)<h2\b[^>]*>(.*?)</h2>|<li\b[^>]*>\s*<strong>(.*?)</strong>\s*[—–-]?\s*<em>(.*?)</em>(.*?)</li>', contenido):
        if m.group(1) is not None:
            h = re.search(r'(' + '|'.join(MESES) + r') (\d{4})', _texto(m.group(1)), re.I)
            anio = int(h.group(2)) if h else None
            continue
        f = re.fullmatch(r'(\d{1,2})(?:\s*[–-]\s*(\d{1,2}))? de (\w+)', _texto(m.group(2)), re.I)
        if not f or anio is None or f.group(3).lower() not in MESES:
            continue
        mes = MESES[f.group(3).lower()]
        try:
            ini, fin = date(anio, mes, int(f.group(1))), date(anio, mes, int(f.group(2) or f.group(1)))
        except ValueError:
            continue
        if fin < ini:
            continue
        partes = [x.strip() for x in _texto(m.group(4)).split('|') if x.strip()]
        salida.append({'nombre': _texto(m.group(3)), 'inicio': ini.isoformat(), 'fin': fin.isoformat(),
                       'lugar_completo': partes[0] if partes else '', 'detalle': ' · '.join(partes[1:])})
    return salida


def es_de_videojuegos(f: dict) -> bool:
    texto = f"{f['nombre']} {f['detalle']}"
    return not _NO.search(texto) and bool(_VIDEOJUEGOS.search(texto))


def tipo_de(f: dict) -> str | None:
    """Tipo de la lista aprobada, o None si no entra (político, religioso, privado, cartas/casino, o nada de la lista)."""
    texto = f"{f.get('nombre', '')} {f.get('detalle', '')}"
    if _FUERA.search(texto) or _LIGA.search(texto):
        return None
    if TIPOS['convenciones'].search(texto):    # una convención entra aunque tenga cartas o casino en el programa
        return 'convenciones'
    if _NO.search(texto):                      # ligas y pre-releases de tienda (TCG, VGC, Pokémon): siguen fuera
        return None
    if _VIDEOJUEGOS.search(texto):
        return 'convenciones'
    return next((t for t, rx in TIPOS.items() if rx.search(texto)), None)


def separar_lugar(completo: str) -> tuple[str, str]:
    partes = [p.strip() for p in re.sub(r',?\s*PR$', '', completo).rsplit(',', 1)]
    return (partes[0], partes[1]) if len(partes) == 2 else (partes[0], '')


def combinar(calendario: list[dict], propios: list[dict], hoy: date) -> list[dict]:
    """Solo lo que no ha terminado (lo confirmado que pasó va a eventos-pasados.json). Lo propio gana: mismo nombre."""
    por_slug = {}
    for f in calendario:
        tipo = tipo_de(f)
        if not tipo or f['fin'] < hoy.isoformat():
            continue
        lugar, municipio = separar_lugar(f['lugar_completo'])
        por_slug[slug_de(f['nombre'])] = {
            'nombre': f['nombre'], 'inicio': f['inicio'], 'fin': f['fin'], 'lugar': lugar, 'municipio': municipio,
            'detalle': f['detalle'], 'precio': '', 'web': '', 'confirmado': False, 'fuente_nombre': FUENTE_NOMBRE,
            'fuente_url': FUENTE_URL, 'voz_extra': '', 'tipo': tipo}
    for p in propios:
        if p['fin'] < hoy.isoformat():
            por_slug.pop(slug_de(p['nombre']), None)
            continue
        # Lo propio lo verificó una persona, pero igual tiene que tener fuente y caer en la lista aprobada.
        tipo = p.get('tipo') if p.get('tipo') in TIPOS else tipo_de(p)
        if not str(p.get('fuente_url', '')).startswith('https://') or not tipo or _FUERA.search(f"{p['nombre']} {p.get('detalle', '')}"):
            print(f"  ! se queda fuera (sin fuente https o fuera de la lista aprobada): {p['nombre']}")
            continue
        por_slug[slug_de(p['nombre'])] = {'precio': '', 'web': '', 'voz_extra': '', 'detalle': '', **p, 'tipo': tipo}
    return [{'slug': s, **e} for s, e in sorted(por_slug.items(), key=lambda x: (x[1]['inicio'], x[0]))]


def bajar_calendario() -> str:
    r = httpx.get(API, params={'slug': FUENTE_URL.rstrip('/').rsplit('/', 1)[1]}, headers={'User-Agent': AGENTE}, timeout=30,
                  follow_redirects=True)
    r.raise_for_status()
    return r.json()[0]['content']['rendered']


def probar(cal: list[dict], hoy: date):
    """Prueba en seco: qué filas del calendario (de hoy en adelante) entran, con qué tipo, y cuáles no."""
    for f in cal:
        if f['fin'] >= hoy.isoformat():
            t = tipo_de(f)
            print(f"  {('+ ' + t) if t else '- fuera':16} {f['inicio']} {f['nombre']} | {f['detalle'][:70]}")


def main():
    hoy = datetime.now(ZONA).date()
    cal = filas(bajar_calendario())
    if '--probar' in sys.argv:
        print(f'calendario {len(cal)} filas'); probar(cal, hoy); return
    if len(cal) < MINIMO_FILAS:
        sys.exit(f'El calendario dio solo {len(cal)} filas: ¿cambió la página? No toco los eventos.')
    propios = [e for e in json.loads(PROPIOS.read_text())['eventos']]
    eventos = combinar(cal, propios, hoy)
    viejo = json.loads(SALIDA.read_text()) if SALIDA.exists() else {}
    cambio = eventos != viejo.get('eventos')
    # Los confirmados que salen de la lista porque ya pasaron van al archivo: así su ficha no da 404 (solo crece).
    archivo = json.loads(PASADOS.read_text()) if PASADOS.exists() else {'eventos': []}
    ya = {e['slug'] for e in archivo['eventos']}
    nuevos_pasados = [e for e in viejo.get('eventos', []) if e.get('confirmado') and e['fin'] < hoy.isoformat() and e['slug'] not in ya]
    if nuevos_pasados:
        archivo['eventos'] += nuevos_pasados
        PASADOS.write_text(json.dumps(archivo, ensure_ascii=False, indent=1) + '\n')
        print('al archivo de pasados:', ', '.join(e['nombre'] for e in nuevos_pasados))
        cambio = True
    print(f"calendario {len(cal)} filas · {len(eventos)} próximos ({sum(e['confirmado'] for e in eventos)} confirmados) · "
          f"{'CAMBIÓ' if cambio else 'sin cambios'}")
    for e in eventos:
        print(f"  {'✓' if e['confirmado'] else '?'} {e['inicio']} [{e['tipo']}] {e['nombre']} — {e['lugar']}, {e['municipio']}")
    if not cambio:
        return
    SALIDA.write_text(json.dumps({'actualizado': hoy.isoformat(), 'eventos': eventos}, ensure_ascii=False, indent=1) + '\n')
    if '--publicar' in sys.argv:
        subprocess.run(['git', '-C', str(REPO), 'add', str(SALIDA), str(PASADOS)], check=True)
        subprocess.run(['git', '-C', str(REPO), 'commit', '-qm', 'Eventos: calendario al día'], check=True)
        subprocess.run(['bash', str(SERVER / 'publicar_corillo.sh'), 'main'], check=True, timeout=1800)


if __name__ == '__main__':
    main()
