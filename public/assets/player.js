/* ── PLAYER SHARED JS — loaded by all individual channel pages ── */

// Globals needed by chat.js (which runs synchronously after this file)
window.$ = (s, el = document) => el.querySelector(s);
const __rawChannel = (location.pathname.replace(/^\/|\/$/g, '').split('/')[0]
  || new URLSearchParams(location.search).get('ch') || 'katatonia').trim().toLowerCase();
const __validChannelRe = /^[a-z0-9_]{1,32}$/;
const __reservedChannels = new Set([
  'assets','chat-api','mediamtx-api','twitch-api','webrtc','live','player','vods','join','faq','legal','dmca',
  'roadmap','streamers','multiplayer','perfil','configuracion','software','noticias','corillo-css','que-es-corillo'
]);
const __knownChannels = new Set((window.STREAMERS || []).map(s => s && s.key).filter(Boolean));
const __validFormat = __validChannelRe.test(__rawChannel) && !__reservedChannels.has(__rawChannel);
const __inStaticList = __knownChannels.has(__rawChannel);

if (!__validFormat) {
  location.replace('/_404/');
} else if (!__inStaticList) {
  // Canal no en la lista estática — verificar via API (streamers nuevos en PocketBase).
  // Solo un 404 de verdad manda a /_404/. Si la API falla (5xx, sin conexión, tarda), el canal NO se da por
  // inexistente: se reintenta y se avisa con un botón (antes cualquier error mandaba a «no existe»; 27-dic-2026).
  let __perfilIntentos = 0;
  const __avisoPerfil = (mostrar) => {
    let el = document.getElementById('canalAvisoRed');
    if (!mostrar) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement('div');
      el.id = 'canalAvisoRed';
      el.setAttribute('role', 'status');
      el.style.cssText = 'position:fixed;left:50%;bottom:84px;transform:translateX(-50%);z-index:9999;max-width:calc(100vw - 24px);' +
        'display:flex;gap:10px;align-items:center;padding:10px 14px;border-radius:12px;background:#0b1d57;color:#f5f8ff;' +
        'border:1px solid rgba(245,248,255,.18);box-shadow:0 8px 30px rgba(0,0,0,.35);font:500 .9rem/1.35 system-ui,sans-serif';
      el.innerHTML = '<span>No pudimos cargar la información de este canal.</span>' +
        '<button type="button" style="flex-shrink:0;padding:6px 12px;border-radius:8px;border:0;background:#ff6a3d;color:#06143f;font-weight:700;cursor:pointer">Reintentar</button>';
      el.querySelector('button').addEventListener('click', () => { __perfilIntentos = 0; __verificarPerfil(); });
      document.body.appendChild(el);
    }
  };
  const __verificarPerfil = () => {
    fetch('https://api.corillo.live/api/profile/' + encodeURIComponent(__rawChannel), { signal: AbortSignal.timeout(6000) })
      .then(r => {
        if (r.status === 404) { location.replace('/_404/'); return null; }
        if (!r.ok) throw new Error('http ' + r.status);
        return r.json();
      })
      .then(d => {
        __avisoPerfil(false);
        if (d && d.nuevo) { window.__canalNuevo = d.name || d.display_name || __rawChannel; window.__marcarNuevo?.(); }
      })
      .catch(() => {
        __perfilIntentos++;
        if (__perfilIntentos < 3) setTimeout(__verificarPerfil, 1500 * __perfilIntentos);
        else __avisoPerfil(true);
      });
  };
  __verificarPerfil();
}
window.channel = __validFormat ? __rawChannel : '';

(function () {
  "use strict";

  // ================================
  // Constants
  // ================================
  const RECONNECT_DELAYS = { FAST: 1200, BASE: 1200, MAX: 30000, BACKOFF_FACTOR: 1.8 };
  const MAX_RETRIES_BEFORE_OFFLINE = 4;
  const KICK_BANNER_DURATION  = 20000;   // ms
  const KICK_MAX_AGE          = 300;     // seconds
  const STATS_INTERVAL        = 1000;    // ms
  const WATCH_INTERVAL        = 15000;   // ms
  const STALL_CHECK_INTERVAL  = 5000;    // ms

  // ================================
  // DOM References (cached once)
  // ================================
  const $ = (s, el = document) => el.querySelector(s);
  const DOM = {
    video:            $('#video'),
    ctrlBar:          $('#ctrlBar'),
    playerWrap:       $('.playerWrap'),
    liveDot:          $('#liveDot'),
    liveTxt:          $('#liveTxt'),
    overlay:          $('#overlay'),
    ovTitle:          $('#ovTitle'),
    ovMsg:            $('#ovMsg'),
    ovRetry:          $('#ovRetry'),
    ovRetryLow:       $('#ovRetryLow'),
    unmuteBtn:        $('#unmuteBtn'),
    chTag:            $('#chTag'),
    twitchLink:       $('#twitchLink'),
    chatChannelLabel: $('#chatChannelLabel'),
    hlsTxt:           $('#hlsTxt'),
    sRetries:         $('#sRetries'),
    retryTxt:         $('#retryTxt'),
    sBitrate:         $('#sBitrate'),
    sBuffer:          $('#sBuffer'),
    sLatency:         $('#sLatency'),
    sLevel:           $('#sLevel'),
    liveViewers:      $('#liveViewers'),
    btnH:             $('#btnH'),
    btnV:             $('#btnV'),
    btnThemeOg:       $('#btnThemeOg'),
    btnThemeTm:       $('#btnThemeTm'),
    btnThemeTw:       $('#btnThemeTw'),
    ctrlPlay:         $('#ctrlPlay'),
    ctrlMute:         $('#ctrlMute'),
    ctrlVol:          $('#ctrlVol'),
    ctrlQuality:      $('#ctrlQuality'),
    ctrlQualityLow:   $('#ctrlQualityLow'),
    ctrlFs:           $('#ctrlFs'),
    themeBtn:         $('#themeBtn'),
    statsRow:         $('#statsRow'),
    // ch-info-bar (new design)
    navChAva:         $('#navChAva'),
    navChName:        $('#navChName'),
    chAva:            $('#chAva'),
    chName:           $('#chName'),
    chHostTag:        $('#chHostTag'),
    chSub:            $('#chSub'),
    chStreamTitle:    $('#chStreamTitle'),
    chBio:            $('#chBio'),
    chLinks:          $('#chLinks'),
    otherLiveSection: $('#otherLiveSection'),
    otherLiveList:    $('#otherLiveList'),
  };

  // ================================
  // App State
  // ================================
  const App = {
    channel:  '',
    twitchUser: '',
    // Orientación (19-dic-2026). live/<canal> es el horizontal y live/<canal>_v el vertical 9:16 del mismo canal.
    //   mode:      la que se está viendo ('horizontal' | 'vertical')
    //   modeUser:  la que escogió la persona (botón o ?mode=); null = automático:
    //              celular en vertical (de pie) → vertical si existe; computadora → horizontal si existe.
    //   hasH/hasV: qué hay en vivo ahora (se mira en cada arranque del player)
    mode:     'horizontal',
    modeUser: null,
    hasH:     false,
    hasV:     false,
    // Estado de reproducción (una sola fuente de verdad; ver setState):
    //   idle → checking → loading → playing → recovering → (loading | offline)
    state:    'idle',
    startSeq: 0,          // cada startPlayer() incrementa; los async viejos se descartan
    // Player
    hls:      null,
    rtcPc:    null,
    retries:  0,
    retryTimer:      null,
    rtcDisconnectTimer: null,
    watchTimer:      null,
    statsTimer:      null,
    viewersTimer:    null,
    kickBannerTimer: null,
    ctrlTimer:       null,
    othersTimer:     null,
    wakeLock:        null,
    // FIX #1: separate controller for per-session video listeners only.
    // Permanent UI listeners (buttons, controls) live in initAc and are never aborted.
    sessionAc: null,
    // Flags
    useWebRTC:             false,
    // Calidad: 'auto' (ABR: master.m3u8 con 720p+1080p, hls.js/Safari eligen según la conexión),
    // 'high' (fuerza 1080p) o 'low' (fuerza 720p). Clave nueva 'crl-quality2' para no heredar
    // la preferencia vieja ('crl-quality'), que dejaba a viewers atascados en 1080p fijo.
    quality:               (['auto','high','low'].includes(localStorage.getItem('crl-quality2'))
                             ? localStorage.getItem('crl-quality2') : 'auto'),
    unmuteAttemptPending:  false,
    // HLS stats
    emaBitrate:  null,
    hookedHls:   false,
    // Offline thumb
    offlineThumb: null,
    thumbReady:   false,
    // Volume
    volume: 1,
    muted:  true,
    // VOD fallback mode
    inVodMode:  false,
    currentVod: null,
    vodBadge:   null,
  };

  // ================================
  // Helpers
  // ================================

  function getRetryDelay(retries) {
    if (retries <= MAX_RETRIES_BEFORE_OFFLINE) return RECONNECT_DELAYS.FAST;
    return Math.min(
      RECONNECT_DELAYS.MAX,
      RECONNECT_DELAYS.BASE * Math.pow(RECONNECT_DELAYS.BACKOFF_FACTOR, Math.min(retries - MAX_RETRIES_BEFORE_OFFLINE, 9))
    );
  }

  function formatBitrate(bps) {
    if (!bps || !isFinite(bps) || bps <= 0) return '—';
    return (bps / 1_000_000).toFixed(1) + ' Mbps';
  }

  function isMobile() {
    return window.matchMedia('(hover: none) and (pointer: coarse)').matches;
  }

  // Máquina de estados: registra transiciones (últimas 40) para diagnóstico desde consola:
  //   window.__corilloPlayer.log  /  window.__corilloPlayer.snapshot()
  const STATE_LOG = [];
  function setState(next, why) {
    if (App.state === next && !why) return;
    STATE_LOG.push([new Date().toISOString().slice(11, 19), App.state, '→', next, why || '']);
    if (STATE_LOG.length > 40) STATE_LOG.shift();
    App.state = next;
  }
  window.__corilloPlayer = {
    log: STATE_LOG,
    snapshot() {
      const v = DOM.video;
      return { state: App.state, quality: App.quality, mode: App.mode, modeUser: App.modeUser, hasH: App.hasH, hasV: App.hasV, rtc: App.useWebRTC, retries: App.retries, lowReady: !!App.lowReady,
        engine: App.hls ? 'hlsjs' : App.rtcPc ? 'webrtc' : v?.src ? 'native' : '-',
        level: App.hls ? App.hls.currentLevel : null, res: v ? v.videoWidth + 'x' + v.videoHeight : null, t: v ? +v.currentTime.toFixed(1) : null };
    },
  };

  // ================================
  // UI
  // ================================

  function setLive(on) {
    DOM.liveDot.className   = 'dot' + (on ? ' on' : '');
    DOM.liveTxt.textContent = on ? 'en vivo' : 'offline';
    const pill = document.getElementById('navLivePill');
    if (pill) pill.classList.toggle('live', on);
    if (on) {
      pollViewers();
      if (!App.viewersTimer) App.viewersTimer = setInterval(pollViewers, 30000);
    } else {
      if (App.viewersTimer) { clearInterval(App.viewersTimer); App.viewersTimer = null; }
      if (DOM.liveViewers) DOM.liveViewers.style.display = 'none';
    }
  }

  async function pollViewers() {
    try {
      const r = await fetch('https://media.corillo.live/mediamtx-api/v3/paths/list', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
      if (!r.ok) return;
      const j = await r.json();
      const count = window.corilloEspectadores(j.items || [], App.channel);
      // Si el streamer prende o apaga el vertical a mitad del stream, el botón Horizontal/Vertical aparece o se
      // va solo. No se cambia lo que se está viendo: si esa señal se cae, la recuperación del player escoge la otra.
      const c = window.corilloEnVivo ? window.corilloEnVivo(j.items || [])[App.channel] : null;
      if (c && (c.horizontal !== App.hasH || c.vertical !== App.hasV)) {
        App.hasH = c.horizontal; App.hasV = c.vertical;
        document.body.classList.toggle('solo-vertical', App.hasV && !App.hasH);
        syncOrientUI();
      }
      if (DOM.liveViewers) {
        DOM.liveViewers.textContent = ` · ${count}`;
        DOM.liveViewers.style.display = '';
      }
    } catch(e) {}
  }

  // Cuenta que todavía no ha salido en vivo (1-nov-2026): en vez de «Sin transmisión», una bienvenida.
  const NUEVO_T = 'Todavía no ha transmitido';
  const nuevoMsg = () => `${window.__canalNuevo} acaba de llegar a Corillo. Cuando salga en vivo por primera vez, lo ves aquí.`;
  window.__marcarNuevo = () => {
    if (DOM.ovTitle && DOM.ovTitle.textContent === 'Sin transmisión') { DOM.ovTitle.textContent = NUEVO_T; DOM.ovMsg.textContent = nuevoMsg(); }
  };
  function showOverlay(title, msg) {
    if (window.__canalNuevo && title === 'Sin transmisión') { title = NUEVO_T; msg = nuevoMsg(); }
    hideUnmuteBanner();
    DOM.ovTitle.textContent = title;
    DOM.ovMsg.textContent   = msg;
    DOM.overlay.classList.add('show');
    if (App.thumbReady) App.offlineThumb.classList.add('visible');
  }

  function hideOverlay() {
    DOM.overlay.classList.remove('show');
    if (App.offlineThumb) App.offlineThumb.classList.remove('visible');
  }

  function showUnmuteBanner() {
    if (!DOM.video.muted) return;
    if (localStorage.getItem('corillo_muted') === 'false') {
      if (App.unmuteAttemptPending) return;
      App.unmuteAttemptPending = true;
      const onPause = () => {
        DOM.video.removeEventListener('pause', onPause);
        DOM.video.muted = true;
        DOM.unmuteBtn.classList.add('show');
      };
      DOM.video.addEventListener('pause', onPause);
      DOM.video.muted = false;
      setTimeout(() => {
        DOM.video.removeEventListener('pause', onPause);
        App.unmuteAttemptPending = false;
        if (DOM.video.muted) DOM.unmuteBtn.classList.add('show');
      }, 1000);
    } else {
      DOM.unmuteBtn.classList.add('show');
    }
  }

  function hideUnmuteBanner() { DOM.unmuteBtn.classList.remove('show'); }

  /* Sin estar en vivo, el último video se reproduce sin sonido y esta tarjeta dice qué es y lleva a verlo. */
  function showVodBadge(vod) {
    if (!App.vodBadge) {
      const c = document.createElement('div');
      c.id = 'vodBadge'; c.className = 'canal-video';
      c.innerHTML = '<div class="canal-video-meta"></div><div class="canal-video-titulo"></div><a class="canal-video-btn"><i class="fa-solid fa-play"></i> Ver el video</a>';
      DOM.playerWrap.appendChild(c);
      App.vodBadge = c;
    }
    const nombre = (DOM.chName && DOM.chName.textContent) || App.channel;
    const t = vod.date ? new Date(String(vod.date).replace(' ', 'T')) : null;
    const fecha = t && !isNaN(t) ? t.toLocaleDateString('es-PR', { month: 'long', day: 'numeric' }) : '';
    const s = Math.round(vod.duration || 0), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    const dur = s ? (h ? h + ' h ' + m + ' min' : (m ? m + ' min' : s + ' s')) : '';
    App.vodBadge.querySelector('.canal-video-meta').textContent = ['Último video', fecha, dur].filter(Boolean).join(' · ');
    App.vodBadge.querySelector('.canal-video-titulo').textContent = vod.title || 'Video de ' + nombre;
    App.vodBadge.querySelector('.canal-video-btn').href = '/vods/v/?id=' + vod.id;
    App.vodBadge.style.display = '';
  }

  function hideVodBadge() {
    if (App.vodBadge) App.vodBadge.style.display = 'none';
  }

  // ── Orientación ──
  // ¿La pantalla pide vertical? Celular o tableta de pie. Una computadora (o el celular acostado) prefiere horizontal.
  function prefiereVertical() {
    return window.matchMedia('(orientation: portrait) and (max-width: 960px)').matches;
  }

  // Qué orientación toca según lo que hay en vivo y lo que escogió la persona.
  function elegirOrient() {
    if (App.hasH && App.hasV) return App.modeUser || (prefiereVertical() ? 'vertical' : 'horizontal');
    if (App.hasV) return 'vertical';
    return 'horizontal';
  }

  // Pinta la orientación: clase del <video>, clase del body (el CSS acomoda video y chat) y el botón.
  function aplicarOrient(m) {
    App.mode = m;
    DOM.video.className = m;
    document.body.classList.toggle('es-vertical', m === 'vertical');
    document.body.classList.toggle('solo-vertical', App.hasV && !App.hasH);
    syncOrientUI();
  }

  function syncOrientUI() {
    const ambos = App.hasH && App.hasV;
    DOM.btnH.classList.toggle('active', App.mode === 'horizontal');
    DOM.btnV.classList.toggle('active', App.mode === 'vertical');
    // En el menú (⋯) solo se ofrece lo que está en vivo
    DOM.btnH.disabled = App.hasV && !App.hasH;
    DOM.btnV.disabled = !App.hasV;
    if (DOM.orient) {
      DOM.orient.hidden = !ambos;
      DOM.orient.querySelectorAll('button[data-orient]').forEach(b => {
        const on = b.dataset.orient === App.mode;
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    }
  }

  // Botón «Horizontal / Vertical» sobre el video, arriba a la derecha. Solo se ve cuando el canal está en los dos.
  function construirOrientUI() {
    if (DOM.orient || !DOM.playerWrap) return;
    const ico = {
      horizontal: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="6" width="19" height="12" rx="2.2"/></svg>',
      vertical:   '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="2.5" width="11" height="19" rx="2.2"/></svg>',
    };
    const g = document.createElement('div');
    g.className = 'orient-switch';
    g.setAttribute('role', 'group');
    g.setAttribute('aria-label', 'Orientación del video');
    g.hidden = true;
    g.innerHTML = ['horizontal', 'vertical'].map(o =>
      `<button type="button" data-orient="${o}" aria-pressed="false" aria-label="${o === 'vertical' ? 'Vertical' : 'Horizontal'}" title="${o === 'vertical' ? 'Ver en vertical (9:16)' : 'Ver en horizontal (16:9)'}">`
      + `${ico[o]}<span>${o === 'vertical' ? 'Vertical' : 'Horizontal'}</span></button>`).join('');
    g.addEventListener('click', e => {
      const b = e.target.closest('button[data-orient]');
      if (b) { e.stopPropagation(); setMode(b.dataset.orient); }
    });
    DOM.playerWrap.appendChild(g);
    DOM.orient = g;
  }

  // Botón «Horizontal / Vertical» (o el menú ⋯): la escoge la persona y se guarda en el enlace (?mode=).
  function setMode(m) {
    if (m === App.mode && App.modeUser === m) return;
    if (m === 'vertical' && !App.hasV) return;
    if (m === 'horizontal' && App.hasV && !App.hasH) return;
    App.modeUser = m;
    const url = new URL(location.href);
    url.searchParams.set('mode', m);
    history.replaceState(null, '', url.toString());
    aplicarOrient(m);
    App.retries = 0;
    startPlayer();
  }

  // Lee de la lista de mediamtx qué orientaciones están en vivo (corilloEnVivo, espectadores.js).
  function leerEnVivo(items) {
    const c = window.corilloEnVivo ? window.corilloEnVivo(items)[App.channel] : null;
    App.hasH = !!(c && c.horizontal);
    App.hasV = !!(c && c.vertical);
    return !!c;
  }

  function setTheme(name) {
    document.body.classList.remove('theme-terminal', 'theme-twitch');
    if (name !== 'original') document.body.classList.add('theme-' + name);
    localStorage.setItem('corillo_theme', name);
    DOM.btnThemeOg.classList.toggle('active', name === 'original');
    DOM.btnThemeTm.classList.toggle('active', name === 'terminal');
    DOM.btnThemeTw.classList.toggle('active', name === 'twitch');
  }


  function syncQualityButtons() {
    DOM.ctrlQuality?.classList.toggle('active', App.quality === 'high');
    DOM.ctrlQualityLow?.classList.toggle('active', App.quality === 'low');
  }

  function qualityBadge(height) {
    if (App.mode === 'vertical') return '9:16';
    const res = height > 0 ? height + 'p' : (App.quality === 'low' ? '720p' : App.quality === 'high' ? '1080p' : '…');
    return App.quality === 'auto' ? 'AUTO ' + res : res;
  }

  // mode: 'auto' | 'high' | 'low'. Pulsar el botón ya activo vuelve a 'auto'.
  function setQuality(mode) {
    App.quality = mode;
    localStorage.setItem('crl-quality2', mode);
    syncQualityButtons();
    DOM.hlsTxt.textContent = qualityBadge(0);
    App.retries = 0;
    startPlayer();
  }

  function toggleQuality(mode) { setQuality(App.quality === mode ? 'auto' : mode); }

  function toggleWebRTC() {
    App.useWebRTC = !App.useWebRTC;
    const btn = $('#ctrlRtc');
    if (btn) {
      btn.style.opacity = App.useWebRTC ? '1' : '.4';
      btn.style.color   = App.useWebRTC ? '#00D4FF' : '';
      btn.title = App.useWebRTC ? 'Cambiar a HLS' : 'Activar WebRTC (latencia baja ~200ms)';
    }
    App.retries = 0;
    startPlayer();
  }

  function syncVolume() {
    const v = DOM.video;
    App.volume = v.volume;
    App.muted  = v.muted;
    DOM.ctrlVol.value = v.muted ? 0 : v.volume;
    const icon = DOM.ctrlMute.querySelector('i');
    if      (v.muted || v.volume === 0) icon.className = 'fa-solid fa-volume-xmark';
    else if (v.volume < 0.5)            icon.className = 'fa-solid fa-volume-low';
    else                                icon.className = 'fa-solid fa-volume-high';
  }

  function isFullscreen() { return !!(document.fullscreenElement || document.webkitFullscreenElement); }

  function updateFsIcon() {
    DOM.ctrlFs.querySelector('i').className = isFullscreen() ? 'fa-solid fa-compress' : 'fa-solid fa-expand';
  }

  function showControls() {
    DOM.ctrlBar.classList.add('visible');
    clearTimeout(App.ctrlTimer);
    App.ctrlTimer = setTimeout(() => DOM.ctrlBar.classList.remove('visible'), 3000);
  }

  // ================================
  // Kick Banner
  // ================================

  function checkKickBanner() {
    fetch('/assets/kick/' + App.channel + '.json?t=' + Date.now(), { cache: 'no-store', signal: AbortSignal.timeout(3000) })
      .then(r => r.ok ? r.json() : null)
      .then(kick => {
        if (!kick || (Date.now() / 1000 - kick.ts) >= KICK_MAX_AGE) return;
        const banner = $('#kickBanner');
        if (!banner) return;
        banner.textContent =
          '⛔ Stream desconectado por bitrate alto (' + kick.kbps.toLocaleString() + ' Kbps). ' +
          'Si eres el streamer y aún no lo corregiste: configura máximo 6,500 Kbps en OBS / Meld Studio. ' +
          '(Toca para cerrar)';
        banner.style.display = 'block';
        clearTimeout(App.kickBannerTimer);
        App.kickBannerTimer = setTimeout(() => { banner.style.display = 'none'; }, KICK_BANNER_DURATION);
      })
      .catch(() => {});
  }

  // ================================
  // Wake Lock
  // ================================

  async function requestWakeLock() {
    if (!('wakeLock' in navigator)) return;
    try {
      App.wakeLock = await navigator.wakeLock.request('screen');
      App.wakeLock.addEventListener('release', () => { App.wakeLock = null; });
    } catch {}
  }

  function releaseWakeLock() {
    if (App.wakeLock) { App.wakeLock.release(); App.wakeLock = null; }
  }

  // ================================
  // Stats
  // ================================

  function startStatsPolling() {
    if (App.statsTimer) return;

    // Hook FRAG_LOADED once per HLS session for bitrate EMA
    if (!App.hookedHls && window.Hls && App.hls) {
      App.hookedHls = true;
      App.hls.on(Hls.Events.FRAG_LOADED, (_, data) => {
        try {
          const bytes = data?.stats?.loaded || 0;
          const dur   = data?.frag?.duration || 0;
          if (bytes > 0 && dur > 0) {
            const bps = (bytes * 8) / dur;
            App.emaBitrate = App.emaBitrate == null ? bps : App.emaBitrate * .75 + bps * .25;
          }
        } catch {}
      });
    }

    const v = DOM.video;
    App.statsTimer = setInterval(() => {
      if (!v) return;
      if (v.readyState >= 2 && v.buffered.length) {
        const buf = v.buffered.end(v.buffered.length - 1) - v.currentTime;
        DOM.sBuffer.textContent = isFinite(buf) ? buf.toFixed(1) + 's' : '—';
      }
      if (v.seekable?.length > 0) {
        const lat = v.seekable.end(v.seekable.length - 1) - v.currentTime;
        DOM.sLatency.textContent = (isFinite(lat) && lat >= 0) ? lat.toFixed(1) + 's' : '—';
      }
      const w = v.videoWidth, h = v.videoHeight;
      DOM.sLevel.textContent   = (w > 0 && h > 0) ? `${w}×${h}` : '—';
      // Safari nativo no emite LEVEL_SWITCHED: el badge sigue la resolución real del video.
      if (!App.hls && !App.useWebRTC && h > 0) DOM.hlsTxt.textContent = qualityBadge(h);
      DOM.sBitrate.textContent = formatBitrate(App.emaBitrate);
    }, STATS_INTERVAL);
  }

  function stopStatsPolling() {
    clearInterval(App.statsTimer);
    App.statsTimer  = null;
    App.emaBitrate  = null;
    App.hookedHls   = false;
    ['sBitrate','sBuffer','sLatency','sLevel'].forEach(id => { if (DOM[id]) DOM[id].textContent = '—'; });
  }

  // ================================
  // Watch Mode
  // ================================

  function stopWatch() {
    if (App.watchTimer) { clearInterval(App.watchTimer); App.watchTimer = null; }
  }

  async function startWatch() {
    cleanup();   // limpia timers, hls, retryTimer — garantiza estado limpio
    setState('offline');
    document.body.classList.add('canal-offline');
    // Sin estar en vivo se muestra el último video (horizontal) y el botón de orientación se esconde.
    App.hasH = App.hasV = false;
    aplicarOrient('horizontal');

    // Try to show the latest VOD while the channel is offline
    try {
      const r = await fetch(
        'https://pb.corillo.live/api/collections/vods/records'
        + '?filter=channel%3D%22' + encodeURIComponent(App.channel) + '%22&sort=-date&perPage=1',
        { cache: 'no-store', signal: AbortSignal.timeout(5000) }
      );
      const { items = [] } = await r.json();
      const vod = items[0];
      if (vod && vod.filename) {
        App.inVodMode  = true;
        App.currentVod = vod;
        App.retries    = 0;
        DOM.sRetries.textContent = 0;
        DOM.retryTxt.textContent = 0;
        const statsRow = document.getElementById('statsRow');
        if (statsRow) statsRow.style.display = 'none';
        const v = DOM.video;
        v.muted = true;
        v.src   = 'https://vods.corillo.live/' + vod.channel + '/' + vod.filename;   // R2 (antes /vods/…: no existía)
        v.load();
        v.addEventListener('loadedmetadata', () => {
          if (v.duration > 60) v.currentTime = 30;
          v.play().catch(() => {});
        }, { once: true });
        const date = vod.date ? new Date(vod.date).toLocaleDateString('es-PR', { month: 'short', day: 'numeric' }) : '';
        DOM.ovTitle.textContent  = 'Último video';
        DOM.ovMsg.textContent    = (date ? date + ' · ' : '') + 'Ahora mismo no está en vivo';
        DOM.ovRetry.innerHTML    = '<i class="fa-solid fa-play"></i> Ver el video';
        DOM.ovRetry.onclick      = () => { location.href = '/vods/v/?id=' + vod.id; };
        if (DOM.ovRetryLow) DOM.ovRetryLow.style.display = 'none';
        DOM.overlay.classList.add('show');
      } else {
        document.body.classList.add('canal-sin-video');
        showOverlay('Sin transmisión', 'Cuando salga en vivo, lo ves aquí.');
      }
    } catch {
      document.body.classList.add('canal-sin-video');
      showOverlay('Sin transmisión', 'Cuando salga en vivo, lo ves aquí.');
    }

    App.watchTimer = setInterval(async () => {
      try {
        const r    = await fetch('https://media.corillo.live/mediamtx-api/v3/paths/list', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
        const data = await r.json();
        // En vivo en horizontal, en vertical (_v) o en los dos
        const live = window.corilloEnVivo ? window.corilloEnVivo(data.items || [])[App.channel]
          : (data.items || []).find(p => p.name === 'live/' + App.channel && p.ready);
        if (live) { stopWatch(); App.retries = 0; startPlayer(); }
      } catch {}
    }, WATCH_INTERVAL);
  }

  // ================================
  // Cleanup
  // ================================

  function cleanup() {
    stopWatch();
    stopStatsPolling();
    if (App.retryTimer)      { clearTimeout(App.retryTimer);      App.retryTimer      = null; }
    if (App.rtcDisconnectTimer) { clearTimeout(App.rtcDisconnectTimer); App.rtcDisconnectTimer = null; }
    if (App.kickBannerTimer) { clearTimeout(App.kickBannerTimer); App.kickBannerTimer = null; }
    // NOTE: othersTimer is intentionally NOT cleared here — it runs independently of stream state

    // FIX #1: only abort per-session listeners, never the permanent UI listeners from init()
    if (App.sessionAc) { App.sessionAc.abort(); App.sessionAc = null; }

    if (App.hls) {
      try { App.hls.destroy(); } catch {}
      App.hls = null;
      window._hlsInstance = null;
    }
    if (App.rtcPc) {
      try { App.rtcPc.close(); } catch {}
      App.rtcPc = null;
    }

    const v = DOM.video;
    if (v) {
      try { v.pause(); } catch {}
      if (v.srcObject) { v.srcObject.getTracks().forEach(t => t.stop()); v.srcObject = null; }
      v.removeAttribute('src');
      v.load();
    }

    App.unmuteAttemptPending = false;
    App.inVodMode  = false;
    App.currentVod = null;
    hideVodBadge();
    // Reset overlay retry buttons to default
    DOM.ovRetry.innerHTML    = '<i class="fa-solid fa-rotate"></i> Reintentar';
    DOM.ovRetry.onclick      = null;
    if (DOM.ovRetryLow) DOM.ovRetryLow.style.display = '';
    // Restore stats row if it was hidden in VOD mode
    const statsRow = document.getElementById('statsRow');
    if (statsRow) statsRow.style.display = '';
    setLive(false);
  }

  // ================================
  // Native HLS — Safari
  // ================================

  function setupNativeHLS(url) {
    const v = DOM.video;
    v.src = url;
    v.load(); // Fuerza inicio de carga en iOS antes de play()

    // FIX #1: use sessionAc for session-specific listeners only
    const sessionAc = new AbortController();
    App.sessionAc = sessionAc;

    // Error del elemento <video> en nativo: casi siempre es que la playlist ya no existe (canal offline).
    v.addEventListener('error', () => scheduleRetry('error nativo', 'offline'), { signal: sessionAc.signal, once: true });

    // Stall watcher (solo tras 'playing'): el nativo no avisa cuando se queda sin datos. Se exige
    // 2 comprobaciones seguidas sin avanzar (10 s) — con 5 s reiniciaba en cambios de nivel legítimos.
    let stallTimer = null;
    let lastTime   = -1;
    let stalled    = 0;

    function startStallWatch() {
      lastTime   = DOM.video.currentTime;
      stallTimer = setInterval(() => {
        if (!v.paused && v.currentTime === lastTime) {
          stalled++;
          if (stalled >= 2) { clearInterval(stallTimer); scheduleRetry('stall nativo ' + (stalled * STALL_CHECK_INTERVAL / 1000) + 's', 'transient'); }
        } else stalled = 0;
        lastTime = v.currentTime;
      }, STALL_CHECK_INTERVAL);
    }

    function stopStallWatch() { clearInterval(stallTimer); stallTimer = null; }

    v.addEventListener('playing', startStallWatch,  { signal: sessionAc.signal, once: true });
    v.addEventListener('pause',   stopStallWatch,   { signal: sessionAc.signal });
    v.addEventListener('ended',   stopStallWatch,   { signal: sessionAc.signal });

    // Timeout: si play() no resuelve en 20s, reintentar
    let playSettled = false;
    const playTimeout = setTimeout(() => {
      if (!playSettled) scheduleRetry('timeout nativo');
    }, 20000);

    v.play()
      .then(() => { playSettled = true; clearTimeout(playTimeout); hideOverlay(); setLive(true); startStatsPolling(); showUnmuteBanner(); })
      .catch(e => {
        playSettled = true;
        clearTimeout(playTimeout);
        if (e?.name === 'NotAllowedError') showOverlay('Toca para reproducir', 'Presiona el botón para iniciar el stream.');
        else scheduleRetry('Error al reproducir nativo');
      });
  }

  // ================================
  // HLS.js
  // ================================

  function setupHlsJs(url) {
    const hls = new Hls({
      lowLatencyMode:          false,
      liveSyncDurationCount:   3,     // 3 × 2s = 6s behind live edge — stable with mpegts
      backBufferLength:        8,
      maxBufferLength:         12,
      maxLiveSyncPlaybackRate: 1.1,
      manifestLoadingMaxRetry: 1,
      fragLoadingMaxRetry:     2,
      // ABR: un celular nunca baja 1080p si su player no lo puede mostrar.
      capLevelToPlayerSize:    true,
    });
    App.hls = hls;
    window._hlsInstance = hls;

    hls.on(Hls.Events.MEDIA_ATTACHED, () => hls.loadSource(url));
    hls.on(Hls.Events.LEVEL_SWITCHED, (_, d) => {
      const lvl = hls.levels?.[d?.level];
      if (lvl && !App.useWebRTC) DOM.hlsTxt.textContent = qualityBadge(lvl.height);
    });
    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      let hlsPlaySettled = false;
      const hlsPlayTimeout = setTimeout(() => {
        if (!hlsPlaySettled) scheduleRetry('timeout hls');
      }, 20000);
      DOM.video.play()
        .then(() => { hlsPlaySettled = true; clearTimeout(hlsPlayTimeout); hideOverlay(); setLive(true); startStatsPolling(); showUnmuteBanner(); })
        .catch(() => { hlsPlaySettled = true; clearTimeout(hlsPlayTimeout); showOverlay('Toca para reproducir', 'Presiona el botón para iniciar el stream.'); });
    });
    hls.on(Hls.Events.ERROR, (_, d) => {
      if (!d) return;
      if (d.fatal) {
        // 404/403 de la playlist principal = el canal dejó de emitir → offline. Todo lo demás es transitorio.
        const status  = d.response?.code || 0;
        const offline = d.type === Hls.ErrorTypes.NETWORK_ERROR && (status === 404 || status === 403 || d.details === Hls.ErrorDetails.MANIFEST_LOAD_ERROR);
        cleanup(); scheduleRetry(d.details || d.type || 'hls fatal', offline ? 'offline' : 'transient'); return;
      }
      // Stalls no fatales: hls.js los resuelve solo (nudge/skip). recoverMediaError() aquí era un
      // error: es para MEDIA_ERROR de decodificación y provocaba reinicios innecesarios.
      if (d.details === Hls.ErrorDetails.BUFFER_STALLED_ERROR) setState('playing', 'stall (hls.js lo maneja)');
    });
    hls.attachMedia(DOM.video);
  }

  // ================================
  // WebRTC — WHEP
  // ================================

  async function startWebRTC() {
    cleanup();
    showOverlay('Cargando', 'Conectando (WebRTC)…');
    DOM.hlsTxt.textContent = '⚡ RTC';
    DOM.video.muted = true;

    const pc = new RTCPeerConnection({ iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] });
    App.rtcPc = pc;
    pc.addTransceiver('video', { direction: 'recvonly' });
    pc.addTransceiver('audio', { direction: 'recvonly' });
    pc.ontrack = (e) => {
      if (!DOM.video.srcObject) DOM.video.srcObject = new MediaStream();
      DOM.video.srcObject.addTrack(e.track);
    };
    pc.onconnectionstatechange = () => {
      const s = pc.connectionState;
      if (s === 'connected') {
        if (App.rtcDisconnectTimer) {
          clearTimeout(App.rtcDisconnectTimer);
          App.rtcDisconnectTimer = null;
        }
        return;
      }
      if (s === 'disconnected') {
        if (App.rtcDisconnectTimer) clearTimeout(App.rtcDisconnectTimer);
        App.rtcDisconnectTimer = setTimeout(() => {
          if (App.rtcPc === pc && (pc.connectionState === 'disconnected' || pc.connectionState === 'failed')) {
            scheduleRetry('WebRTC disconnected');
          }
        }, 5000);
        return;
      }
      if (s === 'failed' || s === 'closed') {
        if (App.rtcDisconnectTimer) {
          clearTimeout(App.rtcDisconnectTimer);
          App.rtcDisconnectTimer = null;
        }
        scheduleRetry('WebRTC disconnected');
      }
    };

    try {
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await Promise.race([
        new Promise(resolve => {
          if (pc.iceGatheringState === 'complete') { resolve(); return; }
          pc.addEventListener('icegatheringstatechange', function onState() {
            if (pc.iceGatheringState === 'complete') {
              pc.removeEventListener('icegatheringstatechange', onState);
              resolve();
            }
          });
        }),
        new Promise(resolve => setTimeout(resolve, 4000)),
      ]);

      const rtcBase = App.mode === 'vertical' ? App.channel + '_v' : App.channel;   // vertical: live/<canal>_v_rtc
      const whepUrl = 'https://media.corillo.live/webrtc/live/' + encodeURIComponent(rtcBase) + '_rtc/whep';
      const resp = await fetch(whepUrl, { method: 'POST', headers: { 'Content-Type': 'application/sdp' }, body: pc.localDescription.sdp, signal: AbortSignal.timeout(10000) });
      if (!resp.ok) throw new Error('WHEP response not OK');
      await pc.setRemoteDescription({ type: 'answer', sdp: await resp.text() });

      // FIX #3: separate try/catch for play() — NotAllowedError shows overlay, not retry
      try {
        await DOM.video.play();
        hideOverlay(); setLive(true); showUnmuteBanner();
      } catch (playErr) {
        if (playErr?.name === 'NotAllowedError') showOverlay('Toca para reproducir', 'Presiona el botón para iniciar el stream.');
        else scheduleRetry('WebRTC play error');
      }
    } catch {
      scheduleRetry('WebRTC error');
    }
  }

  // ================================
  // Retry Logic
  // ================================

  // Único punto de entrada para cualquier fallo de reproducción.
  //   reason: texto para el log de estados.
  //   kind:   'offline'   → el servidor dice que no hay stream (404 de playlist, error nativo de red)
  //           'transient' → red/decodificación/stall; el stream probablemente sigue ahí
  // Política: transitorios reintentan con backoff; offline reintenta 4 veces rápido y pasa a
  // modo espera (startWatch, que muestra el último VOD y sondea cada 15 s).
  function scheduleRetry(reason, kind = 'transient') {
    App.retries++;
    DOM.sRetries.textContent = App.retries;
    DOM.retryTxt.textContent = App.retries;
    setState('recovering', reason + ' (' + kind + ')');

    // WebRTC: tras 2 fallos, caer a HLS sin drama
    if (App.useWebRTC && App.retries >= 2) {
      App.useWebRTC = false;
      const btn = $('#ctrlRtc');
      if (btn) { btn.style.opacity = '.4'; btn.style.color = ''; btn.title = 'Activar WebRTC (latencia baja ~200ms)'; }
      retryLater(1500, 'Reconectando', 'WebRTC no disponible en esta red. Cambiando a HLS…');
      return;
    }

    const isOffline = kind === 'offline';
    if (isOffline && App.retries > MAX_RETRIES_BEFORE_OFFLINE) { startWatch(); return; }

    const delay = getRetryDelay(App.retries);
    const fallback = () => retryLater(delay,
      isOffline ? 'Sin transmisión' : 'Reconectando',
      (isOffline ? 'El canal no está en vivo ahora mismo.' : 'Error de conexión.') + ' Reintentando en ' + Math.round(delay / 1000) + 's…');

    // ¿Lo kickeó el monitor de bitrate? (máx. una consulta cada 30 s)
    const now = Date.now();
    if (App.lastKickCheck && (now - App.lastKickCheck) < 30000) { fallback(); return; }
    App.lastKickCheck = now;
    fetch('/assets/kick/' + App.channel + '.json?t=' + now, { cache: 'no-store', signal: AbortSignal.timeout(3000) })
      .then(r => r.ok ? r.json() : null)
      .then(kick => {
        if (kick && (now / 1000 - kick.ts) < KICK_MAX_AGE) {
          retryLater(delay, 'Stream pausado temporalmente',
            'El stream fue desconectado por bitrate alto (' + kick.kbps.toLocaleString() + ' Kbps). ' +
            'Si eres el streamer: configura máximo 6,500 Kbps en OBS o Meld Studio y reconecta. ' +
            'Reintentando en ' + Math.round(delay / 1000) + 's…');
        } else fallback();
      })
      .catch(fallback);
  }

  function retryLater(delay, title, msg) {
    showOverlay(title, msg);
    clearTimeout(App.retryTimer);
    App.retryTimer = setTimeout(startPlayer, delay);
  }

  // ================================
  // Player Entry Point
  // ================================

  async function startPlayer() {
    if (App.useWebRTC) { startWebRTC(); return; }
    cleanup();
    const seq = ++App.startSeq;   // si otro startPlayer arranca mientras esperamos, este se descarta
    setState('checking');
    showOverlay('Cargando', 'Verificando…');
    DOM.video.muted = true;

    // Se mira MediaMTX antes de pedir el HLS: qué orientaciones hay (horizontal live/<canal>, vertical live/<canal>_v)
    // y, en la primera carga, si el canal está apagado (se ahorra 4 reintentos, ~8 s).
    // En los reintentos un canal que no aparece sigue el camino de siempre (reintentar el HLS y luego esperar),
    // para que un OBS que se reconecta no caiga en el último video al instante.
    try {
      const r     = await fetch('https://media.corillo.live/mediamtx-api/v3/paths/list', { cache: 'no-store', signal: AbortSignal.timeout(3000) });
      const data  = await r.json();
      if (seq !== App.startSeq) return;
      const items = data.items || [];
      const live  = leerEnVivo(items);
      if (!live && App.retries === 0) { startWatch(); return; }
      if (live) aplicarOrient(elegirOrient());
      // La variante _low la genera corillo-stream-up.sh unos segundos después de que
      // arranca el canal; si todavía no está, no ofrecerla (ni en auto ni forzada).
      App.lowReady = !!items.find(p => p.name === 'live/' + App.channel + '_low' && p.ready);
      if (App.quality === 'low' && !App.lowReady) { App.quality = 'auto'; syncQualityButtons(); }
    } catch {} // network error → fall through and attempt HLS normally
    if (seq !== App.startSeq) return;
    setState('loading');

    // El vertical no tiene variante _low (v1): siempre live/<canal>_v tal cual.
    const basePath = App.mode === 'vertical' ? App.channel + '_v' : App.channel;

    // hls.js siempre que se pueda (Chrome, Firefox, Edge, Android, Safari macOS). Nativo SOLO en
    // iOS/iPadOS. El HLS nativo de Chrome 152+ existe pero se traba al cambiar de nivel, y las
    // variantes 720p/1080p no tienen segmentos alineados (2 s vs keyframe de OBS), así que el
    // ABR con master.m3u8 va únicamente por hls.js; el nativo recibe una sola variante.
    const isIOS    = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const useHlsJs = !isIOS && !!(window.Hls && Hls.isSupported());
    const canNative = !!DOM.video.canPlayType('application/vnd.apple.mpegurl');

    // ABR con master.m3u8 APAGADO (31-oct-2026): mediamtx v1.21 pide sesión (cookie o ?session=) para
    // main_stream.m3u8 y el master sintético de corillo-api apunta directo ahí → 401 y el player no arranca.
    // Mientras se rehace el ABR: una sola variante por index.m3u8 (720p en pantallas pequeñas, 1080p en el resto).
    const ABR_MASTER = false;
    let url;
    if (ABR_MASTER && useHlsJs && App.mode !== 'vertical' && App.quality === 'auto' && App.lowReady) {
      url = 'https://media.corillo.live/live/' + encodeURIComponent(basePath) + '/master.m3u8';
    } else {
      // Auto: 720p en pantallas pequeñas, 1080p en el resto (una sola variante, sin cambios).
      const smallScreen = window.matchMedia('(max-width: 768px)').matches;
      const wantLow = App.mode !== 'vertical' && (App.quality === 'low' || (App.quality === 'auto' && App.lowReady && smallScreen));
      url = 'https://media.corillo.live/live/' + encodeURIComponent(wantLow ? basePath + '_low' : basePath) + '/index.m3u8';
    }
    DOM.hlsTxt.textContent = qualityBadge(0);
    showOverlay('Cargando', 'Iniciando stream…');

    if (useHlsJs) {
      setupHlsJs(url);
    } else if (canNative) {
      setupNativeHLS(url);
    } else if (window.Hls && Hls.isSupported()) {
      setupHlsJs(url);
    } else {
      showOverlay('No compatible', 'Este navegador no puede reproducir HLS. Usa Safari en iOS o un navegador moderno.');
    }
  }

  // ================================
  // Public Profile
  // ================================

  function buildPanel(el, p) {
    if (p.title) {
      const t = document.createElement('div');
      t.className = 'panel-title';
      t.textContent = p.title;
      el.appendChild(t);
    }
    if (p.text) {
      const d = document.createElement('div');
      d.className = 'panel-text';
      d.textContent = p.text;
      el.appendChild(d);
    }
    if (p.url) {
      const lbl = document.createElement('div');
      lbl.className = 'panel-url-lbl';
      lbl.innerHTML = '<i class="fa-solid fa-arrow-up-right-from-square"></i>';
      el.appendChild(lbl);
    }
  }

  function initChannelUI() {
    const s = (window.STREAMERS || []).find(st => st.key === App.channel);
    if (!s) return;
    const initial = (s.name || s.key)[0].toUpperCase();
    const color   = s.color || '#1a3040';
    if (DOM.chAva)    { DOM.chAva.textContent = initial; DOM.chAva.style.background = color; }
    if (DOM.navChAva) { DOM.navChAva.textContent = initial; DOM.navChAva.style.background = color; }
    if (DOM.chName)    DOM.chName.textContent = (s.name || s.key);  // sin forzar mayúsculas: el diseño nuevo usa el nombre tal cual
    if (DOM.navChName) DOM.navChName.textContent = (s.name || s.key).toUpperCase();
    if (DOM.chHostTag && s.host) DOM.chHostTag.style.display = '';
    if (DOM.chSub && s.sub) DOM.chSub.textContent = s.sub;
  }

  function loadProfile() {
    initChannelUI();
    // El perfil viene dentro del HTML (functions/[[path]].js); si no, se pide a la API.
    (window.__PERFIL__ ? Promise.resolve(window.__PERFIL__)
      : fetch('https://api.corillo.live/api/profile/' + App.channel, { signal: AbortSignal.timeout(5000) }).then(r => r.ok ? r.json() : null))
      .then(data => {
        if (!data) return;
        const nombre = data.name || data.display_name;
        if (nombre) {
          if (DOM.chName) DOM.chName.textContent = nombre;
          if (DOM.navChName) DOM.navChName.textContent = nombre.toUpperCase();
          if (App.currentVod && App.vodBadge) showVodBadge(App.currentVod);
        }
        if (data.avatar_url) {
          [DOM.chAva, DOM.navChAva].forEach(el => {
            if (!el) return;
            const img = document.createElement('img');
            img.src = data.avatar_url;
            img.style.cssText = 'width:100%;height:100%;object-fit:cover;border-radius:50%';
            el.textContent = '';
            el.appendChild(img);
          });
        }
        if (data.sub && data.sub.trim() && DOM.chSub) DOM.chSub.textContent = data.sub.trim();
        if (DOM.chStreamTitle) {
          const title = (data.stream_title || '').trim();
          DOM.chStreamTitle.textContent = title;
          DOM.chStreamTitle.style.display = title ? '' : 'none';
          const navTitle = document.getElementById('navStreamTitle');
          if (navTitle) { navTitle.textContent = title; navTitle.style.display = title ? '' : 'none'; }
        }
        if (data.bio && data.bio.trim() && data.bio.trim() !== (data.sub || '').trim() && DOM.chBio) {   // sin repetir la misma línea
          DOM.chBio.textContent = data.bio.trim();
          DOM.chBio.style.display = '';
        }
        if (DOM.chLinks) {
          let html = '';
          if (data.twitch)    html += `<a href="https://twitch.tv/${data.twitch}" target="_blank" rel="noopener" class="ch-link crl-player-link is-twitch twitch"><i class="fa-brands fa-twitch"></i> Twitch</a>`;
          if (data.instagram) html += `<a href="https://instagram.com/${data.instagram}" target="_blank" rel="noopener" class="ch-link crl-player-link"><i class="fa-brands fa-instagram"></i> Instagram</a>`;
          if (data.tiktok)    html += `<a href="https://tiktok.com/@${data.tiktok}" target="_blank" rel="noopener" class="ch-link crl-player-link"><i class="fa-brands fa-tiktok"></i> TikTok</a>`;
          DOM.chLinks.innerHTML = html;
        }
        const panels = Array.isArray(data.panels) ? data.panels.filter(p => p && p.title) : [];
        const trasVideos = document.getElementById('canalEnlaces');
        if (panels.length && trasVideos) {
          const grid = document.createElement('div');
          grid.className = 'panels-grid';
          panels.forEach(p => {
            const card = document.createElement('div');
            card.className = 'panel-card';
            if (p.url) {
              const a = document.createElement('a');
              a.href = p.url; a.target = '_blank'; a.rel = 'noopener'; a.className = 'panel-link';
              buildPanel(a, p); card.appendChild(a);
            } else { buildPanel(card, p); }
            grid.appendChild(card);
          });
          trasVideos.appendChild(grid);
          trasVideos.hidden = false;
        }
      })
      .catch(() => {});
  }

  function loadOthersLive() {
    const sec  = DOM.otherLiveSection;
    const list = DOM.otherLiveList;
    if (!sec || !list) return;
    fetch('https://media.corillo.live/mediamtx-api/v3/paths/list', { signal: AbortSignal.timeout(5000) })
      .then(r => r.ok ? r.json() : null)
      .then(j => {
        if (!j) return;
        const paths   = j.items || [];
        // Una vez por canal, aunque transmita solo en vertical (live/<canal>_v): espectadores.js
        const liveMap = {};
        Object.values(window.corilloEnVivo(paths)).forEach(c => { liveMap[c.key] = c.viewers; });
        const others = (window.STREAMERS || [])
          .filter(s => !s.soon && s.key !== App.channel && liveMap[s.key] !== undefined);
        if (!others.length) { sec.style.display = 'none'; return; }
        sec.style.display = '';
        list.innerHTML = others.map(s => {
          const v = liveMap[s.key] || 0;
          const c = s.color || 'var(--panel)';
          const i = (s.name || s.key)[0].toUpperCase();
          return `<a href="/${s.key}/" class="other-row crl-player-rail-row">
            <div class="other-ava crl-player-rail-avatar" style="background:${c};color:#000">${i}</div>
            <div class="other-info crl-player-rail-meta">
              <div class="other-name crl-player-rail-name">${String(s.name || s.key.toUpperCase()).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))}</div>
              <div class="other-status crl-player-rail-status">En vivo</div>
            </div>
            <div class="other-viewers crl-player-rail-viewers"><i class="fa-solid fa-eye" style="font-size:9px"></i> ${v}</div>
          </a>`;
        }).join('');
      })
      .catch(() => {});
  }

  // ================================
  // Init — runs once, permanent listeners never removed
  // ================================

  function init() {
    // Channel (already set as window.channel before IIFE for chat.js)
    App.channel = window.channel;
    const streamerDef = (window.STREAMERS || []).find(s => s.key === App.channel);
    App.twitchUser = (streamerDef && streamerDef.twitch) ? streamerDef.twitch : App.channel;

    const chUpper  = App.channel.toUpperCase();
    if (DOM.chTag)            DOM.chTag.textContent            = '— ' + chUpper;
    if (DOM.twitchLink)       DOM.twitchLink.href              = 'https://twitch.tv/' + App.twitchUser;
    if (DOM.chatChannelLabel) DOM.chatChannelLabel.textContent = App.twitchUser;

    // Offline thumbnail
    App.offlineThumb = document.createElement('img');
    App.offlineThumb.className = 'offline-thumb';
    App.offlineThumb.onload = () => {
      App.thumbReady = true;
      if (DOM.overlay.classList.contains('show')) App.offlineThumb.classList.add('visible');
    };
    App.offlineThumb.src = 'https://media.corillo.live/assets/thumbs/' + App.channel + '.jpg';
    // Fondo difuminado del vertical en la computadora: su miniatura 9:16 (la hace corillo-thumbs cada minuto)
    DOM.playerWrap.style.setProperty('--fondo-vertical', "url('https://media.corillo.live/assets/thumbs/" + App.channel + "_v.jpg')");
    DOM.playerWrap.insertBefore(App.offlineThumb, DOM.playerWrap.firstChild);

    // Kick banner
    const kickBanner = document.createElement('div');
    kickBanner.id = 'kickBanner';
    kickBanner.style.cssText = [
      'display:none','position:absolute','bottom:56px','left:50%','transform:translateX(-50%)',
      'background:rgba(180,30,30,.92)','color:#fff','padding:10px 18px','border-radius:8px',
      'font-size:.82rem','text-align:center','z-index:50','max-width:92%','cursor:pointer',
      'box-shadow:0 2px 12px rgba(0,0,0,.5)','line-height:1.4',
    ].join(';');
    kickBanner.addEventListener('click', () => { kickBanner.style.display = 'none'; });
    DOM.playerWrap.appendChild(kickBanner);

    // Orientación: ?mode=vertical|horizontal es la que se escogió (enlace compartido o botón); si no, automática.
    const modeParam = (new URLSearchParams(location.search).get('mode') || '').trim();
    App.modeUser = (modeParam === 'vertical' || modeParam === 'horizontal') ? modeParam : null;
    construirOrientUI();
    aplicarOrient('horizontal');   // hasta saber qué hay en vivo (startPlayer)

    // Theme
    setTheme(localStorage.getItem('corillo_theme') || 'original');


    // Control de calidad: la pastilla "AUTO 720p" rota AUTO → 1080p → 720p → AUTO.
    // (La página no tiene botones #ctrlQuality/#ctrlQualityLow; si algún día los tiene, siguen funcionando.)
    const pill   = DOM.hlsTxt.closest('.pill') || DOM.hlsTxt.parentElement;
    const QUALITY_CYCLE = { auto: 'high', high: 'low', low: 'auto' };
    const qualityTitle = () => 'Calidad: ' + ({ auto: 'automática (según tu conexión)', high: '1080p fija', low: '720p fija' })[App.quality] + ' — clic para cambiar';
    pill.style.cursor = 'pointer';
    pill.title = qualityTitle();
    pill.addEventListener('click', (e) => {
      if (e.target.closest('#ctrlRtc')) return;
      setQuality(QUALITY_CYCLE[App.quality] || 'auto');
      pill.title = qualityTitle();
    });

    // WebRTC toggle button
    const rtcBtn = document.createElement('button');
    rtcBtn.id = 'ctrlRtc';
    rtcBtn.className = 'ctrl-btn';
    rtcBtn.title = 'Activar WebRTC (latencia baja ~200ms)';
    rtcBtn.innerHTML = '<i class="fa-solid fa-bolt"></i>';
    rtcBtn.style.cssText = 'opacity:.4;font-size:.8rem';
    pill.after(rtcBtn);
    rtcBtn.addEventListener('click', toggleWebRTC);

    // Chat toggle: gestionado por chat.js (showChat/hideChat) para evitar
    // doble handler. No duplicar aquí.

    // Volume from storage
    const savedVol = parseFloat(localStorage.getItem('corillo_volume'));
    if (!isNaN(savedVol)) { DOM.video.volume = savedVol; App.volume = savedVol; }
    DOM.ctrlVol.value = DOM.video.volume;
    syncVolume();

    // ── Permanent event listeners — never removed ──────────────────

    // Mode / theme
    DOM.btnH.addEventListener('click', () => setMode('horizontal'));
    DOM.btnV.addEventListener('click', () => setMode('vertical'));
    // El celular que se acuesta o se para: si la orientación es automática, se ajusta sola.
    window.matchMedia('(orientation: portrait) and (max-width: 960px)').addEventListener?.('change', () => {
      if (!App.modeUser && App.hasH && App.hasV && elegirOrient() !== App.mode) { aplicarOrient(elegirOrient()); App.retries = 0; startPlayer(); }
    });
    DOM.btnThemeOg.addEventListener('click', () => setTheme('original'));
    DOM.btnThemeTm.addEventListener('click', () => setTheme('terminal'));
    DOM.btnThemeTw.addEventListener('click', () => setTheme('twitch'));

    // Overlay retry — HD or 720p
    DOM.ovRetry.addEventListener('click',    () => { App.retries = 0; setQuality('auto'); });
    DOM.ovRetryLow?.addEventListener('click', () => { App.retries = 0; setQuality('low');  });

    // Unmute button
    DOM.unmuteBtn.addEventListener('click', () => {
      DOM.video.muted = false;
      DOM.video.volume = App.volume || 1;
      if (DOM.video.paused) DOM.video.play().catch(() => {});
      localStorage.setItem('corillo_muted', 'false');
      hideUnmuteBanner();
    });

    // Video lifecycle
    DOM.video.addEventListener('waiting', () => setLive(false));
    DOM.video.addEventListener('playing', () => {
      if (App.inVodMode) {
        hideOverlay();
        if (App.currentVod) showVodBadge(App.currentVod);
        return;
      }
      setState('playing');
      document.body.classList.remove('canal-offline', 'canal-sin-video');
      if (window.__canalEnVivo) window.__canalEnVivo();
      setLive(true); hideOverlay(); startStatsPolling(); showUnmuteBanner(); checkKickBanner(); requestWakeLock();
    });
    DOM.video.addEventListener('pause',   releaseWakeLock);
    DOM.video.addEventListener('ended',   releaseWakeLock);
    DOM.video.addEventListener('volumechange', () => {
      syncVolume();
      localStorage.setItem('corillo_volume', App.volume);
      localStorage.setItem('corillo_muted', App.muted ? 'true' : 'false');
      if (!App.muted) hideUnmuteBanner();
    });
    DOM.video.addEventListener('play',  () => { DOM.ctrlPlay.querySelector('i').className = 'fa-solid fa-pause'; });
    DOM.video.addEventListener('pause', () => { DOM.ctrlPlay.querySelector('i').className = 'fa-solid fa-play';  });

    // Controls bar
    DOM.playerWrap.addEventListener('mousemove', showControls);
    DOM.playerWrap.addEventListener('mouseleave', () => { clearTimeout(App.ctrlTimer); DOM.ctrlBar.classList.remove('visible'); });
    DOM.playerWrap.addEventListener('touchstart', showControls, { passive: true });

    // Control buttons
    DOM.ctrlPlay.addEventListener('click', () => { if (DOM.video.paused) DOM.video.play().catch(() => {}); else DOM.video.pause(); });
    DOM.ctrlMute.addEventListener('click', () => { DOM.video.muted = !DOM.video.muted; if (!DOM.video.muted && DOM.video.volume === 0) DOM.video.volume = 1; });
    DOM.ctrlQuality?.addEventListener('click', () => toggleQuality('high'));
    DOM.ctrlQualityLow?.addEventListener('click', () => toggleQuality('low'));
    DOM.ctrlVol.addEventListener('input',  () => { DOM.video.volume = +DOM.ctrlVol.value; DOM.video.muted = DOM.video.volume === 0; });

    // Fullscreen
    DOM.ctrlFs.addEventListener('click', () => {
      if (isFullscreen()) { (document.exitFullscreen || document.webkitExitFullscreen).call(document).catch(() => {}); }
      else {
        const v = DOM.video;
        if      (v.requestFullscreen)      v.requestFullscreen().catch(() => {});
        else if (v.webkitRequestFullscreen) v.webkitRequestFullscreen();
        else if (v.webkitEnterFullscreen)   v.webkitEnterFullscreen();
      }
    });
    document.addEventListener('fullscreenchange',        updateFsIcon);
    document.addEventListener('webkitfullscreenchange',  updateFsIcon);
    DOM.video.addEventListener('webkitbeginfullscreen', () => { DOM.ctrlFs.querySelector('i').className = 'fa-solid fa-compress'; });
    DOM.video.addEventListener('webkitendfullscreen',   () => { DOM.ctrlFs.querySelector('i').className = 'fa-solid fa-expand';   });

    // Visibility / wake lock
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) releaseWakeLock();
      else if (!DOM.video.paused) requestWakeLock();
    });

    // Dark/Light theme
    if (DOM.themeBtn) {
      DOM.themeBtn.addEventListener('click', () => {
        const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        localStorage.setItem('corillo-theme', next);
      });
    }
    const savedGlobalTheme = localStorage.getItem('corillo-theme') || 'dark';
    document.documentElement.setAttribute('data-theme', savedGlobalTheme);

    // Dropdown menu
    const dropBtn   = document.getElementById('dropBtn');
    const dropPanel = document.getElementById('dropPanel');
    const dropBdrop = document.getElementById('dropBackdrop');
    function openDrop()  { if (dropPanel) dropPanel.classList.add('open');  if (dropBdrop) dropBdrop.classList.add('show'); }
    function closeDrop() { if (dropPanel) dropPanel.classList.remove('open'); if (dropBdrop) dropBdrop.classList.remove('show'); }
    if (dropBtn)  dropBtn.addEventListener('click', e => { e.stopPropagation(); dropPanel.classList.contains('open') ? closeDrop() : openDrop(); });
    if (dropBdrop) dropBdrop.addEventListener('click', closeDrop);
    document.addEventListener('click', e => {
      if (dropPanel && dropPanel.classList.contains('open') && !dropPanel.contains(e.target) && e.target !== dropBtn) closeDrop();
    });
    if (dropPanel) dropPanel.addEventListener('click', e => {
      if (e.target.closest('.drop-btn, .drop-item') && !e.target.closest('#twitchLink, [href]')) closeDrop();
    });

    // Share
    const shareBtn = document.getElementById('shareBtn');
    if (shareBtn) {
      shareBtn.addEventListener('click', async () => {
        const s = (window.STREAMERS || []).find(x => x.key === App.channel);
        const name = s?.name || App.channel.toUpperCase();
        const url = `https://corillo.live/${App.channel}/`;
        try {
          if (navigator.share) {
            await navigator.share({ title: `${name} en vivo — CORILLO`, url });
          } else {
            await navigator.clipboard.writeText(url);
            shareBtn.innerHTML = '<i class="fa-solid fa-check"></i> ¡Copiado!';
            setTimeout(() => { shareBtn.innerHTML = '<i class="fa-solid fa-share-nodes"></i> Compartir'; }, 2000);
          }
        } catch(e) {}
      });
    }

    // Clip
    const clipBtn = document.getElementById('clipBtn');
    if (clipBtn) {
      clipBtn.addEventListener('click', async () => {
        const orig = clipBtn.innerHTML;
        clipBtn.disabled = true;
        clipBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Generando…';
        try {
          const r = await fetch(`https://api.corillo.live/api/clip/${App.channel}`, { signal: AbortSignal.timeout(30000) });
          if (!r.ok) throw new Error(r.status);
          const blob = await r.blob();
          const a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = `clip_${App.channel}.mp4`;
          a.click();
          URL.revokeObjectURL(a.href);
          clipBtn.innerHTML = '<i class="fa-solid fa-check"></i> Guardado';
          setTimeout(() => { clipBtn.innerHTML = orig; clipBtn.disabled = false; }, 2000);
        } catch(e) {
          clipBtn.innerHTML = '<i class="fa-solid fa-xmark"></i> Sin grabación';
          setTimeout(() => { clipBtn.innerHTML = orig; clipBtn.disabled = false; }, 2500);
        }
      });
    }

    // Profile + others live + start
    loadProfile();
    loadOthersLive();
    if (App.othersTimer) clearInterval(App.othersTimer);
    App.othersTimer = setInterval(loadOthersLive, 15000);

    // Pause othersTimer when tab is hidden, resume (with immediate fetch) when visible
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) {
        if (App.othersTimer) { clearInterval(App.othersTimer); App.othersTimer = null; }
      } else {
        loadOthersLive();
        if (!App.othersTimer) App.othersTimer = setInterval(loadOthersLive, 15000);
      }
    });

    // Reconectar cuando el teléfono recupera señal de red
    window.addEventListener('online', () => {
      if (DOM.video.paused || DOM.overlay.classList.contains('show')) {
        App.retries = 0;
        cleanup();
        startPlayer();
      }
    });

    // Reconectar si el stream murió mientras la pantalla estaba apagada
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && (DOM.video.paused || DOM.overlay.classList.contains('show'))) {
        if (!App.inVodMode) {
          App.retries = 0;
          cleanup();
          startPlayer();
        }
      }
    });

    // Sync quality buttons to initial state (auto por defecto, o preferencia guardada)
    syncQualityButtons();

    startPlayer();
  }

  // Run
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

})();



