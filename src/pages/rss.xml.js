import rss from '@astrojs/rss';
import { getCollection } from 'astro:content';
import { catOf } from '../data/news';

export async function GET(context) {
  const posts = (await getCollection('noticias')).sort(
    (a, b) => b.data.pubDate.valueOf() - a.data.pubDate.valueOf()
  );

  return rss({
    title: 'CORILLO — Noticias',
    description: 'Juegos y eSports, cine y series, tecnología, cultura y entretenimiento, y Puerto Rico. Por CORILLO.',
    site: context.site,
    items: posts.map(post => ({
      title: post.data.heroTitle,
      description: post.data.summary,
      pubDate: post.data.pubDate,
      link: `/noticias/${post.id}/`,
      categories: [catOf(post.data).label, ...(post.data.tags || [])],
    })),
    customData: `<language>es-pr</language>`,
  });
}
