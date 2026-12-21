"""
Informes de diagnóstico de Streamer Pro 4 (POST /api/sp4/informe) — lo monta server.py con include_router.

La app los manda solo cuando la persona le da a «Enviar informe» (nunca solos), ya tachados (claves, usuario de
Windows, rutas, correos, IP). Aquí:
  - límite de tamaño: 2 MB comprimido y 8 MB descomprimido (contra bombas de gzip);
  - límite por IP SIN guardar la IP: se cuenta por un hash con una sal al azar que vive solo en memoria y cambia cada
    día (UTC); además un tope global por día;
  - se valida el formato, se vuelve a tachar todo con las mismas reglas que la app (por si acaso) y se guarda en disco
    (gzip) en SP4_INFORMES_DIR/AAAA-MM-DD/SP4-XXXX.json.gz;
  - se borra solo a los 90 días (al recibir uno y cada 6 horas), y hay un tope de espacio.
Para verlos: sp4_ver.py (en el VPS) o scripts/server/informes_sp4.sh de corillo-server.
"""
import asyncio, gzip, hashlib, json, os, re, secrets, shutil, time, zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from mercado import ip_cliente

DIR = Path(os.environ.get("SP4_INFORMES_DIR", str(Path.home() / "sp4-informes")))
DIAS = int(os.environ.get("SP4_INFORMES_DIAS", "90"))
MAX_GZ = 2 * 1024 * 1024
MAX_JSON = 8 * 1024 * 1024
MAX_REGISTRO = 4 * 1024 * 1024
MAX_DISCO = int(os.environ.get("SP4_INFORMES_MAX_MB", "500")) * 1024 * 1024
POR_HORA, POR_DIA, GLOBAL_DIA = 5, 20, 300
ALFABETO = "23456789ABCDEFGHJKMNPQRSTVWXYZ"          # igual que ReportCode de la app (sin 0 O 1 I L U)
CODIGO_RE = re.compile(r"^SP4-[" + ALFABETO + r"]{4}$")
MOTIVOS = {"manual", "error", "cierre"}

router = APIRouter(prefix="/sp4")

# ── límite por IP sin guardar la IP ──────────────────────────────────────────────────────────────────────────────

_sal = {"dia": "", "sal": b""}
_cuenta: dict[str, list[float]] = {}
_global = {"dia": "", "n": 0}


def _hoy() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def huella(ip: str) -> str:
    """Hash de la IP con una sal al azar del día. La sal nunca se escribe en disco: mañana no se puede volver a
    calcular, y ni con el código se sabe qué IP era."""
    dia = _hoy()
    if _sal["dia"] != dia:
        _sal.update(dia=dia, sal=secrets.token_bytes(32))
        _cuenta.clear()
    return hashlib.sha256(_sal["sal"] + ip.encode()).hexdigest()[:24]


def limite(ip: str, ahora: float | None = None) -> bool:
    """True si esta conexión puede mandar otro (y lo cuenta): 5 por hora y 20 por día; y 300 por día entre todos."""
    ahora = time.time() if ahora is None else ahora
    h = huella(ip)
    if _global["dia"] != _hoy():
        _global.update(dia=_hoy(), n=0)
    v = [t for t in _cuenta.get(h, []) if ahora - t < 86400]
    if len(v) >= POR_DIA or len([t for t in v if ahora - t < 3600]) >= POR_HORA or _global["n"] >= GLOBAL_DIA:
        _cuenta[h] = v
        return False
    v.append(ahora)
    _cuenta[h] = v
    _global["n"] += 1
    return True


# ── tachar (las mismas reglas que StreamerPro4.Core/Diagnostics/ReportRedactor.cs) ───────────────────────────────

M = "***"
_I = re.IGNORECASE
_PAT = [
    (re.compile(r"(https?://[^\s\"'<>\\]*?/(?:api/webhooks|webhooks?|hooks|services)/)[^\s\"'<>\\]+", _I), r"\1" + M),
    (re.compile(r"\b([a-z][a-z0-9+.\-]*://)[^/\s@\"'<>]+@", _I), r"\1" + M + "@"),
    (re.compile(r"([?&;](?:secret|key|streamkey|stream_key|token|access_token|refresh_token|id_token|auth|authorization|password|passwd|pass|pwd|sig|signature|apikey|api_key|client_secret|code|streamid|passphrase|clave)=)[^&\s\"'<>#]*", _I), r"\1" + M),
]
_STREAM = re.compile(r"\b((?:rtmps?|rtmpt|srt|rist)://([^/\s\"'<>]+)/[^/\s\"'<>?]+/)([^\s\"'<>?,;)]+)", _I)
_PAT2 = [
    (re.compile(r"\blive_[A-Za-z0-9_]{6,}"), "live_" + M),
    (re.compile(r"\bsk_[A-Za-z0-9][A-Za-z0-9_\-]{10,}"), "sk_" + M),
    (re.compile(r"\bFB-[0-9]+-[0-9]+-[A-Za-z0-9_\-]+"), "FB-" + M),
    (re.compile(r"(?<![A-Za-z0-9\-])[A-Za-z0-9]{4}(?:-[A-Za-z0-9]{4}){4}(?![A-Za-z0-9\-])"), M),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}"), M),
    (re.compile(r"\b[MNO][A-Za-z0-9_\-]{23,}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}"), M),
]
_BEARER = re.compile(r"\b(bearer[ \t]+[A-Za-z0-9\-._~+/]{8,}=*|basic[ \t]+[A-Za-z0-9+/]{16,}=*)", _I)
_KV = re.compile(r"(\"?\b(?:password|passwd|contrase(?:ñ|n)a|secret|secreto|token|access_token|api[_\-]?key|stream[_\-]?key|clave(?:\s+de\s+transmisi(?:ó|o)n)?|protected_?keys?|authorization|x-api-key|webhook(?:_?url)?)\"?[ \t]*[:=][ \t]*)(\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;}&\"']+)", _I)
_LARGO = re.compile(r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{20,}={0,2}(?![A-Za-z0-9_\-=])")
_PALABRAS = re.compile(r"[A-Z]?[a-z]{2,}|[A-Z]{2,}(?![a-z])|[0-9]{2,}")
_RUTA = re.compile(r"(\b[A-Za-z]:(?:\\{1,2}|/|%5C|%2F)(?:Users|Usuarios|Documents and Settings)(?:\\{1,2}|/|%5C|%2F))((?:[^\\/:*?\"<>|\r\n%]|%20)+)", _I)
_UNIX = re.compile(r"(?<![A-Za-z:])(/(?:home|Users)/)([^/\s\"'<>]+)")
_UNC = re.compile(r"(?<![A-Za-z0-9])\\\\(?!\?\\|\.\\)[^\\\s\"'<>]+\\[^\\\s\"'<>]+")
_CORREO = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}\b")
_IP4 = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.]*\d)")
_IP6 = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}(?![0-9A-Fa-f:])|(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){1,6}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,5})?(?![0-9A-Fa-f:])")
_INOFENSIVOS = {"", "***", "<usuario>", "no", "si", "sí", "yes", "true", "false", "null", "none", "ninguna", "ninguno",
                "vacía", "vacia", "empty", "missing", "falta", "ok", "cifrada", "guardada", "nueva", "(vacía)", "(sin", "sin",
                "bearer", "basic"}


def _al_azar(s: str) -> bool:
    core = s.rstrip("=")
    if all(c in "0123456789abcdefABCDEF-_" for c in core):
        return False
    a = "".join(c for c in core if c.isascii() and c.isalnum())
    if len(a) < 20:
        return False
    k = lambda c: 0 if c.isupper() else 1 if c.islower() else 2
    cambios = sum(1 for i in range(1, len(a)) if k(a[i]) != k(a[i - 1]))
    if cambios < 0.3 * (len(a) - 1):
        return False
    return sum(len(w) for w in _PALABRAS.findall(a) if len(w) >= 3) < 0.8 * len(a)


def _kv(m: re.Match) -> str:
    v = m.group(2)
    if v in (M, f'"{M}"'):
        return m.group(0)
    bare = v.strip("\"'")
    if len(bare) <= 3 or bare.lower() in _INOFENSIVOS:
        return m.group(0)
    if "clave" in m.group(1).lower() and not (len(bare) >= 16 or any(c.isdigit() or c.isupper() or not c.isalpha() for c in bare)):
        return m.group(0)
    q = '"' if v.startswith('"') else "'" if v.startswith("'") else ""
    return m.group(1) + q + M + q


def _ip4(m: re.Match, texto: str) -> str:
    if any(int(g) > 255 for g in m.groups()) or m.group(0) in ("127.0.0.1", "0.0.0.0", "255.255.255.255"):
        return m.group(0)
    antes = texto[max(0, m.start() - 24):m.start()].lower()
    if "versi" in antes or "driver" in antes or "build" in antes or antes.endswith("v"):
        return m.group(0)
    return "IP-oculta"


def tachar(t: str) -> str:
    if not t:
        return t
    for p, r in _PAT:
        t = p.sub(r, t)

    def stream(m):
        host = m.group(2).split(":")[0].lower()
        if host == "corillo.live" or host.endswith(".corillo.live") or m.group(3) == M:
            return m.group(0)
        return m.group(1) + M
    t = _STREAM.sub(stream, t)
    for p, r in _PAT2:
        t = p.sub(r, t)
    t = _BEARER.sub(lambda m: m.group(0).split()[0] + " " + M, t)
    t = _KV.sub(_kv, t)
    t = _LARGO.sub(lambda m: M if _al_azar(m.group(0)) else m.group(0), t)
    t = _RUTA.sub(lambda m: m.group(1) + "<usuario>", t)
    t = _UNIX.sub(lambda m: m.group(1) + "<usuario>", t)
    t = _UNC.sub(r"\\\\<red>\\<carpeta>", t)
    t = _CORREO.sub("<correo>", t)
    orig = t
    t = _IP4.sub(lambda m: _ip4(m, orig), t)
    t = _IP6.sub(lambda m: m.group(0) if "::" in m.group(0) and len(m.group(0)) < 6 else "IP-oculta", t)
    return t


def tachar_todo(x, prof: int = 0):
    """Tacha cada texto del JSON. Límite de profundidad: la app nunca manda más de 5 niveles."""
    if prof > 12:
        raise ValueError("demasiado anidado")
    if isinstance(x, str):
        return tachar(x)
    if isinstance(x, list):
        return [tachar_todo(v, prof + 1) for v in x[:500]]
    if isinstance(x, dict):
        return {tachar(str(k)[:64]): tachar_todo(v, prof + 1) for k, v in list(x.items())[:300]}
    if isinstance(x, (int, float, bool)) or x is None:
        return x
    raise ValueError("tipo raro")


# ── validar y guardar ────────────────────────────────────────────────────────────────────────────────────────────

CAMPOS = {"formato", "version_formato", "codigo", "creado", "motivo", "version_app", "que_paso", "cierre_anterior",
          "equipo", "configuracion", "transmision", "registro", "incluye"}


def validar(d) -> dict:
    """El informe tal como lo arma la app (DiagnosticReport.Build); lo que sobra se quita. ValueError si no sirve."""
    if not isinstance(d, dict):
        raise ValueError("no es un objeto")
    if d.get("formato") != "sp4-informe" or d.get("version_formato") != 1:
        raise ValueError("formato desconocido")
    if not isinstance(d.get("codigo"), str) or not CODIGO_RE.match(d["codigo"]):
        raise ValueError("código inválido")
    if d.get("motivo") not in MOTIVOS:
        raise ValueError("motivo inválido")
    for k, n in (("version_app", 64), ("creado", 40), ("que_paso", 2000)):
        if k in d and (not isinstance(d[k], str) or len(d[k]) > n):
            raise ValueError(f"{k} inválido")
    for k in ("cierre_anterior", "equipo", "configuracion", "transmision", "incluye"):
        if k in d and not isinstance(d[k], dict):
            raise ValueError(f"{k} inválido")
    if "registro" in d and (not isinstance(d["registro"], str) or len(d["registro"]) > MAX_REGISTRO):
        raise ValueError("registro inválido")
    return {k: v for k, v in d.items() if k in CAMPOS}


def _existe(codigo: str) -> bool:
    return any(DIR.glob(f"*/{codigo}.json.gz"))


def _codigo_nuevo() -> str:
    return "SP4-" + "".join(secrets.choice(ALFABETO) for _ in range(4))


def _uso_disco() -> int:
    return sum(f.stat().st_size for f in DIR.glob("*/*.json.gz")) if DIR.exists() else 0


def purgar(ahora: datetime | None = None) -> int:
    """Borra los días de hace más de DIAS días. Devuelve cuántos informes se borraron."""
    if not DIR.exists():
        return 0
    corte = ((ahora or datetime.now(timezone.utc)) - timedelta(days=DIAS)).strftime("%Y-%m-%d")
    n = 0
    for d in DIR.iterdir():
        if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name) and d.name < corte:
            n += len(list(d.glob("*.json.gz")))
            shutil.rmtree(d, ignore_errors=True)
    return n


def guardar(d: dict) -> str:
    """Guarda (gzip, solo para el dueño) y devuelve el código final (otro si ya existía)."""
    purgar()
    if _uso_disco() > MAX_DISCO:
        raise HTTPException(503, "No podemos recibir informes ahora mismo. Guárdalo en un archivo y mándalo por Discord.")
    codigo = d["codigo"]
    for _ in range(20):
        if not _existe(codigo):
            break
        codigo = _codigo_nuevo()
    else:
        raise HTTPException(503, "No hay códigos libres")
    d["codigo"] = codigo
    d["recibido"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    carpeta = DIR / _hoy()
    DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(DIR, 0o700)            # mode= solo vale para la última carpeta; la raíz salía 755 (21-dic)
    carpeta.mkdir(exist_ok=True, mode=0o700)
    tmp = carpeta / f".{codigo}.tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    tmp.rename(carpeta / f"{codigo}.json.gz")
    return codigo


async def _leer_cuerpo(request: Request) -> bytes:
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_GZ:
        raise HTTPException(413, "El informe es demasiado grande")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_GZ:
            raise HTTPException(413, "El informe es demasiado grande")
    return bytes(buf)


def descomprimir(cuerpo: bytes, gz: bool) -> bytes:
    if not gz:
        if len(cuerpo) > MAX_GZ:
            raise HTTPException(413, "El informe es demasiado grande")
        return cuerpo
    try:
        z = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out = z.decompress(cuerpo, MAX_JSON + 1)
    except zlib.error:
        raise HTTPException(400, "No es un gzip válido")
    if len(out) > MAX_JSON or z.unconsumed_tail:
        raise HTTPException(413, "El informe es demasiado grande")
    return out


@router.post("/informe")
async def recibir(request: Request):
    # Primero el límite (antes de leer 2 MB de alguien que ya mandó muchos).
    if not limite(ip_cliente(request)):
        raise HTTPException(429, "Ya recibimos varios informes desde tu conexión. Intenta otra vez en un rato.")
    cuerpo = await _leer_cuerpo(request)
    gz = "gzip" in request.headers.get("content-encoding", "").lower()
    texto = descomprimir(cuerpo, gz)
    try:
        d = validar(json.loads(texto.decode("utf-8")))
        d = tachar_todo(d)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise HTTPException(400, "Informe con un formato que no conocemos")
    codigo = await asyncio.to_thread(guardar, d)
    return {"ok": True, "codigo": codigo}


async def _purgar_siempre():
    while True:
        try:
            await asyncio.to_thread(purgar)
        except Exception:
            pass
        await asyncio.sleep(6 * 3600)


def arrancar():
    """Lo llama server.py al arrancar: borra lo viejo cada 6 horas aunque no lleguen informes."""
    asyncio.get_event_loop().create_task(_purgar_siempre())
