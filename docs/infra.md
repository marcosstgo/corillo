# Corillo — referencia de infraestructura y backend

> Detalle que NO se carga en cada sesión. Leer solo la sección que se necesite.
> Escrito en may–jun 2026 (frontend fue rediseñado en sep 2026; ver `CLAUDE.md` para el frontend vigente).
> Antes de actuar sobre un servicio, contrastar con `systemctl status <nombre>`.

## Repositorio

**GitHub:** `marcosstgo/corillo` (público)
**Working tree en producción:** `/var/www/stream/`
**CI/CD:** GitHub Actions → `.github/workflows/deploy.yml`

El repo es el monorepo completo. `/var/www/stream/` es el clone directo donde se edita, se hace build y se pushea. No hay entorno separado de staging.

### Deploy pipeline

Cada push a `main` ejecuta en orden:
1. Bump de versión en `version.json`
2. `npm ci` + `npm run build` (Astro → `dist/`)
3. `rsync` del repo completo a `/var/www/stream/` en el servidor
4. Si `nginx.conf` cambió → `sudo cp` a `/etc/nginx/nginx.conf` + `nginx reload`
5. Si `mediamtx.yml` cambió → reinicia MediaMTX
6. Despliega `api/server.py` → `/home/corillo-adm/corillo-api/` + reinicia servicio
7. Despliega `auth/server.py` → `/home/corillo-adm/corillo-auth/` + reinicia servicio
8. Despliega `chat/server.py` → `/home/corillo-adm/corillo-bot/` + reinicia servicio
9. Despliega `telegram/server.py` → `/home/corillo-adm/corillo-telegram/` + reinicia servicio
10. Despliega scripts VOD y bitrate-monitor

> **IMPORTANTE:** El nginx que importa es `/var/www/stream/nginx.conf` en el repo.
> Editar `/etc/nginx/nginx.conf` directamente es temporal — el CI lo sobreescribe en el próximo push.

---

## Servicios en producción

| Servicio | Puerto | Proceso | Directorio |
|---|---|---|---|
| corillo-api | 3004 | uvicorn | `/home/corillo-adm/corillo-api/` |
| corillo-bot (chat) | 3001 | uvicorn | `/home/corillo-adm/corillo-bot/` |
| corillo-telegram | 3003 | uvicorn | `/home/corillo-adm/corillo-telegram/` |
| corillo-auth | 3002 | uvicorn | `/home/corillo-adm/corillo-auth/` |
| corillo-reel | — | python | `/home/corillo-adm/corillo-reel/` |
| PocketBase (corillo) | 8090 | pocketbase | `/home/corillo-adm/pocketbase/pb_data` |
| MediaMTX (HLS) | 8888 | mediamtx | — |
| MediaMTX (WebRTC) | 8889 | mediamtx | — |
| MediaMTX (RTSP interno) | 8554 | mediamtx | solo localhost |
| MediaMTX (API) | 9997 | mediamtx | — |
| corillo-thumbs | — | python3 | `scripts/thumb-gen.py` |
| thumbgen | — | bash | `/usr/local/bin/thumbgen-all.sh` |
| bitrate-monitor | — | python3 | `/home/corillo-adm/bitrate-monitor.py` |
| win-monitor | 8200 | uvicorn | `/home/corillo-adm/win-monitor/` |
| corillo-bf6-proxy | 3011 | node | `/opt/corillo/bf6-proxy/` |

Todos corren como systemd units. Para reiniciar: `sudo systemctl restart <nombre>`.

> **Otros servicios en el mismo servidor (no corillo):** `conteo.service` (portal financiero `conteo.marcossantiago.com`, puertos 8300+8095, repo `marcosstgo/conteo`), `gbn-mikrowisp.service` (puerto 8100), `openclaw.service` (AI gateway, puertos 18789+18791), `netdata.service` (monitoreo, puerto 19999). No tocar a menos que se sepa lo que se hace.

---

## Routing nginx

```
/api/bf6/*                → 3011  corillo-bf6-proxy
/api/*                    → 3004  corillo-api  (catch-all ^~, sin regex)
  /api/join               → 3003  corillo-telegram
  /api/admin              → 3003  corillo-telegram
  /api/telegram-webhook   → 3003  corillo-telegram
  /api/upload-vod         → 3004  (timeout 600s, sin buffering, max 3G)

/chat-api/*               → 3001  corillo-bot  (WebSocket, chat, digest, IA)

/live/*                   → 8888  MediaMTX HLS
/mediamtx-api/*           → 9997  MediaMTX HTTP API
/twitch-api/*             → 8880  Twitch proxy (inactivo al 2026-05-19)
/webrtc/*                 → 8889  MediaMTX WebRTC WHEP
/vods/reels/*             → /var/vods/reels/
/vods/*                   → /var/vods/live/
/assets/thumbs/*          → /var/www/stream/assets/thumbs/
/assets/kick/*            → /var/www/stream/assets/kick/
/overlay/bf6/*            → /opt/corillo/bf6-proxy/public/  (archivos estáticos)
/*                        → /var/www/stream/dist/  (Astro SSG)
```

Los canales (`/katatonia/`, `/tea/`, etc.) los captura la regex
`^/([a-z0-9][a-z0-9_]*)(/|$)` y nginx inyecta el key en
`player/index.html` via `sub_filter '__CHANNEL__'`.

### Otros dominios en el mismo nginx.conf

| Dominio | Backend | Notas |
|---|---|---|
| `conteo.marcossantiago.com` | `/var/www/conteo/` + proxy `/api/` → 8300, `/pb-conteo/` → 8095 | Repo: `marcosstgo/conteo` |
| `marcossantiago.com` | Docker 3010 | Repo: `marcosstgo/marcossantiago-web` |
| `kioskko.com` | Landing estática + Docker 4321 | — |
| `pagos.gbnsolutions.com` | gbn-mikrowisp 8100 | — |
| `pb.corillo.live` | PocketBase corillo 8090 | — |
| `uptime.corillo.live` / `status.corillo.live` | Proxy a 192.168.8.148:3001 | Red local |
| `vault.marcossantiago.com` | Proxy a 192.168.8.148:8080 | Red local |
| `oc.marcossantiago.com` | OpenClaw 18789 | — |

---

## corillo-api — Endpoints (`/api/`)

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/streamers` | Roster completo activo con `avatar_url` desde PocketBase |
| GET | `/api/profile/{key}` | Perfil individual de un streamer |
| POST | `/api/regen-stream-key` | Regenerar stream key (autenticado); le pide a corillo-auth que olvide la caché del canal |
| GET | `/api/publicacion/rechazo` | Último intento de transmitir rechazado en el canal del que pregunta (autenticado; lo guarda corillo-auth) |
| GET | `/api/push-config` | Config VAPID para notificaciones push |
| POST | `/api/subscribe` | Suscribirse a notificaciones push de un canal (solo servicios de push conocidos, canal existente, 30 cambios/10 min por IP, máx. 50 canales por navegador) |
| POST | `/api/subscribe/estado` | ¿Este navegador (endpoint) tiene avisos de este canal? |
| DELETE | `/api/subscribe` | Cancelar la suscripción de UN canal; devuelve cuántos le quedan al navegador |
| POST | `/api/internal/notify` | Disparar notificación push (uso interno) |
| GET | `/api/internal/nombres` | Canales y nombres visibles de todas las cuentas, para el chat (uso interno) |
| GET | `/api/clip/{channel}` | Crear clip de 30s del live actual |
| GET | `/api/clip/vod/{vod_id}` | Crear clip de un VOD |
| POST | `/api/reel` | Crear reel (autenticado) |
| POST | `/api/reel/upload` | Subir video como reel (autenticado) |
| DELETE | `/api/reel/{id}` | Eliminar reel (autenticado) |
| PATCH | `/api/reel/{id}/visibility` | Cambiar visibilidad de reel |
| DELETE | `/api/vod/{id}` | Eliminar VOD (autenticado) |
| POST | `/api/upload-vod` | Subir VOD (autenticado, hasta 3G) |
| GET | `/api/health` | Health check |
| GET | `/api/mercado/meta` | Categorías y municipios del Mercado |
| GET | `/api/mercado/anuncios` | Anuncios públicos con filtros (`q`, `categoria`, `subcategoria`, `pueblo`, `precio_min/max`, `condicion`, `entrega`, `orden`, `cerca`, `vendidos`, `pagina`) |
| GET | `/api/mercado/resumen` | Conteo por categoría + anuncios públicos (lo usa el build) |
| GET | `/api/mercado/anuncios/{id}` | Un anuncio (si no es público, solo dueño/admin) |
| GET | `/api/mercado/mis-anuncios` | Anuncios del usuario (autenticado) |
| POST | `/api/mercado/anuncios` | Crear (multipart: `datos` JSON + `fotos`; autenticado y verificado) |
| PATCH | `/api/mercado/anuncios/{id}` | Editar (dueño/admin) |
| PUT | `/api/mercado/anuncios/{id}/fotos` | Reemplazar todas las fotos, en ese orden |
| POST | `/api/mercado/anuncios/{id}/orden-fotos` | Reordenar sin volver a subir |
| POST | `/api/mercado/anuncios/{id}/estado` | `disponible` / `reservado` / `vendido` |
| POST | `/api/mercado/anuncios/{id}/pausa` | Pausar / reanudar |
| DELETE | `/api/mercado/anuncios/{id}` | Borrar (los mensajes se conservan para moderar abuso) |

Código del Mercado: `api/mercado.py` (router montado en `server.py`). Variables: `MERCADO_ADMINS` (keys de cuentas admin, separadas por coma), `MERCADO_MAX_ACTIVOS` (15), `MERCADO_MAX_CREA_HORA` (5), `CORILLO_REPO` (de dónde lee `src/data/categorias.json` y `municipios.json`; por defecto `/var/www/stream`).

---

## PocketBase — Colecciones principales

| Colección | Campos clave |
|---|---|
| `streamers` | `key`, `display_name`, `sub`, `bio`, `color`, `avatar`, `twitch`, `instagram`, `tiktok`, `stream_title`, `active`, `stream_key`, `upload_enabled` |
| `vods` | `channel`, `filename`, `title`, `duration`, `size`, `thumb`, `date`, `public` |
| `reels` | `channel`, `filename`, `title`, `duration`, `public` |
| `push_subscriptions` | `channel`, `endpoint`, `p256dh`, `auth` |
| `mercado_anuncios`, `mercado_reportes`, `mercado_mensajes`, `mercado_bloqueos` | Mercado. **Todas las reglas en null**: solo se accede vía `/api/mercado/*`. Esquema versionado en `pb/migrations/` |

`streamers.first_live_at`: fecha del primer directo (la marca `/internal/notify`). Sin ella la cuenta es solo "perfil" (vendedor del Mercado) y no sale como canal en `/api/streamers` ni `/api/profile`.

**Admin UI:** `https://pb.corillo.live`
**Credenciales:** en `/home/corillo-adm/corillo-api/.env`

> El campo nombre en PocketBase es `display_name`, no `name`.
> El endpoint `/api/streamers` lo mapea a `name` y computa `ava` (inicial).

---

## Fuente de verdad de streamers

**PocketBase** es la fuente primaria. `/api/streamers` devuelve el roster con `avatar_url`.

`window.STREAMERS` (en `assets/streamers.js`) es fallback de emergencia si la API falla — no tiene `avatar_url`, solo letra inicial (`ava`).

**Para borrar un streamer:**
1. PocketBase → borrar o desactivar el record en colección `streamers`
2. `assets/streamers.js` → eliminar la línea correspondiente
3. Build + push

---

## Archivos fuera del repo (no versionados)

| Path | Descripción |
|---|---|
| `/home/corillo-adm/corillo-*/.env` | Variables de entorno de cada servicio |
| `/home/corillo-adm/corillo-*/*.db` | Datos runtime SQLite |
| `/home/corillo-adm/corillo-auth/*.pem` | Claves VAPID |
| `/home/corillo-adm/corillo-reel/.env` | Variables del reel bot — BOT_TOKEN, ALLOWED_USERS |
| `/home/corillo-adm/bitrate-monitor.py` | Desplegado por CI desde `scripts/bitrate-monitor.py` |
| `/usr/local/bin/thumbgen-all.sh` | Script de thumbnails alternativo — fuera del repo |
| `/var/vods/` | Grabaciones VOD y reels |
| `/var/www/stream/assets/thumbs/` | Thumbnails generados cada 60s |
| `/var/www/stream/assets/kick/` | Banners Kick del bitrate-monitor |
| `/home/corillo-adm/pocketbase/pb_data` | Datos PocketBase de corillo.live |

---

## Servicios — qué hace cada uno

### corillo-api (`api/server.py`) — Puerto 3004
API pública de la plataforma. Sin dependencias del chat ni Telegram.
- Roster de streamers con avatares desde PocketBase
- Perfiles individuales por canal
- Regeneración de stream keys
- Notificaciones push (VAPID): config, suscripción, envío
- Clips de 30s desde live o VOD
- Subida, borrado y visibilidad de reels
- Subida y borrado de VODs
- Health check

**Cache:** `/api/streamers` cachea el roster en memoria por 30 segundos (`STREAMERS_CACHE_TTL`).
Al añadir o borrar un streamer en PocketBase, el cambio tarda hasta 30s en aparecer en el sitio.
Para forzar actualización inmediata: `sudo systemctl restart corillo-api`.

### corillo-bot (`chat/server.py`) — Puerto 3001
Chat en vivo, IA y WebSocket. Solo responsabilidad: el chat.
- WebSocket por canal para mensajes en tiempo real
- Integración con LLM (Anthropic) — bot comenta el stream con visión
- Historial de mensajes persistido en SQLite
- Digest de resumen de chat
- Anti-spam y rate limiting

### corillo-telegram (`telegram/server.py`) — Puerto 3003
Telegram webhook, onboarding de streamers y notificaciones en vivo.
- Webhook de Telegram para comandos del bot
- Formulario `/join` — recibe solicitudes de nuevos streamers
- Aprobación/rechazo de streamers desde Telegram con botones inline
- Al aprobar: crea el record en PocketBase y se auto-actualiza en GitHub
- **Monitor de live** — polling a MediaMTX cada 15s, notifica al grupo de Telegram cuando un streamer nuevo va en vivo: `🔴 NOMBRE está en vivo · corillo.live/{canal}/`

### corillo-auth (`auth/server.py`) — Puerto 3002
Servicio minimalista de autenticación RTMP para MediaMTX.
- Una sola función: valida stream keys de publishers contra PocketBase
- MediaMTX llama a este endpoint antes de aceptar un stream entrante
- Cache de 60s por canal para no saturar PocketBase
- Cada publicación rechazada queda en el log y como «último rechazo» por canal (motivo y hora, nunca la clave) en
  `rechazos.json` (variable `RECHAZOS_FILE`). Internos, solo desde el VPS: `POST /internal/olvidar` (lo llama la API al
  regenerar la clave) y `GET /internal/rechazo/{canal}` (lo muestra /perfil/ por `GET /api/publicacion/rechazo`).

### corillo-reel (`reel/bot.py`)
Bot de Telegram que descarga videos de redes sociales y los sube al servidor.
- Acepta URLs de Instagram, TikTok, YouTube Shorts, Twitter/X, Facebook
- Usa `yt-dlp` para la descarga y `ffmpeg` para procesamiento
- Solo usuarios en `ALLOWED_USERS` pueden usarlo
- **Corre en Docker**, parte del stack `/home/corillo-adm/marcossantiago-web/docker-compose.yml`
- Depende de `telegram-bot-api` container (misma red Docker) — no puede correr como systemd
- El CI copia `bot.py` a `/home/corillo-adm/corillo-reel/` y hace `docker compose build + up`
- Variables de entorno en el `.env` del stack `marcossantiago-web`

### corillo-thumbs (`scripts/thumb-gen.py`) y thumbgen (`thumbgen-all.sh`)
Dos servicios de thumbnails distintos que corren en paralelo:
- `corillo-thumbs.service` → `scripts/thumb-gen.py` — genera thumbnails de streams en vivo, los guarda en `/var/www/stream/assets/thumbs/`. **Versionado en el repo**, se despliega via CI.
- `thumbgen.service` → `/usr/local/bin/thumbgen-all.sh` — script bash alternativo de thumbnails. **No está en el repo**, instalado manualmente en el sistema.

### corillo-bf6-proxy — Puerto 3011

Proxy Node.js que sirve stats de Battlefield 6 desde gametools.network sin problemas de CORS.
- **Directorio:** `/opt/corillo/bf6-proxy/`
- **Endpoint proxy:** `GET /bf6/stats?name=JUGADOR&platform=PLATAFORMA`
- Llama a `https://api.gametools.network/bf6/stats/` y devuelve el JSON con `Access-Control-Allow-Origin: *`
- Caché en memoria de 5 minutos por jugador+plataforma
- Timeout de 12s hacia gametools — si falla devuelve JSON de error limpio
- Plataformas válidas: `ea`, `steam`, `psn`, `xbox`, `ps5`, `epic` (BF6 disponible en EA y Steam al 2026-06-05)

**Overlays estáticos** servidos en `/overlay/bf6/` desde `/opt/corillo/bf6-proxy/public/`:

| Archivo | URL pública | Tamaño OBS | Descripción |
|---|---|---|---|
| `index.html` | `/overlay/bf6/` | — | Generador público (no es overlay) |
| `overlay.html` | `/overlay/bf6/overlay.html?name=X&platform=Y` | 380×175 | Stats generales |
| `weapons.html` | `/overlay/bf6/weapons.html?name=X&platform=Y` | 380×255 | Top 5 armas |
| `accuracy.html` | `/overlay/bf6/accuracy.html?name=X&platform=Y` | 380×195 | Accuracy / headshots |
| `objective.html` | `/overlay/bf6/objective.html?name=X&platform=Y` | 380×225 | Objetivo / soporte |
| `lowerthird.html` | `/overlay/bf6/lowerthird.html?name=X&platform=Y` | 1920×80 | Barra inferior full-width, 4 bloques rotativos (General → Armas → Accuracy → Objetivo) cada 8s con animación slide+fade y barra de progreso. Ubicar en la parte inferior de la escena en OBS. |

> Las rutas `/api/bf6/` y `/overlay/bf6/` están en `nginx.conf` del repo (añadidas 2026-06-05). Los archivos HTML del proxy están en `/opt/corillo/bf6-proxy/public/` — **fuera del repo**, editar directamente en el servidor.

### bitrate-monitor (`scripts/bitrate-monitor.py`)
Daemon que vigila el bitrate de los streams en vivo.
- Polling a MediaMTX cada `INTERVAL` segundos
- Si el bitrate supera `AUTO_KICK_KBPS`: alerta por Telegram, auto-kick via `ss -K`
- Lista `KICK_EXEMPT` de streamers exentos del kick (alertas siguen activas)
- Cooldown de 300s entre notificaciones para no spamear
- Notifica al recuperarse dentro del límite

---

## Scripts — referencia rápida

| Script | Cuándo usar |
|---|---|
| `scripts/vod-process.py` | Llamado automáticamente por MediaMTX al terminar un segmento grabado. Re-encodea a 5 Mbps, genera thumbnail, registra en PocketBase. No ejecutar manualmente. |
| `scripts/thumb-gen.py` | Daemon que genera thumbnails y previews de streams en vivo cada 60s. Corre como `corillo-thumbs.service`. |
| `scripts/vod-cleanup-short.py` | One-time: borra VODs con duración menor a un mínimo (limpieza de grabaciones cortas/fallidas). |
| `scripts/audit.sh` | Compara archivos críticos entre el repo y producción. Útil para detectar desincronías. |
| `scripts/pb-setup-vods.py` | One-time setup: crea la colección `vods` en PocketBase. |
| `scripts/pb-setup-reels.py` | One-time setup: crea la colección `reels` en PocketBase. |
| `scripts/pb-setup-push.py` | One-time setup: crea la colección `push_subscriptions` en PocketBase. |
| `scripts/pb-setup-vod-upload.py` | One-time: añade campo `upload_enabled` a la colección `streamers`. |
| `scripts/pb-add-stream-title.py` | One-time: añade campo `stream_title` a la colección `streamers`. |
| `scripts/pb-add-sub-field.py` | One-time: añade campo `sub` (categoría/status) a la colección `streamers`. |

> Los scripts `pb-setup-*` y `pb-add-*` son migraciones one-time. Ya están aplicados en producción — no volver a ejecutar.
