/* Cuántas PERSONAS están viendo un canal (31-oct-2026).
   mediamtx cuenta como "readers" también a sus procesos internos: el ffmpeg que hace la variante 720p (_low) lee el
   canal por RTSP, y el de WebRTC (_rtc) también. Eso inflaba el contador en +1. Y quien ve la variante 720p o por
   WebRTC queda en live/<canal>_low o live/<canal>_rtc, que no se sumaban.
   Aquí: solo sesiones de gente (HLS y WebRTC), sumando live/<canal>, _low, _rtc y el vertical (_v y _v_rtc).
   Uso: corilloEspectadores(itemsDeMediamtx, 'katatonia') */
window.corilloEspectadores = function (paths, key) {
  var gente = function (r) { return r && (r.type === 'hlsSession' || r.type === 'webRTCSession'); };
  var n = 0;
  ['', '_low', '_rtc', '_v', '_v_rtc'].forEach(function (sufijo) {
    var p = (paths || []).find(function (x) { return x.name === 'live/' + key + sufijo; });
    if (p) n += (p.readers || []).filter(gente).length;
  });
  return n;
};

/* Quién está en vivo, UNA vez por canal (19-dic-2026).
   live/<canal> es el horizontal y live/<canal>_v el vertical (9:16) del MISMO canal; _low y _rtc son copias internas.
   corilloEnVivo(itemsDeMediamtx) → { katatonia: { key, horizontal, vertical, soloVertical, viewers, readyTime } }
   Un canal que solo transmite en vertical sale igual, con soloVertical: true. */
window.corilloEnVivo = function (paths) {
  var out = {};
  (paths || []).forEach(function (p) {
    var m = p && p.ready && /^live\/([a-z0-9_-]+)$/.exec(p.name || '');
    if (!m || /_(low|rtc)$/.test(m[1])) return;
    var vertical = /_v$/.test(m[1]);
    var key = vertical ? m[1].slice(0, -2) : m[1];
    var c = out[key] || (out[key] = { key: key, horizontal: false, vertical: false, readyTime: null });
    c[vertical ? 'vertical' : 'horizontal'] = true;
    if (p.readyTime && (!c.readyTime || p.readyTime < c.readyTime)) c.readyTime = p.readyTime;
  });
  Object.keys(out).forEach(function (k) {
    out[k].soloVertical = out[k].vertical && !out[k].horizontal;
    out[k].viewers = window.corilloEspectadores(paths, k);
  });
  return out;
};
