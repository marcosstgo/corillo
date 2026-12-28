// Secciones de Noticias (Etapa 2, 28-dic-2026). Una sola definición para el listado, las páginas de sección, las notas, el RSS
// y el redactor automático (scripts/daily-news.py lleva un espejo en CATS). Alcance aprobado: entretenimiento, tecnología, cultura
// y eSports; sin política ni sucesos.
// El `id` es lo que va en el frontmatter (category:) y NO se cambia; el `slug` es la URL de la sección: /noticias/<slug>/.
export interface Cat {
  id: string; slug: string; label: string; icon: string; color: string;
  blurb: string;        // una frase para el visitante (encabezado de la sección)
  seoTitle: string;     // <title> de la página de la sección (sin la marca)
  seoDesc: string;      // meta description (≤160)
}
export const CATEGORIES: Cat[] = [
  { id: 'gaming', slug: 'juegos', label: 'Juegos y eSports', icon: 'fa-gamepad', color: 'var(--h2-cyan, #ff6a3d)',
    blurb: 'Lanzamientos, actualizaciones, torneos y lo que se está jugando, explicado sin vueltas.',
    seoTitle: 'Noticias de videojuegos y eSports',
    seoDesc: 'Noticias de videojuegos y eSports en español: lanzamientos, actualizaciones, torneos y lo que se está jugando. Con sus fuentes, por Corillo.' },
  { id: 'cine', slug: 'cine-y-series', label: 'Cine y series', icon: 'fa-film', color: '#ff8fb1',
    blurb: 'Estrenos, adaptaciones de videojuegos, lo que pasa en Hollywood y el cine que se hace en Puerto Rico.',
    seoTitle: 'Noticias de cine y series',
    seoDesc: 'Noticias de cine y series en español: estrenos, adaptaciones de videojuegos, Hollywood y cine boricua. Con sus fuentes, por Corillo.' },
  { id: 'tech', slug: 'tecnologia', label: 'Tecnología', icon: 'fa-microchip', color: 'var(--h2-mag, #ffd23f)',
    blurb: 'Inteligencia artificial, consolas, computadoras y apps: lo que cambia cómo juegas, creas y te entretienes.',
    seoTitle: 'Noticias de tecnología e inteligencia artificial',
    seoDesc: 'Noticias de tecnología en español: inteligencia artificial, consolas, computadoras y apps que cambian cómo juegas y creas. Por Corillo.' },
  { id: 'cultura', slug: 'cultura', label: 'Cultura y entretenimiento', icon: 'fa-masks-theater', color: '#8b95ff',
    blurb: 'Anime, cómics, música, festivales y la cultura pop que mueve al corillo.',
    seoTitle: 'Noticias de cultura y entretenimiento',
    seoDesc: 'Noticias de cultura y entretenimiento en español: anime, cómics, música, festivales y cultura pop. Con sus fuentes, por Corillo.' },
  { id: 'pr', slug: 'puerto-rico', label: 'Puerto Rico', icon: 'fa-flag', color: '#7aa2ff',
    blurb: 'Juegos, cine, tecnología y cultura hechos en la isla o que tocan a Puerto Rico.',
    seoTitle: 'Noticias de Puerto Rico: juegos, cine, tecnología y cultura',
    seoDesc: 'Lo que pasa en Puerto Rico en juegos, cine, tecnología y cultura: talento boricua, estrenos y proyectos de la isla. Por Corillo.' },
  { id: 'streaming', slug: 'streaming', label: 'Streaming y creadores', icon: 'fa-tower-broadcast', color: 'var(--crl-confirm, #35e0a1)',
    blurb: 'Twitch, YouTube, Kick y TikTok: cambios y herramientas que afectan a quien transmite y crea contenido.',
    seoTitle: 'Noticias de streaming y creadores de contenido',
    seoDesc: 'Noticias de streaming en español: Twitch, YouTube, Kick y TikTok, y los cambios que afectan a quien transmite y crea contenido. Por Corillo.' },
  { id: 'corillo', slug: 'corillo', label: 'Novedades de Corillo', icon: 'fa-bolt', color: 'var(--h2-live, #ff2d55)',
    blurb: 'Lo nuevo en corillo.live: funciones, mejoras y anuncios de la comunidad.',
    seoTitle: 'Novedades de Corillo',
    seoDesc: 'Lo nuevo en corillo.live: funciones, mejoras y anuncios de la comunidad boricua de juegos y entretenimiento.' },
];
/** Ids viejos que ya no son sección propia: «Cultura geek» se repartió entre Cine y series y Cultura y entretenimiento. */
const ALIAS: Record<string, string> = { geek: 'cultura' };
/** Una sección con menos notas que esto lleva noindex (y por eso queda fuera del sitemap) hasta que crezca. */
export const MIN_NOTAS_INDEXAR = 5;

const BY_ID: Record<string, Cat> = Object.fromEntries(CATEGORIES.map(c => [c.id, c]));
/** Categoría de una nota: la del frontmatter (con los alias viejos); en las notas sin category se infiere de la etiqueta. */
export function catOf(data: { category?: string; badgeLabel?: string }): Cat {
  const id = data.category ? (ALIAS[data.category] || data.category) : '';
  if (BY_ID[id]) return BY_ID[id];
  const l = (data.badgeLabel || '').toLowerCase();
  if (l.includes('gaming') || l.includes('juego')) return BY_ID.gaming;
  return BY_ID.corillo;
}
/** URL de la página de una sección. */
export const catHref = (c: Cat) => `/noticias/${c.slug}/`;
/** Minutos de lectura estimados (200 palabras/min). */
export function readMinutes(body: string | undefined): number {
  const words = (body || '').replace(/<[^>]+>/g, ' ').split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / 200));
}
