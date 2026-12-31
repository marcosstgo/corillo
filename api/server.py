"""
corillo-api — API pública de streamers: perfiles y regeneración de stream key.
Puerto 3004. Sin dependencias del chat ni de Telegram.
"""
import os, re, time, secrets, json, glob, asyncio, threading
from datetime import datetime, timezone
from pathlib import Path
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pywebpush import webpush, WebPushException

load_dotenv()

PB_URL         = os.environ.get("PB_URL", "https://pb.corillo.live")
# Links que ve el público (avatares). PB_URL puede ser interno (http://127.0.0.1:8090).
PB_PUBLIC_URL  = os.environ.get("PB_PUBLIC_URL", PB_URL)
PB_ADMIN_EMAIL = os.environ.get("PB_ADMIN_EMAIL", "")
PB_ADMIN_PASS  = os.environ.get("PB_ADMIN_PASS", "")

MEDIAMTX_URL = os.environ.get("MEDIAMTX_URL", "http://127.0.0.1:9997")
CHANNEL_RE   = re.compile(r"^[a-z0-9_-]+$")


def _q(v) -> str:
    """Valor entre comillas y escapado para un filtro de PocketBase. Sin esto, un endpoint o canal con comillas
    cambiaba el filtro (y la API lo corre con token de superusuario). Auditoría 31-oct-2026."""
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'

VAPID_PUBLIC_KEY  = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_MAILTO      = os.environ.get("VAPID_MAILTO", "hello@corillo.live")

# Orígenes que pueden llamar a esta API desde el navegador (la página vive en Cloudflare Pages, otro dominio).
ORIGENES = ["https://corillo.live", "https://www.corillo.live", "http://localhost:4321", "http://localhost:8080"] + \
    [o.strip() for o in os.environ.get("CORS_EXTRA", "").split(",") if o.strip()]

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENES,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)

_http: httpx.AsyncClient = None

_pb_token: dict = {"token": "", "ts": 0.0}
PB_TOKEN_TTL = 86400

_streamers_cache: dict = {"data": None, "ts": 0.0}
STREAMERS_CACHE_TTL = 30  # segundos


async def _streamer_from_token(auth: str) -> str:
    """Verifica el token del streamer via auth-refresh y retorna su channel key."""
    me = await _http.post(
        f"{PB_URL}/api/collections/streamers/auth-refresh",
        headers={"Authorization": auth},
    )
    if me.status_code != 200:
        raise HTTPException(status_code=401, detail="Token inválido")
    key = me.json().get("record", {}).get("key", "")
    if not key:
        raise HTTPException(status_code=403)
    return key


async def _get_reel(reel_id: str, token: str) -> dict:
    """Obtiene un reel por ID con token admin. Lanza 404 si no existe."""
    r = await _http.get(
        f"{PB_URL}/api/collections/reels/records/{reel_id}",
        auth=_SU,
        params={"fields": "channel,filepath,filename,public"},
    )
    if r.status_code != 200:
        raise HTTPException(status_code=404, detail="Reel no encontrado")
    return r.json()


async def _verify_reel_owner(reel_id: str, auth: str, token: str) -> tuple:
    """Verifica que el token autenticado sea el dueño del reel.
    Retorna (reel_record, channel_key)."""
    rec     = await _get_reel(reel_id, token)
    channel = await _streamer_from_token(auth)
    if channel != rec["channel"]:
        raise HTTPException(status_code=403, detail="Este reel no te pertenece")
    return rec, channel


async def _admin_token() -> str:
    now = time.time()
    if _pb_token["token"] and now - _pb_token["ts"] < PB_TOKEN_TTL:
        return _pb_token["token"]
    r = await _http.post(
        f"{PB_URL}/api/collections/_superusers/auth-with-password",
        json={"identity": PB_ADMIN_EMAIL, "password": PB_ADMIN_PASS},
    )
    token = r.json()["token"]
    _pb_token.update({"token": token, "ts": now})
    return token


def _olvidar_token():
    _pb_token.update({"token": "", "ts": 0.0})


def token_sospechoso(status: int, edad_token: float) -> bool:
    """¿La respuesta de PocketBase puede venir de un token de superusuario que ya no vale? Con un token inválido PB
    trata la llamada como de un invitado: las listas dan 403, pero ver/editar/borrar un registro da 404 (la regla
    no deja y PB no dice que existe; medido con PB 0.36.7). Un 404 solo se trata como sospechoso si el token tiene
    más de 5 minutos, para no pedir uno nuevo con cada 404 de verdad."""
    return status in (401, 403) or (status == 404 and edad_token > 300)


class _Superusuario(httpx.Auth):
    """Pone el token de superusuario en cada llamada a PocketBase y, si la respuesta indica que el token ya no vale
    (token_sospechoso), pide uno nuevo y repite la llamada UNA vez. Como _pb() de mercado.py.
    Antes el token se guardaba 24 h sin revisar: si PocketBase lo invalidaba, la API fallaba hasta reiniciarla
    (auditoría de flujos, 27-dic-2026). Uso: _http.get(url, auth=_SU)."""
    requires_request_body = True   # para poder repetir un POST/PATCH con su cuerpo

    async def async_auth_flow(self, request):
        request.headers["Authorization"] = await _admin_token()
        edad = time.time() - _pb_token["ts"]
        response = yield request
        if token_sospechoso(response.status_code, edad):
            _olvidar_token()
            request.headers["Authorization"] = await _admin_token()
            yield request


_SU = _Superusuario()


@app.get("/streamers")
async def get_streamers():
    if not PB_ADMIN_EMAIL or not PB_ADMIN_PASS:
        raise HTTPException(status_code=503)
    now = time.time()
    if _streamers_cache["data"] is not None and now - _streamers_cache["ts"] < STREAMERS_CACHE_TTL:
        return _streamers_cache["data"]
    try:
        token = await _admin_token()
        r = await _http.get(
            f"{PB_URL}/api/collections/streamers/records",
            auth=_SU,
            params={
                # Sin first_live_at = cuenta que nunca ha transmitido (p. ej. solo vende en el
                # Mercado): no aparece como canal. Ver pb/migrations/1790300000_*.
                "filter": 'active=true && first_live_at!=""',
                "fields": "id,key,display_name,sub,bio,color,twitch,instagram,tiktok,avatar,stream_title,portada",
                "perPage": "200",
            },
        )
        items = r.json().get("items", [])
        for rec in items:
            rec["name"] = rec.pop("display_name", "") or rec.get("key", "")
            rec["ava"]  = (rec["name"][0] if rec["name"] else "?").upper()
            if rec.get("avatar"):
                rec["avatar_url"] = f"{PB_PUBLIC_URL}/api/files/streamers/{rec['id']}/{rec['avatar']}"
            if rec.get("portada"):   # portada del canal (30-dic-2026): thumb-gen.py la pone cuando no está en vivo
                rec["portada_url"] = f"{PB_PUBLIC_URL}/api/files/streamers/{rec['id']}/{rec['portada']}"
        _streamers_cache.update({"data": items, "ts": now})
        return items
    except Exception:
        if _streamers_cache["data"] is not None:
            return _streamers_cache["data"]
        raise HTTPException(status_code=503)


@app.get("/profile/{key}")
async def get_profile(key: str):
    if not PB_ADMIN_EMAIL or not PB_ADMIN_PASS:
        raise HTTPException(status_code=503)
    try:
        token = await _admin_token()
        r = await _http.get(
            f"{PB_URL}/api/collections/streamers/records",
            auth=_SU,
            params={
                # La LISTA de streamers sigue pidiendo first_live_at (ver /streamers); la página del canal no: así el
                # enlace funciona desde el día uno y dice «todavía no ha transmitido» (1-nov-2026). Las cuentas de
                # solo Mercado (contenido = «Mercado» al registrarse) siguen sin canal.
                "filter": f'key={_q(key)} && active=true && (first_live_at!="" || bio!="Mercado")',
                "fields": "id,key,display_name,sub,bio,color,twitch,instagram,tiktok,avatar,panels,stream_title,first_live_at",
            },
        )
        if r.status_code != 200:
            raise HTTPException(status_code=503)   # PocketBase falló: el canal puede existir (no es un 404)
        items = r.json().get("items", [])
        if not items:
            raise HTTPException(status_code=404)
        rec = items[0]
        rec["nuevo"] = not rec.pop("first_live_at", "")
        if rec.get("avatar"):
            rec["avatar_url"] = f"{PB_PUBLIC_URL}/api/files/streamers/{rec['id']}/{rec['avatar']}"
        return rec
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503)   # sin conexión con PocketBase: el player reintenta, no manda a /_404/


@app.post("/regen-stream-key")
async def regen_stream_key(request: Request):
    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        raise HTTPException(status_code=401)
    try:
        data = await request.json()
        record_id = data.get("record_id", "")
        if not record_id:
            raise HTTPException(status_code=400)
        r = await _http.get(
            f"{PB_URL}/api/collections/streamers/records/{record_id}",
            headers={"Authorization": auth_header},
        )
        if r.status_code != 200:
            raise HTTPException(status_code=401)
        handle = r.json().get("key", record_id)
        new_key = secrets.token_urlsafe(24)
        admin_token = await _admin_token()
        r2 = await _http.patch(
            f"{PB_URL}/api/collections/streamers/records/{record_id}",
            auth=_SU,
            json={"stream_key": new_key, "stream_key_full": f"{handle}?secret={new_key}"},
        )
        if r2.status_code != 200:
            raise HTTPException(status_code=500)
        # corillo-auth guarda la clave 60 s: se le pide que la olvide para que la vieja deje de valer y la nueva
        # funcione ya (antes, durante ese minuto, la nueva se rechazaba). No corta el directo que ya está al aire:
        # la API de MediaMTX solo deja leer desde el VPS (ver infra/nginx/corillo-server/mediamtx-api-tunel.conf).
        cache_olvidada = await _auth_olvidar(handle)
        return {"stream_key": new_key, "cache_olvidada": cache_olvidada}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500)


# ── corillo-auth (validación de claves, 10.77.0.1:3002 por WireGuard) ──
AUTH_URL = os.environ.get("AUTH_URL", "http://10.77.0.1:3002")


async def _auth_olvidar(channel: str) -> bool:
    """Le dice a corillo-auth que olvide la clave en caché de ese canal. Nunca lanza."""
    try:
        r = await _http.post(f"{AUTH_URL}/internal/olvidar", json={"channel": channel}, timeout=3)
        return r.status_code == 200
    except Exception:
        return False


@app.get("/publicacion/rechazo")
async def publicacion_rechazo(request: Request):
    """Último intento de transmitir rechazado en el canal de quien pregunta (lo guarda corillo-auth, sin la clave).
    Lo muestra /perfil/ para que el streamer sepa por qué OBS no conecta."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)
    channel = await _streamer_from_token(auth)
    try:
        r = await _http.get(f"{AUTH_URL}/internal/rechazo/{channel}", timeout=3)
        if r.status_code != 200:
            return {"rechazo": None, "disponible": False}
        return {"rechazo": r.json().get("rechazo"), "disponible": True}
    except Exception:
        return {"rechazo": None, "disponible": False}


_nombres_cache: dict = {"data": None, "ts": 0.0}


@app.get("/internal/nombres")
async def internal_nombres(request: Request):
    """Canales y nombres visibles de TODAS las cuentas (también las que nunca han transmitido), para que el chat
    no deje que un anónimo use el nombre de un streamer. Solo llamadas internas (corillo-chat en el mismo VPS)."""
    if not _es_llamada_interna(request):
        raise HTTPException(status_code=403)
    now = time.time()
    if _nombres_cache["data"] is not None and now - _nombres_cache["ts"] < 120:
        return _nombres_cache["data"]
    nombres, pagina = [], 1
    while pagina <= 20:
        r = await _http.get(
            f"{PB_URL}/api/collections/streamers/records",
            auth=_SU,
            params={"fields": "key,display_name", "perPage": 500, "page": pagina, "skipTotal": "true"},
        )
        if r.status_code != 200:
            raise HTTPException(status_code=502)
        items = r.json().get("items", [])
        nombres += [{"key": i.get("key", ""), "nombre": i.get("display_name", "")} for i in items]
        if len(items) < 500:
            break
        pagina += 1
    _nombres_cache.update({"data": nombres, "ts": now})
    return nombres


# ── Push notifications ──────────────────────────────────────────────────────

@app.get("/push-config")
def push_config():
    if not VAPID_PUBLIC_KEY:
        raise HTTPException(status_code=503)
    return {"public_key": VAPID_PUBLIC_KEY}


# Endurecido el 27-dic-2026 (auditoría de flujos): antes /subscribe aceptaba cualquier endpoint (incluso una dirección
# interna, a la que el servidor después le hacía POST), cualquier canal y sin límite.
# Solo los servicios de push de los navegadores: Chrome/Edge/Android (FCM), Firefox, Windows y Safari/iPhone.
PUSH_HOSTS_EXACTOS = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
PUSH_HOSTS_SUFIJOS = (".notify.windows.com", ".push.apple.com")
MAX_CANALES_POR_ENDPOINT = 50     # un navegador suscrito a más de 50 canales no es una persona
SUSC_POR_IP = 30                  # altas/bajas por IP en SUSC_VENTANA segundos
SUSC_VENTANA = 600
_susc_ip: dict = {}               # ip → [horas de las últimas llamadas]


def endpoint_push_valido(endpoint: str) -> bool:
    """https, puerto 443 y el host de un servicio de push conocido (nunca una IP ni un host interno)."""
    from urllib.parse import urlsplit
    if not isinstance(endpoint, str) or len(endpoint) > 1024:
        return False
    try:
        u = urlsplit(endpoint)
        host = (u.hostname or "").lower()
        puerto = u.port
    except ValueError:
        return False
    if u.scheme != "https" or u.username or u.password or puerto not in (None, 443):
        return False
    return host in PUSH_HOSTS_EXACTOS or any(host.endswith(suf) and len(host) > len(suf) for suf in PUSH_HOSTS_SUFIJOS)


def _ip_cliente(request: Request) -> str:
    """Igual que mercado.ip_cliente: X-Real-IP solo si viene de nginx (localhost)."""
    h = request.client.host if request.client else ""
    if h in ("127.0.0.1", "::1"):
        return request.headers.get("x-real-ip", "").strip() or h
    return h


def _limite_susc(request: Request):
    ip, ahora = _ip_cliente(request), time.time()
    if len(_susc_ip) > 5000:   # memoria acotada: se olvidan las IPs viejas
        for k in [k for k, v in _susc_ip.items() if not v or ahora - v[-1] > SUSC_VENTANA]:
            _susc_ip.pop(k, None)
    vistas = [t for t in _susc_ip.get(ip, []) if ahora - t < SUSC_VENTANA]
    if len(vistas) >= SUSC_POR_IP:
        raise HTTPException(status_code=429, detail="Demasiados cambios seguidos. Espera unos minutos e intenta otra vez.")
    vistas.append(ahora)
    _susc_ip[ip] = vistas


async def _leer_susc(request: Request) -> tuple[str, str, dict]:
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400)
    if not isinstance(data, dict):
        raise HTTPException(status_code=400)
    channel = str(data.get("channel", "")).strip().lower()
    sub = data.get("subscription") if isinstance(data.get("subscription"), dict) else {}
    endpoint = str(data.get("endpoint") or sub.get("endpoint") or "")
    if not CHANNEL_RE.match(channel) or len(channel) > 40:
        raise HTTPException(status_code=400, detail="Canal inválido")
    if not endpoint_push_valido(endpoint):
        raise HTTPException(status_code=400, detail="Este navegador no tiene un servicio de avisos compatible.")
    return channel, endpoint, sub


async def _susc_de(endpoint: str) -> list[dict]:
    r = await _http.get(
        f"{PB_URL}/api/collections/push_subscriptions/records",
        auth=_SU,
        params={"filter": f"endpoint={_q(endpoint)}", "perPage": 200, "fields": "id,channel"},
    )
    if r.status_code != 200:
        raise HTTPException(status_code=502)
    return r.json().get("items", [])


async def _canal_existe(channel: str) -> bool:
    r = await _http.get(
        f"{PB_URL}/api/collections/streamers/records",
        auth=_SU,
        params={"filter": f"key={_q(channel)} && active=true", "fields": "id", "perPage": 1},
    )
    if r.status_code != 200:
        raise HTTPException(status_code=502)
    return bool(r.json().get("items"))


@app.post("/subscribe")
async def subscribe(request: Request):
    _limite_susc(request)
    channel, endpoint, sub = await _leer_susc(request)
    keys = sub.get("keys") if isinstance(sub.get("keys"), dict) else {}
    if not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(status_code=400, detail="Suscripción incompleta")
    try:
        if not await _canal_existe(channel):
            raise HTTPException(status_code=404, detail="Ese canal no existe")
        actuales = await _susc_de(endpoint)
        if any(i.get("channel") == channel for i in actuales):
            return {"ok": True, "suscrito": True, "canales": len(actuales)}
        if len(actuales) >= MAX_CANALES_POR_ENDPOINT:
            raise HTTPException(status_code=429, detail="Llegaste al máximo de canales con avisos en este navegador.")
        limpio = {"endpoint": endpoint, "keys": {"p256dh": str(keys["p256dh"])[:200], "auth": str(keys["auth"])[:100]}}
        if sub.get("expirationTime") is not None:
            limpio["expirationTime"] = sub.get("expirationTime")
        r = await _http.post(
            f"{PB_URL}/api/collections/push_subscriptions/records",
            auth=_SU,
            json={"channel": channel, "endpoint": endpoint, "subscription": json.dumps(limpio)},
        )
        if r.status_code != 200:
            raise HTTPException(status_code=502)
        return {"ok": True, "suscrito": True, "canales": len(actuales) + 1}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500)


@app.post("/subscribe/estado")
async def subscribe_estado(request: Request):
    """¿Este navegador (endpoint) tiene avisos de ESTE canal? El botón «Avísame» es por canal, no por navegador."""
    channel, endpoint, _ = await _leer_susc(request)
    try:
        actuales = await _susc_de(endpoint)
        return {"suscrito": any(i.get("channel") == channel for i in actuales), "canales": len(actuales)}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500)


@app.delete("/subscribe")
async def unsubscribe(request: Request):
    """Borra solo la suscripción de ese canal. Devuelve cuántos canales le quedan al navegador: el navegador solo
    cancela su suscripción (sub.unsubscribe()) cuando ya no queda ninguno."""
    _limite_susc(request)
    channel, endpoint, _ = await _leer_susc(request)
    try:
        actuales = await _susc_de(endpoint)
        quedan = 0
        for it in actuales:
            if it.get("channel") == channel:
                r = await _http.delete(f"{PB_URL}/api/collections/push_subscriptions/records/{it['id']}", auth=_SU)
                # 404 = ya no estaba. Cualquier otro fallo se informa: si no, el botón diría «cancelado» y los avisos
                # de este canal seguirían llegando (revisión de Codex, PR #21).
                if r.status_code not in (200, 204, 404):
                    raise HTTPException(status_code=502, detail="No pudimos quitar el aviso. Intenta otra vez.")
            else:
                quedan += 1
        return {"ok": True, "suscrito": False, "canales": quedan}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500)


async def _marcar_primer_directo(channel: str):
    """La primera vez que un canal sale en vivo queda visible como canal (first_live_at).
    Nunca lanza: un fallo aquí no puede afectar el aviso ni la transmisión."""
    try:
        if not CHANNEL_RE.match(channel):
            return
        token = await _admin_token()
        r = await _http.get(
            f"{PB_URL}/api/collections/streamers/records",
            auth=_SU,
            params={"filter": f'key={_q(channel)} && first_live_at=""', "fields": "id", "perPage": 1},
        )
        for rec in r.json().get("items", []):
            await _http.patch(
                f"{PB_URL}/api/collections/streamers/records/{rec['id']}",
                auth=_SU,
                json={"first_live_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.000Z")},
            )
            _streamers_cache["data"] = None
    except Exception:
        pass


_ULTIMO_AVISO: dict = {}   # path → hora del último push "está en vivo"
AVISO_PAUSA = 600


def _es_llamada_interna(request: Request) -> bool:
    """Solo scripts del propio servidor (o de corillo-server por el túnel WireGuard, 10.77.0.2) hablando
    directo con :3004. Lo que entra por nginx también llega desde 127.0.0.1, pero nginx siempre añade
    X-Real-IP: así se distingue. El puerto 3004 no está abierto en el firewall de Linode."""
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "10.77.0.2") and "x-real-ip" not in request.headers


@app.post("/internal/notify")
async def internal_notify(request: Request):
    if not _es_llamada_interna(request):
        raise HTTPException(status_code=403)
    try:
        path = (await request.json()).get("path", "")
    except Exception:
        path = ""
    if path.startswith("live/"):
        await _marcar_primer_directo(path[5:])
    # Si OBS se reconecta (internet que parpadea), mediamtx vuelve a llamar: no repetir el push en 10 min.
    ahora = time.time()
    if ahora - _ULTIMO_AVISO.get(path, 0) < AVISO_PAUSA:
        return {"sent": 0, "stale": 0, "repetido": True}
    _ULTIMO_AVISO[path] = ahora
    if not VAPID_PRIVATE_KEY or not VAPID_PUBLIC_KEY:
        raise HTTPException(status_code=503)
    try:
        if not path.startswith("live/"):
            raise HTTPException(status_code=400)
        channel = path[5:]

        token = await _admin_token()

        # Suscripciones del canal
        r = await _http.get(
            f"{PB_URL}/api/collections/push_subscriptions/records",
            auth=_SU,
            params={"filter": f'channel={_q(channel)}', "perPage": 500},
        )
        items = r.json().get("items", [])
        if not items:
            return {"sent": 0, "stale": 0}

        # Nombre del streamer
        sr = await _http.get(
            f"{PB_URL}/api/collections/streamers/records",
            auth=_SU,
            params={"filter": f'key={_q(channel)}', "fields": "display_name", "perPage": 1},
        )
        name = (sr.json().get("items") or [{}])[0].get("display_name", channel.upper())

        payload = json.dumps({
            "title": f"{name} está en vivo",
            "body": "corillo.live · Puerto Rico",
            "url": f"/{channel}/",
            "channel": channel,
        })

        # webpush() es síncrono: en un hilo y todos a la vez (antes bloqueaba la API con cada suscripción).
        def enviar(item):
            try:
                raw = item["subscription"]
                sub = raw if isinstance(raw, dict) else json.loads(raw)
                # Nunca un POST a una dirección interna: solo servicios de push conocidos (las suscripciones viejas,
                # guardadas antes de validar el endpoint, se descartan aquí).
                if not endpoint_push_valido(sub.get("endpoint", "")):
                    return item["id"]
                webpush(
                    subscription_info=sub,
                    data=payload,
                    vapid_private_key=VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": f"mailto:{VAPID_MAILTO}"},
                    timeout=10,
                )
            except WebPushException as ex:
                # 403: la suscripción se hizo con otras llaves VAPID (las viejas se perdieron con el disco)
                if ex.response is not None and ex.response.status_code in (403, 404, 410):
                    return item["id"]
            except Exception:
                pass
            return None

        resultados = await asyncio.gather(*(asyncio.to_thread(enviar, it) for it in items))
        stale = [r for r in resultados if r]

        for rec_id in stale:
            await _http.delete(
                f"{PB_URL}/api/collections/push_subscriptions/records/{rec_id}",
                auth=_SU,
            )

        return {"sent": len(items) - len(stale), "stale": len(stale)}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500)


_CLIPS = asyncio.Semaphore(2)   # máximo 2 ffmpeg de clips a la vez (antes: uno por petición, sin límite)


@app.get("/clip/{channel}")
async def get_clip(channel: str):
    if not CHANNEL_RE.match(channel or ""):
        raise HTTPException(status_code=400)
    if _CLIPS.locked():
        raise HTTPException(status_code=429, detail="Hay otros clips en proceso, intenta en unos segundos")
    async with _CLIPS:
        return await _clip_canal(channel)


async def _clip_canal(channel: str):
    files = sorted(glob.glob(f"/var/vods/live/{channel}/*.mp4"), key=os.path.getmtime)
    if not files:
        raise HTTPException(status_code=404, detail="Sin grabación activa")
    latest = files[-1]
    out = f"/tmp/clip_{channel}_{int(time.time())}.mp4"
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-sseof", "-30", "-i", latest,
        "-c", "copy", "-movflags", "+faststart", out,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.communicate(), timeout=25)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(status_code=504, detail="Timeout generando clip")
    if proc.returncode != 0 or not os.path.exists(out):
        raise HTTPException(status_code=500, detail="Error generando clip")
    def _cleanup():
        time.sleep(120)
        try: os.unlink(out)
        except: pass
    threading.Thread(target=_cleanup, daemon=True).start()
    return FileResponse(out, media_type="video/mp4", filename=f"clip_{channel}.mp4")


@app.get("/clip/vod/{vod_id}")
async def get_vod_clip(vod_id: str, t: float = 0, dur: float = 30):
    if not vod_id or not re.match(r'^[a-zA-Z0-9]+$', vod_id):
        raise HTTPException(status_code=400)
    t   = max(0.0, t)
    dur = min(max(1.0, dur), 300.0)
    token = await _admin_token()
    r = await _http.get(
        f"{PB_URL}/api/collections/vods/records/{vod_id}",
        auth=_SU,
        params={"fields": "channel,filename,public"},
    )
    if r.status_code != 200:
        raise HTTPException(status_code=404)
    vod = r.json()
    if not vod.get("public"):
        raise HTTPException(status_code=404)   # VOD privado: antes se podían sacar clips igual
    if _CLIPS.locked():
        raise HTTPException(status_code=429, detail="Hay otros clips en proceso, intenta en unos segundos")
    async with _CLIPS:
        return await _clip_vod(vod, vod_id, t, dur)


async def _clip_vod(vod: dict, vod_id: str, t: float, dur: float):
    channel  = vod.get("channel", "")
    filename = vod.get("filename", "")
    if not channel or '/' in channel or '..' in channel:
        raise HTTPException(status_code=400)
    if not filename or '/' in filename or '..' in filename:
        raise HTTPException(status_code=400)
    filepath = f"/var/vods/live/{channel}/{filename}"
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    out = f"/tmp/vod_clip_{vod_id}_{int(t)}_{int(time.time())}.mp4"
    timeout_secs = 30
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y",
        "-ss", str(t), "-i", filepath,
        "-t", str(dur),
        "-c", "copy",
        "-avoid_negative_ts", "1",
        "-movflags", "+faststart", out,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.communicate(), timeout=timeout_secs)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(status_code=504)
    if proc.returncode != 0 or not os.path.exists(out):
        raise HTTPException(status_code=500)
    def _cleanup():
        time.sleep(120)
        try: os.unlink(out)
        except: pass
    threading.Thread(target=_cleanup, daemon=True).start()
    return FileResponse(out, media_type="video/mp4", filename=f"clip_{channel}_{int(t)}s.mp4")



# ── Versiones livianas de los reels (720p / 480p) para que carguen rápido en el celular ──
REEL_VARIANTS_SCRIPT = "/var/www/stream/scripts/reel-variants.py"


def _spawn_reel_variants(path: str) -> None:
    """Genera 720p/480p en segundo plano (nice/ionice al mínimo); no bloquea la respuesta ni falla el reel."""
    try:
        import subprocess as _sp, sys as _sys
        _sp.Popen([_sys.executable, REEL_VARIANTS_SCRIPT, path], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, start_new_session=True)
    except Exception:
        pass


def _unlink_variants(fp: "Path") -> None:
    for t in ("720", "480"):
        Path(fp.parent / f"{fp.stem}_{t}.mp4").unlink(missing_ok=True)


@app.post("/reel")
async def create_reel(request: Request):
    """Genera un reel 9:16 desde un VOD. Requiere auth del streamer propietario."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)

    data   = await request.json()
    vod_id = data.get("vod_id", "")
    start  = float(data.get("start", 0))
    end    = float(data.get("end", 60))
    public = bool(data.get("public", False))
    title  = str(data.get("title", ""))[:80]
    # crop_x: posición horizontal normalizada 0.0 (izq) → 1.0 (der). None = center crop.
    crop_x_raw = data.get("crop_x")
    crop_x = float(crop_x_raw) if crop_x_raw is not None else None
    if crop_x is not None:
        crop_x = max(0.0, min(1.0, crop_x))

    # face overlay: region of the source video to composite on top of the 9:16 output.
    # All values normalized 0-1 relative to video dimensions. None = no overlay.
    def _clamp01(v): return max(0.0, min(1.0, float(v)))
    face_x_raw = data.get("face_x")
    face_y_raw = data.get("face_y")
    face_w_raw = data.get("face_w")
    face_h_raw = data.get("face_h")
    use_face = all(v is not None for v in [face_x_raw, face_y_raw, face_w_raw, face_h_raw])
    if use_face:
        face_x = _clamp01(face_x_raw)
        face_y = _clamp01(face_y_raw)
        face_w = max(0.05, _clamp01(face_w_raw))
        face_h = max(0.05, _clamp01(face_h_raw))

    face_pos = data.get("face_pos", "bl")
    if face_pos not in ("tl", "tr", "bl", "br"):
        face_pos = "bl"
    face_shape = data.get("face_shape", "square")
    if face_shape not in ("square", "circle"):
        face_shape = "square"

    if not vod_id:
        raise HTTPException(status_code=400, detail="Falta vod_id")

    duration = end - start
    if duration < 5 or duration > 60:
        raise HTTPException(status_code=400, detail="Duración debe ser entre 5 y 60 segundos")
    if start < 0:
        raise HTTPException(status_code=400, detail="Inicio inválido")

    # Verificar identidad del streamer
    channel = await _streamer_from_token(auth)

    # Obtener info del VOD con token admin
    token = await _admin_token()
    rv = await _http.get(
        f"{PB_URL}/api/collections/vods/records/{vod_id}",
        auth=_SU,
        params={"fields": "channel,filename,filepath,duration"},
    )
    if rv.status_code != 200:
        raise HTTPException(status_code=404, detail="VOD no encontrado")
    vod = rv.json()

    if vod.get("channel") != channel:
        raise HTTPException(status_code=403, detail="Este VOD no te pertenece")

    vod_filepath = vod.get("filepath", "")
    if not vod_filepath or not os.path.exists(vod_filepath):
        raise HTTPException(status_code=404, detail="Archivo VOD no encontrado en el servidor")

    vod_duration = float(vod.get("duration") or 0)
    if vod_duration > 0 and end > vod_duration:
        raise HTTPException(status_code=400, detail=f"El fin ({end}s) supera la duración del VOD ({vod_duration}s)")

    # Preparar rutas de salida
    reel_dir = Path(f"/var/vods/reels/{channel}")
    reel_dir.mkdir(parents=True, exist_ok=True)
    ts  = int(time.time())
    out = str(reel_dir / f"{ts}.mp4")
    thumb_out = str(reel_dir / f"{ts}.jpg")

    # ffmpeg: crop 9:16 desde posición elegida por el usuario (o centro si no viene)
    # crop=w=ih*9/16 : h=ih : x=(iw-ih*9/16)*crop_x : y=0  → scale 1080×1920
    if crop_x is not None:
        bg_filter = f"crop=ih*9/16:ih:(iw-ih*9/16)*{crop_x:.6f}:0,scale=1080:1920"
    else:
        bg_filter = "scale=-2:1920,crop=1080:1920"

    if use_face:
        # Overlay position in the 9:16 output (16px padding from edges)
        pos_map = {"tl": ("16", "16"), "tr": ("W-w-16", "16"),
                   "bl": ("16", "H-h-16"), "br": ("W-w-16", "H-h-16")}
        ox, oy = pos_map[face_pos]

        if face_shape == "circle":
            # Scale to square, apply circular alpha mask via geq, overlay with alpha
            face_part = (
                f"[0:v]crop=iw*{face_w:.6f}:ih*{face_h:.6f}:iw*{face_x:.6f}:ih*{face_y:.6f},"
                f"scale=360:360,"
                f"format=rgba,"
                f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='255*lte(sqrt((X-180)*(X-180)+(Y-180)*(Y-180)),180)'[face]"
            )
            overlay_expr = f"overlay={ox}:{oy}:format=auto"
        else:
            face_part = (
                f"[0:v]crop=iw*{face_w:.6f}:ih*{face_h:.6f}:iw*{face_x:.6f}:ih*{face_y:.6f},"
                f"scale=360:-2[face]"
            )
            overlay_expr = f"overlay={ox}:{oy}"

        filter_complex = (
            f"[0:v]{bg_filter}[bg];"
            f"{face_part};"
            f"[bg][face]{overlay_expr}[out]"
        )
    else:
        filter_complex = f"[0:v]{bg_filter}[out]"

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y",
        "-ss", str(int(start)), "-i", vod_filepath,
        "-t", str(int(duration) + 1),
        "-filter_complex", filter_complex,
        "-map", "[out]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        out,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.communicate(), timeout=180)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(status_code=504, detail="Timeout generando reel")

    if proc.returncode != 0 or not os.path.exists(out):
        raise HTTPException(status_code=500, detail="Error generando reel con ffmpeg")

    # Thumbnail del reel
    thumb_url = ""
    tp = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-ss", "1", "-i", out,
        "-vframes", "1", "-vf", "scale=540:960", "-q:v", "3",
        thumb_out,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(tp.communicate(), timeout=20)
        if os.path.exists(thumb_out):
            thumb_url = f"/vods/reels/{channel}/{ts}.jpg"
    except Exception:
        pass

    size = os.path.getsize(out) if os.path.exists(out) else 0

    # Guardar en PocketBase
    rr = await _http.post(
        f"{PB_URL}/api/collections/reels/records",
        auth=_SU,
        json={
            "channel":   channel,
            "vod_id":    vod_id,
            "filename":  f"{ts}.mp4",
            "filepath":  out,
            "duration":  int(duration),
            "start_sec": int(start),
            "end_sec":   int(end),
            "thumb":     thumb_url,
            "public":    public,
            "title":     title,
            "size":      size,
            "date":      datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.000Z'),
        },
        timeout=15,
    )
    if rr.status_code not in (200, 201):
        raise HTTPException(status_code=500, detail="Error guardando reel en base de datos")

    rec = rr.json()
    _spawn_reel_variants(out)
    return {
        "id":           rec["id"],
        "filename":     f"{ts}.mp4",
        "thumb":        thumb_url,
        "duration":     int(duration),
        "public":       public,
        "download_url": f"/vods/reels/{channel}/{ts}.mp4",
    }


@app.post("/reel/upload")
async def upload_reel(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(""),
    public: str = Form("false"),
    record_id: str = Form(""),
):
    """Sube un video propio como reel. Solo streamers autenticados."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)

    # Verificar identidad del streamer
    channel = await _streamer_from_token(auth)

    # Validar tipo MIME
    ct = file.content_type or ""
    if not ct.startswith("video/"):
        raise HTTPException(status_code=400, detail="Solo se aceptan archivos de video")

    # Leer archivo en memoria (límite 500 MB)
    MAX_SIZE = 500 * 1024 * 1024
    data = await file.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="El archivo supera los 500 MB")

    # Guardar temporal
    reel_dir = Path(f"/var/vods/reels/{channel}")
    reel_dir.mkdir(parents=True, exist_ok=True)
    ts  = int(time.time())
    tmp = str(reel_dir / f"{ts}_upload_tmp{Path(file.filename or '.mp4').suffix}")
    out = str(reel_dir / f"{ts}.mp4")
    thumb_out = str(reel_dir / f"{ts}.jpg")

    with open(tmp, "wb") as f_:
        f_.write(data)

    # Obtener duración con ffprobe
    pp = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "format=duration", "-of", "csv=p=0", tmp,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    stdout, _ = await pp.communicate()
    try:
        duration = float(stdout.decode().strip())
    except Exception:
        os.unlink(tmp)
        raise HTTPException(status_code=400, detail="No se pudo leer la duración del video")

    if duration > 60:
        os.unlink(tmp)
        raise HTTPException(status_code=400, detail="El video no puede superar los 60 segundos")

    # Detectar dimensiones para saber si es 16:9 o ya está en 9:16
    dp = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0", tmp,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    dim_out, _ = await dp.communicate()
    try:
        w, h = [int(x) for x in dim_out.decode().strip().split(",")]
        is_landscape = w > h
    except Exception:
        is_landscape = False

    if is_landscape:
        # 16:9 → center crop al centro para 9:16
        vf_args = ["-vf", "scale=-2:1920,crop=1080:1920"]
    else:
        # Ya es 9:16 o portrait — solo escalar a 1080×1920 sin cortar
        vf_args = ["-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2"]

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-i", tmp,
        *vf_args,
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        out,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.communicate(), timeout=300)
    except asyncio.TimeoutError:
        proc.kill()
        os.unlink(tmp)
        raise HTTPException(status_code=504, detail="Timeout procesando video")

    os.unlink(tmp)

    if proc.returncode != 0 or not os.path.exists(out):
        raise HTTPException(status_code=500, detail="Error procesando el video")

    # Thumbnail
    thumb_url = ""
    tp = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-ss", "1", "-i", out,
        "-vframes", "1", "-vf", "scale=540:960", "-q:v", "3",
        thumb_out,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(tp.communicate(), timeout=20)
        if os.path.exists(thumb_out):
            thumb_url = f"/vods/reels/{channel}/{ts}.jpg"
    except Exception:
        pass

    size = os.path.getsize(out) if os.path.exists(out) else 0
    is_public = public.lower() in ("true", "1", "yes")
    token = await _admin_token()

    rr = await _http.post(
        f"{PB_URL}/api/collections/reels/records",
        auth=_SU,
        json={
            "channel":   channel,
            "vod_id":    "",
            "filename":  f"{ts}.mp4",
            "filepath":  out,
            "duration":  int(duration),
            "start_sec": 0,
            "end_sec":   int(duration),
            "thumb":     thumb_url,
            "public":    is_public,
            "title":     title.strip()[:120],
            "size":      size,
            "date":      datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.000Z'),
        },
        timeout=15,
    )
    if rr.status_code not in (200, 201):
        raise HTTPException(status_code=500, detail="Error guardando reel en base de datos")

    rec = rr.json()
    _spawn_reel_variants(out)
    return {
        "id":           rec["id"],
        "filename":     f"{ts}.mp4",
        "thumb":        thumb_url,
        "duration":     int(duration),
        "public":       is_public,
        "download_url": f"/vods/reels/{channel}/{ts}.mp4",
    }


@app.delete("/reel/{reel_id}")
async def delete_reel(reel_id: str, request: Request):
    """Elimina un reel. Solo el streamer propietario puede borrarlo."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)

    token       = await _admin_token()
    rec, _      = await _verify_reel_owner(reel_id, auth, token)

    # Borrar archivos físicos
    fp = Path(rec.get("filepath", ""))
    fp.unlink(missing_ok=True)
    fp.with_suffix(".jpg").unlink(missing_ok=True)
    _unlink_variants(fp)

    # Borrar registro en PocketBase
    await _http.delete(
        f"{PB_URL}/api/collections/reels/records/{reel_id}",
        auth=_SU,
    )
    return {"ok": True}


@app.delete("/vod/{vod_id}")
async def delete_vod(vod_id: str, request: Request):
    """Elimina un VOD. Solo el streamer propietario puede borrarlo."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)

    channel = await _streamer_from_token(auth)
    token   = await _admin_token()

    # Obtener el registro del VOD
    rv = await _http.get(
        f"{PB_URL}/api/collections/vods/records/{vod_id}",
        auth=_SU,
        params={"fields": "channel,filepath,filename"},
    )
    if rv.status_code != 200:
        raise HTTPException(status_code=404, detail="VOD no encontrado")
    vod = rv.json()

    # Verificar ownership
    if vod.get("channel") != channel:
        raise HTTPException(status_code=403, detail="Este VOD no te pertenece")

    # Borrar archivos físicos — solo bajo /var/vods/live/
    fp = Path(vod.get("filepath", ""))
    if str(fp).startswith("/var/vods/live/"):
        fp.unlink(missing_ok=True)
        fp.with_suffix(".jpg").unlink(missing_ok=True)
        _unlink_variants(fp)
        Path(fp.parent / (fp.stem + "-preview.mp4")).unlink(missing_ok=True)

    # Borrar registro en PocketBase
    await _http.delete(
        f"{PB_URL}/api/collections/vods/records/{vod_id}",
        auth=_SU,
    )
    return {"ok": True}


@app.patch("/reel/{reel_id}/visibility")
async def reel_visibility(reel_id: str, request: Request):
    """Cambia la visibilidad pública de un reel. Solo el propietario puede hacerlo."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)

    body   = await request.json()
    public = bool(body.get("public", False))

    token      = await _admin_token()
    _, _channel = await _verify_reel_owner(reel_id, auth, token)

    pr = await _http.patch(
        f"{PB_URL}/api/collections/reels/records/{reel_id}",
        auth=_SU,
        json={"public": public},
    )
    if pr.status_code != 200:
        raise HTTPException(status_code=500, detail="Error actualizando visibilidad")

    return {"ok": True, "public": public}


@app.post("/upload-vod")
async def upload_vod(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(""),
):
    """Sube un video como VOD. Solo streamers con upload_enabled=true."""
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise HTTPException(status_code=401)

    channel = await _streamer_from_token(auth)
    token   = await _admin_token()

    # Verificar upload_enabled
    sr = await _http.get(
        f"{PB_URL}/api/collections/streamers/records",
        auth=_SU,
        params={"filter": f'key={_q(channel)}', "fields": "upload_enabled,vod_plan", "perPage": 1},
    )
    items = sr.json().get("items", [])
    if not items or not items[0].get("upload_enabled"):
        raise HTTPException(status_code=403, detail="Upload no habilitado para este canal")
    vod_plan = items[0].get("vod_plan", "free")

    ct = file.content_type or ""
    if not ct.startswith("video/"):
        raise HTTPException(status_code=400, detail="Solo se aceptan archivos de video")

    # Stream a disco en chunks — evita cargar GB en memoria
    vod_dir = Path(f"/var/vods/live/{channel}")
    vod_dir.mkdir(parents=True, exist_ok=True)
    ts  = int(time.time())
    ext = Path(file.filename or ".mp4").suffix or ".mp4"
    tmp = str(vod_dir / f"{ts}_upload_tmp{ext}")
    out = str(vod_dir / f"{ts}.mp4")

    MAX_SIZE = 3 * 1024 * 1024 * 1024  # 3 GB
    written  = 0
    try:
        with open(tmp, "wb") as fh:
            while True:
                chunk = await file.read(4 * 1024 * 1024)  # 4 MB chunks
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_SIZE:
                    raise HTTPException(status_code=413, detail="El archivo supera los 3 GB")
                fh.write(chunk)
    except HTTPException:
        Path(tmp).unlink(missing_ok=True)
        raise

    # Duración
    pp = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", tmp,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    stdout, _ = await pp.communicate()
    try:
        duration = float(stdout.decode().strip())
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="No se pudo leer la duración del video")

    # Re-encode a MP4 web-optimizado: 1080p máx, cap 5 Mbps, AAC 128k, faststart.
    # El original suele venir a 15-20 Mbps (bitrate de transmisión), lo que causa
    # buffering en conexiones móviles. Re-encodear a 5 Mbps mantiene calidad web
    # comparable a YouTube/Netflix y baja el peso ~3×.
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-i", tmp,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-maxrate", "5M", "-bufsize", "10M",
        "-vf", "scale='min(1920,iw)':'min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos",
        "-profile:v", "high", "-level", "4.0", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-movflags", "+faststart",
        out,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        # Timeout generoso: re-encode toma ≈0.3-0.6× tiempo real con preset fast.
        # 1800s ≈ alcanza para videos de hasta ~45 min.
        await asyncio.wait_for(proc.communicate(), timeout=1800)
    except asyncio.TimeoutError:
        proc.kill()
        Path(tmp).unlink(missing_ok=True)
        raise HTTPException(status_code=504, detail="Timeout procesando video")

    Path(tmp).unlink(missing_ok=True)
    if proc.returncode != 0 or not os.path.exists(out):
        raise HTTPException(status_code=500, detail="Error procesando el video")

    # Thumbnail (JPEG, seek al 20% o 10s)
    seek      = min(10, max(1, int(duration * 0.2)))
    thumb_out = str(vod_dir / f"{ts}.jpg")
    tp = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-ss", str(seek), "-i", out,
        "-vframes", "1", "-vf", "scale=640:-2", "-q:v", "3",
        thumb_out,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(tp.communicate(), timeout=30)
    except Exception:
        pass

    # Preview 4s muted
    preview_out = str(vod_dir / f"{ts}-preview.mp4")
    prp = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-ss", str(seek), "-i", out,
        "-t", "4", "-vf", "scale=640:-2",
        "-c:v", "libx264", "-preset", "fast", "-crf", "32", "-an",
        "-movflags", "+faststart",
        preview_out,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(prp.communicate(), timeout=60)
    except Exception:
        pass

    size        = os.path.getsize(out) if os.path.exists(out) else 0
    thumb_url   = f"/vods/{channel}/{ts}.jpg"   if os.path.exists(thumb_out)   else ""
    preview_url = f"/vods/{channel}/{ts}-preview.mp4" if os.path.exists(preview_out) else ""
    title_clean = title.strip()[:120]

    vr = await _http.post(
        f"{PB_URL}/api/collections/vods/records",
        auth=_SU,
        json={
            "channel":  channel,
            "filename": f"{ts}.mp4",
            "filepath": out,
            "duration": int(duration),
            "size":     size,
            "date":     datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.000Z'),
            "thumb":    thumb_url,
            "preview":  preview_url,
            **({"title": title_clean} if title_clean else {}),
        },
        timeout=15,
    )
    if vr.status_code not in (200, 201):
        raise HTTPException(status_code=500, detail="Error guardando VOD en base de datos")

    rec = vr.json()

    # Retención (igual que vod-process.py)
    keep = 5 if vod_plan == "free" else 9999
    if keep < 9999:
        rv_list = await _http.get(
            f"{PB_URL}/api/collections/vods/records",
            auth=_SU,
            params={"filter": f'channel={_q(channel)}', "sort": "-date", "perPage": 200, "fields": "id,filepath"},
        )
        all_vods = rv_list.json().get("items", [])
        for old in all_vods[keep:]:
            fp = Path(old.get("filepath", ""))
            if str(fp).startswith("/var/vods/live/"):
                fp.unlink(missing_ok=True)
                fp.with_suffix(".jpg").unlink(missing_ok=True)
                _unlink_variants(fp)
                Path(fp.parent / (fp.stem + "-preview.mp4")).unlink(missing_ok=True)
            await _http.delete(
                f"{PB_URL}/api/collections/vods/records/{old['id']}",
                auth=_SU,
            )

    return {
        "id":       rec["id"],
        "filename": f"{ts}.mp4",
        "thumb":    thumb_url,
        "preview":  preview_url,
        "duration": int(duration),
        "size":     size,
    }


async def _mediamtx_resolution(path: str) -> tuple[int, int] | None:
    """Lee width/height reales del track de video de un path de mediamtx (None si no está online)."""
    try:
        r = await _http.get(f"{MEDIAMTX_URL}/v3/paths/get/{path}")
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    for t in r.json().get("tracks2", []):
        props = t.get("codecProps") or {}
        if "width" in props and "height" in props:
            return props["width"], props["height"]
    return None


@app.get("/live-manifest/{channel}")
async def live_manifest(channel: str):
    """Master playlist ABR con la RESOLUTION real de cada variante (lee mediamtx en vivo).
    Antes esto era un 'return' estático en nginx con 1920x1080/1280x720 fijos, que no
    reflejaba lo que el streamer manda de verdad — ver incidente 2026-09-09 (audio
    distorsionado por confiar en la etiqueta de calidad equivocada)."""
    if not CHANNEL_RE.match(channel):
        raise HTTPException(status_code=400)

    low_res, main_res = await asyncio.gather(
        _mediamtx_resolution(f"live/{channel}_low"),
        _mediamtx_resolution(f"live/{channel}"),
    )
    low_w,  low_h  = low_res  or (1280, 720)
    main_w, main_h = main_res or (1920, 1080)

    body = (
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-INDEPENDENT-SEGMENTS\n"
        f'#EXT-X-STREAM-INF:BANDWIDTH=2600000,RESOLUTION={low_w}x{low_h},NAME="{low_h}p"\n'
        f"/live/{channel}_low/main_stream.m3u8\n"
        f'#EXT-X-STREAM-INF:BANDWIDTH=7000000,RESOLUTION={main_w}x{main_h},NAME="{main_h}p"\n'
        f"/live/{channel}/main_stream.m3u8\n"
    )
    return Response(
        content=body,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"},
    )


@app.get("/stats/{channel}")
async def channel_stats(channel: str):
    if not channel or '/' in channel or '..' in channel:
        raise HTTPException(status_code=400)
    token = await _admin_token()
    r = await _http.get(
        f"{PB_URL}/api/collections/vods/records",
        auth=_SU,
        params={
            "filter": f'channel={_q(channel)}',
            "fields": "duration",
            "perPage": 500,
        },
    )
    if r.status_code != 200:
        raise HTTPException(status_code=502)
    items = r.json().get("items", [])
    if not items:
        return {"streams": 0, "total_hours": 0, "avg_duration_min": 0, "peak_viewers": None}
    total_secs = sum(v.get("duration") or 0 for v in items)
    total_hours = round(total_secs / 3600, 1)
    avg_min = round(total_secs / len(items) / 60)
    return {
        "streams":          len(items),
        "total_hours":      total_hours,
        "avg_duration_min": avg_min,
        "peak_viewers":     None,
    }


# ── Mercado (/api/mercado/*) ──
# Salió del sitio el 28-dic-2026 (código del sitio en la marca mercado-guardado-28dic). La API queda apagada salvo
# MERCADO_ACTIVO=1 (las pruebas lo prenden). Para traerlo de vuelta: MERCADO_ACTIVO=1 en corillo-api/.env y reiniciar.
if os.environ.get("MERCADO_ACTIVO") == "1":
    import mercado
    mercado.bind(lambda: _http, _admin_token, _olvidar_token)
    app.include_router(mercado.router)

# ── Avisos de overlays (/api/overlays/reporte) ──
import overlays
overlays.bind(lambda: _http)
app.include_router(overlays.router)


# ── Informes de diagnóstico de Streamer Pro 4 (/api/sp4/informe) ──
import sp4_informes
app.include_router(sp4_informes.router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.on_event("startup")
async def startup():
    global _http
    _http = httpx.AsyncClient(timeout=8, limits=httpx.Limits(max_connections=10, max_keepalive_connections=3))
    sp4_informes.arrancar()


@app.on_event("shutdown")
async def shutdown():
    if _http:
        await _http.aclose()
