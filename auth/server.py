"""
corillo-auth — servicio minimalista de autenticación RTMP para MediaMTX.
Solo hace una cosa: validar stream keys contra PocketBase.
Puerto 3002. Sin dependencias del bot de chat.
"""
import hmac, json, os, re, time
from pathlib import Path
from urllib.parse import parse_qs
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import Response

load_dotenv()

PB_URL         = os.environ.get("PB_URL", "https://pb.corillo.live")
PB_ADMIN_EMAIL = os.environ.get("PB_ADMIN_EMAIL", "")
PB_ADMIN_PASS  = os.environ.get("PB_ADMIN_PASS", "")

app = FastAPI()

_http: httpx.AsyncClient = None

_pb_token: dict = {"token": "", "ts": 0.0}
PB_TOKEN_TTL = 86400  # 24h

_key_cache: dict = {}  # canal → {"stream_key": str, "ts": float}
KEY_CACHE_TTL = 60     # segundos

CANAL_RE   = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")   # nombre de canal válido (y seguro para el filtro de PocketBase)
INTERNA_RE = re.compile(r"^live/[a-z0-9_-]+_(low|rtc)$")  # variantes que genera el propio server (720p y WebRTC)
# Canal de pruebas (17-dic-2026, pedido de Marcos): Streamer Pro transmite desde el CI de GitHub a pruebas/<nombre>
# para probar contra la plataforma real. Fuera de live/: no sale en el sitio, no graba VOD y no avisa en Discord.
# Clave aparte (PRUEBAS_STREAM_KEY en el .env); sin ella, nadie puede publicar ahí.
PRUEBAS_RE  = re.compile(r"^pruebas/[a-z0-9_-]{1,40}$")
# Vertical 9:16 (19-dic-2026): live/<canal>_v es el MISMO canal en vertical y se publica con la clave de <canal>.
# Así solo el dueño del canal puede publicar su vertical. Ningún canal puede llamarse *_v (corillo-cuentas lo impide).
VERTICAL_RE = re.compile(r"^live/([a-z0-9][a-z0-9_-]{0,39})_v$")
PRUEBAS_KEY = os.environ.get("PRUEBAS_STREAM_KEY", "")
LOCAL      = ("127.0.0.1", "::1")


@app.on_event("startup")
async def startup():
    global _http
    _http = httpx.AsyncClient(timeout=5.0)
    _cargar_rechazos()


@app.on_event("shutdown")
async def shutdown():
    await _http.aclose()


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


async def _pb_get(url: str, **kw) -> httpx.Response:
    """GET a PocketBase con el token de superusuario. Si contesta 401/403 (token vencido o revocado), se olvida el
    token y se repite una vez con uno nuevo (igual que _pb() de api/mercado.py; auditoría de flujos, 27-dic-2026)."""
    r = await _http.get(url, headers={"Authorization": await _admin_token()}, **kw)
    if r.status_code in (401, 403):
        _pb_token.update({"token": "", "ts": 0.0})
        r = await _http.get(url, headers={"Authorization": await _admin_token()}, **kw)
    return r


# ── Último rechazo por canal (27-dic-2026) ──
# Para que /perfil/ le diga al streamer por qué OBS no conecta. Se guarda el motivo y la hora, NUNCA la clave.
# En memoria y copiado a un archivo pequeño (sobrevive un reinicio).
RECHAZOS_FILE = Path(os.environ.get("RECHAZOS_FILE", Path(__file__).resolve().parent / "rechazos.json"))
MOTIVOS = {
    "sin_clave":      "no se envió ninguna clave",
    "clave":          "clave incorrecta",
    "inactiva":       "la cuenta no está activa",
    "no_existe":      "ese canal no existe",
    "duplicado":      "hay más de una cuenta con ese canal",
    "sin_stream_key": "la cuenta no tiene clave de transmisión",
    "error":          "no pudimos comprobar la clave (falla del servidor)",
}
_rechazos: dict = {}


def _cargar_rechazos():
    try:
        datos = json.loads(RECHAZOS_FILE.read_text())
        if isinstance(datos, dict):
            _rechazos.update({k: v for k, v in datos.items() if isinstance(v, dict) and v.get("motivo") in MOTIVOS})
    except Exception:
        pass


def _anotar_rechazo(channel: str, motivo: str, ip: str = ""):
    print(f"[auth] publicación rechazada canal={channel} motivo={motivo} ip={ip}", flush=True)
    if not CANAL_RE.match(channel):
        return
    _rechazos[channel] = {"motivo": motivo, "texto": MOTIVOS[motivo], "ts": time.time()}
    if len(_rechazos) > 2000:   # acotado: se quedan los más recientes
        for k, _ in sorted(_rechazos.items(), key=lambda kv: kv[1]["ts"])[:500]:
            _rechazos.pop(k, None)
    # A disco a lo más cada 10 s: una ráfaga de claves malas no escribe el archivo en cada intento (revisión de DeepSeek).
    if time.time() - _rechazos_guardado[0] < 10:
        return
    _rechazos_guardado[0] = time.time()
    try:
        tmp = RECHAZOS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_rechazos))
        tmp.replace(RECHAZOS_FILE)
    except Exception:
        pass


_rechazos_guardado = [0.0]


async def _validate(channel: str, secret: str) -> tuple[bool, str]:
    """(válida, motivo del rechazo). El motivo es una llave de MOTIVOS ('' si es válida)."""
    now = time.time()
    cached = _key_cache.get(channel)
    if cached and now - cached["ts"] < KEY_CACHE_TTL:
        ok = bool(cached["stream_key"]) and hmac.compare_digest(cached["stream_key"], secret)
        return ok, "" if ok else ("clave" if cached["stream_key"] else "sin_stream_key")
    try:
        # Sin filtrar por active: así se distingue «cuenta no activa» de «canal no existe» al explicarle al streamer.
        r = await _pb_get(
            f"{PB_URL}/api/collections/streamers/records",
            params={"filter": f'key="{channel}"', "fields": "key,stream_key,active"},
        )
        if r.status_code != 200:
            return False, "error"
        items = r.json().get("items", [])
        # 1-nov-2026 (auditoría): exactamente un canal con ese key. Si hubiera dos (antes se podía), no se adivina
        # cuál es el bueno: se rechaza y se avisa en el log.
        if not items:
            return False, "no_existe"
        if len(items) != 1:
            print(f"[auth] {len(items)} registros con key={channel!r}: publicación rechazada", flush=True)
            return False, "duplicado"
        if not items[0].get("active"):
            return False, "inactiva"
        sk = items[0].get("stream_key", "")
        _key_cache[channel] = {"stream_key": sk, "ts": now}
        if not sk:
            return False, "sin_stream_key"
        ok = hmac.compare_digest(sk, secret)
        return ok, "" if ok else "clave"
    except Exception:
        return False, "error"


def _interna(request: Request) -> bool:
    """Solo corillo-api en el mismo VPS (sale por 10.77.0.1 o localhost). corillo-server (10.77.0.2) no entra."""
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "10.77.0.1")


@app.post("/internal/olvidar")
async def internal_olvidar(request: Request):
    """corillo-api lo llama al regenerar la clave: la vieja deja de valer ya y la nueva funciona sin esperar 60 s."""
    if not _interna(request):
        return Response(status_code=403)
    try:
        channel = str((await request.json()).get("channel", ""))
    except Exception:
        channel = ""
    if not CANAL_RE.match(channel):
        return Response(status_code=400)
    _key_cache.pop(channel, None)
    _rechazos.pop(channel, None)   # el rechazo viejo ya no explica nada con la clave nueva
    return {"ok": True}


@app.get("/internal/rechazo/{channel}")
async def internal_rechazo(channel: str, request: Request):
    if not _interna(request):
        return Response(status_code=403)
    if not CANAL_RE.match(channel):
        return Response(status_code=400)
    return {"rechazo": _rechazos.get(channel)}


@app.post("/auth")
async def mtx_auth(request: Request):
    try:
        data = await request.json()
    except Exception:
        return Response(status_code=401)

    action = data.get("action", "")
    path   = data.get("path", "")
    ip     = data.get("ip", "")
    query  = data.get("query", "")

    # Viewers — libre
    if action in ("read", "playback"):
        return Response(status_code=200)

    # API interna — solo localhost y corillo-vps por el túnel WireGuard (10.77.0.1)
    if action in ("api", "metrics", "pprof"):
        if ip in ("127.0.0.1", "::1", "10.77.0.1"):
            return Response(status_code=200)
        return Response(status_code=401)

    # Publish de las variantes _low/_rtc: solo los ffmpeg del propio corillo-server (31-oct-2026).
    # Antes mediamtx las excluía de la auth y cualquiera en internet podía publicar ahí y reemplazar
    # el 720p o el WebRTC de un canal (overridePublisher: yes).
    if action == "publish" and INTERNA_RE.match(path):
        return Response(status_code=200 if ip in LOCAL else 401)

    if action == "publish" and PRUEBAS_RE.match(path):
        params = parse_qs(query.lstrip("?"))
        secret = (params.get("secret") or params.get("pass") or [None])[0]
        ok = bool(PRUEBAS_KEY) and bool(secret) and hmac.compare_digest(PRUEBAS_KEY, secret)
        return Response(status_code=200 if ok else 401)

    # Publish — validar stream key
    if action == "publish":
        params  = parse_qs(query.lstrip("?"))
        secret  = (params.get("secret") or params.get("pass") or [None])[0]
        channel = path.removeprefix("live/").split("?")[0]
        vertical = VERTICAL_RE.match(path)
        if vertical:
            channel = vertical.group(1)   # la clave que vale es la del canal, no la de "<canal>_v"
        if not CANAL_RE.match(channel):
            print(f"[auth] publicación rechazada: path inválido ip={ip}", flush=True)
            return Response(status_code=401)
        if not secret:
            _anotar_rechazo(channel, "sin_clave", ip)
            return Response(status_code=401)
        valid, motivo = await _validate(channel, secret)
        if not valid:
            _anotar_rechazo(channel, motivo or "clave", ip)
        return Response(status_code=200 if valid else 401)

    return Response(status_code=401)


@app.get("/health")
def health():
    return {"status": "ok"}
