/**
 * Job and score helpers shared by the Next.js search page, the dashboard and
 * the interview room.
 *
 * Job titles and descriptions come from other companies' job boards and the
 * scores from a language model, so nothing here builds HTML and links are only
 * kept when they are http or https.
 */

export interface ScoreBreakdown {
  skills?: number | string | null;
  experience?: number | string | null;
  education?: number | string | null;
}

export interface Job {
  jobId?: string;
  jobTitle?: string;
  job_title?: string;
  companyName?: string;
  company_name?: string;
  location?: string;
  job_location?: string;
  jobDescription?: string;
  job_description?: string;
  companyUrl?: string;
  url?: string;
  publishedAt?: string;
  resumeScore?: number | string | null;
  score?: number | string | null;
  scoreBreakdown?: ScoreBreakdown | null;
  matchedSkills?: unknown;
  missingSkills?: unknown;
  scoreSummary?: unknown;
  /** Share of the job's named skills the resume names, from /match_openings. */
  skillMatch?: number | string | null;
  /** True for the made up jobs the backend replays in mock mode. */
  mock?: boolean;
}

export interface JobBoardsResponse {
  count?: number;
  total?: number;
  jobs?: Job[];
  /** Skills found in the resume, when the openings were matched against one. */
  resumeSkills?: unknown;
}

export type ScoreClass = 'high' | 'medium' | 'low' | 'none';

/** The same weights as Project/resume_scoring.py. */
export const SCORE_PARTS = [
  { key: 'skills', label: 'Skills', weight: 50 },
  { key: 'experience', label: 'Experience', weight: 35 },
  { key: 'education', label: 'Education', weight: 15 },
] as const;

export const SHORT_DESCRIPTION = 110;
export const MAX_OPENINGS = 10;
const MAX_SKILLS = 6;

export function asScore(value: unknown): number | null {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') {
    return null;
  }
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  return Math.max(0, Math.min(100, Math.round(number)));
}

export function overallScore(job: Job): number | null {
  return asScore(job.resumeScore !== undefined ? job.resumeScore : job.score);
}

export function scoreClass(score: number | null): ScoreClass {
  if (score === null) return 'none';
  if (score >= 90) return 'high';
  if (score >= 70) return 'medium';
  return 'low';
}

export interface ScorePart {
  key: string;
  label: string;
  weight: number;
  score: number;
}

export function breakdown(job: Job): ScorePart[] {
  const parts = job.scoreBreakdown;
  if (!parts || typeof parts !== 'object') return [];
  const rows: ScorePart[] = [];
  for (const part of SCORE_PARTS) {
    const score = asScore(parts[part.key]);
    if (score !== null) rows.push({ ...part, score });
  }
  return rows;
}

export function skillList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((item): item is string => typeof item === 'string' && item.trim() !== '')
    .slice(0, MAX_SKILLS);
}

export function scoreSummary(job: Job): string {
  return typeof job.scoreSummary === 'string' ? job.scoreSummary.trim() : '';
}

export function safeLink(url: unknown, httpsOnly = false): string {
  if (typeof url !== 'string') return '';
  const pattern = httpsOnly ? /^https:\/\//i : /^https?:\/\//i;
  return pattern.test(url) ? url : '';
}

export function truncate(text: string, maxLength: number): string {
  if (!text) return '';
  if (text.length <= maxLength) return text;
  return text.slice(0, maxLength).replace(/\s+\S*$/, '') + '...';
}

/** Highest score first, with unscored jobs last. */
export function byScore(a: Job, b: Job): number {
  const left = overallScore(a);
  const right = overallScore(b);
  return (right === null ? -1 : right) - (left === null ? -1 : left);
}

export function jobTitle(job: Job): string {
  return String(job.jobTitle || job.job_title || 'Job Title');
}

export function jobCompany(job: Job): string {
  return String(job.companyName || job.company_name || 'Company');
}

export function jobLocation(job: Job): string {
  return String(job.location || job.job_location || 'Location');
}

export function jobDescription(job: Job): string {
  return String(job.jobDescription || job.job_description || 'Job description not available');
}

/** True when the list holds the sample jobs of mock mode, not real postings. */
export function areSampleJobs(jobs: Job[]): boolean {
  return jobs.some((job) => job?.mock === true);
}

/** Read the job list from a /latest_jobs answer, whatever shape it took. */
export function jobsFromResponse(data: unknown): Job[] {
  if (Array.isArray(data)) return data as Job[];
  if (data && typeof data === 'object') {
    const body = data as { jobs?: unknown; results?: unknown };
    if (Array.isArray(body.jobs)) return body.jobs as Job[];
    if (Array.isArray(body.results)) return body.results as Job[];
  }
  return [];
}

export function openingsPath(keyword: string, location: string, limit = MAX_OPENINGS): string {
  const params = new URLSearchParams({
    keyword: (keyword || '').trim(),
    location: (location || '').trim(),
    limit: String(limit),
  });
  return `/job_boards?${params.toString()}`;
}

export interface OpeningMatch {
  /** 0 to 100, or null when the posting names none of the listed skills. */
  score: number | null;
  matched: string[];
  missing: string[];
}

/** The skill match /match_openings added to an opening, or null for a plain opening. */
export function openingMatch(job: Job): OpeningMatch | null {
  if (!job || !('skillMatch' in job)) return null;
  return {
    score: asScore(job.skillMatch),
    matched: skillList(job.matchedSkills),
    missing: skillList(job.missingSkills),
  };
}

export function skillMatchLabel(match: OpeningMatch): string {
  return match.score === null ? 'No listed skills' : `${match.score}% skill match`;
}

/** One line naming the skills found in the resume, or '' when it was not matched. */
export function resumeSkillsSummary(data: JobBoardsResponse): string {
  if (!data || !('resumeSkills' in data)) return '';
  const skills = Array.isArray(data.resumeSkills)
    ? data.resumeSkills.filter((item): item is string => typeof item === 'string' && item !== '')
    : [];
  if (!skills.length) {
    return 'We could not find any skills from our list in your resume, so each opening shows what it asks for.';
  }
  return `Your resume names ${skills.join(', ')}. Openings are ranked by how many of their listed skills you have.`;
}

/** What the search page says once a search ends. */
/**
 * The largest resume the search sends. The hosted backend is a Vercel
 * function, which refuses bodies over 4.5 MB with a page that explains
 * nothing, and Project/backend.py keeps resumes to the same 4 MB.
 */
export const MAX_RESUME_BYTES = 4_000_000;

/** Why a resume of this many bytes cannot be sent, or null when it can. */
export function resumeSizeProblem(bytes: number): string | null {
  if (bytes <= MAX_RESUME_BYTES) return null;
  // Round up so a file just over the limit never reads as 4.0 MB.
  const megabytes = (Math.ceil(bytes / 100_000) / 10).toFixed(1);
  return `Your resume is ${megabytes} MB. Upload a PDF of 4 MB or less, for example by saving it again with smaller images.`;
}

export function searchMessage(search: {
  /** Openings matched against the resume, or null when the match failed. */
  matches: number | null;
  /** Whether the browser stored them for the dashboard. */
  kept: boolean;
  /** What /trigger answered, or null when it failed. */
  outcome: { mock: boolean } | null;
  reason: string;
}): { text: string; ok: boolean } {
  const { matches, kept, outcome, reason } = search;
  if (matches === null) {
    if (!outcome) return { text: `The search did not finish. ${reason}`, ok: false };
    const shown = outcome.mock ? 'sample jobs' : 'recent openings without your scores';
    return {
      text: `Your resume could not be matched here, so the dashboard shows ${shown}.`,
      ok: true,
    };
  }
  if (matches === 0) {
    return { text: 'No live openings fit this search. Try a broader role or location.', ok: true };
  }
  if (!kept) {
    return {
      text: 'Your matches are listed below. This browser blocks storage, so the dashboard cannot show them.',
      ok: true,
    };
  }
  const saved = `Your ${matches === 1 ? 'best match is' : `${matches} best matches are`} on your dashboard.`;
  return {
    text: outcome ? saved : `${saved} The detailed scoring did not finish. ${reason}`,
    ok: true,
  };
}

export function postedLabel(iso: string | undefined, now: number = Date.now()): string {
  const time = Date.parse(iso || '');
  if (Number.isNaN(time)) return '';
  const days = Math.floor((now - time) / 86400000);
  if (days <= 0) return 'Posted today';
  if (days === 1) return 'Posted yesterday';
  if (days < 60) return `Posted ${days} days ago`;
  return `Posted ${new Date(time).toISOString().slice(0, 10)}`;
}

export function openingsSummary(
  data: JobBoardsResponse,
  keyword: string,
  location: string,
): string {
  const place = (location || '').trim();
  const where = !place ? '' : /^remote$/i.test(place) ? ' that are remote' : ` in ${place}`;
  const what = keyword ? `${keyword} openings` : 'openings';
  const count = data.count || 0;
  if (!count) return `No live ${what}${where} on the job boards we search right now.`;
  const total = data.total || count;
  const shown = count < total ? `${count} of ${total}` : String(count);
  return `${shown} live ${what}${where} from public company job boards.`;
}
