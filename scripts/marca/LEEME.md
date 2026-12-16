# Logo de Corillo «La Ronda» (16-dic-2026)

Escogido por Marcos: dirección B (cinco puntos en «C», uno naranja) con la letra **Outfit Bold** (licencia OFL,
`public/assets/marca/OUTFIT-OFL.txt`). La palabra va en trazos, no depende de la fuente.

- `texto_a_svg.py` convierte «corillo» en Outfit 700 a trazos (fontTools + uharfbuzz; tracking −30/1000).
  `python texto_a_svg.py Outfit[wght].ttf corillo 700 -30 > wm.json` (la fuente sale de github.com/google/fonts, ofl/outfit).
- `hacer_marca.py` arma con `wm.json` los SVG: logo claro y oscuro, símbolo, favicon (puntos más gordos para 16 px),
  ícono de app y avatar de Discord. Los PNG se sacaron con Chromium desde esos SVG.
- En el sitio, el logo va dentro del HTML (`aria-label="Corillo"`) con `fill:var(--logo-tinta,#f5f8ff)`;
  el perfil, en tema claro, lo pone oscuro (`corillo.css`).
