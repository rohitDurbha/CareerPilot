import { careerpilotApiUrl } from './careerpilotApi';
import {
  MAX_OPENINGS,
  jobsFromResponse,
  openingsPath,
  type Job,
  type JobBoardsResponse,
} from './jobs';
import { backendFetch, type FetchLike } from './staticDemo';

const PREFS_KEYS = { keyword: 'cp_role', location: 'cp_location' } as const;
export const DEFAULT_PREFS = { keyword: 'Software Engineer', location: 'San Jose, CA' };

export interface SearchPrefs {
  keyword: string;
  location: string;
}

async function readJson(response: Response): Promise<unknown> {
  if (!response.ok) throw new Error(`The backend answered ${response.status}`);
  return response.json();
}

/** The jobs saved by the last search, with their scores. */
export async function fetchLatestJobs(fetchImpl: FetchLike = backendFetch): Promise<Job[]> {
  const response = await fetchImpl(careerpilotApiUrl('/latest_jobs'));
  return jobsFromResponse(await readJson(response));
}

/** Live openings from the public Greenhouse, Lever and Ashby boards. */
export async function fetchOpenings(
  keyword: string,
  location: string,
  fetchImpl: FetchLike = backendFetch,
): Promise<JobBoardsResponse> {
  const response = await fetchImpl(careerpilotApiUrl(openingsPath(keyword, location)));
  const data = (await readJson(response)) as JobBoardsResponse;
  const jobs = Array.isArray(data?.jobs) ? data.jobs : [];
  return { count: data?.count ?? jobs.length, total: data?.total ?? jobs.length, jobs };
}

/**
 * Live openings ranked against the resume by /match_openings, which needs no
 * key and saves nothing.
 */
export async function matchOpenings(
  prefs: SearchPrefs,
  resume: Blob,
  resumeName: string,
  fetchImpl: FetchLike = backendFetch,
): Promise<JobBoardsResponse> {
  const form = new FormData();
  form.append('keyword', prefs.keyword);
  form.append('location', prefs.location);
  form.append('limit', String(MAX_OPENINGS));
  form.append('resume', resume, resumeName);
  const response = await fetchImpl(careerpilotApiUrl('/match_openings'), {
    method: 'POST',
    body: form,
  });
  const data = (await readJson(response)) as JobBoardsResponse;
  const jobs = Array.isArray(data?.jobs) ? data.jobs : [];
  return {
    count: data?.count ?? jobs.length,
    total: data?.total ?? jobs.length,
    jobs,
    resumeSkills: Array.isArray(data?.resumeSkills) ? data.resumeSkills : [],
  };
}

export interface SearchOutcome {
  /** True when the backend replayed its samples instead of searching. */
  mock: boolean;
  /** The resume scores of real openings, keyed by jobId. Empty in mock mode. */
  scores: Job[];
}

/** Read the scores from a /trigger answer, leaving out the mock mode samples. */
export function searchOutcome(body: unknown): SearchOutcome {
  const results = (body as { results?: unknown } | null)?.results;
  const parts = (Array.isArray(results) ? results : []).map(
    (result) => (result as { data?: { mock?: unknown; scores?: unknown } } | null)?.data,
  );
  const mock = parts.some((data) => data?.mock === true);
  const scores = parts.flatMap((data) => (Array.isArray(data?.scores) ? data.scores : []));
  return { mock, scores: mock ? [] : (scores as Job[]) };
}

/** Send the search and resume to /trigger, which saves and scores the jobs. */
export async function submitSearch(
  prefs: SearchPrefs,
  resume: Blob,
  resumeName: string,
  fetchImpl: FetchLike = backendFetch,
): Promise<SearchOutcome> {
  const form = new FormData();
  form.append('keyword', prefs.keyword);
  form.append('location', prefs.location);
  form.append('resume', resume, resumeName);
  const response = await fetchImpl(careerpilotApiUrl('/trigger'), { method: 'POST', body: form });
  if (!response.ok) {
    let reason = `The backend answered ${response.status}`;
    try {
      const body = (await response.json()) as { error?: unknown };
      if (typeof body?.error === 'string' && body.error) reason = body.error;
    } catch {
      // Keep the status message when the body is not JSON.
    }
    throw new Error(reason);
  }
  return searchOutcome(await response.json().catch(() => null));
}

/**
 * Ask the backend to start the interviewer for one job in its own room.
 *
 * Returns false when the backend is in mock mode and only pretended to, so no
 * interviewer is coming to the room.
 */
export async function startInterviewAgents(
  title: string,
  description: string,
  roomName: string,
  fetchImpl: FetchLike = backendFetch,
): Promise<boolean> {
  const response = await fetchImpl(careerpilotApiUrl('/run_agents'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job_title: title, job_description: description, room_name: roomName }),
  });
  const body = (await readJson(response)) as { mock?: unknown } | null;
  return body?.mock !== true;
}

/** Saved search preferences. Storage can be missing or blocked, so every call is guarded. */
export function loadPrefs(
  storage?: Pick<Storage, 'getItem'>,
  query?: URLSearchParams,
): SearchPrefs {
  const read = (key: string) => {
    try {
      return storage?.getItem(key) || '';
    } catch {
      return '';
    }
  };
  return {
    keyword: query?.get('keyword')?.trim() || read(PREFS_KEYS.keyword) || DEFAULT_PREFS.keyword,
    location: query?.get('location')?.trim() || read(PREFS_KEYS.location) || DEFAULT_PREFS.location,
  };
}

export function savePrefs(prefs: SearchPrefs, storage?: Pick<Storage, 'setItem'>): void {
  try {
    storage?.setItem(PREFS_KEYS.keyword, prefs.keyword);
    storage?.setItem(PREFS_KEYS.location, prefs.location);
  } catch {
    // The dashboard falls back to the address bar and the defaults.
  }
}

export function dashboardHref(prefs: SearchPrefs): string {
  const params = new URLSearchParams({ keyword: prefs.keyword, location: prefs.location });
  return `/dashboard?${params.toString()}`;
}
