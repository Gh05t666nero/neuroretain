// Menulis material.js, theme.css, dan fon ke src/neuroretain/web/vendor/. Jalankan dengan `npm run build` dari folder ini.
import {copyFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {build} from 'esbuild';
import {Hct, MaterialDynamicColors, SchemeTonalSpot, argbFromHex, hexFromArgb} from '@material/material-color-utilities';

const OUT = resolve('../../src/neuroretain/web/vendor');
const SEED = '#3B5BA9'; // warna sumber; seluruh peran warna diturunkan dari sini

await build({
  entryPoints: ['entry.js'], bundle: true, minify: true, format: 'iife', target: 'es2021',
  loader: {'.svg': 'text'}, legalComments: 'eof', outfile: resolve(OUT, 'material.js'),
});

function scheme(dark) {
  const s = new SchemeTonalSpot(Hct.fromInt(argbFromHex(SEED)), dark, 0, '2025', 'phone');
  return new MaterialDynamicColors().allColors
    .filter((c) => !c.name.endsWith('palette_key_color'))
    .map((c) => `  --md-sys-color-${c.name.replaceAll('_', '-')}: ${hexFromArgb(c.getArgb(s))};`).join('\n');
}
writeFileSync(resolve(OUT, 'theme.css'), `/* Dibuat oleh tools/web-vendor/build.mjs dari warna sumber ${SEED} (skema tonal spot, spesifikasi 2025). Jangan disunting. */
@font-face { font-family: Roboto; font-style: normal; font-weight: 100 900; font-display: swap; src: url(roboto-latin.woff2) format('woff2'); }
:root {
  color-scheme: light dark;
  --md-ref-typeface-brand: Roboto, system-ui, sans-serif;
  --md-ref-typeface-plain: Roboto, system-ui, sans-serif;
${scheme(false)}
}
@media (prefers-color-scheme: dark) {
:root {
${scheme(true)}
}
}
`);
copyFileSync('node_modules/@fontsource-variable/roboto/files/roboto-latin-wght-normal.woff2', resolve(OUT, 'roboto-latin.woff2'));
