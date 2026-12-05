// Builds the static half of the hosted CareerPilot demo into site/.
//
// Vercel runs this before each deploy. The search page and dashboard live in
// the interview room's Next.js app as /jobs and /dashboard, so the site only
// holds two small pages that send visitors there, keeping any search in the
// address. The backend function is served beside them at /api.
//
//   CAREERPILOT_MEET_URL  the interview room's https address. Without it the
//                         pages explain where the search page and dashboard
//                         run instead of redirecting.
//
// The static GitHub Pages copy is built from the Next.js pages instead, by
// scripts/build-static-demo.mjs.

import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');

// Each site page and the Next.js page it sends visitors to.
export const NEXT_PAGES = { 'index.html': '/jobs', 'dashboard.html': '/dashboard' };

export function meetAddress(env) {
  const meetUrl = (env.CAREERPILOT_MEET_URL || '').trim().replace(/\/+$/, '');
  return /^https:\/\//i.test(meetUrl) ? meetUrl : '';
}

function escapeHtml(text) {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

export function sitePage(env, page) {
  const target = NEXT_PAGES[page];
  if (!target) throw new Error(`no Next.js page for ${page}`);
  const meetUrl = meetAddress(env);
  const title = target === '/jobs' ? 'CareerPilot job search' : 'CareerPilot dashboard';
  const body = meetUrl
    ? `<p>Opening <a href="${escapeHtml(meetUrl + target)}">${escapeHtml(title)}</a>…</p>`
    : `<p>The search page and dashboard run in the interview room app. Start it with <code>npm run dev</code> in <code>meet</code> and open <code>${target}</code>.</p>`;
  const redirect = meetUrl
    ? `  <script>location.replace(${JSON.stringify(meetUrl + target)} + location.search);</script>\n`
    : '';
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(title)}</title>
${redirect}  <style>
    body { font-family: system-ui, sans-serif; background: #0b1020; color: #e8ecff; margin: 0; padding: 48px 16px; }
    main { max-width: 560px; margin: 0 auto; line-height: 1.6; }
    a { color: #8fb4ff; }
  </style>
</head>
<body>
  <main>
    <h1>CareerPilot</h1>
    ${body}
  </main>
</body>
</html>
`;
}

function build(outArg, env) {
  const out = resolve(root, outArg || 'site');
  rmSync(out, { recursive: true, force: true });
  mkdirSync(out, { recursive: true });
  for (const page of Object.keys(NEXT_PAGES)) {
    writeFileSync(join(out, page), sitePage(env, page));
  }
  console.log(`Built ${out}`, meetAddress(env) ? `sending visitors to ${meetAddress(env)}` : 'without a room address');
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  build(process.argv[2], process.env);
}
