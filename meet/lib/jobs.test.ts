import { describe, expect, it } from 'vitest';
import {
  asScore,
  breakdown,
  byScore,
  jobsFromResponse,
  jobTitle,
  openingsPath,
  openingMatch,
  openingsSummary,
  resumeSkillsSummary,
  skillMatchLabel,
  overallScore,
  postedLabel,
  safeLink,
  scoreClass,
  skillList,
  truncate,
  areSampleJobs,
  searchMessage,
  resumeSizeProblem,
  MAX_RESUME_BYTES,
} from './jobs';

describe('scores', () => {
  it('clamps and rounds scores and rejects anything that is not a number', () => {
    expect(asScore(91.6)).toBe(92);
    expect(asScore('78')).toBe(78);
    expect(asScore(140)).toBe(100);
    expect(asScore(-3)).toBe(0);
    expect(asScore(null)).toBeNull();
    expect(asScore('')).toBeNull();
    expect(asScore('high')).toBeNull();
    expect(asScore(true)).toBeNull();
  });

  it('prefers resumeScore and falls back to score', () => {
    expect(overallScore({ resumeScore: 64, score: 10 })).toBe(64);
    expect(overallScore({ score: 10 })).toBe(10);
    expect(overallScore({})).toBeNull();
  });

  it('groups scores the same way as the HTML dashboard', () => {
    expect(scoreClass(90)).toBe('high');
    expect(scoreClass(70)).toBe('medium');
    expect(scoreClass(69)).toBe('low');
    expect(scoreClass(null)).toBe('none');
  });

  it('keeps breakdown parts in weight order and skips missing ones', () => {
    const parts = breakdown({ scoreBreakdown: { education: 85, skills: 95, experience: 'n/a' } });
    expect(parts.map((part) => [part.key, part.weight, part.score])).toEqual([
      ['skills', 50, 95],
      ['education', 15, 85],
    ]);
    expect(breakdown({ scoreBreakdown: null })).toEqual([]);
  });

  it('sorts the highest score first and unscored jobs last', () => {
    const jobs = [{ resumeScore: 64 }, {}, { resumeScore: 91 }];
    expect(jobs.sort(byScore).map(overallScore)).toEqual([91, 64, null]);
  });

  it('keeps at most six non-empty skills', () => {
    expect(skillList(['SQL', '', 3, 'a', 'b', 'c', 'd', 'e', 'f'])).toEqual([
      'SQL',
      'a',
      'b',
      'c',
      'd',
      'e',
    ]);
    expect(skillList('SQL')).toEqual([]);
  });
});

describe('text and links', () => {
  it('drops links that are not http or https', () => {
    expect(safeLink('https://example.com/jobs/1')).toBe('https://example.com/jobs/1');
    expect(safeLink('http://example.com')).toBe('http://example.com');
    expect(safeLink('http://example.com', true)).toBe('');
    expect(safeLink('javascript:alert(1)')).toBe('');
    expect(safeLink(undefined)).toBe('');
  });

  it('cuts long text at a word boundary', () => {
    expect(truncate('short', 10)).toBe('short');
    expect(truncate('Build dashboards in SQL and Python', 20)).toBe('Build dashboards in...');
  });

  it('falls back to the snake case fields', () => {
    expect(jobTitle({ job_title: 'Analyst' })).toBe('Analyst');
    expect(jobTitle({})).toBe('Job Title');
  });

  it('reads jobs from every answer shape the backend has used', () => {
    expect(jobsFromResponse({ jobs: [{ jobId: '1' }] })).toHaveLength(1);
    expect(jobsFromResponse({ results: [{ jobId: '1' }, { jobId: '2' }] })).toHaveLength(2);
    expect(jobsFromResponse([{ jobId: '1' }])).toHaveLength(1);
    expect(jobsFromResponse({ error: 'nope' })).toEqual([]);
    expect(jobsFromResponse(null)).toEqual([]);
  });
});

describe('job board openings', () => {
  it('builds the job_boards query', () => {
    expect(openingsPath(' Data Analyst ', 'San Jose, CA')).toBe(
      '/job_boards?keyword=Data+Analyst&location=San+Jose%2C+CA&limit=10',
    );
  });

  it('labels how long ago a job was posted', () => {
    const now = Date.parse('2026-12-04T12:00:00Z');
    expect(postedLabel('2026-12-04T08:00:00Z', now)).toBe('Posted today');
    expect(postedLabel('2026-12-03T08:00:00Z', now)).toBe('Posted yesterday');
    expect(postedLabel('2026-11-24T12:00:00Z', now)).toBe('Posted 10 days ago');
    expect(postedLabel('2026-01-02T12:00:00Z', now)).toBe('Posted 2026-01-02');
    expect(postedLabel('soon', now)).toBe('');
  });

  it('summarises how many openings were found', () => {
    expect(openingsSummary({ count: 0 }, 'Engineer', 'Remote')).toBe(
      'No live Engineer openings that are remote on the job boards we search right now.',
    );
    expect(openingsSummary({ count: 10, total: 42 }, 'Engineer', 'Austin')).toBe(
      '10 of 42 live Engineer openings in Austin from public company job boards.',
    );
    expect(openingsSummary({ count: 3, total: 3 }, '', '')).toBe(
      '3 live openings from public company job boards.',
    );
  });
});

describe('resume skill match on openings', () => {
  it('reads the match only from matched openings', () => {
    expect(openingMatch({ jobTitle: 'Plain opening' })).toBeNull();
    expect(
      openingMatch({ skillMatch: 66.6, matchedSkills: ['Python', 3], missingSkills: ['Go'] }),
    ).toEqual({ score: 67, matched: ['Python'], missing: ['Go'] });
    expect(openingMatch({ skillMatch: null })).toEqual({ score: null, matched: [], missing: [] });
  });

  it('labels the match and postings that list no known skill', () => {
    expect(skillMatchLabel({ score: 67, matched: [], missing: [] })).toBe('67% skill match');
    expect(skillMatchLabel({ score: null, matched: [], missing: [] })).toBe('No listed skills');
  });

  it('names the resume skills only when the openings were matched', () => {
    expect(resumeSkillsSummary({ count: 1 })).toBe('');
    expect(resumeSkillsSummary({ resumeSkills: ['Python', 'SQL', 7] })).toBe(
      'Your resume names Python, SQL. Openings are ranked by how many of their listed skills you have.',
    );
    expect(resumeSkillsSummary({ resumeSkills: [] })).toMatch(/could not find any skills/);
  });
});

describe('what a search tells the visitor', () => {
  const live = { mock: false };
  const mock = { mock: true };

  it('counts the matches waiting on the dashboard', () => {
    const search = { matches: 10, kept: true, outcome: mock, reason: '' };
    expect(searchMessage(search).text).toBe('Your 10 best matches are on your dashboard.');
    expect(searchMessage({ ...search, matches: 1 }).text).toContain('best match is');
  });

  it('says so when the dashboard has samples instead', () => {
    const search = { matches: null, kept: false, outcome: mock, reason: '' };
    expect(searchMessage(search).text).toContain('sample jobs');
    expect(searchMessage({ ...search, outcome: live }).text).toContain('recent openings');
  });

  it('keeps the matches when only the scoring failed', () => {
    const search = { matches: 4, kept: true, outcome: null, reason: 'The backend answered 502' };
    const message = searchMessage(search);
    expect(message.ok).toBe(true);
    expect(message.text).toContain('on your dashboard');
    expect(message.text).toContain('502');
  });

  it('explains an empty search, blocked storage and a failed search', () => {
    const search = { matches: 0, kept: true, outcome: mock, reason: '' };
    expect(searchMessage(search).text).toContain('No live openings fit');
    expect(searchMessage({ ...search, matches: 3, kept: false }).text).toContain('blocks storage');
    const failed = { matches: null, kept: false, outcome: null, reason: 'Not a PDF' };
    expect(searchMessage(failed)).toEqual({
      text: 'The search did not finish. Not a PDF',
      ok: false,
    });
  });

  it('knows sample jobs from real ones', () => {
    expect(areSampleJobs([{ jobId: 'mock-1001', mock: true }])).toBe(true);
    expect(areSampleJobs([{ jobId: 'ashby-ramp-1' }])).toBe(false);
    expect(areSampleJobs([])).toBe(false);
  });
});

describe('resumeSizeProblem', () => {
  it("stays under the backend limit, which stays under Vercel's 4.5 MB body limit", () => {
    expect(MAX_RESUME_BYTES).toBe(4_000_000);
  });

  it('lets a resume of 4 MB or less through', () => {
    expect(resumeSizeProblem(250_000)).toBeNull();
    expect(resumeSizeProblem(MAX_RESUME_BYTES)).toBeNull();
  });

  it('says how big a larger resume is and what to do about it', () => {
    expect(resumeSizeProblem(MAX_RESUME_BYTES + 1)).toBe(
      'Your resume is 4.1 MB. Upload a PDF of 4 MB or less, for example by saving it again with smaller images.',
    );
    expect(resumeSizeProblem(6_240_000)).toMatch(/^Your resume is 6.3 MB\./);
  });
});
