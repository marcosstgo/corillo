#!/usr/bin/env python3
"""
Ver los informes de diagnóstico de Streamer Pro 4 (los que guarda sp4_informes.py). Solo librería estándar.

En el VPS:            python3 ~/corillo-api/sp4_ver.py [días=7]
Desde corillo-server: bash ~/Corillo/server/scripts/server/informes_sp4.sh [lo mismo]

  sp4_ver.py                 lista de los últimos 7 días (código, hora, motivo, versión, Windows, GPU, qué pasó)
  sp4_ver.py 30              lista de los últimos 30 días
  sp4_ver.py SP4-7K2Q        resumen: equipo, configuración, sesión y los últimos eventos importantes
  sp4_ver.py SP4-7K2Q log    el registro (sp4.log) entero
  sp4_ver.py SP4-7K2Q errores  solo las líneas con ERROR o aviso del registro
  sp4_ver.py SP4-7K2Q json   el informe completo (JSON)
"""
import gzip, json, os, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DIR = Path(os.environ.get("SP4_INFORMES_DIR", str(Path.home() / "sp4-informes")))


def leer(f: Path) -> dict:
    with gzip.open(f, "rt", encoding="utf-8") as g:
        return json.load(g)


def buscar(codigo: str) -> Path | None:
    return next(iter(sorted(DIR.glob(f"*/{codigo}.json.gz"))), None)


def corto(s, n=70) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def gpus(d: dict) -> str:
    g = (d.get("equipo") or {}).get("tarjetas_de_video") or []
    return ", ".join(f"{x.get('nombre')} ({x.get('driver')})" for x in g) or "?"


def lista(dias: int):
    desde = (datetime.now(timezone.utc) - timedelta(days=dias)).strftime("%Y-%m-%d")
    fs = sorted(f for f in DIR.glob("*/*.json.gz") if f.parent.name >= desde)
    if not fs:
        print(f"Sin informes en {dias} día(s) ({DIR}).")
        return
    for f in fs:
        try:
            d = leer(f)
        except Exception as e:
            print(f"{f.name}: no se pudo leer ({e})")
            continue
        s = ((d.get("transmision") or {}).get("sesion") or {})
        print(f"■ {d.get('codigo')}  {d.get('recibido', '?')}  {d.get('motivo')}  v{d.get('version_app')}  "
              f"errores {s.get('errores', '?')}  {(d.get('equipo') or {}).get('windows', '?')}")
        print(f"    GPU: {gpus(d)}")
        if d.get("que_paso"):
            print(f"    «{corto(d['que_paso'], 110)}»")
    print(f"\n{len(fs)} informe(s) desde {desde}. Se borran solos a los 90 días.")


def resumen(d: dict):
    print(f"■ {d.get('codigo')} · recibido {d.get('recibido')} · creado {d.get('creado')} · motivo {d.get('motivo')} · v{d.get('version_app')}")
    if d.get("que_paso"):
        print(f"\n¿Qué pasó?\n  {d['que_paso']}")
    if d.get("cierre_anterior"):
        c = d["cierre_anterior"]
        print(f"\nCierre inesperado: versión {c.get('version')}, abierta {c.get('abierta')}")
    e = d.get("equipo") or {}
    if e:
        print(f"\nEquipo: {e.get('windows')} · {e.get('procesador', '?')} · {e.get('nucleos')} núcleos · {e.get('memoria_gb')} GB")
        print(f"  GPU: {gpus(d)}")
        if e.get("pantallas"):
            print(f"  Pantallas: {', '.join(e['pantallas'])}")
    c = d.get("configuracion") or {}
    if c:
        print(f"\nConfiguración: {c.get('formato')} · {c.get('lienzo')} · {c.get('bitrate_kbps')} kbps · codificador {c.get('codificador')} · "
              f"{c.get('plataforma')} · motor {c.get('motor', '?')} (libobs {c.get('libobs', '?')})")
        if c.get("fuentes_por_tipo"):
            print("  Fuentes: " + ", ".join(f"{k} {v}" for k, v in c["fuentes_por_tipo"].items()))
        if c.get("codificadores_disponibles"):
            print("  Codificadores: " + ", ".join(c["codificadores_disponibles"]))
    t = d.get("transmision") or {}
    if t:
        print(f"\nTransmisión: {t.get('estado')} · {t.get('contexto', '')}")
        if t.get("ultima"):
            u = t["ultima"]
            print(f"  Última: {u.get('segundos')} s, {u.get('mb')} MB, {u.get('cuadros')} cuadros, {u.get('perdidos')} perdidos, {u.get('codificador')}")
        s = t.get("sesion") or {}
        if s:
            p = s.get("peor_pico_10s") or {}
            print(f"  Sesión: {s.get('abierta_minutos')} min abierta, {s.get('transmisiones')} transmisiones, {s.get('minutos_en_vivo')} min en vivo, "
                  f"{s.get('cuadros_perdidos')} perdidos ({s.get('perdidos_pct')} %), {s.get('reconexiones')} reconexiones, {s.get('caidas')} caídas, "
                  f"{s.get('fallas_grabacion')} fallas de grabación, {s.get('errores')} errores")
            print(f"  Peor pico en 10 s: red {p.get('perdidos_red')}, render {p.get('retraso_render')}, codificación {p.get('saltados_codificacion')}")
            ev = s.get("eventos") or []
            if ev:
                print(f"\nÚltimos {len(ev)} eventos:")
                for x in ev:
                    print(f"  {x.get('hora')}  {x.get('tipo'):<14} {corto(x.get('texto'), 160)}")
    reg = d.get("registro")
    cod = d.get("codigo")
    if reg is None:
        print("\nRegistro: no vino (la persona lo desmarcó)")
    else:
        print(f"\nRegistro: {len(reg) // 1024} KB, {reg.count(chr(10))} líneas. Verlo: sp4_ver.py {cod} log (o {cod} errores)")


def main(a: list[str]):
    if not a or a[0].isdigit():
        lista(int(a[0]) if a else 7)
        return
    codigo = a[0].upper()
    f = buscar(codigo)
    if f is None:
        print(f"No encuentro {codigo} en {DIR}.")
        sys.exit(1)
    d = leer(f)
    que = a[1] if len(a) > 1 else ""
    if que == "json":
        print(json.dumps(d, ensure_ascii=False, indent=2))
    elif que == "log":
        print(d.get("registro") or "(el informe no trae registro)")
    elif que == "errores":
        for l in (d.get("registro") or "").splitlines():
            if "ERROR" in l or "aviso]" in l or "Pico:" in l or "Contexto" in l:
                print(l)
    else:
        resumen(d)


if __name__ == "__main__":
    main(sys.argv[1:])
