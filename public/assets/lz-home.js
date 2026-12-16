/* Portada, «Lo que viene» (16-dic-2026): esconde lo que ya salió (por si la página es de ayer), pone «Hoy / Mañana / en N días»
   y la cuenta regresiva del más cercano. Las fechas son días de Puerto Rico (UTC-4, sin horario de verano). */
(() => {
  const via = document.querySelector('.lzh-via'); if (!via) return;
  const hoyPR = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Puerto_Rico' }).format(new Date());
  const dias = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86400000);
  const cuenta = document.querySelector('[data-lzh-cuenta]');
  function poner() {
    const hoy = hoyPR();
    let primero = null;
    for (const li of via.querySelectorAll('.lzh-dia')) {
      const f = li.dataset.fecha, n = dias(hoy, f);
      li.hidden = n < 0;
      if (n < 0) { const h = li.previousElementSibling; if (h?.classList.contains('lzh-hueco')) h.hidden = true; continue; }
      if (!primero) { primero = li; const h = li.previousElementSibling; if (h?.classList.contains('lzh-hueco')) h.hidden = true; }
      li.classList.toggle('is-primero', li === primero);
      const rel = li.querySelector('[data-rel]');
      rel.textContent = n === 0 ? 'Hoy' : n === 1 ? 'Mañana' : n < 7 ? `en ${n} días` : rel.dataset.sem || rel.textContent;
      rel.classList.toggle('is-pronto', n < 7);
    }
    if (!primero) { via.closest('section').hidden = true; return; }
    const fin = Date.parse(primero.dataset.fecha + 'T00:00:00-04:00'), falta = fin - Date.now();
    const nombre = primero.querySelector('strong')?.textContent || '';
    if (falta <= 0) cuenta.textContent = `Sale hoy: ${nombre}`;
    else if (falta < 86400000 * 2) {
      const h = Math.floor(falta / 3600000), m = Math.floor(falta / 60000) % 60;
      cuenta.textContent = `${nombre} sale en ${h} h ${String(m).padStart(2, '0')} min`;
    } else cuenta.textContent = `${nombre} sale en ${Math.ceil(falta / 86400000)} días`;
  }
  for (const r of via.querySelectorAll('[data-rel]')) r.dataset.sem = r.textContent;
  poner(); setInterval(poner, 30000);
})();
