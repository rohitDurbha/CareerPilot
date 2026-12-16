/**
 * The openings from a visitor's last search, kept in their own browser.
 *
 * /match_openings saves nothing on the backend, so the search page keeps the
 * ranked openings here and the dashboard reads them back. Only the openings
 * and their matched skills are stored, never the resume.
 */
import type { Job } from './jobs';
import type { SearchPrefs } from './jobsClient';

const MATCHES_KEY = 'cp_matches';

export interface SavedMatches {
  prefs: SearchPrefs;
  jobs: Job[];
  /** When the search ran, in milliseconds. */
  savedAt: number;
}

/** Keep the openings of a search, or return false when the browser refuses. */
export function saveMatches(
  prefs: SearchPrefs,
  jobs: Job[],
  storage?: Pick<Storage, 'setItem'>,
  now: number = Date.now(),
): boolean {
  if (!storage) return false;
  try {
    const saved: SavedMatches = { prefs, jobs, savedAt: now };
    storage.setItem(MATCHES_KEY, JSON.stringify(saved));
    return true;
  } catch {
    return false;
  }
}

/** The last search's openings, or null when there are none or they cannot be read. */
export function loadMatches(storage?: Pick<Storage, 'getItem'>): SavedMatches | null {
  try {
    const saved = JSON.parse(storage?.getItem(MATCHES_KEY) || 'null');
    if (!saved || !Array.isArray(saved.jobs) || typeof saved.savedAt !== 'number') return null;
    if (typeof saved.prefs?.keyword !== 'string' || typeof saved.prefs?.location !== 'string') {
      return null;
    }
    const jobs = saved.jobs.filter((job: unknown) => job !== null && typeof job === 'object');
    return { prefs: saved.prefs, jobs, savedAt: saved.savedAt };
  } catch {
    return null;
  }
}

export function clearMatches(storage?: Pick<Storage, 'removeItem'>): void {
  try {
    storage?.removeItem(MATCHES_KEY);
  } catch {
    // Storage is blocked, so nothing was saved in it either.
  }
}

/**
 * Add the resume scores /trigger returned to the openings they belong to.
 *
 * A Groq score brings its own matched and missing skills, and openings without
 * a score keep their skill match.
 */
export function withScores(jobs: Job[], scores: Job[]): Job[] {
  const byId = new Map(scores.filter((score) => score?.jobId).map((s) => [s.jobId, s]));
  return jobs.map((job) => ({ ...job, ...(job.jobId ? byId.get(job.jobId) : undefined) }));
}
