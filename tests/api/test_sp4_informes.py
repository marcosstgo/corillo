"""Informes de diagnóstico de Streamer Pro 4 (/sp4/informe): tamaño, límite por IP sin guardarla, formato, tachar
otra vez, guardar 90 días y la herramienta para verlos."""
import gzip, json, os, subprocess, sys, zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cli(tmp_path, monkeypatch):
    import server, sp4_informes as s
    monkeypatch.setattr(s, "DIR", tmp_path / "informes")
    # TestClient no viene de nginx: la IP del encabezado se toma tal cual (en producción solo la pone nginx).
    monkeypatch.setattr(s, "ip_cliente", lambda r: r.headers.get("x-real-ip", "x"))
    s._cuenta.clear()
    s._global.update(dia="", n=0)
    return TestClient(server.app), s, tmp_path / "informes"


def informe(**k):
    d = {"formato": "sp4-informe", "version_formato": 1, "codigo": "SP4-7K2Q", "creado": "2026-12-20T21:30:05Z",
         "motivo": "manual", "version_app": "4.0.0-beta.6", "que_paso": "se trabó",
         "equipo": {"windows": "Windows 11 Pro 24H2 (10.0.26100)", "tarjetas_de_video": [{"nombre": "NVIDIA GeForce RTX 4070", "driver": "32.0.15.6094"}]},
         "configuracion": {"formato": "ambos"}, "transmision": {"sesion": {"errores": 1, "eventos": [{"hora": "x", "tipo": "error", "texto": "falló"}]}},
         "registro": "2026-12-20 21:30:05.000 [app] Salida: Started (código 0)\n", "incluye": {"registro": True}}
    d.update(k)
    return d


def post(c, d, ip="203.0.113.5", gz=True, raw=None):
    body = raw if raw is not None else json.dumps(d).encode()
    if gz and raw is None:
        body = gzip.compress(body)
    h = {"Content-Type": "application/json", "X-Real-IP": ip}
    if gz:
        h["Content-Encoding"] = "gzip"
    return c.post("/sp4/informe", content=body, headers=h)


def leer(carpeta: Path, codigo: str) -> dict:
    f = next(carpeta.glob(f"*/{codigo}.json.gz"))
    return json.loads(gzip.decompress(f.read_bytes()))


def test_recibe_y_guarda(cli):
    c, s, carpeta = cli
    r = post(c, informe())
    assert r.status_code == 200 and r.json() == {"ok": True, "codigo": "SP4-7K2Q"}
    d = leer(carpeta, "SP4-7K2Q")
    assert d["equipo"]["tarjetas_de_video"][0]["driver"] == "32.0.15.6094"
    assert "recibido" in d
    f = next(carpeta.glob("*/SP4-7K2Q.json.gz"))
    assert oct(f.stat().st_mode & 0o777) == "0o600"


def test_no_guarda_la_ip(cli, monkeypatch):
    c, s, carpeta = cli
    post(c, informe(), ip="198.51.100.77")
    todo = b"".join(gzip.decompress(f.read_bytes()) for f in carpeta.rglob("*.json.gz"))
    assert b"198.51.100.77" not in todo
    assert all("198.51.100.77" not in k for k in s._cuenta)


def test_vuelve_a_tachar(cli):
    c, s, carpeta = cli
    d = informe(que_paso="mi clave es live_123456789_AbCdEfGhIjKlMnOp y mi correo yo@ejemplo.com",
                registro="rtmp://a.rtmp.youtube.com/live2/x7kq-9m2p-4vtz-8hj3-wq5n\nC:\\Users\\Marcos\\Videos\\a.mp4\n"
                         "rtmp://media.corillo.live/live/tea?secret=Zq7Xw2Lm9Pk4Rt6Yh3Nb\nAuthorization: Bearer pQ3x_Rk8ZtW2mN5vLb7Yc9Hd4Fs6Gj1A\n"
                         "https://discord.com/api/webhooks/1187654321098765432/AbCdEf-GhIjKl_MnOpQrStUvWxYz\nIP 198.51.100.9\n"
                         "obs: Driver Version: 32.0.15.6094 Failed GetDefaultAudioEndpoint\n")
    assert post(c, d).status_code == 200
    t = json.dumps(leer(carpeta, "SP4-7K2Q"), ensure_ascii=False)
    for x in ("AbCdEfGhIjKl", "x7kq-9m2p", "Marcos", "Zq7Xw2Lm9Pk4", "pQ3x_Rk8", "AbCdEf-GhIjKl", "198.51.100.9", "yo@ejemplo.com"):
        assert x not in t, x
    for x in ("media.corillo.live/live/tea", "32.0.15.6094", "GetDefaultAudioEndpoint", "<usuario>"):
        assert x in t, x


def test_mismas_reglas_que_la_app():
    import sp4_informes as s
    for linea in ("\tis_clear_on_media_end:   yes", "plataformas con clave: corillo", "Control local: conexión rechazada (401 Token incorrecto o ausente)",
                  "Vertical: saliendo a rtmp://media.corillo.live/pruebas/sp4-ci-50665070069_v", "local 127.0.0.1:4455",
                  "SHA-256 9f2c4e1b7a0d3c58e6f1a2b4c7d9e0f1a3b5c7d9e1f2a4b6c8d0e2f4a6b8c0d2 cuadra"):
        assert s.tachar(linea) == linea, linea
    assert "miclave" not in s.tachar("destino rtmp://mi-servidor.net:1935/live/miclave-de-casa, x")
    assert s.tachar(r"C:\Users\Marcos Santiago\Videos") == r"C:\Users\<usuario>\Videos"
    # El registro entero de una vez: «clave: » al final de una línea no se lleva la fecha de la siguiente.
    log = "x plataformas con clave: \n2026-12-20 22:52:06.209 [obs] y\ntoken:\n2026-12-20 z\n"
    assert s.tachar(log) == log
    assert s.tachar("Authorization: Bearer pQ3x_Rk8ZtW2mN5vLb7Yc9Hd4Fs6Gj1A") == "Authorization: Bearer ***"


def test_codigo_repetido_da_otro(cli):
    c, s, carpeta = cli
    assert post(c, informe()).json()["codigo"] == "SP4-7K2Q"
    otro = post(c, informe(), ip="203.0.113.6").json()["codigo"]
    assert otro != "SP4-7K2Q" and s.CODIGO_RE.match(otro)
    assert len(list(carpeta.rglob("*.json.gz"))) == 2


@pytest.mark.parametrize("mal", [
    {"formato": "otro"}, {"version_formato": 2}, {"codigo": "SP4-0OIL"}, {"codigo": "../../etc"}, {"motivo": "spam"},
    {"que_paso": "x" * 2001}, {"equipo": "texto"}, {"registro": 5},
])
def test_formato_invalido(cli, mal):
    c, *_ = cli
    assert post(c, informe(**mal)).status_code == 400


def test_no_es_json_ni_gzip(cli):
    c, *_ = cli
    assert post(c, None, raw=b"\x1f\x8bnope").status_code == 400
    assert post(c, None, raw=gzip.compress(b"[1,2]")).status_code == 400
    assert post(c, None, gz=False, raw=b"hola").status_code == 400


def test_tamano(cli):
    c, s, _ = cli
    grande = os.urandom(s.MAX_GZ + 10)
    assert post(c, None, raw=grande).status_code == 413
    # Bomba de gzip: 50 MB de ceros caben en ~50 KB comprimido.
    bomba = gzip.compress(b"0" * (50 * 1024 * 1024))
    assert len(bomba) < s.MAX_GZ
    assert post(c, None, raw=bomba).status_code == 413


def test_limite_por_ip(cli):
    c, s, _ = cli
    codes = [post(c, informe(codigo="SP4-AAAA"), ip="203.0.113.9").status_code for _ in range(6)]
    assert codes[:5] == [200] * 5 and codes[5] == 429
    assert post(c, informe(), ip="203.0.113.10").status_code == 200  # otra conexión sí


def test_sal_cambia_cada_dia(monkeypatch):
    import sp4_informes as s
    monkeypatch.setattr(s, "_hoy", lambda: "2026-12-20")
    a = s.huella("203.0.113.5")
    assert a == s.huella("203.0.113.5")
    monkeypatch.setattr(s, "_hoy", lambda: "2026-12-21")
    assert s.huella("203.0.113.5") != a


def test_borra_a_los_90_dias(cli):
    c, s, carpeta = cli
    hoy = datetime.now(timezone.utc)
    for dias in (1, 89, 91, 200):
        d = carpeta / (hoy - timedelta(days=dias)).strftime("%Y-%m-%d")
        d.mkdir(parents=True)
        (d / "SP4-BBBB.json.gz").write_bytes(gzip.compress(b"{}"))
    assert s.purgar() == 2
    quedan = sorted(p.parent.name for p in carpeta.rglob("*.json.gz"))
    assert len(quedan) == 2


def test_ver(cli):
    c, s, carpeta = cli
    post(c, informe(que_paso="se cayó al salir en vivo"))
    env = {**os.environ, "SP4_INFORMES_DIR": str(carpeta)}
    ver = str(Path(s.__file__).with_name("sp4_ver.py"))
    out = subprocess.run([sys.executable, ver], env=env, capture_output=True, text=True).stdout
    assert "SP4-7K2Q" in out and "se cayó al salir en vivo" in out and "RTX 4070" in out
    out = subprocess.run([sys.executable, ver, "sp4-7k2q"], env=env, capture_output=True, text=True).stdout
    assert "Últimos 1 eventos" in out and "falló" in out
    out = subprocess.run([sys.executable, ver, "SP4-7K2Q", "log"], env=env, capture_output=True, text=True).stdout
    assert "Salida: Started" in out


def test_carpetas_privadas(cli):
    c, s, carpeta = cli
    assert post(c, informe()).status_code == 200
    assert oct(carpeta.stat().st_mode & 0o777) == "0o700"
    assert all(oct(d.stat().st_mode & 0o777) == "0o700" for d in carpeta.iterdir() if d.is_dir())
