/* Formato de los videos (VODs) en la lista /vods/ y en la página de cada video /vods/v/ (27-dic-2026, Etapa 1).
   Un solo lugar para que el título de respaldo y la fecha salgan iguales en las dos páginas.
   PocketBase guarda la fecha como «2026-12-27 06:40:44.000Z»: Safari no la entiende con el espacio, por eso fechaVod(). */

const TZ = 'America/Puerto_Rico';

export const fechaVod = (d: string) => new Date(String(d || '').replace(' ', 'T'));

/** Partes de la fecha en la hora de Puerto Rico. */
function partes(dt: Date) {
  const p: Record<string, string> = {};
  for (const x of new Intl.DateTimeFormat('es-PR', { timeZone: TZ, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: '2-digit', hourCycle: 'h23', weekday: 'short' }).formatToParts(dt)) p[x.type] = x.value;
  return { y: +p.year, m: +p.month, d: +p.day, h: +p.hour, min: p.minute, sem: (p.weekday || '').replace('.', '') };
}

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

/** «Transmisión de Katatonia del 27 de diciembre» — cuando el streamer no le puso título. */
export function tituloVod(vod: { title?: string; date: string }, canal: string): string {
  const t = (vod.title || '').trim();
  if (t) return t;
  const p = partes(fechaVod(vod.date));
  const año = p.y !== partes(new Date()).y ? ` de ${p.y}` : '';
  return `Transmisión de ${canal} del ${p.d} de ${MESES[p.m - 1]}${año}`;
}

/** «52 min», «1 h 24 min», «45 s». */
export function duracionVod(s: number): string {
  if (!s) return '';
  if (s < 60) return `${Math.round(s)} s`;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} h${m ? ` ${m} min` : ''}` : `${m} min`;
}

/** «2:40 AM» en la hora de Puerto Rico. */
export function horaVod(dt: Date): string {
  const p = partes(dt);
  return `${p.h % 12 || 12}:${p.min} ${p.h < 12 ? 'AM' : 'PM'}`;
}

/** «hace 20 h · 2:40 AM · 52 min» (últimas 24 h) o «sáb 27 dic · 2:40 AM · 52 min»: los títulos repetidos se distinguen. */
export function cuandoVod(vod: { date: string; duration?: number }): string {
  const dt = fechaVod(vod.date);
  const min = Math.floor((Date.now() - dt.getTime()) / 60000);
  const p = partes(dt);
  let dia: string;
  if (min >= 0 && min < 60) dia = min < 2 ? 'hace un momento' : `hace ${min} min`;
  else if (min >= 0 && min < 24 * 60) dia = `hace ${Math.floor(min / 60)} h`;
  else dia = `${p.sem} ${p.d} ${MESES[p.m - 1].slice(0, 3)}${p.y !== partes(new Date()).y ? ` ${p.y}` : ''}`;
  return [dia, horaVod(dt), duracionVod(vod.duration || 0)].filter(Boolean).join(' · ');
}

/** Grupo del archivo: «Esta semana» (desde el lunes), «Este mes», y después el nombre del mes. */
export function periodoVod(d: string, ahora = new Date()): string {
  const dt = fechaVod(d), p = partes(dt), h = partes(ahora);
  const diaN = (x: { y: number; m: number; d: number }) => Date.UTC(x.y, x.m - 1, x.d) / 864e5;
  const lunes = diaN(h) - ((new Date(Date.UTC(h.y, h.m - 1, h.d)).getUTCDay() + 6) % 7);
  if (diaN(p) >= lunes) return 'Esta semana';
  if (p.y === h.y && p.m === h.m) return 'Este mes';
  const mes = MESES[p.m - 1][0].toUpperCase() + MESES[p.m - 1].slice(1);
  return p.y === h.y ? mes : `${mes} de ${p.y}`;
}
