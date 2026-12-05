// Builds the static GitHub Pages copy of CareerPilot from the Next.js pages.
//
//   CAREERPILOT_DEMO_RESPONSES=demo-api.json node scripts/build-static-demo.mjs OUTPUT
//
// GitHub Pages only serves files, so this copies the `meet` app to a temporary
// folder without the parts that need a server (the API routes that sign
// LiveKit tokens and the live interview room), puts a short notice in place of
// the room, adds the mock backend answers recorded by
// scripts/record_demo_api.py as public/demo-api.json and exports the search
// page and dashboard as plain files. In the browser, lib/staticDemo.ts answers
// every backend call from that recording.
//
//   CAREERPILOT_DEMO_RESPONSES  recorded answers (required)
//   CAREERPILOT_BASE_PATH       where the copy is served (default /CareerPilot)
//
// `npm ci` must have run in meet first, since the copy borrows its node_modules.

import { spawnSync } from 'node:child_process';
import {
  cpSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const meet = join(root, 'meet');

// Paths in meet that need a server, are rebuilt or only serve the live room,
// so the copy leaves them out. The avatar alone is 11.5 MB.
export const LEFT_OUT = [
  'node_modules',
  '.next',
  'out',
  'app/api',
  'app/rooms',
  'app/custom',
  'app/left',
  'app/page.tsx',
  'public/avatars',
  'public/background-images',
];

// Notice pages from meet/static-demo that take the place of the room.
export const NOTICE_PAGES = {
  'static-demo/home-page.tsx': 'app/page.tsx',
  'static-demo/room-page.tsx': 'app/rooms/test-room/page.tsx',
};

export function keepInCopy(relativePath) {
  const path = relativePath.split(sep).join('/');
  return !LEFT_OUT.some((left) => path === left || path.startsWith(left + '/'));
}

export function exportEnv(env) {
  const basePath = (env.CAREERPILOT_BASE_PATH ?? '/CareerPilot').trim().replace(/\/+$/, '');
  return {
    ...env,
    CAREERPILOT_STATIC_EXPORT: '1',
    CAREERPILOT_BASE_PATH: basePath,
    NEXT_PUBLIC_CAREERPILOT_STATIC_DEMO: '1',
    NEXT_PUBLIC_CAREERPILOT_API_URL: 'demo-api',
    NEXT_TELEMETRY_DISABLED: '1',
  };
}

function build(outArg, env) {
  const responses = (env.CAREERPILOT_DEMO_RESPONSES || '').trim();
  if (!outArg || !responses) {
    throw new Error(
      'usage: CAREERPILOT_DEMO_RESPONSES=demo-api.json node scripts/build-static-demo.mjs OUTPUT',
    );
  }
  if (!existsSync(join(meet, 'node_modules'))) {
    throw new Error('run npm ci in meet before building the static demo');
  }
  const out = resolve(root, outArg);
  const work = mkdtempSync(join(tmpdir(), 'careerpilot-static-'));
  try {
    cpSync(meet, work, {
      recursive: true,
      filter: (source) => keepInCopy(relative(meet, source)),
    });
    symlinkSync(join(meet, 'node_modules'), join(work, 'node_modules'), 'dir');
    for (const [from, to] of Object.entries(NOTICE_PAGES)) {
      mkdirSync(dirname(join(work, to)), { recursive: true });
      cpSync(join(meet, from), join(work, to));
    }
    cpSync(resolve(responses), join(work, 'public', 'demo-api.json'));

    const result = spawnSync(join(work, 'node_modules', '.bin', 'next'), ['build'], {
      cwd: work,
      env: exportEnv(env),
      stdio: 'inherit',
    });
    if (result.status !== 0) throw new Error(`next build failed with status ${result.status}`);

    rmSync(out, { recursive: true, force: true });
    cpSync(join(work, 'out'), out, { recursive: true });
    // The pages are plain files, so GitHub Pages should not run Jekyll, which
    // would also hide the _next folder.
    writeFileSync(join(out, '.nojekyll'), '');
    console.log(`Built the static demo into ${out} for ${exportEnv(env).CAREERPILOT_BASE_PATH}/`);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    build(process.argv[2], process.env);
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}
