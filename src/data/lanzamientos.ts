/* Lanzamientos de juegos (15-dic-2026). Lo escribe scripts/update-lanzamientos.py desde Wikipedia y Steam. */
import datos from './lanzamientos.json';

export interface Lanzamiento {
  titulo: string; slug: string; fecha: string; plataformas: string[]; tipo: string; generos: string[];
  estudio: string; editora: string; grande: boolean; region: string; appid?: number; imagen?: string; igdb?: string;
}
export interface Grupo { clave: string; titulo: string; sub?: string; juegos: Lanzamiento[]; }

export const actualizado: string = datos.actualizado;
export const juegos = datos.juegos as Lanzamiento[];

export const PLATAFORMA: Record<string, { nombre: string; filtro: string }> = {
  pc: { nombre: 'PC', filtro: 'pc' }, ps5: { nombre: 'PS5', filtro: 'ps' }, ps4: { nombre: 'PS4', filtro: 'ps' },
  xbox: { nombre: 'Xbox', filtro: 'xbox' }, switch2: { nombre: 'Switch 2', filtro: 'switch' },
  switch: { nombre: 'Switch', filtro: 'switch' }, movil: { nombre: 'Móvil', filtro: 'movil' }, vr: { nombre: 'VR', filtro: 'vr' },
};
const ORDEN_PLAT = ['pc', 'ps5', 'ps4', 'xbox', 'switch2', 'switch', 'movil', 'vr'];
export const plataformas = (j: Lanzamiento) => ORDEN_PLAT.filter(p => j.plataformas.includes(p));

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
const MESES_C = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
const DIAS_C = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];

const aFecha = (iso: string) => { const [a, m, d] = iso.split('-').map(Number); return new Date(Date.UTC(a, m - 1, d)); };
const aIso = (f: Date) => f.toISOString().slice(0, 10);
const mas = (f: Date, n: number) => new Date(f.getTime() + n * 86400000);

/** Hoy en Puerto Rico (la página se vuelve a armar cada mañana). */
export const hoyPR = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Puerto_Rico' }).format(new Date());

export const dia = (iso: string) => { const f = aFecha(iso); return { sem: DIAS_C[f.getUTCDay()], num: f.getUTCDate(), mes: MESES_C[f.getUTCMonth()] }; };
export const fechaLarga = (iso: string) => { const f = aFecha(iso); return `${DIAS[f.getUTCDay()]} ${f.getUTCDate()} de ${MESES[f.getUTCMonth()]}`; };
export const fechaActualizado = () => {
  const [, a, m, d, h, mi] = actualizado.match(/^(\d+)-(\d+)-(\d+)T(\d+):(\d+)/)!.map(Number) as number[];
  return `${d} de ${MESES[m - 1]} de ${a}, ${h % 12 || 12}:${String(mi).padStart(2, '0')} ${h < 12 ? 'a. m.' : 'p. m.'}`;
};

/** Hoy, Mañana, Esta semana, La próxima semana, Más adelante en <mes>, y un bloque por mes. */
export function agrupar(hoyIso = hoyPR()): Grupo[] {
  const hoy = aFecha(hoyIso);
  const manana = aIso(mas(hoy, 1));
  const dow = (hoy.getUTCDay() + 6) % 7;            // lunes = 0
  const finSemana = aIso(mas(hoy, 6 - dow));         // domingo
  const finProxima = aIso(mas(hoy, 13 - dow));
  const mesHoy = hoyIso.slice(0, 7);
  const grupos = new Map<string, Grupo>();
  const meter = (clave: string, titulo: string, j: Lanzamiento, sub?: string) => {
    if (!grupos.has(clave)) grupos.set(clave, { clave, titulo, sub, juegos: [] });
    grupos.get(clave)!.juegos.push(j);
  };
  for (const j of juegos) {
    if (j.fecha < hoyIso) meter('ya', 'Ya salió', j, 'Los últimos 7 días');
    else if (j.fecha === hoyIso) meter('hoy', 'Hoy', j, fechaLarga(hoyIso));
    else if (j.fecha === manana) meter('manana', 'Mañana', j, fechaLarga(manana));
    else if (j.fecha <= finSemana) meter('semana', 'Esta semana', j);
    else if (j.fecha <= finProxima) meter('proxima', 'La próxima semana', j);
    else if (j.fecha.slice(0, 7) === mesHoy) meter('mes', `Más adelante en ${MESES[hoy.getUTCMonth()]}`, j);
    else {
      const f = aFecha(j.fecha);
      const nombre = MESES[f.getUTCMonth()];
      const anio = f.getUTCFullYear() !== hoy.getUTCFullYear() ? ` ${f.getUTCFullYear()}` : '';
      meter(j.fecha.slice(0, 7), nombre[0].toUpperCase() + nombre.slice(1) + anio, j);
    }
  }
  const orden = ['hoy', 'manana', 'semana', 'proxima', 'mes'];
  const lista = [...grupos.values()].sort((a, b) => {
    const ia = orden.indexOf(a.clave), ib = orden.indexOf(b.clave);
    if (a.clave === 'ya') return 1;                 // lo que ya salió va al final
    if (b.clave === 'ya') return -1;
    if (ia >= 0 || ib >= 0) return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    return a.clave.localeCompare(b.clave);
  });
  return lista;
}

/** Colores para la tarjeta sin portada: salen del nombre, siempre los mismos. */
export function tono(slug: string) {
  let h = 0;
  for (const c of slug) h = (h * 31 + c.charCodeAt(0)) % 360;
  return h;
}

/** Para la portada (16-dic-2026): los próximos grandes, agrupados por día, hasta `max` juegos. */
export function proximosGrandes(max = 10, hoyIso = hoyPR()) {
  const dias = new Map<string, Lanzamiento[]>();
  let n = 0;
  for (const j of juegos) {
    if (j.fecha < hoyIso || !j.grande) continue;
    if (n >= max && !dias.has(j.fecha)) break;
    if (!dias.has(j.fecha)) dias.set(j.fecha, []);
    dias.get(j.fecha)!.push(j); n++;
  }
  return [...dias].map(([fecha, js]) => ({ fecha, ...dia(fecha), juegos: js.sort((a, b) => +!!b.imagen - +!!a.imagen) }));
}

/** Días enteros entre dos fechas ISO. */
export const diasEntre = (a: string, b: string) => Math.round((aFecha(b).getTime() - aFecha(a).getTime()) / 86400000);
