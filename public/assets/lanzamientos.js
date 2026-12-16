/* /lanzamientos/: filtros por plataforma, «Solo los grandes» y cuenta regresiva (15-dic-2026). */
(() => {
  const raiz = document.querySelector('.lz'); if (!raiz) return;
  const botones = [...raiz.querySelectorAll('.lz-f')], grandes = raiz.querySelector('#lzGrandes');
  const guardado = JSON.parse(localStorage.getItem('corillo-lz') || '{}');
  let plat = guardado.plat || '';
  if (typeof guardado.grandes === 'boolean') grandes.checked = guardado.grandes;
  function aplicar() {
    botones.forEach(b => b.classList.toggle('on', b.dataset.plat === plat));
    for (const g of raiz.querySelectorAll('.lz-grupo')) {
      let n = 0;
      for (const c of g.querySelectorAll('.lz-c')) {
        const ve = (!plat || c.dataset.plat.split(' ').includes(plat)) && (!grandes.checked || c.dataset.grande === '1');
        c.hidden = !ve; if (ve) n++;
      }
      g.querySelector('[data-n]').textContent = n ? `${n} ${n === 1 ? 'juego' : 'juegos'}` : '';
      g.querySelector('.lz-vacio').hidden = n > 0;
      g.hidden = n === 0 && g.id !== 'hoy';
    }
    for (const a of raiz.querySelectorAll('.lz-saltos a')) a.hidden = document.getElementById(a.hash.slice(1))?.hidden;
    localStorage.setItem('corillo-lz', JSON.stringify({ plat, grandes: grandes.checked }));
  }
  botones.forEach(b => b.addEventListener('click', () => { plat = b.dataset.plat; aplicar(); }));
  // Si se llega desde la portada a un juego que el filtro guardado esconde, se enseña todo para que se vea.
  const meta = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (meta && meta.classList.contains('lz-c')) {
    const ve = (!plat || meta.dataset.plat.split(' ').includes(plat)) && (!grandes.checked || meta.dataset.grande === '1');
    if (!ve) { plat = ''; grandes.checked = meta.dataset.grande === '1' ? grandes.checked : false; }
    requestAnimationFrame(() => meta.scrollIntoView({ block: 'center' }));
  }
  grandes.addEventListener('change', aplicar);
  aplicar();
  // Cuenta regresiva hasta la medianoche de Puerto Rico (UTC-4) del día de salida.
  const cuentas = raiz.querySelectorAll('[data-cuenta]');
  function contar() {
    const ahora = Date.now();
    for (const el of cuentas) {
      const fin = Date.parse(el.dataset.cuenta + 'T00:00:00-04:00'), falta = fin - ahora;
      if (falta <= 0) { el.textContent = ahora - fin < 86400000 ? 'Sale hoy' : ''; continue; }
      const h = Math.floor(falta / 3600000), m = Math.floor(falta / 60000) % 60;
      el.textContent = `Sale en ${h} h ${String(m).padStart(2, '0')} min`;
    }
  }
  if (cuentas.length) { contar(); setInterval(contar, 30000); }
})();
