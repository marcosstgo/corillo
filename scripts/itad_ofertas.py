"""Ofertas de Humble Store desde IsThereAnyDeal (10-dic-2026).

CheapShark marcó Humble como inactiva el 23-nov y dejó de dar sus ofertas. IsThereAnyDeal (API oficial, gratis,
uso comercial permitido en apps públicas) sí la cubre. Llave: ITAD_API_KEY en ~/.config/corillo/tokens.env
(copia cifrada en corillo-server/secretos/itad.env.age).

Mismas reglas que las otras tiendas: al menos 30 % de descuento, precio que cuadre con el descuento, y solo juegos bien
reseñados (75 % positivas en Steam con 500 reseñas o más). Las reseñas se piden juego por juego y se guardan 7 días en
state['itad_info'] para no repetir consultas.
"""
import os
import time

import httpx

API = 'https://api.isthereanydeal.com'
UA = 'CorilloOfertas/1.0 (+https://corillo.live/ofertas/)'
SHOPS = {'humble': 37}
INFO_DIAS = 7
INFO_MAX = 80          # consultas nuevas de reseñas por corrida, como mucho


def _cliente():
    return httpx.Client(headers={'User-Agent': UA}, timeout=25, follow_redirects=True)


def _info(c, key, gid, cache):
    """(puntuación de Steam, cantidad de reseñas, appid) de un juego, con caché."""
    hit = cache.get(gid)
    if hit and time.time() - hit[0] < INFO_DIAS * 86400:
        return hit[1], hit[2], hit[3]
    r = c.get(f'{API}/games/info/v2', params={'key': key, 'id': gid}); r.raise_for_status()
    d = r.json()
    st = next((x for x in d.get('reviews') or [] if x.get('source') == 'Steam'), {})
    val = (time.time(), int(st.get('score') or 0), int(st.get('count') or 0), d.get('appid'))
    cache[gid] = val
    return val[1], val[2], val[3]


def tienda(nombre, state, key=None):
    """Lista de ofertas de una tienda en el mismo formato que cs_store() de update-deals.py."""
    key = key or os.environ.get('ITAD_API_KEY')
    if not key:
        raise RuntimeError('falta ITAD_API_KEY')
    cache = state.setdefault('itad_info', {})
    for gid in [g for g, v in cache.items() if time.time() - v[0] > INFO_DIAS * 86400]:
        del cache[gid]
    out, nuevas = [], 0
    with _cliente() as c:
        r = c.get(f'{API}/deals/v2', params={'key': key, 'country': 'US', 'shops': SHOPS[nombre], 'limit': 200,
                                             'sort': 'rank', 'mature': 'false'})
        r.raise_for_status()
        for x in r.json().get('list', []):
            d = x.get('deal') or {}
            if x.get('type') != 'game':
                continue
            sale, normal, pct = d.get('price', {}).get('amount'), d.get('regular', {}).get('amount'), d.get('cut')
            if not sale or not normal or sale <= 0 or normal <= 0 or not pct or pct < 30:
                continue
            if abs((1 - sale / normal) * 100 - pct) > 1.5:          # el precio debe cuadrar con el descuento
                continue
            if x['id'] not in cache:
                if nuevas >= INFO_MAX:
                    continue
                nuevas += 1
            sr, sc, appid = _info(c, key, x['id'], cache)
            if not (sr >= 75 and sc >= 500):                         # solo juegos bien valorados
                continue
            img = (f'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg' if appid
                   else (x.get('assets') or {}).get('banner400') or (x.get('assets') or {}).get('boxart'))
            if not img or not d.get('url'):
                continue
            low = (d.get('historyLow') or {}).get('amount')
            out.append({'id': f'{nombre}:{x["id"]}', 'title': x['title'].strip(), 'store': nombre, 'url': d['url'],
                        'image': img, 'price': f'${sale:,.2f}', 'priceNum': sale, 'original': f'${normal:,.2f}',
                        'origNum': normal, 'pct': round(pct), 'rating': sr, 'reviews': sc,
                        **({'appid': str(appid)} if appid else {}),
                        **({'lowest': True} if low is not None and sale <= low + 0.005 else {})})
    return out


if __name__ == '__main__':                                          # prueba: python itad_ofertas.py
    import json, sys
    from pathlib import Path
    for l in (Path.home() / '.config/corillo/tokens.env').read_text().splitlines():
        if l.startswith('ITAD_API_KEY='):
            os.environ.setdefault('ITAD_API_KEY', l.split('=', 1)[1].strip())
    st = {}
    t = time.time(); r = tienda(sys.argv[1] if len(sys.argv) > 1 else 'humble', st)
    print(f'{len(r)} ofertas válidas en {time.time() - t:.1f} s; {len(st["itad_info"])} juegos consultados')
    for x in r[:8]:
        print(f"  {x['title'][:40]:40} {x['price']:>7} (antes {x['original']}, -{x['pct']}%) "
              f"{x['rating']}% de {x['reviews']}{' · mínimo histórico' if x.get('lowest') else ''}")
    print(json.dumps(r[0], ensure_ascii=False)[:400] if r else '')
