/* Eventos en Puerto Rico (1-nov-2026; lista ampliada el 28-dic-2026). Los escribe scripts/update-eventos.py. */
import datos from './eventos.json';
import archivo from './eventos-pasados.json';

export interface Evento {
  slug: string; nombre: string; inicio: string; fin: string; lugar: string; municipio: string; detalle: string; precio: string;
  web: string; confirmado: boolean; fuente_nombre: string; fuente_url: string; voz_extra: string;
  tipo?: string;   // ver TIPOS; los eventos de antes del 28-dic-2026 no lo tienen (eran todos de videojuegos)
}

/* Lista aprobada por Marcos el 28-dic-2026 (el mismo orden y los mismos ids que TIPOS en scripts/update-eventos.py).
   Fuera: político, religioso, privado y lo que no tenga fuente confirmable. */
export const TIPOS: { id: string; label: string; icon: string }[] = [
  { id: 'convenciones', label: 'Convenciones, geek y eSports', icon: 'fa-gamepad' },
  { id: 'cine', label: 'Festivales de cine', icon: 'fa-film' },
  { id: 'cultura', label: 'Festivales culturales y de pueblo', icon: 'fa-masks-theater' },
  { id: 'musica', label: 'Música', icon: 'fa-music' },
  { id: 'tecnologia', label: 'Tecnología y creadores', icon: 'fa-microchip' },
];
const GENERICO = { id: 'evento', label: 'Evento', icon: 'fa-calendar' };
/** Sin tipo = evento de antes del 28-dic-2026 (todos eran de videojuegos); un tipo desconocido sale como «Evento», no se adivina. */
export const tipoDe = (e: Pick<Evento, 'tipo'>) => !e.tipo ? TIPOS[0] : (TIPOS.find(t => t.id === e.tipo) || GENERICO);

const hoy = () => new Date(Date.now() - 4 * 3600 * 1000).toISOString().slice(0, 10);   // Puerto Rico: AST todo el año
export const eventos = (): Evento[] => (datos.eventos as Evento[]).filter(e => e.fin >= hoy());
export const actualizado: string = datos.actualizado;

/* Confirmados que ya pasaron (8-dic-2026): su ficha NO se borra. Google sigue mandando gente a la ficha después del evento
   (Arcadia Battle Royale traía clics y dio 404 desde el 16-nov). Archivo + lo que pasó desde el último recolector. */
export const pasados = (): Evento[] => {
  const proximos = new Set(eventos().map(e => e.slug));
  const todos = [...(archivo.eventos as Evento[]), ...(datos.eventos as Evento[]).filter(e => e.confirmado && e.fin < hoy())];
  const unicos = new Map(todos.filter(e => !proximos.has(e.slug)).map(e => [e.slug, e]));
  return [...unicos.values()].sort((a, b) => b.inicio.localeCompare(a.inicio));
};

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
export function fechaEvento(e: Pick<Evento, 'inicio' | 'fin'>): string {
  const [a, m, d] = e.inicio.split('-').map(Number);
  const f = Number(e.fin.split('-')[2]);
  return `${d}${e.fin !== e.inicio ? ` y ${f}` : ''} de ${MESES[m - 1]} de ${a}`;
}
export const dondeEvento = (e: Pick<Evento, 'lugar' | 'municipio'>) => [e.lugar, e.municipio].filter(Boolean).join(', ');

/* schema.org/Event: solo para lo confirmado. Una fecha equivocada en Google es peor que no salir. */
export const eventoLd = (e: Evento, url: string) => ({
  '@context': 'https://schema.org', '@type': 'Event', name: e.nombre, url, startDate: e.inicio, endDate: e.fin,
  eventStatus: 'https://schema.org/EventScheduled', eventAttendanceMode: 'https://schema.org/OfflineEventAttendanceMode',
  description: e.detalle || `${e.nombre} en ${dondeEvento(e)}, Puerto Rico.`,
  location: { '@type': 'Place', name: e.lugar, address: { '@type': 'PostalAddress', addressLocality: e.municipio, addressRegion: 'PR', addressCountry: 'US' } },
  ...(e.web ? { sameAs: e.web } : {}),
});
