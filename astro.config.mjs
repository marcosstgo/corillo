// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import { readdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// Cine: al sitemap solo las fichas con texto propio de Corillo (src/content/cine/*.md). Las que solo tienen datos de
// TMDB llevan noindex (texto repetido en miles de sitios) y no se listan (1-nov-2026).
const FICHAS_PROPIAS = new Set(readdirSync(new URL('./src/content/cine/', import.meta.url)).filter(f => f.endsWith('.md')).map(f => f.slice(0, -3)));
const fichaAjena = (u) => { const m = u.match(/\/cine\/([^/]+)\/$/); return !!m && m[1] !== 'pr' && !FICHAS_PROPIAS.has(m[1]); };

// Después del sitemap: saca toda URL cuya página ya construida diga noindex (8-dic-2026). Search Console contaba 224
// «excluidas por noindex», muchas pedidas en el mismo sitemap (ofertas terminadas, Mercado, perfil, reels, verificar).
const sinNoindex = () => ({
  name: 'corillo-sitemap-sin-noindex',
  hooks: {
    'astro:build:done': ({ dir, logger }) => {
      const raiz = fileURLToPath(dir);
      const ni = /<meta\s+name="robots"\s+content="[^"]*noindex/i;
      for (const f of readdirSync(raiz).filter(x => /^sitemap-\d+\.xml$/.test(x))) {
        const xml = readFileSync(raiz + f, 'utf8');
        let quitadas = 0;
        const limpio = xml.replace(/<url>.*?<\/url>/gs, (u) => {
          const loc = (u.match(/<loc>([^<]+)<\/loc>/) || [])[1];
          if (!loc) return u;
          const html = raiz + decodeURI(new URL(loc).pathname).replace(/^\//, '') + 'index.html';
          if (existsSync(html) && ni.test(readFileSync(html, 'utf8'))) { quitadas++; return ''; }
          return u;
        });
        writeFileSync(raiz + f, limpio);
        logger.info(`${f}: ${quitadas} páginas con noindex fuera del sitemap`);
      }
    },
  },
});

export default defineConfig({
  site: 'https://corillo.live',
  output: 'static',
  outDir: 'dist',
  build: {
    format: 'directory',
  },
  trailingSlash: 'always',
  prefetch: {
    prefetchAll: true,
    defaultStrategy: 'hover',
  },
  // Fuera del sitemap: páginas sin contenido propio o con noindex (31-oct-2026).
  integrations: [sitemap({ filter: (u) => !/\/(roadmap|player|embed|bochinchero\/panel)\//.test(u) && !fichaAjena(u) }), sinNoindex()],
});
