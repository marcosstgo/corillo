#!/usr/bin/env python3
"""update-lanzamientos.py — lo que sale en juegos, para corillo.live/lanzamientos/ (15-dic-2026).

Fuentes (sin llaves):
  - Wikipedia en inglés, «List of video games released in AAAA»: fecha, plataformas, tipo, género, estudio y editora.
    Cada fila allí cita su fuente (Gematsu, tiendas). Las fechas son hechos; se guardan solo hechos, no textos.
  - Steam (storesearch + appdetails) para la portada de los que salen en PC, como /juegos/.
  - IGDB (API de Twitch) para los que no están en Steam (exclusivos de consola, japoneses). Necesita
    TWITCH_CLIENT_ID y TWITCH_CLIENT_SECRET (ambiente o ~/.config/corillo/igdb.env); sin ellas, se salta.
    PRENDIDO desde el 17-dic-2026: IGDB (Christian Frithiof) dijo que el acuerdo de socio comercial es gratis y que
    podemos usarlo mientras procesan la solicitud (lista de espera). Exigen el crédito «IGDB.com» con enlace en la página.
    Se apaga con LANZAMIENTOS_IGDB=0.
Un juego con artículo propio en Wikipedia ([[enlace]] en el título) cuenta como «grande» (filtro «Solo los grandes»).

Uso: python3 scripts/update-lanzamientos.py [--publicar]  (--publicar = commit + publicar_corillo.sh main; lo usa el
timer corillo-lanzamientos, todos los días a las 5:20 AM).
Escribe src/data/lanzamientos.json. Las portadas ya buscadas se guardan en data/lanzamientos-portadas.json
para no preguntarle a Steam cada día por lo mismo.

Uso:  python3 scripts/update-lanzamientos.py [--sin-portadas]
"""
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

REPO = Path(os.environ.get('CORILLO_REPO', Path(__file__).resolve().parent.parent))
SALIDA = REPO / 'src/data/lanzamientos.json'
PORTADAS = REPO / 'data/lanzamientos-portadas.json'
WIKI = 'https://en.wikipedia.org/w/api.php'
AGENTE = 'CorilloLanzamientos/1.0 (https://corillo.live/lanzamientos/)'
ZONA = ZoneInfo('America/Puerto_Rico')
DIAS_ATRAS = 7          # lo que salió la semana pasada todavía se enseña («Ya salió»)
DIAS_ADELANTE = 120     # unos cuatro meses hacia delante
MINIMO = 40             # si Wikipedia devuelve menos, algo anda mal: no se toca el archivo

MESES_EN = {m: i for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
                                         'september', 'october', 'november', 'december'], 1)}
PLATAFORMAS = {  # siglas de Wikipedia → las nuestras
    'WIN': 'pc', 'LIN': 'pc', 'OSX': 'pc', 'PS5': 'ps5', 'PS4': 'ps4', 'XBX/S': 'xbox', 'XBO': 'xbox',
    'NS2': 'switch2', 'NS': 'switch', 'iOS': 'movil', 'DROID': 'movil', 'Quest': 'vr', 'PSVR': 'vr', 'PSVR2': 'vr',
}
TIPOS = {'original': 'Nuevo', 'port': 'Llega a otra consola', 'remake': 'Remake', 'remaster': 'Remaster',
         'early access': 'Acceso anticipado', 'expansion': 'Expansión', 'dlc': 'Expansión', 'full release': 'Versión final',
         'collection': 'Colección', 'enhanced': 'Edición mejorada'}
GENEROS = {
    'action': 'Acción', 'action rpg': 'RPG de acción', 'action-adventure': 'Acción y aventura', 'adventure': 'Aventura',
    'rpg': 'RPG', 'fps': 'Disparos (FPS)', 'tps': 'Disparos en tercera persona', 'horror': 'Terror',
    'survival horror': 'Terror de supervivencia', 'survival': 'Supervivencia', 'platformer': 'Plataformas',
    'puzzle': 'Rompecabezas', 'racing': 'Carreras', 'sports': 'Deportes', 'fighting': 'Peleas', 'strategy': 'Estrategia',
    'simulation': 'Simulación', 'roguelike': 'Roguelike', 'rougelike': 'Roguelike', 'metroidvania': 'Metroidvania',
    'soulslike': 'Soulslike', 'visual novel': 'Novela visual', 'cozy': 'Tranquilo', 'sandbox': 'Sandbox',
    'mmo': 'MMO', 'moba': 'MOBA', 'battle royale': 'Battle royale', 'hero shooter': 'Hero shooter',
    'tactical shooter': 'Disparos tácticos', 'extraction shooter': 'Extracción', 'tactical rpg': 'RPG táctico',
    'tbs': 'Estrategia por turnos', 'rts': 'Estrategia en tiempo real', 'stealth': 'Sigilo', 'party': 'Fiesta',
    'rhythm': 'Ritmo', 'city builder': 'Construir ciudades', 'farming': 'Granja', 'life sim': 'Simulación de vida',
    'hack and slash': 'Hack and slash', 'brawler': 'Beat \'em up', 'narrative adventure': 'Aventura narrativa',
    'interactive film': 'Película interactiva', 'tower defense': 'Defensa de torres', 'deck building': 'Cartas',
    'vehicle sim': 'Simulador de vehículos', 'monster tamer': 'Atrapar monstruos', 'looter shooter': 'Looter shooter',
    'shoot em up': 'Shoot \'em up', 'bullet hell': 'Bullet hell', 'card game': 'Cartas', 'tbt': 'Táctico por turnos',
    'action adventure': 'Acción y aventura', 'shooter': 'Disparos', 'scrolling shooter': 'Shoot \'em up', 'pca': 'Point and click',
    'cms': 'Gestión', 'business sim': 'Gestión', 'government sim': 'Gestión', 'cooking': 'Cocina', 'fitness': 'Ejercicio',
    'casual': 'Casual', 'graphic adventure': 'Aventura gráfica', 'dungeon crawl': 'Mazmorras', 'social sim': 'Simulación social',
    'auto battler': 'Auto battler', 'otome': 'Otome', 'god game': 'Juego de dios', 'vehicular combat': 'Combate de vehículos',
    'run and gun': 'Run and gun', 'platform': 'Plataformas', 'puzzle-platformer': 'Plataformas y rompecabezas',
    'digital tabletop': 'Juego de mesa', 'hidden object': 'Objetos ocultos', 'bullet heaven': 'Bullet heaven',
    '4x': 'Estrategia 4X', 'rougelite': 'Roguelite', 'deckbuilder': 'Cartas', 'dccg': 'Cartas', 'mmorpg': 'MMO',
    'dating sim': 'Citas', 'rtt': 'Táctica en tiempo real', 'tile matching': 'Combinar fichas',
}


def genero_es(g: str) -> str:
    base = re.sub(r'\s*\([^)]*\)', '', g).strip()
    clave = re.sub(r"['’]", '', base.lower()).replace('  ', ' ')
    return GENEROS.get(clave, base)


def slug_de(nombre: str) -> str:
    t = unicodedata.normalize('NFKD', nombre.lower())
    t = ''.join(c for c in t if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')


def wikitexto(http: httpx.Client, pagina: str) -> str:
    r = http.get(WIKI, params={'action': 'parse', 'page': pagina, 'prop': 'wikitext', 'format': 'json',
                               'formatversion': 2, 'redirects': 1})
    r.raise_for_status()
    d = r.json()
    if 'error' in d:
        return ''
    return d['parse']['wikitext']


def limpiar(celda: str) -> tuple[str, bool]:
    """Quita el marcado de Wikipedia. Devuelve (texto, tenía enlace interno)."""
    t = re.sub(r'<ref[^>]*/>|<ref[^>]*>.*?</ref>', '', celda, flags=re.S)
    t = re.sub(r'\{\{efn[^}]*\}\}', '', t)
    m = re.match(r'\s*\{\{sort\|[^|]*\|(.*)\}\}\s*$', t, re.S)   # {{sort|clave|texto}}
    if m:
        t = m.group(1)
    enlace = '[[' in t
    t = re.sub(r'\{\{dts\|([^}]*)\}\}', r'\1', t)
    t = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', t)
    t = re.sub(r'\{\{[^{}]*\}\}', '', t)
    t = re.sub(r"'{2,}", '', t)
    t = re.sub(r'<[^>]+>', '', t)
    return re.sub(r'\s+', ' ', t).strip(), enlace


def partir_atributos(celda: str) -> tuple[str, int, int]:
    """«rowspan="2" colspan="2" | valor» → (valor, rowspan, colspan)."""
    m = re.match(r'\s*((?:[a-z-]+\s*=\s*"?[^"|]*"?\s*)+)\|(?!\|)(.*)$', celda, re.S)
    rs = cs = 1
    if m and '[[' not in m.group(1) and '{{' not in m.group(1):
        attrs, celda = m.group(1), m.group(2)
        if (x := re.search(r'rowspan\s*=\s*"?(\d+)', attrs)):
            rs = int(x.group(1))
        if (x := re.search(r'colspan\s*=\s*"?(\d+)', attrs)):
            cs = int(x.group(1))
    return celda, rs, cs


def filas_de_tablas(texto: str):
    """Recorre las tablas «wikitable» y da cada fila como lista de 8 celdas, resolviendo rowspan y colspan."""
    for tabla in re.findall(r'\{\| class="wikitable[^\n]*\n(.*?)\n\|\}', texto, re.S):
        pendientes: dict[int, tuple[str, int]] = {}   # columna → (valor, filas que faltan)
        for bloque in re.split(r'\n\|-[^\n]*', '\n' + tabla):
            lineas = [l for l in bloque.split('\n') if l.startswith('|') and not l.startswith('|}')]
            if not lineas:
                continue
            crudas: list[str] = []
            for l in lineas:   # una celda por línea, o varias con «||»
                crudas.extend(l[1:].split('||'))
            fila: list[str] = []
            col = 0
            for cruda in crudas:
                while col in pendientes:
                    v, n = pendientes[col]
                    fila.append(v)
                    if n <= 1:
                        del pendientes[col]
                    else:
                        pendientes[col] = (v, n - 1)
                    col += 1
                valor, rs, cs = partir_atributos(cruda)
                for _ in range(cs):
                    fila.append(valor)
                    if rs > 1:
                        pendientes[col] = (valor, rs - 1)
                    col += 1
            while col in pendientes:
                v, n = pendientes[col]
                fila.append(v)
                if n <= 1:
                    del pendientes[col]
                else:
                    pendientes[col] = (v, n - 1)
                col += 1
            if len(fila) >= 7:
                yield fila


def fecha_de(txt: str, anio: int) -> str | None:
    m = re.match(r'([A-Za-z]+)\s+(\d{1,2})\b', txt)
    if not m or m.group(1).lower() not in MESES_EN:
        return None
    try:
        return date(anio, MESES_EN[m.group(1).lower()], int(m.group(2))).isoformat()
    except ValueError:
        return None


def de_wikipedia(http: httpx.Client, anio: int) -> list[dict]:
    texto = wikitexto(http, f'List of video games released in {anio}')
    sin_fecha = texto.find('Unscheduled releases===')
    juegos = []
    for f in filas_de_tablas(texto[:sin_fecha] if sin_fecha > 0 else texto):
        fecha_txt, _ = limpiar(f[0])
        fecha = fecha_de(fecha_txt, anio)
        if not fecha:
            continue
        titulo, grande = limpiar(f[1])
        titulo = re.sub(r'\s*\((?:WW|JP|NA|EU|PAL|KR|CN|AS)\)\s*$', '', titulo)   # región que Wikipedia pone al lado
        if not titulo:
            continue
        plats = sorted({PLATAFORMAS[p.strip()] for p in limpiar(f[2])[0].split(',') if p.strip() in PLATAFORMAS})
        tipo_en = limpiar(f[3])[0].lower()
        tipo = next((v for k, v in TIPOS.items() if k in tipo_en), '')
        generos = []
        for g in limpiar(f[4])[0].split(','):
            g = genero_es(g)
            if g and g not in generos:
                generos.append(g)
        estudio = limpiar(f[5])[0]
        editora = limpiar(f[6])[0]
        region = re.search(r'\((JP|NA|EU|KR|CN|AS)\)', limpiar(f[1])[0] + f[1])
        juegos.append({'titulo': titulo, 'slug': slug_de(titulo), 'fecha': fecha, 'plataformas': plats, 'tipo': tipo,
                       'generos': generos[:3], 'estudio': estudio, 'editora': editora if editora != estudio else '',
                       'grande': grande, 'region': region.group(1) if region else ''})
    return juegos


EDICION = re.compile(r'\s*(?:[–:-]\s*)?(?:(?:Nintendo )?Switch 2 Edition|Deluxe Edition|Definitive Edition|Special Edition|'
                     r'Complete Edition|Ultimate Edition|Enhanced Edition|Remastered|Remaster|HD|Plus)\s*$', re.I)


def variantes(titulo: str, tipo: str = '') -> list[str]:
    """El título y, si lleva coletilla de edición, el título sin ella. «2×2» se busca también como «2x2»."""
    vs = [titulo]
    base = EDICION.sub('', titulo).strip(' –:-')
    if base and base != titulo:
        vs.append(base)
    if '×' in titulo:
        vs.append(titulo.replace('×', 'x'))
    if tipo == 'Expansión':   # una expansión usa la portada de su juego: «Silksong – Sea of Sorrow» → «Silksong»
        for sep in (' – ', ': '):
            if sep in titulo:
                vs.append(titulo.rsplit(sep, 1)[0])
    return vs


def portada_steam(http: httpx.Client, titulo: str, cache: dict, tipo: str = '') -> dict | None:
    if titulo in cache:
        return cache[titulo]
    try:
        r = http.get('https://store.steampowered.com/api/storesearch/', params={'term': titulo, 'cc': 'us', 'l': 'english'})
        r.raise_for_status()
        items = r.json().get('items') or []
        cerca = [i for i in items if slug_de(i['name']) == slug_de(titulo)]
        for v in variantes(titulo, tipo)[1:]:      # «… Deluxe Edition», «– Nintendo Switch 2 Edition»: la portada del juego base
            if cerca:
                break
            r = http.get('https://store.steampowered.com/api/storesearch/', params={'term': v, 'cc': 'us', 'l': 'english'})
            cerca = [i for i in (r.json().get('items') or []) if slug_de(i['name']) == slug_de(v)]
            time.sleep(1.2)
    except (httpx.HTTPError, ValueError):
        return None   # no se guarda: se intenta otra vez mañana
    ficha = None
    if cerca:
        appid = cerca[0]['id']
        try:   # la dirección de la portada cambia según el juego (los nuevos llevan un código): se pide a la tienda
            d = http.get('https://store.steampowered.com/api/appdetails',
                         params={'appids': appid, 'filters': 'basic', 'cc': 'us'}).json().get(str(appid)) or {}
        except (httpx.HTTPError, ValueError):
            return None
        imagen = (d.get('data') or {}).get('header_image', '').split('?')[0]
        if imagen and http.head(imagen).status_code == 200:
            ficha = {'appid': appid, 'imagen': imagen}
        else:
            ficha = {'appid': appid}
        time.sleep(1.2)
    cache[titulo] = ficha
    time.sleep(1.2)   # la tienda limita
    return ficha


def llaves_igdb() -> tuple[str, str] | None:
    env = dict(os.environ)
    f = Path.home() / '.config/corillo/igdb.env'
    if f.exists():
        for linea in f.read_text().splitlines():
            if '=' in linea and not linea.lstrip().startswith('#'):
                k, v = linea.split('=', 1)
                env.setdefault(k.strip(), v.strip().strip('"'))
    cid, sec = env.get('TWITCH_CLIENT_ID', ''), env.get('TWITCH_CLIENT_SECRET', '')
    return (cid, sec) if cid and sec else None


def token_igdb(http: httpx.Client) -> dict | None:
    if os.environ.get('LANZAMIENTOS_IGDB') == '0' or not (ll := llaves_igdb()):
        return None
    try:
        r = http.post('https://id.twitch.tv/oauth2/token',
                      data={'client_id': ll[0], 'client_secret': ll[1], 'grant_type': 'client_credentials'})
        r.raise_for_status()
        return {'Client-ID': ll[0], 'Authorization': f'Bearer {r.json()["access_token"]}'}
    except (httpx.HTTPError, ValueError, KeyError):
        print('IGDB: no se pudo sacar el token; sigo sin IGDB')
        return None


def portada_igdb(http: httpx.Client, cabeceras: dict, titulo: str, cache: dict, tipo: str = '') -> dict | None:
    """Arte horizontal (artwork) si hay, si no la carátula. Solo si el nombre cuadra exacto con alguna variante."""
    clave = 'igdb:' + titulo
    guardado = cache.get(clave)
    if guardado and 'imagen' in guardado:
        return guardado
    if guardado and guardado.get('falta', '') > (date.today() - timedelta(days=7)).isoformat():
        return None   # no tenía portada hace menos de una semana: no se vuelve a preguntar todavía
    ficha = None
    for v in variantes(titulo, tipo):
        q = v.replace('\\', '').replace('"', '')
        try:
            r = http.post('https://api.igdb.com/v4/games', headers=cabeceras,
                          content=f'search "{q}"; fields name,slug,cover.image_id,artworks.image_id; limit 10;')
            r.raise_for_status()
            items = r.json()
        except (httpx.HTTPError, ValueError):
            return None   # no se guarda: se intenta otra vez mañana
        time.sleep(0.3)   # IGDB permite 4 por segundo
        cerca = [i for i in items if slug_de(i.get('name', '')) == slug_de(v) and (i.get('artworks') or i.get('cover'))]
        if cerca:
            i = cerca[0]
            if i.get('artworks'):
                img = f"https://images.igdb.com/igdb/image/upload/t_screenshot_big/{i['artworks'][0]['image_id']}.jpg"
            else:
                img = f"https://images.igdb.com/igdb/image/upload/t_cover_big/{i['cover']['image_id']}.jpg"
            ficha = {'imagen': img, 'igdb': i.get('slug', '')}
            break
    cache[clave] = ficha or {'falta': date.today().isoformat()}   # sin portada: se vuelve a buscar en 7 días
    return ficha


def main() -> int:
    hoy = datetime.now(ZONA).date()
    desde, hasta = hoy - timedelta(days=DIAS_ATRAS), hoy + timedelta(days=DIAS_ADELANTE)
    with httpx.Client(headers={'User-Agent': AGENTE}, timeout=40, follow_redirects=True) as http:
        todos = []
        for anio in sorted({desde.year, hoy.year, hasta.year}):
            todos += de_wikipedia(http, anio)
        print(f'Wikipedia: {len(todos)} filas con fecha')
        if len(todos) < MINIMO:
            print('FALLÓ: muy pocas filas; no se toca el archivo')
            return 1
        vistos, juegos = set(), []
        for j in sorted(todos, key=lambda j: (j['fecha'], not j['grande'], j['titulo'].lower())):
            clave = (j['slug'], j['fecha'])
            if not (desde.isoformat() <= j['fecha'] <= hasta.isoformat()) or clave in vistos:
                continue
            vistos.add(clave)
            juegos.append(j)
        cache = json.loads(PORTADAS.read_text()) if PORTADAS.exists() else {}
        if '--sin-portadas' not in sys.argv:
            for j in juegos:
                if j['grande'] or ('pc' in j['plataformas'] and j['fecha'] <= (hoy + timedelta(days=45)).isoformat()):
                    if (p := portada_steam(http, j['titulo'], cache, j['tipo'])):
                        j.update(p)
            if (cab := token_igdb(http)):
                antes = sum('imagen' in j for j in juegos)
                for j in juegos:
                    if j['grande'] and 'imagen' not in j and (p := portada_igdb(http, cab, j['titulo'], cache, j['tipo'])):
                        j.update(p)
                print(f'IGDB: {sum("imagen" in j for j in juegos) - antes} portadas más')
            PORTADAS.parent.mkdir(parents=True, exist_ok=True)
            PORTADAS.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True))
    SALIDA.write_text(json.dumps({'actualizado': datetime.now(ZONA).isoformat(timespec='minutes'),
                                  'fuente': 'Wikipedia (List of video games released in …), Steam' + (' e IGDB' if any(j.get('igdb') for j in juegos) else ''),
                                  'juegos': juegos}, ensure_ascii=False, indent=1))
    print(f'{len(juegos)} lanzamientos entre {desde} y {hasta}; '
          f'{sum(j["grande"] for j in juegos)} grandes; {sum("imagen" in j for j in juegos)} con portada')
    if '--publicar' in sys.argv:                       # timer diario (corillo-lanzamientos, 17-dic-2026)
        import subprocess
        servidor = Path.home() / 'Corillo/server/scripts/server'
        subprocess.run(['git', '-C', str(REPO), 'add', str(SALIDA), str(PORTADAS)], check=True)
        if subprocess.run(['git', '-C', str(REPO), 'diff', '--cached', '--quiet']).returncode == 0:
            print('Sin cambios: no se publica')
            return 0
        subprocess.run(['git', '-C', str(REPO), 'commit', '-qm', 'Lanzamientos: calendario al día'], check=True)
        subprocess.run(['bash', str(servidor / 'publicar_corillo.sh'), 'main'], check=True, timeout=1800)
    return 0


if __name__ == '__main__':
    sys.exit(main())
