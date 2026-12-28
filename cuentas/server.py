"""
corillo-cuentas — registro de streamers desde el formulario de corillo.live/join/.
Crea la cuenta en PocketBase (active:false) y PocketBase manda el correo de verificación;
el hook pb_hooks/activate_on_verify.pb.js la activa al confirmar. Puerto 3003.
Antes se llamaba corillo-telegram: el flujo de solicitudes por bot de Telegram, los avisos
"en vivo" por Telegram/Stoat/Discord y la escritura en GitHub se quitaron el 30-oct-2026
(los avisos de Discord los dará el Corillo-Bot nuevo).
Desde el 27-dic-2026 cada cuenta creada le llega a Marcos por DM (avisar.py), sin el correo ni la contraseña.
"""
import asyncio, os, re, time, secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

load_dotenv()

PB_URL         = os.environ.get("PB_URL", "https://pb.corillo.live")
PB_ADMIN_EMAIL = os.environ.get("PB_ADMIN_EMAIL", "")
PB_ADMIN_PASS  = os.environ.get("PB_ADMIN_PASS", "")
# Aviso a Marcos por DM de Discord en cada cuenta nueva (27-dic-2026). Es el mismo avisar.py que usan corillo-api
# (overlays) y los vigilantes; vive en ~/avisar.py de corillo-vps (scripts/vps/avisar.py de corillo-server).
AVISAR_PY      = os.environ.get("AVISAR_PY", str(Path.home() / "avisar.py"))

STREAMER_COLORS = [
    "linear-gradient(135deg,#74b9ff,#0984e3)",
    "linear-gradient(135deg,#55efc4,#00b894)",
    "linear-gradient(135deg,#fd79a8,#e84393)",
    "linear-gradient(135deg,#fdcb6e,#e17055)",
    "linear-gradient(135deg,#a29bfe,#6c5ce7)",
    "linear-gradient(135deg,#00cec9,#00838f)",
    "linear-gradient(135deg,#ff7675,#d63031)",
    "linear-gradient(135deg,#ff9f43,#e06010)",
]

# Orígenes que pueden llamar a esta API desde el navegador (la página vive en Cloudflare Pages, otro dominio).
ORIGENES = ["https://corillo.live", "https://www.corillo.live", "http://localhost:4321", "http://localhost:8080"] + \
    [o.strip() for o in os.environ.get("CORS_EXTRA", "").split(",") if o.strip()]

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENES,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_http: httpx.AsyncClient = None

_register_rl: dict[str, list] = {}      # cuentas CREADAS por IP (1-nov-2026: antes contaba también los errores)
_register_intentos: dict[str, list] = {}  # intentos de cualquier tipo por IP (freno contra bots)
REGISTER_RL_MAX    = 3                    # cuentas creadas por hora por IP
REGISTER_INTENTOS_MAX = 15                # intentos por hora por IP (alguien que se equivoca no queda bloqueado)
REGISTER_RL_WINDOW = 3600

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

RESERVED_HANDLES = {
    'join', 'register', 'verificar', 'assets', 'mediamtx-api', 'live', 'api',
    'static', 'admin', 'robots', 'sitemap', 'favicon', 'index', 'stream',
    'dual', 'multiplayer', 'configuracion', 'roadmap', 'dmca', 'legal',
    'streamer-pro', 'player', 'perfil', 'webrtc', 'chat-api', 'twitch-api',
    'katatonia', 'tea', 'mira_sanganooo', '404', 'elbala', 'marcos',
    'pataecabra', 'streamerpro', 'radblaster', 'elhermanoquiles', 'xxdur3xx',
    'kamikazepr',
    # rutas del sitio (una cuenta con ese nombre quedaría tapada por la página)
    'mercado', 'equipo', 'ofertas', 'noticias', 'discord', 'streamers', 'vods', 'reels',
    'faq', 'software', 'embed', 'overlay', 'que_es_corillo', 'rss',
    # 1-nov-2026: todas las páginas del sitio (un canal con ese nombre quedaría tapado por la página)
    'ayuda', 'bochinchero', 'cine', 'configuracion', 'cuentas', 'dev', 'discord', 'dmca', 'embed', 'en', 'equipo', 'faq', 'join', 'legal', 'media', 'mercado', 'multiplayer', 'natcheck', 'noticias', 'ofertas', 'overlay', 'pb', 'perfil', 'player', 'que-es-corillo', 'reels', 'roadmap', 'software', 'stats', 'status', 'stoat', 'streamers', 'uptime', 'verificar', 'vods', 'www',
}


class RegisterRequest(BaseModel):
    handle:    str
    nombre:    str
    email:     str
    password:  str
    contenido: str
    plataforma: str = ""
    mensaje:   str = ""   # el campo «Algo más» se quitó del formulario (27-dic-2026); se acepta y se ignora
    hp:        str = ""


async def _pb_admin_token() -> str:
    r = await _http.post(
        f"{PB_URL}/api/collections/_superusers/auth-with-password",
        json={"identity": PB_ADMIN_EMAIL, "password": PB_ADMIN_PASS},
    )
    r.raise_for_status()
    return r.json()["token"]


@app.on_event("startup")
async def startup():
    global _http
    _http = httpx.AsyncClient(timeout=10.0)


@app.on_event("shutdown")
async def shutdown():
    await _http.aclose()


@app.post("/register")
async def register(req: RegisterRequest, request: Request):
    if req.hp:
        return {"ok": True}
    ip = (request.headers.get("x-real-ip")
          or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else "unknown"))
    now = time.time()
    intentos = [t for t in _register_intentos.get(ip, []) if now - t < REGISTER_RL_WINDOW]
    hits = [t for t in _register_rl.get(ip, []) if now - t < REGISTER_RL_WINDOW]
    if len(intentos) >= REGISTER_INTENTOS_MAX or len(hits) >= REGISTER_RL_MAX:
        raise HTTPException(status_code=429, detail="Demasiados intentos. Intenta más tarde.")
    intentos.append(now)
    _register_intentos[ip] = intentos
    _register_rl[ip] = hits

    handle = req.handle.strip().lower()
    if not re.match(r'^[a-z0-9][a-z0-9_]{2,23}$', handle):   # empieza con letra o número (la página del canal lo exige)
        raise HTTPException(status_code=400, detail="El nombre de canal no es válido: usa de 3 a 24 letras (a-z), números o _, y empieza con letra o número.")
    if "__" in handle:
        raise HTTPException(status_code=400, detail="El nombre de canal no puede tener dos guiones bajos seguidos (__).")
    if handle in RESERVED_HANDLES:
        raise HTTPException(status_code=400, detail="Ese nombre de canal está reservado, escoge otro.")
    # live/<canal>_v (vertical), _low (720p) y _rtc (WebRTC) son variantes de un canal: un handle así chocaría con ellas.
    if re.search(r"_(v|low|rtc)$", handle):
        raise HTTPException(status_code=400, detail="El nombre de canal no puede terminar en _v, _low ni _rtc.")
    if not req.nombre.strip() or not req.contenido.strip() or not req.email.strip():
        raise HTTPException(status_code=400, detail="Faltan campos obligatorios.")
    # El correo va dentro de un filtro de PocketBase: sin comillas ni nada raro
    if not EMAIL_RE.match(req.email.strip()):
        raise HTTPException(status_code=400, detail="Ese correo no parece válido. Revísalo e intenta otra vez.")
    if len(req.password) < 8:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 8 caracteres.")

    try:
        token = await _pb_admin_token()
    except Exception:
        raise HTTPException(status_code=503, detail="El servicio no está disponible en este momento. Intenta otra vez en unos minutos.")
    headers = {"Authorization": token}

    dup = await _http.get(
        f"{PB_URL}/api/collections/streamers/records",
        headers=headers,
        params={"filter": f'key="{handle}" || email="{req.email.strip()}"'},
    )
    if dup.status_code == 200 and dup.json().get("items"):
        items = [i for i in dup.json()["items"] if not await _liberar_si_abandonada(i, headers)]
    else:
        items = []
    if items:
        # Si las dos cosas chocan (mismo canal y mismo correo), se dice lo del correo: esa persona ya tiene cuenta.
        if any((i.get("email") or "").lower() == req.email.strip().lower() for i in items):
            raise HTTPException(status_code=409, detail="Ya hay una cuenta con ese correo: entra o recupera tu contraseña.")
        raise HTTPException(status_code=409, detail="Ese nombre de canal ya está en uso, escoge otro.")

    color = STREAMER_COLORS[hash(handle) % len(STREAMER_COLORS)]
    bio = req.contenido.strip()[:100]
    if req.plataforma.strip():
        bio += f" · antes en {req.plataforma.strip()[:40]}"
    stream_key = secrets.token_urlsafe(24)

    create = await _http.post(
        f"{PB_URL}/api/collections/streamers/records",
        headers=headers,
        json={
            "email": req.email.strip()[:120],
            "password": req.password,
            "passwordConfirm": req.password,
            "key": handle,
            "display_name": req.nombre.strip()[:60].upper(),
            "bio": bio,
            "color": color,
            "stream_key": stream_key,
            "stream_key_full": f"{handle}?secret={stream_key}",
            "active": False,
            "emailVisibility": False,
            "verified": False,
            # 1-nov-2026: los VODs vienen prendidos (plan gratis = 5) para que el primer stream no se pierda;
            # el streamer los puede apagar en su panel. Las cuentas de solo Mercado no los necesitan.
            "vod_enabled": req.contenido.strip() != "Mercado",
            "vod_plan": "free",
        },
    )
    if create.status_code not in (200, 201):
        raise HTTPException(status_code=400, detail="No se pudo crear la cuenta. Revisa los datos e intenta de nuevo.")
    _register_rl.setdefault(ip, []).append(time.time())

    try:
        await _http.post(
            f"{PB_URL}/api/collections/streamers/request-verification",
            json={"email": req.email.strip()[:120]},
        )
    except Exception:
        pass

    asyncio.create_task(_avisar_cuenta_nueva(handle, req.nombre, req.contenido))
    return {"ok": True}


LIBERAR_DIAS = 7


async def _liberar_si_abandonada(rec: dict, headers: dict) -> bool:
    """27-dic-2026 (decisión de Marcos, caso znstar): una cuenta que nunca confirmó el correo, nunca se activó ni
    transmitió y tiene más de 7 días se borra para liberar su canal y su correo. Devuelve True si se borró.
    Las cuentas de antes del campo «created» (vacío) cuentan como viejas: las únicas sin confirmar eran de noviembre."""
    if rec.get("verified") or rec.get("active") or rec.get("first_live_at") or rec.get("last_login"):
        return False
    creado = (rec.get("created") or "").strip()
    if creado:
        try:
            t = datetime.fromisoformat(creado.replace("Z", "+00:00").replace(" ", "T"))
        except ValueError:
            return False
        if datetime.now(timezone.utc) - t < timedelta(days=LIBERAR_DIAS):
            return False
    try:
        r = await _http.delete(f"{PB_URL}/api/collections/streamers/records/{rec['id']}", headers=headers)
    except Exception:
        return False
    if r.status_code in (200, 204):
        print(f"cuenta sin confirmar liberada: {rec.get('key')}", flush=True)
        return True
    return False


def _una_linea(t: str, largo: int) -> str:
    return " ".join((t or "").split())[:largo]


async def _avisar_cuenta_nueva(handle: str, nombre: str, contenido: str):
    """DM a Marcos con avisar.py (sin correo ni contraseña). Nunca rompe el registro: si falla, se ignora."""
    try:
        if not os.path.isfile(AVISAR_PY):
            return
        tipo = "solo Mercado" if contenido.strip() == "Mercado" else _una_linea(contenido, 80)
        texto = (f"Cuenta nueva en Corillo: {handle} ({_una_linea(nombre, 60)}) — sin verificar todavía\n"
                 f"Contenido: {tipo}")
        p = await asyncio.create_subprocess_exec("python3", AVISAR_PY, "dm", stdin=asyncio.subprocess.PIPE,
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await asyncio.wait_for(p.communicate(texto.encode()), timeout=30)
    except Exception:
        pass


@app.get("/health")
def health():
    return {"status": "ok"}
