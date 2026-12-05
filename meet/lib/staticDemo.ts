/**
 * The static GitHub Pages copy of the search page and dashboard.
 *
 * GitHub Pages only serves files, so it cannot run the Flask backend.
 * scripts/build-static-demo.mjs records the mock backend's answers into
 * public/demo-api.json and builds these pages with
 * NEXT_PUBLIC_CAREERPILOT_STATIC_DEMO=1. Every backend call is then answered
 * from that recording in the browser, and every other request goes to the
 * network as usual.
 */

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface RecordedAnswer {
  status: number;
  body: unknown;
}

export type RecordedAnswers = Record<string, RecordedAnswer>;

/** The path a request asks of the backend, or null when it is not a backend call. */
export function backendPath(url: string, apiUrl: string): string | null {
  const base = apiUrl.replace(/\/+$/, '');
  if (url !== base && !url.startsWith(base + '/')) return null;
  const path = url.slice(base.length).split('?')[0].split('#')[0];
  return '/' + path.replace(/^\/+/, '');
}

/** A fetch that answers backend calls from recordings and passes the rest on. */
export function createDemoFetch(
  answers: RecordedAnswers | (() => Promise<RecordedAnswers>),
  apiUrl: string,
  realFetch: FetchLike,
): FetchLike {
  let loaded: Promise<RecordedAnswers> | null = null;
  const load = () => {
    if (!loaded) loaded = Promise.resolve(typeof answers === 'function' ? answers() : answers);
    return loaded;
  };
  return async (url, init) => {
    const path = backendPath(url, apiUrl);
    if (path === null) return realFetch(url, init);
    const method = String(init?.method || 'GET').toUpperCase();
    const recorded = (await load())[`${method} ${path}`] ?? {
      status: 404,
      body: { error: `The static demo has no answer for ${method} ${path}` },
    };
    const isText = typeof recorded.body === 'string';
    return new Response(isText ? (recorded.body as string) : JSON.stringify(recorded.body), {
      status: recorded.status,
      headers: { 'Content-Type': isText ? 'text/plain' : 'application/json' },
    });
  };
}

export function isStaticDemo(flag = process.env.NEXT_PUBLIC_CAREERPILOT_STATIC_DEMO): boolean {
  return flag === '1';
}

/** The base path the static copy is served under, such as /CareerPilot. */
export const BASE_PATH = process.env.NEXT_PUBLIC_CAREERPILOT_BASE_PATH || '';

let staticFetch: FetchLike | null = null;

/** The fetch the pages use for backend calls. */
export const backendFetch: FetchLike = (url, init) => {
  if (!isStaticDemo()) return fetch(url, init);
  if (!staticFetch) {
    const realFetch: FetchLike = (input, options) => fetch(input, options);
    staticFetch = createDemoFetch(
      async () => {
        const response = await realFetch(`${BASE_PATH}/demo-api.json`);
        if (!response.ok) throw new Error(`The demo recordings answered ${response.status}`);
        return (await response.json()) as RecordedAnswers;
      },
      process.env.NEXT_PUBLIC_CAREERPILOT_API_URL || 'demo-api',
      realFetch,
    );
  }
  return staticFetch(url, init);
};
