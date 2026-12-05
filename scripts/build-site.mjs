// Builds the static half of the hosted CareerPilot demo into site/.
//
// Vercel runs this before each deploy. It copies the two HTML pages,
// job_openings.js and settings.js, and puts the hosted addresses in front of settings.js so the
// pages call the backend function at /api on the same site. Locally the pages
// keep using Project/settings.js as it is.
//
//   CAREERPILOT_API_URL   where the pages send requests (default /api)
//   CAREERPILOT_MEET_URL  where the dashboard opens the interview room
//                         (left at the local default when unset)
//
// The static GitHub Pages copy is built from the Next.js pages instead, by
// scripts/build-static-demo.mjs.

import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const project = join(root, 'Project');
const out = resolve(root, process.argv[2] || 'site');

export function hostedSettings(env) {
  const settings = { apiUrl: (env.CAREERPILOT_API_URL || '').trim() || '/api' };
  const meetUrl = (env.CAREERPILOT_MEET_URL || '').trim();
  if (meetUrl) settings.meetUrl = meetUrl;
  return settings;
}

// The search page and dashboard now live in the interview room's Next.js app
// as /jobs and /dashboard. On the hosted site the plain pages send visitors
// there, keeping the search in the address.
const NEXT_PAGES = { 'index.html': '/jobs', 'dashboard.html': '/dashboard' };

export function nextPageRedirect(env, page) {
  const meetUrl = (env.CAREERPILOT_MEET_URL || '').trim().replace(/\/+$/, '');
  if (!/^https:\/\//i.test(meetUrl) || !NEXT_PAGES[page]) return '';
  return (
    '<script>// Added by scripts/build-site.mjs, the page moved to the Next.js app.\n' +
    'location.replace(' + JSON.stringify(meetUrl + NEXT_PAGES[page]) +
    ' + location.search);</script>\n'
  );
}

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
for (const page of ['index.html', 'dashboard.html', 'job_openings.js', 'job_scores.js']) {
  copyFileSync(join(project, page), join(out, page));
  const redirect = nextPageRedirect(process.env, page);
  if (redirect) {
    const html = readFileSync(join(out, page), 'utf8');
    writeFileSync(join(out, page), html.replace(/<head>\n?/, (head) => head + redirect));
  }
}
const prelude =
  '// Added by scripts/build-site.mjs for the hosted site.\n' +
  'window.CAREERPILOT_SETTINGS = Object.assign(' +
  JSON.stringify(hostedSettings(process.env)) +
  ', window.CAREERPILOT_SETTINGS || {});\n';
const settingsJs = prelude + readFileSync(join(project, 'settings.js'), 'utf8');
writeFileSync(join(out, 'settings.js'), settingsJs);
console.log(`Built ${out} with`, hostedSettings(process.env));
