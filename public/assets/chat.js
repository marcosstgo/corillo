/* ── CHAT SHARED JS — loaded by all individual channel pages ── */
/* Requires: player.js loaded first (provides `channel` global) */

// ── CHAT VISIBILITY ──
// Desktop: visible por defecto (columna lateral, como Kick).
// Móvil (≤960px): cerrado por defecto — el chat es un panel deslizable
// que se abre con el botón 💬; así no tapa el contenido al entrar.
const _chatIsMobile = window.matchMedia('(max-width:960px)').matches;
const _chatSaved = localStorage.getItem('corillo_chat');
let chatVisible = _chatSaved !== null ? _chatSaved !== 'hidden' : !_chatIsMobile;

// Bloquea el scroll del fondo mientras el bottom sheet está abierto (solo móvil).
// Evita que iOS arrastre la página hasta abajo al enfocar el input del chat.
let _chatScrollY = 0;
function lockBodyScroll() {
  if (!window.matchMedia('(max-width:960px)').matches) return;
  _chatScrollY = window.scrollY || window.pageYOffset || 0;
  document.body.style.position = 'fixed';
  document.body.style.top = `-${_chatScrollY}px`;
  document.body.style.left = '0';
  document.body.style.right = '0';
  document.body.style.width = '100%';
}
function unlockBodyScroll() {
  if (document.body.style.position !== 'fixed') return;
  document.body.style.position = '';
  document.body.style.top = '';
  document.body.style.left = '';
  document.body.style.right = '';
  document.body.style.width = '';
  window.scrollTo(0, _chatScrollY);
}

// Saca el panel del flujo (display:none) cuando está cerrado en móvil, para que
// el bottom sheet fuera de pantalla no genere scroll fantasma / zona negra en iOS.
const _chatPanel = document.getElementById('chatCol') || document.querySelector('.crl-chat-panel');
let _chatHideTimer = null;
// Al cambiar entre móvil y escritorio (redimensionando la ventana) el display en línea que puso el modo
// móvil no debe quedarse pegado: en escritorio el panel lo maneja solo el CSS (columna lateral).
function chatSyncLayout() {
  if (!_chatPanel) return;
  if (window.matchMedia('(max-width:960px)').matches) {
    clearTimeout(_chatHideTimer);
    _chatPanel.style.display = chatVisible ? 'flex' : 'none';
  } else {
    clearTimeout(_chatHideTimer);
    _chatPanel.style.display = '';
    unlockBodyScroll();
  }
}
window.matchMedia('(max-width:960px)').addEventListener('change', chatSyncLayout);

function chatPanelShow() {
  if (_chatPanel && !window.matchMedia('(max-width:960px)').matches) { _chatPanel.style.display = ''; return; }
  if (!_chatPanel || !window.matchMedia('(max-width:960px)').matches) return;
  clearTimeout(_chatHideTimer);
  _chatPanel.style.display = 'flex';
  void _chatPanel.offsetHeight; // reflow para que la animación de entrada corra
}
function chatPanelHideAfterAnim() {
  if (!_chatPanel || !window.matchMedia('(max-width:960px)').matches) return;
  clearTimeout(_chatHideTimer);
  _chatHideTimer = setTimeout(() => { if (!chatVisible) _chatPanel.style.display = 'none'; }, 360);
}

// Al abrir el panel: bajar a lo último (los mensajes que llegan con el panel cerrado no mueven el scroll)
function chatScrollBottom() {
  const box = $('#chatMsgs'); if (box) box.scrollTop = box.scrollHeight;
  if ($('#chatJump')) $('#chatJump').hidden = true;
}
function chatPlaceholder(text) {
  const box = $('#chatMsgs'); if (!box || box.querySelector('.chat-msg')) return;
  let ph = box.querySelector('.chat-empty');
  if (!ph) { ph = document.createElement('div'); ph.className = 'chat-empty'; box.appendChild(ph); }
  ph.textContent = text;
}
// Si la conexión se cayó mientras el panel estaba cerrado (o el navegador dormía la pestaña), reconecta ya
// en vez de esperar el backoff (hasta 30 s) — era lo que dejaba el chat vacío al reabrirlo.
function chatEnsureConnected() {
  if (!ws || ws.readyState > 1) { _wsRetries = 0; clearTimeout(wsTimer); connectWs(); chatPlaceholder('Conectando con el chat…'); }
}

function showChat() {
  chatVisible = true;
  localStorage.setItem('corillo_chat', 'visible');
  chatPanelShow();
  $('#content').classList.remove('chat-hidden');
  document.body.classList.remove('chat-is-hidden');
  if ($('#railBadge')) $('#railBadge').classList.remove('show');
  if ($('#chatToggleBtn')) $('#chatToggleBtn').classList.add('active');
  lockBodyScroll();
  chatScrollBottom(); requestAnimationFrame(chatScrollBottom); setTimeout(chatScrollBottom, 380);
  chatEnsureConnected();
}

function hideChat() {
  chatVisible = false;
  localStorage.setItem('corillo_chat', 'hidden');
  $('#content').classList.add('chat-hidden');
  document.body.classList.add('chat-is-hidden');
  if ($('#chatToggleBtn')) $('#chatToggleBtn').classList.remove('active');
  unlockBodyScroll();
  chatPanelHideAfterAnim();
}

if (!chatVisible) {
  $('#content').classList.add('chat-hidden');
  document.body.classList.add('chat-is-hidden');
  // Arranca fuera del flujo en móvil (evita scroll fantasma desde el inicio)
  if (_chatPanel && _chatIsMobile) _chatPanel.style.display = 'none';
} else {
  if ($('#chatToggleBtn')) $('#chatToggleBtn').classList.add('active');
}

// En la computadora el chat arranca recogido y se abre al salir en vivo, si la persona no lo tiene apagado.
// No se guarda como preferencia; en el celular sigue siendo la hoja de abajo de siempre.
const _chatQuiereVerse = chatVisible && !_chatIsMobile;
if (_chatQuiereVerse) {
  chatVisible = false;
  $('#content').classList.add('chat-hidden');
  document.body.classList.add('chat-is-hidden');
  if ($('#chatToggleBtn')) $('#chatToggleBtn').classList.remove('active');
}
window.__canalEnVivo = () => {
  if (_chatQuiereVerse && !chatVisible && localStorage.getItem('corillo_chat') !== 'hidden') showChat();
};

if ($('#chatToggleBtn')) $('#chatToggleBtn').addEventListener('click', () => chatVisible ? hideChat() : showChat());
if ($('#chatCloseBtn'))  $('#chatCloseBtn').addEventListener('click', hideChat);
if ($('#chatRailBtn'))   $('#chatRailBtn').addEventListener('click', () => chatVisible ? hideChat() : showChat());
// Cerrar el bottom sheet de móvil al tocar fuera (backdrop)
if ($('#chatBackdrop'))  $('#chatBackdrop').addEventListener('click', hideChat);

// ── WEBSOCKET CHAT ──
const WS_BASE = location.protocol === 'https:' ? 'wss:' : 'ws:';
const _savedUser = localStorage.getItem('corillo_username') || '';
const WS_URL  = `wss://api.corillo.live/chat-api/ws/${channel}${_savedUser ? '?user=' + encodeURIComponent(_savedUser) : ''}`;

let ws = null, wsTimer = null, _wsRetries = 0, _lastMsgTs = 0;

// Sesión de corillo.live (la guarda el SDK de PocketBase en localStorage): si hay, el chat entra verificado con el
// nombre de la cuenta. El token va en un mensaje del WebSocket, nunca en la URL.
function chatSesionToken() {
  try {
    const a = JSON.parse(localStorage.getItem('pocketbase_auth') || 'null');
    if (!a || typeof a.token !== 'string' || !a.token) return '';
    const exp = JSON.parse(atob(a.token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp;
    return exp && exp * 1000 > Date.now() ? a.token : '';
  } catch { return ''; }
}
const CHAT_BADGES = { streamer: 'Streamer', verificado: 'Cuenta verificada' };

function escHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

function userColor(name) {
  const palette = ['#e8c84a','#4ade80','#60a5fa','#f472b6','#fb923c','#a78bfa','#34d399','#f87171','#38bdf8','#facc15'];
  let h = 0;
  for (let i = 0; i < name.length; i++) h = name.charCodeAt(i) + ((h << 5) - h);
  return palette[Math.abs(h) % palette.length];
}

function addChatMsg(msg) {
  if (msg.ts) {
    if (msg.ts <= _lastMsgTs) return;
    _lastMsgTs = msg.ts;
  }
  const box = $('#chatMsgs');
  const ph = box.querySelector('.chat-empty'); if (ph) ph.remove();
  // panel cerrado (display:none → altura 0): cuenta como "al fondo" para que al abrir quede en lo último
  const atBottom = box.clientHeight === 0 || box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  const el = document.createElement('div');
  if (msg.type === 'system') {
    el.className = 'chat-msg is-system';
    el.textContent = msg.text;
  } else {
    const color = msg.bot ? '#5a7bff' : userColor(msg.user);
    el.className = 'chat-msg' + (msg.bot ? ' is-bot' : '');
    // Insignia que pone el servidor: «streamer» (dueño del canal) o cuenta verificada. Los anónimos no llevan.
    const badge = !msg.bot && CHAT_BADGES[msg.badge]
      ? (msg.badge === 'streamer'
          ? `<span class="msg-badge is-streamer" title="${CHAT_BADGES.streamer}">streamer</span> `
          : `<span class="msg-badge is-verified" title="${CHAT_BADGES.verificado}" aria-label="${CHAT_BADGES.verificado}">✓</span> `)
      : '';
    el.innerHTML = `${badge}<span class="msg-user" style="color:${color}">${escHtml(msg.user)}:</span> <span class="msg-text">${escHtml(msg.text)}</span>${msg.bot ? '<button class="reply-btn" tabindex="-1">↩ responder</button>' : ''}`;
  }
  box.appendChild(el);
  if (atBottom) box.scrollTop = box.scrollHeight;
  else if ($('#chatJump')) $('#chatJump').hidden = false;   // leyendo arriba: avisa que hay mensajes nuevos
  // Show badge on rail if chat is hidden and it's a real message
  if (!chatVisible && msg.type !== 'system') {
    if ($('#railBadge')) $('#railBadge').classList.add('show');
  }
}

// Event delegation for reply buttons — one listener instead of one per message
$('#chatMsgs').addEventListener('click', e => {
  const btn = e.target.closest('.reply-btn');
  if (!btn) return;
  const input = $('#chatInput');
  input.value = '@bot ';
  input.focus();
  input.selectionStart = input.selectionEnd = input.value.length;
});

function connectWs() {
  if (ws && ws.readyState < 2) return;
  ws = new WebSocket(WS_URL);
  ws.onopen = () => {
    clearTimeout(wsTimer); _wsRetries = 0;
    const tok = chatSesionToken();
    if (tok) ws.send(JSON.stringify({ type: 'auth', token: tok }));
  };
  ws.onmessage = ({ data }) => {
    try {
      const msg = JSON.parse(data);
      if (!msg || typeof msg !== 'object') return;
      if (msg.type === 'auth') return;   // sesión vencida o inválida: se sigue como anónimo
      if (msg.type === 'welcome') {
        if (typeof msg.user === 'string') {
          // El nombre de la cuenta no se guarda como nombre de anónimo (si no, al cerrar sesión lo pediría y el
          // servidor tendría que cambiarlo).
          if (!msg.badge) localStorage.setItem('corillo_username', msg.user);
          if ($('#chatYou')) {
            $('#chatYou').textContent = msg.user + (msg.badge ? ' ✓' : '');
            $('#chatYou').title = msg.badge === 'streamer' ? 'Tu canal: sales como streamer' : msg.badge ? 'Cuenta verificada' : '';
          }
        }
        setTimeout(() => chatPlaceholder('Todavía no hay mensajes. ¡Rompe el hielo!'), 1500);
        return;
      }
      if (msg.type !== 'system' && (typeof msg.user !== 'string' || typeof msg.text !== 'string')) return;
      if (msg.type === 'system' && typeof msg.text !== 'string') return;
      addChatMsg(msg);
    } catch {}
  };
  ws.onclose = () => {
    // Backoff exponencial: 3s → 4.5s → 6.75s → … → 30s máx
    // Evita tormenta de reconexiones si el servidor cae y vuelve
    const delay = Math.min(30000, 3000 * Math.pow(1.5, _wsRetries));
    _wsRetries++;
    wsTimer = setTimeout(connectWs, delay);
  };
  ws.onerror = () => ws.close();
}

function sendMsg() {
  const input = $('#chatInput');
  const text = input.value.trim();
  if (!text) return;
  if (!ws || ws.readyState !== 1) {
    input.classList.add('input-error');
    setTimeout(() => input.classList.remove('input-error'), 600);
    return;
  }
  ws.send(JSON.stringify({ text }));
  input.value = '';
}

$('#chatSend').addEventListener('click', sendMsg);
$('#chatInput').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMsg(); }
});

// On mobile: scroll the input row into view after the virtual keyboard opens
$('#chatInput').addEventListener('focus', function() {
  setTimeout(() => this.closest('.chat-input-wrap').scrollIntoView({ behavior: 'smooth', block: 'end' }), 350);
});

// "Ir al último mensaje": aparece si estás leyendo arriba y llegan mensajes nuevos
if ($('#chatJump')) $('#chatJump').addEventListener('click', chatScrollBottom);
$('#chatMsgs').addEventListener('scroll', () => {
  const box = $('#chatMsgs');
  if ($('#chatJump') && box.scrollHeight - box.scrollTop - box.clientHeight < 60) $('#chatJump').hidden = true;
}, { passive: true });
document.addEventListener('visibilitychange', () => { if (!document.hidden) chatEnsureConnected(); });
window.addEventListener('online', chatEnsureConnected);

connectWs();
chatPlaceholder('Conectando con el chat…');
